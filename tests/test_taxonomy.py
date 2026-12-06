"""E1-E3: taxonomy, Scout parser (new and old format), incident grouping, search plan, payload tags, policy rules, replay samples."""
import copy
import os
import re
from datetime import date

import pytest

from schemas import ingress, policy_check, taxonomy
from schemas.payload import ActionPayload
from tests.js_harness import run_node
from tests.test_ingress import ERP as OLD_ERP, SCOUT_OK, URLS, analyst
from tests.test_exposure import SNAP

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
TODAY = date(2026, 12, 5)
SOP = "SOP-SC-014_Supply_Disruption_Response.pdf"


def sample(name):
    return open(os.path.join(ROOT, "samples", name), encoding="utf-8").read()


def seen(text):
    return set(ingress._URL.findall(text))


# ------------------------------------------------------------------ taxonomy data
def test_taxonomy_matches_the_contract():
    assert taxonomy.FAMILIES == ("PORT_SHIPPING", "WEATHER_DISASTER", "TRADE_GEOPOLITICS", "LABOUR", "SUPPLIER_SPECIFIC",
                                 "MATERIALS_PRICE", "INFRASTRUCTURE", "HEALTH_SAFETY")
    assert taxonomy.IMPACT_KINDS == ("DELAY", "SUPPLY_CUT", "BACKUP_WEAKENED", "COST", "QUALITY")
    assert set(taxonomy.FAMILY_SWEEPS) == set(taxonomy.FAMILIES)


@pytest.mark.parametrize("text,fam", [
    ("weather (typhoon) - port closure", "WEATHER_DISASTER"), ("port congestion/closure", "PORT_SHIPPING"), ("strike", "LABOUR"),
    ("geopolitical/trade", "TRADE_GEOPOLITICS"), ("export ban on cells", "TRADE_GEOPOLITICS"), ("factory fire", "SUPPLIER_SPECIFIC"),
    ("lithium price spike", "MATERIALS_PRICE"), ("grid power outage", "INFRASTRUCTURE"), ("covid lockdown", "HEALTH_SAFETY"), ("something odd", None)])
def test_legacy_type_maps_to_a_family(text, fam):
    assert taxonomy.infer_family(text) == fam


def test_normalisers_and_l3_types():
    assert taxonomy.normalize_family("port shipping") == "PORT_SHIPPING" and taxonomy.normalize_family("weather") is None
    assert taxonomy.normalize_impact("backup-weakened") == "BACKUP_WEAKENED"
    assert taxonomy.forces_l3("export ban on cells") and taxonomy.forces_l3("supplier force majeure notice") and taxonomy.forces_l3("port blockade")
    assert not taxonomy.forces_l3("export curbs, licence required")


def test_scope_parsing_and_labels():
    sc = taxonomy.parse_scope("lane=Yantian, Shenzhen; suppliers=S401, s402; categories=Battery")
    assert sc == {"lanes": ["Yantian", "Shenzhen"], "supplier_ids": ["S401", "S402"], "part_categories": ["Battery"]}
    assert taxonomy.scope_payload(sc)["kind"] == "supplier" and taxonomy.scope_label({"lanes": ["Taiwan ports"]}) == "Taiwan ports"
    assert taxonomy.scope_kind({"part_categories": ["Battery"]}) == "category"
    for bad in ("", "lane", "suppliers=Penang", "colour=red"):
        with pytest.raises(ValueError):
            taxonomy.parse_scope(bad)


# ------------------------------------------------------------------ parser
def test_old_report_without_new_lines_still_parses_with_best_effort_family():
    rep = ingress.parse_scout_report(sample("scout_typhoon.md"))
    assert all(e.legacy and e.family == "WEATHER_DISASTER" and e.impact_kind == "DELAY" for e in rep.events)
    assert rep.events[0].scope["lanes"] == ["Taiwan"] and rep.worst_case == 21


def test_new_format_fields_are_parsed():
    rep = ingress.parse_scout_report(sample("scout_strike_yantian.md"))
    e = rep.events[0]
    assert (e.family, e.impact_kind, e.worst_case, e.legacy) == ("LABOUR", "DELAY", 10, False) and e.scope["lanes"] == ["Yantian"]


@pytest.mark.parametrize("mutate,needle", [
    (lambda s: s.replace("Family: LABOUR", "Family: STRIKES"), "not one of PORT_SHIPPING"),
    (lambda s: s.replace("Family: LABOUR\n", ""), "missing 'Family'"),
    (lambda s: s.replace("Impact kind: DELAY", "Impact kind: LATE"), "not one of DELAY"),
    (lambda s: s.replace("Impact kind: DELAY\n", ""), "missing 'Impact kind'"),
    (lambda s: s.replace("Scope: lane=Yantian\n", ""), "missing 'Scope'"),
    (lambda s: s.replace("lane=Yantian", "suppliers=Penang"), "not like S101"),
    (lambda s: s.replace("Delay range: 7-10 days | Worst-case delay: 10 days", "Delay range: n/a | Worst-case delay: n/a"), "never n/a"),
])
def test_new_format_errors_are_actionable(mutate, needle):
    with pytest.raises(ValueError) as e:
        ingress.parse_scout_report(mutate(sample("scout_strike_yantian.md")))
    assert needle in str(e.value)


def test_non_delay_kinds_may_omit_the_delay():
    for name, kind in (("scout_fire_penang.md", "BACKUP_WEAKENED"), ("scout_export_curbs.md", "SUPPLY_CUT")):
        rep = ingress.parse_scout_report(sample(name))
        e = rep.events[0]
        assert e.impact_kind == kind and e.worst_case is None and rep.worst_case == 0


# ------------------------------------------------------------------ grouping (two-source rule)
def test_same_storm_with_different_wording_is_one_incident():
    a = sample("scout_strike_yantian.md").replace("LABOUR", "WEATHER_DISASTER").replace("dockworkers strike", "typhoon")
    two = a.replace("## Verdict", """2. Location/port: Shenzhen | Country: China
   Family: WEATHER_DISASTER
   Type: tropical cyclone shuts terminals
   Impact kind: DELAY
   Scope: lane=Yantian
   Date: 2026-12-02
   Delay range: 7-10 days | Worst-case delay: 10 days
   Confidence: high
   Sources: https://example.net/cyclone-terminals
## Verdict""")
    rep = ingress.parse_scout_report(two)
    assert rep.events[0].key == rep.events[1].key
    one_source = two.replace(", https://example.org/shenzhen-port-strike-delays", "").replace("https://example.net/cyclone-terminals", "https://example.com/yantian-dockworkers-strike")
    _, errs = ingress.check_scout_report(one_source, seen(one_source), TODAY)
    assert any("SOP 2.3" in e for e in errs)


def test_different_incidents_on_the_same_day_do_not_merge():
    a = ingress.parse_scout_report(sample("scout_strike_yantian.md")).events[0]
    b = ingress.parse_scout_report(sample("scout_strike_yantian.md").replace("LABOUR", "WEATHER_DISASTER")).events[0]
    c = ingress.parse_scout_report(sample("scout_strike_yantian.md").replace("lane=Yantian", "lane=Kaohsiung")).events[0]
    assert len({a.key, b.key, c.key}) == 3
    one = sample("scout_strike_yantian.md").replace("Family: LABOUR", "Family: WEATHER_DISASTER").replace("## Verdict", """2. Location/port: Yantian | Country: China
   Family: LABOUR
   Type: strike
   Impact kind: DELAY
   Scope: lane=Yantian
   Date: 2026-12-02
   Delay range: 7-10 days | Worst-case delay: 10 days
   Confidence: high
   Sources: https://example.com/yantian-dockworkers-strike
## Verdict""")
    _, errs = ingress.check_scout_report(one, seen(one), TODAY)       # the LABOUR incident has one domain only: it must not borrow the weather sources
    assert any("labour" in e.lower() or "LABOUR" in e for e in errs if "SOP 2.3" in e)


def test_old_typhoon_report_keeps_its_grouping():
    rep, errs = ingress.check_scout_report(SCOUT_OK, URLS, date(2026, 10, 3))
    assert errs == [] and len({e.key for e in rep.events}) == 1


@pytest.mark.parametrize("name", ["scout_strike_yantian.md", "scout_fire_penang.md", "scout_export_curbs.md"])
def test_samples_pass_the_scout_checks(name):
    text = sample(name)
    rep, errs = ingress.check_scout_report(text, seen(text), TODAY)
    assert errs == [] and rep.material and all("example" in u for e in rep.events for u in e.sources)


# ------------------------------------------------------------------ analyst check with the resolver
def _erp_with_snapshot():
    return dict(OLD_ERP, snapshot=SNAP)


def test_analyst_rows_for_the_strike_sample_use_the_resolver():
    rep = ingress.parse_scout_report(sample("scout_strike_yantian.md"))
    ok = "## Exposed parts\n## Affected open POs\n## Parts not at risk\nP-5001: cover 25 >= 15\n"
    assert ingress.check_analyst_report(ok, rep, _erp_with_snapshot()) == []
    errs = ingress.check_analyst_report(analyst([("P-5001", "Cell", "yes", "S401", 25, 96000, 10, -10, 0)]), rep, _erp_with_snapshot())
    assert any("belongs under 'Parts not at risk'" in e for e in errs)
    errs = ingress.check_analyst_report(analyst([("P-1001", "MCU", "yes", "S101", 12, 1200, 10, 3, 3600)]), rep, _erp_with_snapshot())
    assert any("not matched by any event scope" in e for e in errs)


def test_analyst_accepts_na_for_events_without_delay_and_rejects_invented_numbers():
    rep = ingress.parse_scout_report(sample("scout_export_curbs.md"))
    good = analyst([("P-5001", "Cell", "yes", "S401", 25, 96000, "n/a", "n/a", "n/a")]) + "\n## Eligible backups\n| P-5001 | 0 | category |"
    assert ingress.check_analyst_report(good, rep, _erp_with_snapshot()) == []
    bad = analyst([("P-5001", "Cell", "yes", "S401", 25, 96000, 10, -10, 0)])
    assert any("never invent a delay" in e for e in ingress.check_analyst_report(bad, rep, _erp_with_snapshot()))
    wrong = good.replace("| P-5001 | 0 |", "| P-5001 | 2 |")
    assert any("eligible_backups is 0" in e for e in ingress.check_analyst_report(wrong, rep, _erp_with_snapshot()))


def test_backup_only_event_lists_no_exposed_parts_but_checks_eligible_counts():
    rep = ingress.parse_scout_report(sample("scout_fire_penang.md"))
    raw = "## Exposed parts\n## Eligible backups\n| part_id | eligible_backups | matched_by |\n| P-1002 | 0 | supplier |\n| P-1001 | 1 | supplier |\n"
    assert ingress.check_analyst_report(raw, rep, _erp_with_snapshot()) == []
    errs = ingress.check_analyst_report(analyst([("P-1002", "MOSFET", "yes", "S101", 21, 2400, "n/a", "n/a", "n/a")]), rep, _erp_with_snapshot())
    assert any("only a backup supplier is hit" in e for e in errs)


# ------------------------------------------------------------------ payload, policy check, n8n validator
def base_payload(**kw):
    p = {"action_type": "MONITOR_ONLY", "severity": "L2", "disruption_summary": "Export curbs on battery cells", "disruption_location": "China",
         "sources": ["https://example.com/china-battery-cell-export-curbs"],
         "affected_parts": [{"part_id": "P-5001", "part_name": "Li-ion 21700 Cell", "days_of_cover": 25, "projected_delay_days": 0, "shortfall_units": 0}],
         "rfqs": [], "contingency_actions": [], "approval_authority": "Operations Manager - Procurement",
         "policy_citations": [{"document": SOP, "page": 1, "clause": "Section 2 table"}]}
    p.update(kw)
    return p


SCOPE = {"kind": "category", "label": "Battery parts", "supplier_ids": [], "part_categories": ["Battery"], "lanes": []}
ERP_PC = {("S401", "P-5001"): {"role": "PRIMARY", "avl": "APPROVED", "price": 265, "moq": 1, "email": "x@y.example", "lead_days": 30},
          ("S402", "P-5001"): {"role": "APPROVED_BACKUP", "avl": "CONDITIONAL", "price": 298, "moq": 1, "email": "x@y.example", "lead_days": 20},
          ("S201", "P-1002"): {"role": "APPROVED_BACKUP", "avl": "APPROVED", "price": 655, "moq": 1, "email": "x@y.example", "lead_days": 21},
          ("S101", "P-1002"): {"role": "PRIMARY", "avl": "APPROVED", "price": 610, "moq": 1, "email": "x@y.example", "lead_days": 42},
          "parts": {"P-5001": {"cover": 25.0, "daily": 96000}, "P-1002": {"cover": 21.0, "daily": 2400}}}


def test_old_payloads_without_tags_still_validate():
    p = ActionPayload.model_validate(base_payload())
    assert p.event_family is None and p.impact_kind is None and p.scope is None


def test_payload_accepts_the_contract_tags_and_rejects_bad_ones():
    p = ActionPayload.model_validate(base_payload(event_family="TRADE_GEOPOLITICS", impact_kind="SUPPLY_CUT", scope=SCOPE))
    assert p.scope.kind == "category"
    for bad in (dict(event_family="WEATHER"), dict(impact_kind="LATE"), dict(scope=dict(SCOPE, kind="region")), dict(scope=dict(SCOPE, supplier_ids=["Penang"]))):
        with pytest.raises(Exception):
            ActionPayload.model_validate(base_payload(**bad))


def test_no_rfq_kinds_cannot_carry_rfqs():
    rfq = {"supplier_id": "S402", "supplier_name": "Pune CellWorks", "part_id": "P-5001", "quantity": 100000, "unit_price_inr": 298, "est_value_inr": 29800000,
           "required_within_days": 20, "justification": "SOP-SC-014 3.2 trigger"}
    with pytest.raises(Exception):
        ActionPayload.model_validate(base_payload(action_type="RFQ", impact_kind="COST", rfqs=[rfq]))
    errs = policy_check.check(base_payload(impact_kind="QUALITY", rfqs=[dict(rfq)], approval_authority="Chief Financial Officer"), ERP_PC)
    assert any("never raises an RFQ automatically" in e for e in errs)


def test_export_ban_forces_l3_but_curbs_do_not():
    ban = base_payload(event_family="TRADE_GEOPOLITICS", impact_kind="SUPPLY_CUT", disruption_summary="China announces export ban on battery cells")
    assert any("severity must be L3" in e and "section 2" in e for e in policy_check.check(ban, ERP_PC))
    assert not any("L3" in e for e in policy_check.check(dict(ban, severity="L3"), ERP_PC))
    assert not any("L3" in e for e in policy_check.check(base_payload(event_family="TRADE_GEOPOLITICS", impact_kind="SUPPLY_CUT"), ERP_PC))


def test_supply_cut_derives_a_human_review_line_and_no_rfq():
    p = policy_check.derive(base_payload(event_family="TRADE_GEOPOLITICS", impact_kind="SUPPLY_CUT", scope=SCOPE), ERP_PC)
    assert p["rfqs"] == [] and any("Human review required" in c and "Head of Supply Chain Management" in c for c in p["contingency_actions"])


def test_backup_weakened_states_eligible_backups_per_part():
    p = base_payload(action_type="CONTINGENCY_PLAN", event_family="SUPPLIER_SPECIFIC", impact_kind="BACKUP_WEAKENED",
                     scope={"kind": "supplier", "label": "S201", "supplier_ids": ["S201"], "part_categories": [], "lanes": []},
                     affected_parts=[{"part_id": "P-1002", "part_name": "MOSFET Module", "days_of_cover": 21, "projected_delay_days": 0, "shortfall_units": 0}])
    out = policy_check.derive(p, ERP_PC)
    assert any("P-1002 has 0 eligible backups" in c for c in out["contingency_actions"])
    assert policy_check.check(p, ERP_PC) == []


def test_delay_events_are_unchanged_by_the_tags():
    p = base_payload(severity="L2", impact_kind="DELAY", event_family="LABOUR")
    assert policy_check.check(p, ERP_PC) == [] and policy_check.derive(copy.deepcopy(p), ERP_PC)["contingency_actions"] == []


GOOD_JS = {"action_type": "MONITOR_ONLY", "severity": "L2", "event_id": "SCD-20261203-ABCDEF", "company": "Aravalli Mobility Pvt Ltd", "rfqs": [],
           "approval_authority": "Operations Manager - Procurement", "policy_citations": [{"document": SOP, "page": 1, "clause": "2"}]}


def test_n8n_validator_accepts_old_and_tagged_payloads():
    old = run_node("validate_build.js", [{"body": GOOD_JS}])[0]
    assert old["ok"] and old["event_family"] is None and old["scope"] is None
    new = run_node("validate_build.js", [{"body": dict(GOOD_JS, event_family="LABOUR", impact_kind="DELAY", scope=SCOPE)}])[0]
    assert new["ok"] and new["event_family"] == "LABOUR" and new["scope"]["label"] == "Battery parts"
    nulls = run_node("validate_build.js", [{"body": dict(GOOD_JS, event_family=None, impact_kind=None, scope=None)}])[0]
    assert nulls["ok"]


@pytest.mark.parametrize("extra,needle", [(dict(event_family="WEATHER"), "event_family"), (dict(impact_kind="LATE"), "impact_kind"),
                                          (dict(scope={"kind": "region", "label": "x"}), "scope.kind"), (dict(scope={"kind": "lane", "label": ""}), "scope.label"),
                                          (dict(scope="Taiwan"), "scope must be an object"),
                                          (dict(impact_kind="SUPPLY_CUT", action_type="RFQ"), "never raises RFQs automatically")])
def test_n8n_validator_rejects_bad_tags(extra, needle):
    out = run_node("validate_build.js", [{"body": dict(GOOD_JS, **extra)}])[0]
    assert out["ok"] is False and any(needle in e for e in out["errors"]), out["errors"]


# ------------------------------------------------------------------ watchlist and search plan (E2, E3)
ENT = [dict(supplier_id=f"S{i}01", supplier_name=n, country=c, port=pt, role=r, categories=cats) for i, (n, c, pt, r, cats) in enumerate([
    ("Formosa", "Taiwan", "Kaohsiung", "primary", ["Semiconductor"]), ("Penang Semicon", "Malaysia", "Penang", "backup", ["Semiconductor"]),
    ("Bengaluru Embedded", "India", "Domestic (road)", "backup", ["Semiconductor", "Sensor"]), ("Shenzhen PowerCell", "China", "Yantian", "primary", ["Battery"]),
    ("Pune CellWorks", "India", "Domestic (road)", "backup", ["Battery"])], 1)]


def test_search_plan_has_one_sweep_per_family_then_supplier_and_category_queries(monkeypatch):
    monkeypatch.setenv("SCOUT_MAX_SEARCHES", "40")
    plan = taxonomy.build_search_plan(ENT)
    assert [p["family"] for p in plan[:8]] == list(taxonomy.FAMILIES)
    qs = " | ".join(p["query"] for p in plan)
    for name in ("Formosa", "Penang Semicon", "Bengaluru Embedded", "Pune CellWorks"):      # backups are searched too
        assert name in qs
    assert "Battery" in qs and "Sensor" in qs and len(plan) == 8 + 5 + 3
    assert "Domestic" not in plan[0]["query"] and "Kaohsiung" in plan[0]["query"]


def test_search_plan_is_capped_by_env_default_14(monkeypatch):
    monkeypatch.delenv("SCOUT_MAX_SEARCHES", raising=False)
    assert taxonomy.max_searches() == 14 and len(taxonomy.build_search_plan(ENT)) == 14
    monkeypatch.setenv("SCOUT_MAX_SEARCHES", "10")
    assert len(taxonomy.build_search_plan(ENT)) == 10
    monkeypatch.setenv("SCOUT_MAX_SEARCHES", "junk")
    assert taxonomy.max_searches() == 14


def test_watchlist_lists_primary_and_backup_suppliers_and_has_no_hardcoded_countries(monkeypatch):
    from tools import sql_tools
    monkeypatch.delenv("SCOUT_MAX_SEARCHES", raising=False)
    text = sql_tools.format_watchlist(ENT)
    assert "Penang Semicon (backup, Malaysia, port Penang" in text and "Formosa (primary, Taiwan" in text and "SEARCH PLAN" in text
    src = open(os.path.join(ROOT, "agents", "scout.py"), encoding="utf-8").read()
    assert not re.search(r"Taiwan|China|India", src)


def test_scout_task_mentions_the_cap_and_new_format(monkeypatch):
    from crewai import LLM
    from agents.scout import SCOUT_OUTPUT_FORMAT, build_scout_agent, build_scout_task
    monkeypatch.setenv("SCOUT_MAX_SEARCHES", "9")
    t = build_scout_task(build_scout_agent(LLM(model="ollama/x", base_url="http://localhost:11434")))
    assert "more than 9 searches" in t.description and "{watchlist}" in t.description
    assert all(k in SCOUT_OUTPUT_FORMAT for k in ("Family:", "Impact kind:", "Scope:"))


# ------------------------------------------------------------------ web_search family argument and run log
def test_web_search_family_argument_and_run_log(monkeypatch):
    import tools.search_tool as st
    calls = []
    monkeypatch.setattr(st.run_log, "emit", lambda kind, text, **kw: calls.append((kind, kw)))
    monkeypatch.setenv("SERPER_API_KEY", "x")

    class Fake:
        def __init__(self, **kw): pass
        def results(self, q): return {"news": [{"title": "T", "link": "https://u/1", "snippet": "S", "date": "D", "source": "X"},
                                               {"title": "T2", "link": "https://u/2", "snippet": "S", "date": "D", "source": "X"}]}
    monkeypatch.setattr(st, "GoogleSerperAPIWrapper", Fake)
    assert "https://u/1" in st.web_search.run(query="q one")                        # single-string call still works
    st.web_search.run(query="strike", family="labour")
    st.web_search.run(query="q", family="nonsense")
    assert [c[0] for c in calls] == ["search"] * 3
    assert [c[1]["family"] for c in calls] == [None, "LABOUR", None] and all(c[1]["data"]["sources"] == 2 for c in calls)


def test_web_search_unavailable_emits_a_warning_recovery(monkeypatch):
    import tools.search_tool as st
    calls = []
    monkeypatch.setattr(st.run_log, "emit", lambda kind, text, **kw: calls.append((kind, kw)))
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setitem(__import__("sys").modules, "ddgs", None)
    monkeypatch.setitem(__import__("sys").modules, "duckduckgo_search", None)
    out = st.web_search.run(query="q", family="PORT_SHIPPING")
    assert out.startswith("SEARCH UNAVAILABLE")
    assert calls[-1][0] == "recovery" and calls[-1][1]["level"] == "warn" and calls[-1][1]["family"] == "PORT_SHIPPING"
