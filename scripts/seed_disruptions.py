"""Seed the Disruption Desk with real, news-backed disruption records (no model needed).

For each scenario below: scrape live news (tools/news_fetch.py) -> keep the scenario only if real, recent, relevant stories exist
-> resolve exposure from the live ERP -> compute the SOP-SC-014 maths -> write an ActionPayload-valid record into action_log
the same way the n8n workflow does (status DELIVERED, which opens the approval).

The delay figures are PLANNING ASSUMPTIONS (the Scout's upper-end estimate); the news, dates and links are scraped.
Run:  python -m scripts.seed_disruptions [--dry-run] [--only KEY]      Safe to repeat: event ids are stable per scenario and day."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from datetime import date

from sqlalchemy import text

from schemas.payload import ActionPayload
from schemas.policy_constants import BUFFER_DAYS, QTY_UPLIFT, approver_for, severity_for
from tools import news_fetch
from tools.db import get_engine
from tools.exposure import load_snapshot, resolve_from_snapshot

DOC14 = "SOP-SC-014_Supply_Disruption_Response.pdf"

SCENARIOS = [
    dict(key="taiwan-typhoon", family="WEATHER_DISASTER", impact="DELAY", title="Typhoon shuts Taiwan: backlog at Kaohsiung and Keelung ports threatens chips, PCBs and sensors",
         location="Taiwan (Kaohsiung, Keelung)", scope=dict(kind="lane", label="Taiwan ports", lanes=["Taiwan"]), delay=12,
         queries=["Taiwan typhoon port shutdown", "Kaohsiung port typhoon", "Keelung port typhoon closure"],
         must=["taiwan", "kaohsiung", "keelung"], boost=["typhoon", "port", "shut", "shipping"], max_age=60,
         contingency=["Ask Taiwan suppliers for a revised ship date once ports reopen (SOP-SC-014 4.3).",
                      "Raise the safety-stock target 30% for affected parts while the event is active (SOP-SC-014 4.2)."]),
    dict(key="us-chip-controls", family="TRADE_GEOPOLITICS", impact="SUPPLY_CUT", title="US tightens chip export controls: Taiwan semiconductor supply could be restricted",
         location="Taiwan / United States", scope=dict(kind="category", label="Semiconductors", part_categories=["Semiconductor"]), delay=0,
         queries=["semiconductor export controls tighten", "chip export controls TSMC restrictions"], must=["export control", "export controls", "tsmc", "chip"],
         boost=["tighten", "restrict", "control", "ban"], max_age=20,
         contingency=["No purchase yet: the rules target advanced AI chips, so automotive MCUs may be unaffected. Procurement to ask Formosa Microchip for written confirmation.",
                      "Analyst to re-check in 7 days; escalate if the rules widen to mature-node chips."]),
    dict(key="china-export-pause", family="TRADE_GEOPOLITICS", impact="SUPPLY_CUT", title="China extends pause on critical-mineral export controls: Shenzhen cell supply stays exposed",
         location="China", scope=dict(kind="supplier", label="Shenzhen PowerCell Co. (S401)", supplier_ids=["S401"]), delay=0,
         queries=["China extends suspension export controls", "China export controls batteries graphite pause"], must=["china"],
         boost=["export control", "suspension", "suspend", "extend", "graphite", "rare earth"], max_age=30,
         contingency=["The pause ends in January: a lapse could cut battery-material exports. Keep the approved backup (Pune CellWorks, conditional) warm.",
                      "Buyer to get a capacity statement from Pune CellWorks before any sign-off decision (Vendor_Contracts_and_AVL)."]),
    dict(key="lithium-price", family="MATERIALS_PRICE", impact="COST", title="Lithium carbonate price swings: battery cell cost pressure on the Li-ion 21700 cell",
         location="China spot market", scope=dict(kind="category", label="Battery cells", part_categories=["Battery"]), delay=0,
         queries=["lithium carbonate price", "lithium battery cell price", "lithium carbonate spot price"], must=["lithium"],
         boost=["price", "prices", "surge", "rally", "spot", "cost", "battery"], max_age=30,
         contingency=["No purchase: stock covers the next 25 days. Finance to review the cell price in the next contract round.",
                      "Analyst to track the weekly price and raise it if it moves more than 10% in a month."]),
    dict(key="chennai-cyclone", family="WEATHER_DISASTER", impact="DELAY", title="Cyclone floods the Ennore road near Chennai port: harness connector deliveries slip",
         location="Chennai, India", scope=dict(kind="lane", label="Chennai port area", lanes=["Chennai"]), delay=6,
         queries=["Chennai cyclone Ennore port", "Chennai port cyclone flood", "Ennore Kamarajar port rain"], must=["chennai", "ennore"],
         boost=["cyclone", "flood", "waves", "rain", "port"], max_age=60,
         contingency=["Cover is enough: no purchase. Buyer to ask Chennai Interconnect for a ship-date confirmation."]),
]


def build(sc: dict, snap: dict, news: dict) -> dict:
    scope = {k: sc["scope"].get(k, []) for k in ("lanes", "supplier_ids", "part_categories")}
    exp = resolve_from_snapshot(snap, scope, sc["delay"])
    parts, rfqs = [], []
    for x in exp["parts"]:
        if not x["primary_hit"]:
            continue
        parts.append(dict(part_id=x["part_id"], part_name=x["part_name"], days_of_cover=round(x["days_of_cover"], 4),
                          projected_delay_days=sc["delay"], shortfall_units=x["shortfall_units"] or 0))
        if sc["impact"] == "DELAY" and (x["gap_days"] or 0) > 0 and x["eligible_backup_ids"]:
            # cheapest approved backup that the event does not touch
            best = min((l for l in snap["links"] if l["part_id"] == x["part_id"] and l["supplier_id"] in x["eligible_backup_ids"]),
                       key=lambda l: l["supplier_id"])
            sp = _supplier_part(snap, best["supplier_id"], x["part_id"])
            qty = math.ceil(x["shortfall_units"] * QTY_UPLIFT / sp["moq"]) * sp["moq"]
            price = float(sp["unit_price_inr"])
            rfqs.append(dict(supplier_id=best["supplier_id"], supplier_name=best["supplier_name"], supplier_email="", part_id=x["part_id"],
                             quantity=qty, unit_price_inr=price, est_value_inr=round(qty * price, 2), required_within_days=max(7, sc["delay"] + BUFFER_DAYS),
                             justification=f"SOP-SC-014 3.2 and 3.3: cover {x['days_of_cover']:g} d is below delay {sc['delay']} + {BUFFER_DAYS} d buffer; "
                                           f"shortfall {x['shortfall_units']:,} x {QTY_UPLIFT:g}, rounded to MOQ {sp['moq']:,}."))
    total = sum(r["est_value_inr"] for r in rfqs)
    items = news["items"]
    cites = [dict(document=DOC14, page=1, clause="2.3")]
    if sc["impact"] == "DELAY":
        cites += [dict(document=DOC14, page=1, clause="3.2"), dict(document=DOC14, page=1, clause="3.3")]
    top = items[0]
    payload = dict(
        action_type="RFQ" if rfqs else ("CONTINGENCY_PLAN" if sc["impact"] != "DELAY" else "MONITOR_ONLY"),
        severity=severity_for(sc["delay"]) if sc["impact"] == "DELAY" else "L1",
        disruption_summary=f"{top['outlet']} reports: {top['title']}. {top['excerpt']}".strip()[:900],
        disruption_location=sc["location"], sources=[i["url"] for i in items], affected_parts=parts, rfqs=rfqs,
        contingency_actions=sc["contingency"] if not rfqs else sc["contingency"][:2],
        approval_authority=approver_for(total) if rfqs else "Operations Manager - Procurement",
        policy_citations=cites, event_family=sc["family"], impact_kind=sc["impact"],
        scope={**sc["scope"], "supplier_ids": sc["scope"].get("supplier_ids", []), "part_categories": sc["scope"].get("part_categories", []),
               "lanes": sc["scope"].get("lanes", [])},
        title=sc["title"], event_status=None if news["confirmation"]["confirmed"] else "UNCONFIRMED",
        news_items=[{k: i.get(k) for k in ("title", "url", "outlet", "domain", "date", "age_days", "excerpt", "article_read")} for i in items],
        news_meta=dict(method=news["method"], scraped_at=news["scraped_at"], queries=sc["queries"], must_any=sc["must"], boost=sc["boost"],
                       max_age_days=sc["max_age"], outlets=news["confirmation"]["outlets"], confirmed=news["confirmation"]["confirmed"]),
        provenance="Seeded demo scenario: news scraped live; delay is a planning assumption; amounts computed from the live ERP.")
    if not parts:
        raise ValueError("no ERP part matched the scope")
    return payload


def _supplier_part(snap, sid, pid):
    return snap["sp"][(sid, pid)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only")
    a = ap.parse_args()
    ro = get_engine("ro")
    snap = load_snapshot(ro)
    with ro.connect() as c:
        snap["sp"] = {(r["supplier_id"], r["part_id"]): dict(r) for r in c.execute(text("SELECT supplier_id, part_id, unit_price_inr, moq FROM supplier_parts")).mappings()}
    eng = get_engine("audit")
    made = 0
    for sc in SCENARIOS:
        if a.only and sc["key"] != a.only:
            continue
        news = news_fetch.gather(sc["queries"], sc["must"], sc["boost"], max_age_days=sc["max_age"], limit=5)
        if not news["items"]:
            print(f"SKIP {sc['key']}: the scraper found no recent, relevant stories, so no record is made.")
            continue
        payload = build(sc, snap, news)
        ActionPayload.model_validate(payload)
        eid = f"SCD-{date.today():%Y%m%d}-{hashlib.sha1(sc['key'].encode()).hexdigest()[:6].upper()}"
        payload["event_id"] = eid
        total = sum(r["est_value_inr"] for r in payload["rfqs"])
        print(f"{'DRY ' if a.dry_run else ''}{eid} {payload['action_type']:16} {payload['severity']} total={total:>12,.0f} news={len(news['items'])} "
              f"outlets={news['confirmation']['outlets']}  {sc['title'][:70]}")
        if a.dry_run:
            continue
        with eng.begin() as c:
            r = c.execute(text("INSERT INTO action_log (event_id, action_type, severity, total_value_inr, approver, payload, status, attempts) "
                               "VALUES (:e,:t,:s,:v,:a,CAST(:p AS jsonb),'DELIVERED',1) ON CONFLICT (event_id) DO NOTHING"),
                          dict(e=eid, t=payload["action_type"], s=payload["severity"], v=total, a=payload["approval_authority"], p=json.dumps(payload)))
            made += r.rowcount
    print(f"inserted {made} new record(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
