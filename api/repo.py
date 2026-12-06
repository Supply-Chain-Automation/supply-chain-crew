"""All SQL for the API. Reads use the read-only login ('ro'); every write goes through a database function
(approval_decide_as, approval_release, approval_remind, notification_route_set/clear) or a column-restricted grant on the run log
(login 'audit'). No SQL is ever built from user text: every value is a bound parameter."""
from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from api import logic
from api.errors import ApiError
from tools.db import get_engine


def _rows(conn, sql: str, **params) -> list[dict]:
    return [dict(r) for r in conn.execute(text(sql), params).mappings()]


def _plain(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


# ------------------------------------------------------------------ users
USER_COLS = "id, email, name, role, approver_level, active"


def user_by_id(uid: int) -> dict | None:
    with get_engine("ro").connect() as c:
        rows = _rows(c, f"SELECT {USER_COLS} FROM users WHERE id = :i AND active", i=uid)
    return rows[0] if rows else None


def user_for_login(email: str) -> dict | None:
    with get_engine("audit").connect() as c:
        rows = _rows(c, f"SELECT {USER_COLS}, password_hash FROM users WHERE email = :e AND active", e=email.strip().lower())
    return rows[0] if rows else None


def me(u: dict) -> dict:
    return {"id": u["id"], "name": u["name"], "email": u["email"], "role": u["role"], "approver_level": u["approver_level"]}


# ------------------------------------------------------------------ ERP reference (live values; never copied into the payload)
def erp_snapshot() -> dict:
    with get_engine("ro").connect() as c:
        parts = {r["part_id"]: {"part_id": r["part_id"], "part_name": r["part_name"], "is_critical": r["is_critical"],
                                "on_hand": int(r["on_hand_qty"]), "daily": int(r["daily_consumption"]),
                                "primary_supplier_id": r["primary_supplier_id"]}
                 for r in _rows(c, "SELECT part_id, part_name, is_critical, on_hand_qty, daily_consumption, primary_supplier_id FROM v_part_risk")}
        moq = {(r["supplier_id"], r["part_id"]): int(r["moq"]) for r in _rows(c, "SELECT supplier_id, part_id, moq FROM supplier_parts")}
        backups: dict[str, int] = {}
        for r in _rows(c, "SELECT part_id, count(*) AS n FROM v_eligible_backups WHERE rfq_allowed_without_signoff GROUP BY part_id"):
            backups[r["part_id"]] = int(r["n"])
    return {"parts": parts, "moq": moq, "backups": backups}


# ------------------------------------------------------------------ events
def event_rows(limit: int = 500) -> list[dict]:
    with get_engine("ro").connect() as c:
        return _rows(c, "SELECT * FROM v_event_overview ORDER BY created_at DESC LIMIT :n", n=limit)


def event_row(event_id: str) -> dict | None:
    with get_engine("ro").connect() as c:
        rows = _rows(c, "SELECT * FROM v_event_overview WHERE event_id = :e", e=event_id)
    return rows[0] if rows else None


def part_rows_for_event(row: dict, erp: dict) -> list[dict]:
    p = row["payload"] if isinstance(row["payload"], dict) else {}
    parts = p.get("affected_parts") or []
    delays = [a.get("projected_delay_days") for a in parts if isinstance(a.get("projected_delay_days"), int)]
    worst = max(delays) if delays else None             # SOP-SC-014 applies the event's worst-case delay to every part
    scope = logic.clean_scope(p.get("scope"))
    matched_by = scope["kind"] if scope else "lane"
    gaps = {g.get("part_id") for g in p.get("stockout_gaps") or []}
    notified = {n.get("part_id") for n in p.get("production_notifications") or []}
    rfqs: dict[str, dict] = {}
    for q in p.get("rfqs") or []:
        rfqs.setdefault(q.get("part_id"), q)
    out = []
    for a in parts:
        pid = a.get("part_id")
        rfq = rfqs.get(pid)
        out.append(logic.build_part_row(erp["parts"].get(pid), a, worst, rfq,
                                        erp["moq"].get((rfq["supplier_id"], pid)) if rfq else None,
                                        erp["backups"].get(pid, 0), matched_by, pid in gaps, pid in notified))
    return out


def rfq_lines(row: dict) -> list[dict]:
    p = row["payload"] if isinstance(row["payload"], dict) else {}
    released = row.get("approval_status") == "APPROVED" and row.get("released_at") is not None
    return [{"supplier_id": q.get("supplier_id"), "supplier_name": q.get("supplier_name"), "part_id": q.get("part_id"),
             "quantity": q.get("quantity"), "unit_price_inr": q.get("unit_price_inr"), "est_value_inr": q.get("est_value_inr"),
             "required_within_days": q.get("required_within_days"), "justification": q.get("justification"),
             "dispatch_status": "RELEASED" if released else "HELD"} for q in p.get("rfqs") or []]


def approval_from_row(row: dict, user: dict | None) -> dict | None:
    if not row.get("approval_status"):
        return None
    st = row["approval_status"]
    ok, why = logic.can_decide(user["role"], user["approver_level"], row["required_level"], st, row["delivery_status"]) if user \
        else (False, "Not signed in.")
    open_ = st in ("PENDING", "ESCALATED")
    return {"event_id": row["event_id"], "status": st, "required_level": row["required_level"], "current_level": row["current_level"],
            "opened_at": logic.iso(row["opened_at"]), "deadline_at": logic.iso(row["deadline_at"]),
            "seconds_left": row["seconds_left"] if open_ else None, "window_hours": round(row["window_minutes"] / 60, 2),
            "next_step": logic.next_step(st, row["current_rank"], row["released_at"]),
            "can_decide": ok, "cannot_decide_reason": why,
            "decided_by_name": row["decided_by_name"] or row["decided_by"], "decided_by_level": row["decided_by"],
            "decided_at": logic.iso(row["decided_at"]), "decision_note": row["decision_note"],
            "released_at": logic.iso(row["released_at"]), "documents_held": bool(row["documents_held"]) and not row["released_at"]}


def timeline(event_id: str | None = None, q: str | None = None, limit: int = 1000) -> list[dict]:
    """Audit trail across action_log, approval_events, notification_outbox and runs, oldest first."""
    sql = """
    SELECT event_id, ts, kind, actor, note FROM (
      SELECT al.event_id, al.created_at AS ts, 'RECORDED' AS kind, 'Disruption crew' AS actor,
             'Severity ' || al.severity || ', ' || al.action_type || ', INR ' || to_char(al.total_value_inr, 'FM999G999G999G990') AS note
        FROM action_log al
      UNION ALL SELECT al.event_id, al.updated_at, 'DELIVERED', 'Approval workflow', NULL FROM action_log al WHERE al.status = 'DELIVERED' AND al.updated_at > al.created_at
      UNION ALL SELECT al.event_id, al.updated_at, 'QUEUED', 'Approval workflow', al.last_error FROM action_log al WHERE al.status IN ('QUEUED', 'DEAD')
      UNION ALL SELECT ae.event_id, ae.at, ae.kind,
             CASE WHEN ae.kind IN ('APPROVED', 'REJECTED') AND u.name IS NOT NULL THEN u.name || ' (' || ae.actor || ')' ELSE ae.actor END, ae.note
        FROM approval_events ae LEFT JOIN approvals a ON a.event_id = ae.event_id AND ae.kind IN ('APPROVED', 'REJECTED')
                                LEFT JOIN users u ON u.id = a.decided_by_user
      UNION ALL SELECT n.event_id, n.created_at, 'NOTICE', n.recipient, n.subject FROM notification_outbox n WHERE n.event_id IS NOT NULL
      UNION ALL SELECT r.event_id, COALESCE(r.finished_at, r.started_at), 'RUN', 'run ' || left(r.id, 8), r.summary FROM runs r WHERE r.event_id IS NOT NULL
    ) t WHERE (:e IS NULL OR event_id = :e) ORDER BY ts, kind LIMIT :n"""
    with get_engine("ro").connect() as c:
        rows = _rows(c, sql, e=event_id, n=limit)
    items = [logic.timeline_item(r["kind"], r["ts"], r["actor"], r["note"], r["event_id"]) for r in rows]
    if q:
        needle = q.lower()
        items = [i for i in items if needle in json.dumps(i).lower()]
    return items


# ------------------------------------------------------------------ approvals (writes go through DB functions)
def decide(event_id: str, user_id: int, decision: str, note: str | None, key: str) -> str:
    with get_engine("audit").begin() as c:
        outcome = c.execute(text("SELECT approval_decide_as(:e, :u, :d, :n, :k)"),
                            {"e": event_id, "u": user_id, "d": decision, "n": note, "k": key}).scalar()
        if outcome == "APPROVED":                         # same step the CLI performs (tools.approvals.decide); idempotent in the DB
            c.execute(text("SELECT approval_release(:e)"), {"e": event_id})
    return outcome


def remind(event_id: str, user_id: int) -> str:
    with get_engine("audit").begin() as c:
        return c.execute(text("SELECT approval_remind(:e, :u)"), {"e": event_id, "u": user_id}).scalar()


# ------------------------------------------------------------------ reference data
def inventory() -> dict:
    with get_engine("ro").connect() as c:
        lanes = _rows(c, "SELECT port, country, sum(po_value_inr) AS open_po_value_inr, count(DISTINCT part_id) AS parts "
                         "FROM v_lane_exposure GROUP BY port, country ORDER BY open_po_value_inr DESC")
        pos = _rows(c, "SELECT po_id, supplier_id, part_id, quantity, unit_price_inr, po_value_inr, order_date, expected_delivery, "
                       "origin_port, dest_port, transport_mode, status FROM purchase_orders "
                       "WHERE status IN ('CONFIRMED', 'IN_TRANSIT', 'HOLD-REVIEW') ORDER BY expected_delivery")
    return {"lanes": [{k: _plain(v) for k, v in r.items()} for r in lanes],
            "open_pos": [{k: _plain(v) for k, v in r.items()} for r in pos]}


def suppliers() -> list[dict]:
    with get_engine("ro").connect() as c:
        sups = _rows(c, "SELECT supplier_id, supplier_name, country, avl_status FROM suppliers ORDER BY supplier_id")
        links = _rows(c, "SELECT supplier_id, part_id, sourcing_role FROM supplier_parts ORDER BY supplier_id, part_id")
    out = []
    for s in sups:
        mine = [l for l in links if l["supplier_id"] == s["supplier_id"]]
        prim = [l["part_id"] for l in mine if l["sourcing_role"] == "PRIMARY"]
        back = [l["part_id"] for l in mine if l["sourcing_role"] != "PRIMARY"]
        summary = "; ".join(x for x in (f"Primary for {', '.join(prim)}" if prim else "", f"Approved backup for {', '.join(back)}" if back else "") if x)
        out.append({**s, "role_summary": summary or "No parts", "parts": [l["part_id"] for l in mine]})
    return out


# ------------------------------------------------------------------ admin: routes and dead letters
RECIPIENTS = ("Operations Manager - Procurement", "Head of Supply Chain Management", "Chief Financial Officer",
              "Production Planning", "Procurement", "SCM Alerts")


def routes() -> list[dict]:
    with get_engine("ro").connect() as c:
        cur = {r["recipient"]: r["email"] for r in _rows(c, "SELECT recipient, email FROM notification_routes")}
    return [{"recipient": r, "email": cur.get(r), "configured": r in cur} for r in RECIPIENTS]


def set_route(recipient: str, email: str) -> str:
    with get_engine("audit").begin() as c:
        return c.execute(text("SELECT notification_route_set(:r, :e)"), {"r": recipient, "e": email}).scalar()


def clear_route(recipient: str) -> int:
    with get_engine("audit").begin() as c:
        return c.execute(text("SELECT notification_route_clear(:r)"), {"r": recipient}).scalar()


def dlq_items(limit: int = 200) -> list[dict]:
    with get_engine("ro").connect() as c:
        rows = _rows(c, "SELECT id, event_id, status, attempts, next_retry_at, last_error, retryable FROM dead_letter ORDER BY id DESC LIMIT :n", n=limit)
    return [{"id": r["id"], "event_id": r["event_id"], "status": r["status"], "attempts": r["attempts"],
             "next_retry_at": logic.iso(r["next_retry_at"]), "last_error": r["last_error"]} for r in rows]


def dlq_prepare_retry(item_id: int) -> str:
    """Make an OPEN retryable row due now. Returns OK | MISSING | NOT_RETRYABLE."""
    with get_engine("audit").begin() as c:
        row = c.execute(text("SELECT status, retryable FROM dead_letter WHERE id = :i"), {"i": item_id}).mappings().first()
        if not row:
            return "MISSING"
        if not row["retryable"] or row["status"] != "OPEN":
            return "NOT_RETRYABLE"
        c.execute(text("UPDATE dead_letter SET next_retry_at = now() WHERE id = :i AND status = 'OPEN'"), {"i": item_id})
    return "OK"


# ------------------------------------------------------------------ runs
def run_summary(r: dict) -> dict:
    return {"id": r["id"], "status": r["status"], "mode": r["mode"], "focus": r["focus"], "demo": r["demo"],
            "started_at": logic.iso(r["started_at"]), "finished_at": logic.iso(r["finished_at"]),
            "event_id": r["event_id"], "summary": r["summary"], "error": r["error"]}


_RUN_COLS = "id, status, mode, focus, demo, started_at, finished_at, event_id, summary, error"


def runs(limit: int = 50) -> list[dict]:
    with get_engine("ro").connect() as c:
        return [run_summary(r) for r in _rows(c, f"SELECT {_RUN_COLS} FROM runs ORDER BY started_at DESC LIMIT :n", n=limit)]


def run(run_id: str) -> dict | None:
    with get_engine("ro").connect() as c:
        rows = _rows(c, f"SELECT {_RUN_COLS} FROM runs WHERE id = :i", i=run_id)
    return run_summary(rows[0]) if rows else None


def run_create(mode: str, focus: str, demo: bool, simulate: bool, user_id: int) -> dict:
    try:
        with get_engine("audit").begin() as c:
            rid = c.execute(text("INSERT INTO runs (status, mode, focus, demo, simulate_search_failure, started_by) "
                                 "VALUES ('QUEUED', :m, :f, :d, :s, :u) RETURNING id"),
                            {"m": mode, "f": focus, "d": demo, "s": simulate, "u": user_id}).scalar()
    except IntegrityError:
        cur = [r for r in runs(5) if r["status"] in ("QUEUED", "RUNNING")]
        raise ApiError(409, "RUN_IN_PROGRESS", "A run is already in progress.", {"run": cur[0] if cur else None})
    return run(rid)


def run_update(run_id: str, **fields) -> None:
    allowed = {"status", "finished_at", "event_id", "summary", "error"}
    cols = [k for k in fields if k in allowed]
    if not cols:
        return
    sets = ", ".join(f"{k} = :{k}" for k in cols)
    with get_engine("audit").begin() as c:
        c.execute(text(f"UPDATE runs SET {sets} WHERE id = :id"), {**{k: fields[k] for k in cols}, "id": run_id})


def run_event_add(run_id: str, kind: str, text_: str, level: str = "info", agent: str | None = None,
                  family: str | None = None, data: dict | None = None) -> None:
    with get_engine("audit").begin() as c:
        c.execute(text("INSERT INTO run_events (run_id, kind, level, agent, family, text, data) "
                       "VALUES (:r, :k, :l, :a, :f, :t, CAST(:d AS jsonb))"),
                  {"r": run_id, "k": kind, "l": level, "a": agent, "f": family, "t": text_[:4000],
                   "d": json.dumps(data, default=str) if data is not None else None})


def run_events(run_id: str, after: int = 0, limit: int = 500) -> list[dict]:
    with get_engine("ro").connect() as c:
        rows = _rows(c, "SELECT seq, ts, kind, level, agent, family, text, data FROM run_events WHERE run_id = :r AND seq > :a ORDER BY seq LIMIT :n",
                     r=run_id, a=after, n=limit)
    return [{**r, "ts": logic.iso(r["ts"])} for r in rows]


def fail_orphan_runs() -> int:
    """After an API restart no child process survives to finish a QUEUED/RUNNING row: mark it FAILED so new runs can start."""
    with get_engine("audit").begin() as c:
        return c.execute(text("UPDATE runs SET status = 'FAILED', finished_at = now(), error = 'API restarted while this run was active' "
                              "WHERE status IN ('QUEUED', 'RUNNING')")).rowcount
