"""Disruption Desk API against the real database (skipped when it is unreachable or V006 is not applied).
Events created here are removed again in the teardown (best effort; the audit tables are append-only for everyone else)."""
import json
import os
import sys
import time
import uuid

import psycopg2
import pytest
from fastapi.testclient import TestClient

from api import repo, runner as runner_mod
from api.app import create_app
from schemas import policy_constants as pc
from tests.dbconf import admin_dsn

ADMIN = admin_dsn()
PW = "demo"
PAYLOAD = {
    "action_type": "RFQ", "severity": "L2", "disruption_summary": "Typhoon closes Kaohsiung and Keelung ports for three weeks.",
    "disruption_location": "Kaohsiung, Taiwan", "sources": ["https://example.com/a", "https://example.org/b"],
    "affected_parts": [
        {"part_id": "P-1001", "part_name": "32-bit Automotive MCU", "days_of_cover": 12.0, "projected_delay_days": 21, "shortfall_units": 16800},
        {"part_id": "P-3001", "part_name": "Hall-Effect Throttle Sensor", "days_of_cover": 35.0, "projected_delay_days": 21, "shortfall_units": 0}],
    "rfqs": [{"supplier_id": "S201", "supplier_name": "Penang Semicon Sdn. Bhd.", "part_id": "P-1001", "quantity": 22000,
              "unit_price_inr": 452.0, "est_value_inr": 9944000.0, "required_within_days": 14,
              "justification": "SOP-SC-014 3.3 shortfall coverage"}],
    "contingency_actions": ["Watch P-3001"], "approval_authority": pc.APPROVER_HEAD,
    "policy_citations": [{"document": "SOP-SC-014_Supply_Disruption_Response.pdf", "page": 2, "clause": "3.3"}],
    "event_family": "WEATHER_DISASTER", "impact_kind": "DELAY", "scope": {"kind": "lane", "label": "Taiwan ports"},
}
_created: list[str] = []
_runs: list[str] = []


@pytest.fixture(scope="module")
def admin():
    try:
        c = psycopg2.connect(ADMIN, connect_timeout=3)
        cur = c.cursor()
        cur.execute("SELECT to_regclass('public.users') IS NOT NULL AND to_regprocedure('approval_decide_as(text,bigint,text,text,text)') IS NOT NULL")
        if not cur.fetchone()[0]:
            pytest.skip("migration V006 is not applied (run python -m tools.migrate)")
        c.commit()
    except psycopg2.OperationalError as e:
        pytest.skip(f"database unavailable: {e}")
    c.autocommit = True
    yield c
    cur = c.cursor()                                                  # best-effort cleanup of everything this module created
    try:
        cur.execute("SET session_replication_role = replica")
        for eid in _created:
            for t in ("decision_requests", "notification_outbox", "approval_events", "approvals", "action_log"):
                cur.execute(f"DELETE FROM {t} WHERE event_id = %s", (eid,))
        for rid in _runs:
            cur.execute("DELETE FROM run_events WHERE run_id = %s", (rid,))
            cur.execute("DELETE FROM runs WHERE id = %s", (rid,))
        cur.execute("SET session_replication_role = DEFAULT")
    except Exception:
        pass
    c.close()


def new_event(admin, severity="L2", approver=pc.APPROVER_HEAD, total=9944000, status="DELIVERED"):
    eid = f"SCD-20261001-{uuid.uuid4().hex[:6].upper()}"
    p = dict(PAYLOAD, event_id=eid, severity=severity, approval_authority=approver)
    cur = admin.cursor()
    cur.execute("INSERT INTO action_log (event_id, action_type, severity, total_value_inr, approver, payload) VALUES (%s,'RFQ',%s,%s,%s,%s)",
                (eid, severity, total, approver, json.dumps(p)))
    if status != "PENDING":
        cur.execute("UPDATE action_log SET status = %s WHERE event_id = %s", (status, eid))
    _created.append(eid)
    return eid


@pytest.fixture(scope="module")
def app_client(admin):
    with TestClient(create_app()) as c:
        yield c


def login(app_client, who):
    c = TestClient(app_client.app)
    r = c.post("/api/auth/login", json={"email": f"{who}@aravalli.local", "password": PW})
    assert r.status_code == 200, r.text
    return c


def test_login_logout_me(app_client):
    c = TestClient(app_client.app)
    assert c.get("/api/me").status_code == 401
    bad = c.post("/api/auth/login", json={"email": "cfo@aravalli.local", "password": "wrong"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "INVALID_CREDENTIALS"
    ok = c.post("/api/auth/login", json={"email": "CFO@aravalli.local", "password": PW})
    assert ok.status_code == 200 and ok.json()["approver_level"] == pc.APPROVER_CFO and "password" not in json.dumps(ok.json())
    assert "httponly" in ok.headers["set-cookie"].lower() and "samesite=lax" in ok.headers["set-cookie"].lower()
    assert c.get("/api/me").json()["role"] == "cfo"
    c.post("/api/auth/logout")
    assert c.get("/api/me").status_code == 401


def test_read_only_login_cannot_read_password_hashes(admin):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from tools.db import get_engine
    with pytest.raises(DBAPIError):
        with get_engine("ro").connect() as c:
            c.execute(text("SELECT password_hash FROM users"))


def test_event_detail_formulas_and_approval(admin, app_client):
    eid = new_event(admin)
    c = login(app_client, "head_scm")
    d = c.get(f"/api/events/{eid}").json()
    s = d["summary"]
    assert s["status"] == "WAITING_APPROVAL" and s["family"] == "WEATHER_DISASTER" and s["scope"]["label"] == "Taiwan ports"
    assert s["required_level"] == pc.APPROVER_HEAD and 0 < s["seconds_left"] <= 8 * 3600 and s["deadline_at"].endswith("Z")
    mcu = next(p for p in d["parts"] if p["part_id"] == "P-1001")
    assert (mcu["gap_days"], mcu["shortfall_units"], mcu["rfq_qty"], mcu["action"]) == (14, 16800, 22000, "RFQ")
    assert mcu["erp_matched"] and mcu["supplier_id"] == "S201" and "22,000" in mcu["formula"]
    watch = next(p for p in d["parts"] if p["part_id"] == "P-3001")
    assert watch["action"] == "WATCH" and watch["shortfall_units"] == 0
    assert d["rfqs"][0]["dispatch_status"] == "HELD" and d["evidence"]["citations"][0]["clause"] == "3.3"
    a = d["approval"]
    assert a["can_decide"] and a["next_step"] == f"then escalates to {pc.APPROVER_CFO}" and a["documents_held"] is False
    assert [t["kind"] for t in d["timeline"]][:2] == ["RECORDED", "DELIVERED"] or "RECORDED" in [t["kind"] for t in d["timeline"]]
    assert c.get("/api/events/SCD-20200101-000000").status_code == 404
    lst = c.get("/api/events", params={"family": "WEATHER_DISASTER", "q": eid}).json()
    assert [i["event_id"] for i in lst["items"]] == [eid] and lst["family_counts"]["WEATHER_DISASTER"] == 1


def test_decision_ladder_idempotency_and_attribution(admin, app_client):
    eid = new_event(admin, "L3", pc.APPROVER_CFO, 50299000)
    ops, cfo = login(app_client, "ops_manager"), login(app_client, "cfo")
    url = f"/api/approvals/{eid}/decision"
    me = ops.get(f"/api/approvals/{eid}")  # not a route: only to be sure nothing leaks
    assert me.status_code in (404, 405)
    assert ops.get(f"/api/events/{eid}").json()["approval"]["can_decide"] is False
    denied = ops.post(url, json={"decision": "APPROVE", "idempotency_key": "ops-" + eid})
    assert denied.status_code == 403 and denied.json()["outcome"] == "DENIED" and denied.json()["approval"]["status"] == "PENDING"
    key = "cfo-" + eid
    first = cfo.post(url, json={"decision": "APPROVE", "note": "ok", "idempotency_key": key})
    assert first.status_code == 200 and first.json()["outcome"] == "APPROVED"
    a = first.json()["approval"]
    assert a["decided_by_name"] == "Demo CFO" and a["decided_by_level"] == pc.APPROVER_CFO and a["released_at"] and a["status"] == "APPROVED"
    again = cfo.post(url, json={"decision": "APPROVE", "note": "ok", "idempotency_key": key})      # double submit: same result
    assert again.status_code == 200 and again.json()["outcome"] == "APPROVED"
    cur = admin.cursor()
    cur.execute("SELECT count(*) FROM approval_events WHERE event_id = %s AND kind = 'APPROVED'", (eid,))
    assert cur.fetchone()[0] == 1
    cur.execute("SELECT u.email FROM approvals a JOIN users u ON u.id = a.decided_by_user WHERE a.event_id = %s", (eid,))
    assert cur.fetchone()[0] == "cfo@aravalli.local"
    late = cfo.post(url, json={"decision": "REJECT", "note": "changed my mind entirely", "idempotency_key": "other-" + eid})
    assert late.status_code == 409 and late.json()["outcome"] == "ALREADY_DECIDED" and late.json()["approval"]["status"] == "APPROVED"
    reuse = cfo.post(url, json={"decision": "REJECT", "note": "changed my mind entirely", "idempotency_key": key})
    assert reuse.status_code == 422 and reuse.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert cfo.get(f"/api/events/{eid}").json()["summary"]["status"] == "APPROVED_RELEASED"


def test_reject_needs_note_and_records_it(admin, app_client):
    eid = new_event(admin)
    head = login(app_client, "head_scm")
    url = f"/api/approvals/{eid}/decision"
    assert head.post(url, json={"decision": "REJECT", "idempotency_key": "r1-" + eid}).status_code == 422
    r = head.post(url, json={"decision": "REJECT", "note": "Budget is frozen this quarter", "idempotency_key": "r2-" + eid})
    assert r.status_code == 200 and r.json()["outcome"] == "REJECTED" and r.json()["approval"]["decision_note"] == "Budget is frozen this quarter"
    assert head.get(f"/api/events/{eid}").json()["summary"]["status"] == "REJECTED"


def test_decision_blocked_until_delivery_is_confirmed(admin, app_client):
    eid = new_event(admin, status="PENDING")
    cfo = login(app_client, "cfo")
    d = cfo.get(f"/api/events/{eid}").json()
    assert d["summary"]["status"] == "RECORDING" and d["approval"]["can_decide"] is False
    r = cfo.post(f"/api/approvals/{eid}/decision", json={"decision": "APPROVE", "idempotency_key": "p-" + eid})
    assert r.status_code == 409 and r.json()["error"]["code"] == "DELIVERY_PENDING"


def test_approvals_inbox_and_remind(admin, app_client):
    eid = new_event(admin, "L3", pc.APPROVER_CFO, 50299000)
    ops, cfo, analyst = login(app_client, "ops_manager"), login(app_client, "cfo"), login(app_client, "analyst")
    assert eid in [i["event_id"] for i in cfo.get("/api/approvals?mine=1").json()["items"]]
    assert eid not in [i["event_id"] for i in ops.get("/api/approvals?mine=1").json()["items"]]
    assert eid in [i["event_id"] for i in ops.get("/api/approvals?mine=0").json()["items"]]
    assert analyst.post(f"/api/approvals/{eid}/remind").json() == {"ok": True}
    kinds = [t["kind"] for t in analyst.get(f"/api/events/{eid}").json()["timeline"]]
    assert "REMINDER" in kinds
    assert analyst.post("/api/approvals/SCD-20200101-000000/remind").status_code == 404


def test_overview_inventory_reference_and_audit(admin, app_client):
    eid = new_event(admin)
    c = login(app_client, "analyst")
    o = c.get("/api/overview").json()
    assert set(o["counts"]) == {"active_disruptions", "awaiting_decision", "parts_below_trigger", "earliest_stockout_days", "earliest_stockout_part"}
    assert o["health"]["database"] == "ok" and o["health"]["workflows"] in ("ok", "down")
    assert any(e["event_id"] == eid for e in o["events"]) and o["counts"]["awaiting_decision"] >= 1
    inv = c.get("/api/inventory").json()
    assert len(inv["parts"]) == 7 and inv["lanes"] and inv["open_pos"]
    assert any(l["port"] == "Kaohsiung" for l in inv["lanes"])
    sup = c.get("/api/suppliers").json()["items"]
    assert len(sup) == 9 and next(s for s in sup if s["supplier_id"] == "S402")["avl_status"] == "CONDITIONAL"
    assert c.get("/api/policy/clauses", params={"q": "safety buffer"}).json()["items"]
    aud = c.get("/api/audit", params={"event_id": eid}).json()["items"]
    assert aud and all(i["event_id"] == eid for i in aud)
    csv_ = c.get("/api/audit/export.csv", params={"event_id": eid})
    assert csv_.headers["content-type"].startswith("text/csv") and csv_.text.splitlines()[0] == "event_id,ts,kind,actor,text"
    assert login(app_client, "buyer").get("/api/audit").status_code == 403


def test_admin_routes_health_and_dlq(admin, app_client):
    c = login(app_client, "admin")
    before = {r["recipient"]: r["email"] for r in c.get("/api/admin/routes").json()["items"]}
    assert set(before) >= {"Procurement", "SCM Alerts", pc.APPROVER_CFO}
    try:
        r = c.put("/api/admin/routes", json={"recipient": "Procurement", "email": " Buyer@Example.com "})
        assert r.status_code == 200 and next(i for i in r.json()["items"] if i["recipient"] == "Procurement")["email"] == "buyer@example.com"
        assert c.put("/api/admin/routes", json={"recipient": "Nobody", "email": "a@b.co"}).json()["error"]["code"] == "UNKNOWN_RECIPIENT"
        assert c.put("/api/admin/routes", json={"recipient": "Procurement", "email": "nope"}).json()["error"]["code"] == "BAD_EMAIL"
        cleared = c.delete("/api/admin/routes", params={"recipient": "Procurement"}).json()["items"]
        assert next(i for i in cleared if i["recipient"] == "Procurement")["configured"] is False
    finally:
        if before.get("Procurement"):
            repo.set_route("Procurement", before["Procurement"])
    checks = c.get("/api/admin/health").json()["checks"]
    assert {"database", "n8n workflows"} <= {k["name"] for k in checks} and all(k["status"] in ("ok", "warn", "down") for k in checks)
    assert "items" in c.get("/api/admin/dlq").json()
    assert c.post("/api/admin/dlq/999999999/retry").status_code == 404


# ------------------------------------------------------------------ runs (the child process is a stand-in for main.py)
def _fake_command(mode, focus, simulate):
    code = ("import os,sys,time; print('line one'); print('\\x1b[96mline two\\x1b[0m'); sys.stdout.flush(); "
            "time.sleep(float(os.environ.get('FAKE_SLEEP','1.5'))); "
            "from tools import run_log; run_log.emit('agent','fake agent finished',agent='Disruption Scout'); "
            "run_log.emit('search','Serper: x',family='PORT_SHIPPING',data={'sources':3}); "
            "run_log.set_result(None,'fake done'); sys.exit(int(os.environ.get('FAKE_EXIT','0')))")
    return [sys.executable, "-c", code]


def _wait(c, rid, secs=30):
    end = time.time() + secs
    while time.time() < end:
        r = c.get(f"/api/runs/{rid}").json()
        if r["status"] in ("SUCCEEDED", "FAILED", "STOPPED"):
            return r
        time.sleep(0.3)
    pytest.fail("run did not finish")


def test_run_lifecycle_one_at_a_time_stream_and_coverage(admin, app_client, monkeypatch):
    monkeypatch.setattr(runner_mod, "build_command", _fake_command)
    c = login(app_client, "analyst")
    r = c.post("/api/runs", json={"mode": "replay", "focus": "typhoon"})
    assert r.status_code == 200, r.text
    run = r.json()
    _runs.append(run["id"])
    assert run["demo"] is True and run["status"] in ("QUEUED", "RUNNING")
    busy = c.post("/api/runs", json={"mode": "live"})
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "RUN_IN_PROGRESS" and busy.json()["error"]["run"]["id"] == run["id"]
    done = _wait(c, run["id"])
    assert done["status"] == "SUCCEEDED" and done["summary"] == "fake done" and done["finished_at"]
    ev = c.get(f"/api/runs/{run['id']}/events").json()
    texts = [e["text"] for e in ev]
    assert "line one" in texts and "line two" in texts and "fake agent finished" in texts
    assert [e["seq"] for e in ev] == sorted(e["seq"] for e in ev) and ev[-1]["kind"] == "done"
    assert c.get(f"/api/runs/{run['id']}/events", params={"after": ev[-2]["seq"]}).json()[0]["kind"] == "done"
    cov = c.get(f"/api/runs/{run['id']}/coverage").json()
    assert cov == [{"family": "PORT_SHIPPING", "searches": 1, "sources_read": 3, "events": 0, "result": "NOTHING"}]
    with c.stream("GET", f"/api/runs/{run['id']}/stream") as s:
        body = "".join(s.iter_text())
    assert "event: step" in body and "event: end" in body and "line one" in body and '"status": "SUCCEEDED"' in body
    assert run["id"] in [x["id"] for x in c.get("/api/runs").json()]
    assert c.get("/api/runs/nope").status_code == 404


def test_run_failure_and_stop(admin, app_client, monkeypatch):
    monkeypatch.setattr(runner_mod, "build_command", _fake_command)
    c = login(app_client, "admin")
    monkeypatch.setenv("FAKE_EXIT", "3"); monkeypatch.setenv("FAKE_SLEEP", "0.2")
    run = c.post("/api/runs", json={"mode": "live", "simulate_search_failure": True}).json()
    _runs.append(run["id"])
    done = _wait(c, run["id"])
    assert done["status"] == "FAILED" and "code 3" in done["error"]
    monkeypatch.setenv("FAKE_EXIT", "0"); monkeypatch.setenv("FAKE_SLEEP", "30")
    run2 = c.post("/api/runs", json={"mode": "live"}).json()
    _runs.append(run2["id"])
    time.sleep(1.5)
    assert c.post(f"/api/runs/{run2['id']}/stop").json() == {"ok": True}
    assert _wait(c, run2["id"])["status"] == "STOPPED"
    assert c.post(f"/api/runs/{run2['id']}/stop").status_code == 409
