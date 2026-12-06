"""Deterministic exposure resolver: maps an event scope (lanes / supplier ids / part categories) to the parts, open POs and
backups it hits, straight from the ERP (read-only connection). The Analyst uses it as a tool and the Analyst guardrail
recomputes against it, so exposure is never improvised from free-form joins.

Pure logic works on a snapshot dict (see load_snapshot); resolve_exposure() loads the snapshot and calls it."""
import json
import re

from schemas.policy_constants import BUFFER_DAYS

OPEN_PO_STATUSES = ("CONFIRMED", "IN_TRANSIT")


# ------------------------------------------------------------------ pure logic
def _norm_lane(text: str) -> str:
    t = re.sub(r"(?i)\b(ports?|lanes?|harbou?rs?|terminals?|region|area)\b", " ", text or "")
    return re.sub(r"\s+", " ", t).strip().lower()


def lane_matches(lane: str, country: str | None, port: str | None) -> bool:
    """A lane label ('Taiwan ports', 'Yantian', 'Shenzhen/Yantian') matches a country or an export/origin port."""
    ln = _norm_lane(lane)
    if len(ln) < 3:
        return False
    for place in (country, port):
        p = _norm_lane(place or "")
        if not p or p.startswith("domestic"):
            continue
        if ln == p or re.search(rf"\b{re.escape(p)}\b", ln) or re.search(rf"\b{re.escape(ln)}\b", p):
            return True
    return False


def _any_lane(lanes, country, port) -> bool:
    return any(lane_matches(l, country, port) for l in lanes)


def category_matches(category: str, wanted: list[str]) -> bool:
    c = (category or "").strip().lower()
    return bool(c) and any(w.strip().lower() == c or w.strip().lower() in c or c in w.strip().lower() for w in wanted if w.strip())


def resolve_from_snapshot(snap: dict, scope: dict, delay: int | None) -> dict:
    """snap = {'parts': {pid: {part_name, category, is_critical, on_hand, daily}},
               'links': [{supplier_id, supplier_name, part_id, role, avl, country, port}],
               'pos':   [{po_id, supplier_id, part_id, quantity, po_value_inr, expected_delivery, status, origin_port}]}"""
    lanes = [x for x in scope.get("lanes", []) if x]
    sup_ids = {x.upper() for x in scope.get("supplier_ids", [])}
    cats = [x for x in scope.get("part_categories", []) if x]
    suppliers = {l["supplier_id"]: l for l in snap["links"]}
    hit = set(sup_ids) | {sid for sid, l in suppliers.items() if _any_lane(lanes, l["country"], l["port"])}
    open_pos = [p for p in snap["pos"] if p["status"] in OPEN_PO_STATUSES]
    parts_out, po_out, backups_out = [], [], []
    for pid in sorted(snap["parts"]):
        part = snap["parts"][pid]
        links = [l for l in snap["links"] if l["part_id"] == pid]
        primary = next((l for l in links if l["role"] == "PRIMARY"), None)
        pos = [p for p in open_pos if p["part_id"] == pid]
        po_lane = [p for p in pos if any(lane_matches(l, None, p["origin_port"]) for l in lanes)]
        lane_hit = bool(primary and _any_lane(lanes, primary["country"], primary["port"])) or bool(po_lane)
        sup_hit = bool(primary and primary["supplier_id"] in sup_ids)
        cat_hit = category_matches(part["category"], cats)
        primary_hit = lane_hit or sup_hit or cat_hit
        hit_backups = [l for l in links if l["role"] == "APPROVED_BACKUP" and l["supplier_id"] in hit]
        if not primary_hit and not hit_backups:
            continue
        matched = "lane" if lane_hit else "supplier" if sup_hit else "category" if cat_hit else \
                  ("lane" if any(_any_lane(lanes, b["country"], b["port"]) for b in hit_backups) else "supplier")
        eligible = [l for l in links if l["role"] == "APPROVED_BACKUP" and l["avl"] == "APPROVED" and l["supplier_id"] not in hit]
        cover = part["on_hand"] / part["daily"]
        gap = (delay + BUFFER_DAYS - cover) if (primary_hit and delay is not None) else None
        parts_out.append({
            "part_id": pid, "part_name": part["part_name"], "category": part["category"], "is_critical": bool(part["is_critical"]),
            "primary_supplier_id": primary["supplier_id"] if primary else None,
            "supplier_country": primary["country"] if primary else None, "supplier_port": primary["port"] if primary else None,
            "days_of_cover": round(cover, 4), "daily_consumption": part["daily"],
            "delay_days": delay if primary_hit else None,
            "gap_days": round(gap, 4) if gap is not None else None,
            "shortfall_units": int(round(max(0.0, gap) * part["daily"])) if gap is not None else None,
            "matched_by": matched, "primary_hit": primary_hit, "backup_hit": bool(hit_backups),
            "hit_supplier_ids": sorted({l["supplier_id"] for l in links if l["supplier_id"] in hit} | ({primary["supplier_id"]} if primary_hit and primary else set())),
            "eligible_backups": len(eligible), "eligible_backup_ids": sorted(l["supplier_id"] for l in eligible)})
        for b in hit_backups:
            backups_out.append({"part_id": pid, "supplier_id": b["supplier_id"], "supplier_name": b["supplier_name"]})
        if primary_hit:
            for p in pos:
                if p["supplier_id"] in hit or p in po_lane or cat_hit:
                    po_out.append({k: (str(v) if k == "expected_delivery" else float(v) if k == "po_value_inr" else v)
                                   for k, v in p.items()})
    return {"scope": {"lanes": lanes, "supplier_ids": sorted(sup_ids), "part_categories": cats},
            "worst_case_delay_days": delay, "parts": parts_out, "open_pos": po_out, "hit_backups": backups_out}


# ------------------------------------------------------------------ database access
def load_snapshot(engine=None) -> dict:
    from sqlalchemy import text
    if engine is None:
        from tools.db import get_engine
        engine = get_engine("ro")
    with engine.connect() as c:
        parts = c.execute(text("SELECT p.part_id, p.part_name, p.category, p.is_critical, i.on_hand_qty, i.daily_consumption "
                               "FROM parts p JOIN inventory i USING (part_id)")).mappings().all()
        links = c.execute(text("SELECT sp.supplier_id, s.supplier_name, sp.part_id, sp.sourcing_role AS role, s.avl_status AS avl, "
                               "s.country, s.export_port AS port FROM supplier_parts sp JOIN suppliers s USING (supplier_id)")).mappings().all()
        pos = c.execute(text("SELECT po_id, supplier_id, part_id, quantity, po_value_inr, expected_delivery, status, origin_port "
                             "FROM purchase_orders WHERE status IN ('CONFIRMED','IN_TRANSIT')")).mappings().all()
    return {"parts": {r["part_id"]: {"part_name": r["part_name"], "category": r["category"], "is_critical": r["is_critical"],
                                      "on_hand": int(r["on_hand_qty"]), "daily": int(r["daily_consumption"])} for r in parts},
            "links": [dict(r) for r in links], "pos": [dict(r) for r in pos]}


def resolve_exposure(scope: dict, worst_case_delay_days: int | None, engine=None, snapshot: dict | None = None) -> dict:
    """Public entry point: scope = {'lanes': [...], 'supplier_ids': [...], 'part_categories': [...]} (extra keys ignored);
    worst_case_delay_days = the Scout's number, or None for events without a delay (no gap or shortfall is invented)."""
    snap = snapshot if snapshot is not None else load_snapshot(engine)
    delay = None if worst_case_delay_days in (None, "") else int(worst_case_delay_days)
    return resolve_from_snapshot(snap, scope or {}, delay)


def count_eligible_backups(erp: dict, part_id: str, hit_supplier_ids) -> int:
    """Same count from the policy_check snapshot ((supplier, part) -> role/avl): APPROVED backups not hit by the event."""
    return sum(1 for key, row in erp.items()
               if isinstance(key, tuple) and key[1] == part_id and isinstance(row, dict) and row.get("role") == "APPROVED_BACKUP"
               and row.get("avl") == "APPROVED" and key[0] not in set(hit_supplier_ids))


def _tool():
    try:
        from crewai.tools import tool
    except ImportError:    # pure-logic tests can import this module without crewai
        return None

    @tool("Resolve Exposure")
    def resolve_exposure_tool(scope_json: str, worst_case_delay_days: str = "") -> str:
        """Deterministic exposure for ONE Scout event, straight from the ERP. Input: scope_json = the event's scope as JSON,
        e.g. {"lanes": ["Yantian"], "supplier_ids": [], "part_categories": []}; worst_case_delay_days = the Scout's number
        (leave empty when the event has no delay). Returns per part: days_of_cover, daily_consumption, delay_days, gap_days,
        shortfall_units, matched_by (lane|supplier|category), eligible_backups, plus the open POs and backups the event hits."""
        from tools import run_log
        try:
            scope = json.loads(scope_json) if isinstance(scope_json, str) else dict(scope_json)
            out = resolve_exposure(scope, worst_case_delay_days or None)
        except Exception as e:
            return f"ERROR: could not resolve exposure ({type(e).__name__}: {str(e)[:200]}). Check the scope JSON and retry."
        run_log.emit("sql", f"Resolve Exposure: {len(out['parts'])} part(s), {len(out['open_pos'])} open PO(s)", agent="Inventory Impact Analyst",
                     data={"parts": [p["part_id"] for p in out["parts"]]})
        return json.dumps(out, default=str)
    return resolve_exposure_tool


resolve_exposure_tool = _tool()
