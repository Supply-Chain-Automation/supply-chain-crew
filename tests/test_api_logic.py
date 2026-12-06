"""Disruption Desk API: rules that need no database (formula, status mapping, role rules, sessions, validation)."""
import time
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from api import logic, repo, security
from api.app import create_app
from api.config import COOKIE_NAME
from api.runner import build_command
from schemas import policy_constants as pc

NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------ SOP-SC-014 3.2 / 3.3 arithmetic
@pytest.mark.parametrize("delay,cover,daily,moq,gap,short,qty", [
    (21, 12.0, 1200, 2000, 14, 16800, 22000),      # README demo: P-1001 via S201
    (21, 8.0, 1200, 1000, 18, 21600, 26000),       # P-3002 via S301
    (21, 18.0, 1200, 1000, 8, 9600, 12000),        # P-2001 via S202
    (21, 21.0, 2400, 3000, 5, 12000, 15000),       # P-1002 via S201
])
def test_part_math_matches_the_demo_scenario(delay, cover, daily, moq, gap, short, qty):
    m = logic.part_math(delay, cover, daily, moq)
    assert (m["gap_days"], m["shortfall_units"], m["rfq_qty"]) == (gap, short, qty)
    assert f"= {qty:,}" in m["formula"] and "ceil(" in m["formula"]


def test_part_math_no_shortfall_and_no_delay():
    m = logic.part_math(21, 35.0, 1200, 5000)               # P-3001: stays on watch
    assert m["gap_days"] == -9 and m["shortfall_units"] == 0 and m["rfq_qty"] is None
    n = logic.part_math(None, 12.0, 1200, 2000)
    assert n["gap_days"] is None and n["shortfall_units"] is None and n["rfq_qty"] is None


def test_part_math_uses_policy_constants():
    assert pc.BUFFER_DAYS == 5 and pc.QTY_UPLIFT == 1.2
    m = logic.part_math(10, 10.0, 100, 50)                  # gap 5 -> 500 units -> 600 -> ceil(600/50)*50
    assert (m["gap_days"], m["shortfall_units"], m["rfq_qty"]) == (5, 500, 600)


ERP = {"part_id": "P-1001", "part_name": "32-bit Automotive MCU", "is_critical": True, "on_hand": 14400, "daily": 1200}
RFQ = {"supplier_id": "S201", "part_id": "P-1001", "justification": "SOP-SC-014 3.3 quantity; SOP-SC-014 section 3.4 AVL"}


def test_part_row_rfq_and_erp_match():
    row = logic.build_part_row(ERP, {"part_id": "P-1001", "days_of_cover": 12.0, "shortfall_units": 16800}, 21, RFQ, 2000, 2, "lane", True, False)
    assert row["action"] == "RFQ" and row["rfq_qty"] == 22000 and row["supplier_id"] == "S201" and row["erp_matched"]
    assert row["gap_days"] == 14 and row["buffer_days"] == 5 and row["daily_consumption"] == 1200
    assert "SOP-SC-014 3.4" in row["clauses"] and "SOP-SC-014 4.7" in row["clauses"]


def test_part_row_unmatched_and_review_and_watch():
    stale = logic.build_part_row(ERP, {"part_id": "P-1001", "days_of_cover": 30.0, "shortfall_units": 1}, 21, None, None, 0, "lane")
    assert not stale["erp_matched"] and stale["action"] == "REVIEW"
    unknown = logic.build_part_row(None, {"part_id": "P-9999", "part_name": "Ghost", "days_of_cover": 3}, 21, None, None, 0, "lane")
    assert not unknown["erp_matched"] and unknown["gap_days"] is None and unknown["action"] == "REVIEW"
    watch = logic.build_part_row({**ERP, "on_hand": 42000}, {"part_id": "P-1001", "days_of_cover": 35.0}, 21, None, None, 1, "lane")
    assert watch["action"] == "WATCH" and watch["shortfall_units"] == 0
    shortfall_no_rfq = logic.build_part_row(ERP, {"part_id": "P-1001", "days_of_cover": 12.0}, 21, None, None, 0, "supplier")
    assert shortfall_no_rfq["action"] == "REVIEW" and shortfall_no_rfq["matched_by"] == "supplier"
    assert logic.build_part_row(ERP, {"part_id": "P-1001"}, None, None, None, 0, "lane")["action"] == "NONE"


# ------------------------------------------------------------------ database state -> contract event_status
@pytest.mark.parametrize("delivery,appr,released,action,impact,hint,want", [
    ("PENDING", "PENDING", None, "RFQ", None, None, "RECORDING"),
    ("QUEUED", "PENDING", None, "RFQ", None, None, "QUEUED"),
    ("DEAD", "PENDING", None, "RFQ", None, None, "DEAD"),
    ("REJECTED", "PENDING", None, "RFQ", None, None, "REJECTED_BY_WORKFLOW"),
    ("DELIVERED", "PENDING", None, "RFQ", None, None, "WAITING_APPROVAL"),
    ("DELIVERED", "ESCALATED", None, "RFQ", None, None, "ESCALATED"),
    ("DELIVERED", "HELD", None, "RFQ", None, None, "HELD"),
    ("DELIVERED", "APPROVED", None, "RFQ", None, None, "APPROVED_RELEASE_PENDING"),
    ("DELIVERED", "APPROVED", NOW, "RFQ", None, None, "APPROVED_RELEASED"),
    ("DELIVERED", "REJECTED", None, "RFQ", None, None, "REJECTED"),
    ("DELIVERED", None, None, "MONITOR_ONLY", None, None, "NO_ACTION"),
    ("DELIVERED", None, None, "CONTINGENCY_PLAN", "BACKUP_WEAKENED", None, "BACKUP_WEAKENED"),
    ("DELIVERED", None, None, "MONITOR_ONLY", None, "UNCONFIRMED", "UNCONFIRMED"),
    ("DELIVERED", None, None, "MONITOR_ONLY", None, "ANALYST_REVIEW", "ANALYST_REVIEW"),
    ("DELIVERED", None, None, "MONITOR_ONLY", None, "DROP TABLE", "NO_ACTION"),
])
def test_event_status_mapping(delivery, appr, released, action, impact, hint, want):
    assert logic.event_status(delivery, appr, released, action, impact, hint) == want


def test_next_step_text():
    assert logic.next_step("PENDING", 1, None) == f"then escalates to {pc.APPROVER_HEAD}"
    assert logic.next_step("ESCALATED", 2, None) == f"then escalates to {pc.APPROVER_CFO}"
    assert "held" in logic.next_step("PENDING", 3, None) and "automatically" in logic.next_step("PENDING", 3, None)
    assert "released" in logic.next_step("APPROVED", 3, NOW) and "pending" in logic.next_step("APPROVED", 3, None)


# ------------------------------------------------------------------ who may decide (UI hint; the database is the authority)
def test_can_decide_rules():
    ok, why = logic.can_decide("cfo", pc.APPROVER_CFO, pc.APPROVER_CFO, "PENDING", "DELIVERED")
    assert ok and why is None
    assert logic.can_decide("cfo", pc.APPROVER_CFO, pc.APPROVER_OPS, "ESCALATED", "DELIVERED")[0]          # authority above is fine
    ok, why = logic.can_decide("ops_manager", pc.APPROVER_OPS, pc.APPROVER_CFO, "PENDING", "DELIVERED")
    assert not ok and pc.APPROVER_CFO in why
    assert not logic.can_decide("analyst", None, pc.APPROVER_OPS, "PENDING", "DELIVERED")[0]
    assert not logic.can_decide("cfo", pc.APPROVER_CFO, pc.APPROVER_CFO, "APPROVED", "DELIVERED")[0]
    assert not logic.can_decide("cfo", pc.APPROVER_CFO, pc.APPROVER_CFO, "PENDING", "QUEUED")[0]
    assert logic.can_decide("cfo", pc.APPROVER_CFO, pc.APPROVER_CFO, "HELD", "DELIVERED")[0]              # a person may resolve HELD


def test_banner_prefers_held_then_least_time():
    mk = lambda eid, st, left: {"event_id": eid, "status": st, "seconds_left": left, "total_inr": 100.0, "required_level": "CFO"}
    assert logic.banner_for([]) is None
    assert logic.banner_for([mk("A", "APPROVED_RELEASED", None)]) is None
    b = logic.banner_for([mk("A", "WAITING_APPROVAL", 9000), mk("B", "WAITING_APPROVAL", 600)])
    assert b["event_id"] == "B" and b["level"] == "warn"
    assert logic.banner_for([mk("A", "WAITING_APPROVAL", 9000), mk("H", "HELD", None)])["level"] == "error"


def test_coverage_rows():
    ev = [{"kind": "search", "family": "PORT_SHIPPING", "level": "info", "text": "q", "data": {"sources": 4}},
          {"kind": "search", "family": "PORT_SHIPPING", "level": "info", "text": "q", "data": {"sources": 2, "events": 1}},
          {"kind": "recovery", "family": "LABOUR", "level": "warn", "text": "SEARCH UNAVAILABLE: all providers failed", "data": {"sources": 0}},
          {"kind": "search", "family": "WEATHER_DISASTER", "level": "info", "text": "q", "data": {"sources": 3, "result": "UNCONFIRMED"}},
          {"kind": "log", "family": None, "level": "info", "text": "x", "data": None}]
    rows = {r["family"]: r for r in logic.coverage_rows(ev)}
    assert rows["PORT_SHIPPING"] == {"family": "PORT_SHIPPING", "searches": 2, "sources_read": 6, "events": 1, "result": "EVENTS"}
    assert rows["LABOUR"]["result"] == "UNAVAILABLE" and rows["WEATHER_DISASTER"]["result"] == "UNCONFIRMED"


def test_summary_from_row_uses_payload_when_present_else_null():
    base = {"event_id": "SCD-20261001-ABCDEF", "created_at": NOW, "updated_at": NOW, "action_type": "RFQ", "severity": "L2",
            "total_value_inr": 100, "approver": pc.APPROVER_OPS, "delivery_status": "DELIVERED", "approval_status": "PENDING",
            "required_level": pc.APPROVER_OPS, "deadline_at": NOW, "seconds_left": 300, "released_at": None, "escalations": 0,
            "payload": {"disruption_summary": "Typhoon closes Kaohsiung. More text.", "affected_parts": [{"projected_delay_days": 21}], "rfqs": [{}]}}
    s = logic.summary_from_row(base)
    assert s["family"] is None and s["impact_kind"] is None and s["scope"] is None
    assert s["title"] == "Typhoon closes Kaohsiung." and s["worst_case_delay_days"] == 21 and s["seconds_left"] == 300
    base["payload"] |= {"event_family": "WEATHER_DISASTER", "impact_kind": "DELAY", "scope": {"kind": "lane", "label": "Taiwan ports"}}
    s = logic.summary_from_row(base)
    assert (s["family"], s["impact_kind"], s["scope"]) == ("WEATHER_DISASTER", "DELAY", {"kind": "lane", "label": "Taiwan ports"})
    base["payload"] |= {"event_family": "BOGUS", "scope": {"kind": "planet", "label": "x"}}
    assert logic.summary_from_row(base)["family"] is None and logic.summary_from_row(base)["scope"] is None


def test_clean_line_strips_ansi():
    assert logic.clean_line("\x1b[96m[11:00:00] [BOOT]\x1b[0m hello\r\n") == "[11:00:00] [BOOT] hello"


def test_run_command_is_an_argument_list():
    c = build_command("replay", "typhoon; rm -rf /", True)
    assert ["--scout-report", "samples/scout_typhoon.md"] == c[c.index("--scout-report"):c.index("--scout-report") + 2]
    assert c[-1] == "--simulate-search-failure"
    assert "typhoon; rm -rf /" in c and "main.py" in c                      # one argv element, never a shell string
    assert "--scout-report" not in build_command("live", "", False)


# ------------------------------------------------------------------ passwords and sessions
def test_password_hash_roundtrip():
    h = security.hash_password("demo", "00" * 16, 1000)
    assert security.verify_password("demo", h) and not security.verify_password("Demo", h)
    assert not security.verify_password("demo", None) and not security.verify_password("demo", "garbage")


def test_seeded_demo_hash_in_migration_verifies():
    import os, re
    sql = open(os.path.join(os.path.dirname(__file__), "..", "db", "migrations", "V006__disruption_desk.sql"), encoding="utf-8").read()
    hashes = re.findall(r"'(pbkdf2_sha256\$[^']+)'", sql)
    assert len(hashes) == 8 and all(security.verify_password("demo", h) for h in hashes)


def test_session_token_tamper_and_expiry():
    t = security.make_token(7)
    assert security.read_token(t) == 7
    assert security.read_token(t[:-2] + "xx") is None and security.read_token("a.b") is None and security.read_token(None) is None
    payload, sig = t.split(".")
    assert security.read_token(security.make_token(8).split(".")[0] + "." + sig) is None       # signature bound to the payload
    assert security.read_token(security.make_token(7, now=time.time() - 9 * 3600)) is None      # expired


# ------------------------------------------------------------------ HTTP rules that fire before any database access
USERS = {1: {"id": 1, "name": "A", "email": "a@x", "role": "analyst", "approver_level": None, "active": True},
         2: {"id": 2, "name": "O", "email": "o@x", "role": "ops_manager", "approver_level": pc.APPROVER_OPS, "active": True},
         3: {"id": 3, "name": "B", "email": "b@x", "role": "buyer", "approver_level": None, "active": True},
         4: {"id": 4, "name": "D", "email": "d@x", "role": "admin", "approver_level": None, "active": True}}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(repo, "user_by_id", lambda uid: USERS.get(uid))
    return TestClient(create_app(), raise_server_exceptions=False)


def as_user(client, uid):
    client.cookies.set(COOKIE_NAME, security.make_token(uid))
    return client


def test_live_needs_no_session_everything_else_does(client):
    assert client.get("/api/health/live").json() == {"ok": True}
    r = client.get("/api/overview")
    assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHENTICATED"
    assert TestClient(create_app()).get("/api/me", headers={"Cookie": f"{COOKIE_NAME}=forged.value"}).status_code == 401


def test_role_rules(client):
    as_user(client, 3)                                                       # buyer
    assert client.post("/api/runs", json={"mode": "replay"}).status_code == 403
    assert client.get("/api/audit").status_code == 403
    assert client.get("/api/admin/routes").status_code == 403
    assert client.post("/api/approvals/SCD-20261001-ABCDEF/decision", json={"decision": "APPROVE", "idempotency_key": "k1"}).status_code == 403
    as_user(client, 1)                                                       # analyst: may run, may not decide or administer
    assert client.post("/api/approvals/SCD-20261001-ABCDEF/decision", json={"decision": "APPROVE", "idempotency_key": "k1"}).status_code == 403
    assert client.get("/api/admin/dlq").status_code == 403
    as_user(client, 2)                                                       # ops manager: no runs, no admin
    assert client.post("/api/runs", json={"mode": "live"}).status_code == 403
    assert client.post("/api/approvals/SCD-20261001-ABCDEF/remind").status_code != 403     # approvers may remind
    as_user(client, 3)
    assert client.post("/api/approvals/SCD-20261001-ABCDEF/remind").status_code == 403     # buyers may not
    as_user(client, 2)
    assert client.get("/api/admin/health").status_code == 403


def test_request_validation_and_reject_note_rule(client):
    as_user(client, 2)
    ev = "/api/approvals/SCD-20261001-ABCDEF/decision"
    r = client.post(ev, json={"decision": "REJECT", "note": "short", "idempotency_key": "k1"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "NOTE_REQUIRED"
    assert client.post(ev, json={"decision": "MAYBE", "idempotency_key": "k1"}).json()["error"]["code"] == "VALIDATION_ERROR"
    assert client.post(ev, json={"decision": "APPROVE"}).status_code == 422                 # idempotency_key is mandatory
    as_user(client, 1)
    assert client.post("/api/runs", json={"mode": "turbo"}).status_code == 422


def test_signals_are_phase_two(client):
    as_user(client, 1)
    for call in (client.get, client.post):
        r = call("/api/signals")
        assert r.status_code == 501 and r.json()["error"]["code"] == "NOT_IMPLEMENTED"


def test_brief_text_survives_rfq_lines_with_missing_numbers():
    row = {"payload": {"disruption_summary": "Partial record", "disruption_location": "Taiwan",
                       "rfqs": [{"supplier_id": "S201", "part_id": "P-1001", "quantity": None, "unit_price_inr": None}]},
           "severity": "L2", "action_type": "RFQ", "required_level": "Chief Financial Officer", "total_value_inr": None}
    text = logic.brief_text(row)
    assert "S201 / P-1001" in text and "n/a units" in text and "Total RFQ value: INR n/a" in text


def test_news_from_payload_keeps_text_and_safe_links_only():
    n = logic.news_from_payload({"disruption_summary": " Typhoon shuts ports. ", "disruption_location": "Kaohsiung",
                                 "sources": ["https://www.reuters.com/a", "javascript:alert(1)", "https://www.reuters.com/a"]})
    assert n == {"summary": "Typhoon shuts ports.", "location": "Kaohsiung", "sources": [{"url": "https://www.reuters.com/a", "domain": "reuters.com"}]}
    assert logic.news_from_payload({}) is None


def test_news_from_payload_includes_scraped_items_and_meta():
    n = logic.news_from_payload({
        "disruption_summary": "Taiwan typhoon.",
        "disruption_location": "Taiwan",
        "news_items": [{"title": "Typhoon hits port", "url": "https://reuters.com/1", "outlet": "Reuters", "domain": "reuters.com", "age_days": 2.0, "excerpt": "Port shut."}],
        "news_meta": {"method": "duckduckgo", "scraped_at": "2026-12-06T10:00:00Z", "outlets": 2, "confirmed": True},
        "sources": ["https://reuters.com/1", "https://apnews.com/2"],
    })
    assert n["confirmed"] is True and n["outlets"] == 2 and n["method"] == "duckduckgo"
    assert n["sources"][0]["title"] == "Typhoon hits port" and n["sources"][0]["outlet"] == "Reuters"
    assert n["sources"][1] == {"url": "https://apnews.com/2", "domain": "apnews.com"}


def test_derive_title_impact_line_and_story():
    assert logic.inr_words(13_301_000) == "Rs 1.33 crore"
    assert logic.inr_words(3_620_000) == "Rs 36.2 lakh"
    assert logic.derive_title({}, 9_944_000, "RFQ").startswith("Test record: RFQ of Rs 99.4 lakh")
    p = {
        "scope": {"kind": "lane", "label": "Taiwan ports"},
        "affected_parts": [{"part_id": "P-3002", "part_name": "6-axis IMU Sensor Module", "days_of_cover": 8.0, "projected_delay_days": 12}],
        "news_items": [
            {"title": "Typhoon shuts Kaohsiung", "url": "https://reuters.com/1", "outlet": "Reuters", "domain": "reuters.com", "age_days": 4.0},
            {"title": "Taiwan ports closed by typhoon", "url": "https://apnews.com/2", "outlet": "AP", "domain": "apnews.com", "age_days": 4.0},
        ],
        "news_meta": {"outlets": 3, "confirmed": True},
    }
    assert logic.derive_title(p) == "Taiwan ports: 6-axis IMU Sensor Module at 8 days of cover"
    assert "9 days short" in logic.impact_line(p)
    summ = logic.summary_from_row({"event_id": "SCD-20261206-AAAAAA", "created_at": NOW, "updated_at": NOW, "action_type": "RFQ",
                                   "severity": "L2", "total_value_inr": 13_301_000, "approver": pc.APPROVER_CFO,
                                   "delivery_status": "DELIVERED", "approval_status": "PENDING", "required_level": pc.APPROVER_CFO,
                                   "deadline_at": NOW, "seconds_left": 14400, "released_at": None, "escalations": 0, "payload": p})
    parts = [logic.build_part_row({"part_id": "P-3002", "part_name": "6-axis IMU Sensor Module", "is_critical": True, "on_hand": 9600, "daily": 1200},
                                  p["affected_parts"][0], 12, {"supplier_id": "S301", "justification": "SOP-SC-014 3.3"}, 1000, 1, "lane")]
    rfqs = [{"part_id": "P-3002", "supplier_id": "S301", "supplier_name": "Bengaluru Embedded Systems", "quantity": 13000, "est_value_inr": 9685000}]
    story = logic.story_from_event(summ, parts, rfqs, {"required_level": pc.APPROVER_CFO, "window_hours": 8.0}, p)
    assert len(story["steps"]) == 4
    assert "confirmed under SOP-SC-014 2.3" in story["steps"][0]["t"]
    assert "planning estimate" in story["steps"][1]["t"]
    assert "Nothing is sent until a person approves" in story["steps"][2]["t"]
    assert len(story["numbers"]) == 3
