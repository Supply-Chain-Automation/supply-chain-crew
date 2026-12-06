import math
import os
import threading
import time

import requests
from fastapi import APIRouter, Depends

from api import logic, repo
from api.config import n8n_health_url
from api.deps import current_user
from api.errors import ApiError

router = APIRouter()


def _summaries(rows):
    return [logic.summary_from_row(r) for r in rows]


@router.get("/events")
def list_events(family: str | None = None, status: str | None = None, q: str | None = None, user: dict = Depends(current_user)):
    items = _summaries(repo.event_rows())
    if status:
        items = [i for i in items if i["status"] == status]
    if q:
        n = q.lower()
        items = [i for i in items if n in i["event_id"].lower() or n in i["title"].lower() or n in ((i["scope"] or {}).get("label") or "").lower()]
    counts: dict[str, int] = {}
    for i in items:
        counts[i["family"] or "UNCLASSIFIED"] = counts.get(i["family"] or "UNCLASSIFIED", 0) + 1
    if family:
        items = [i for i in items if (i["family"] or "UNCLASSIFIED") == family]
    return {"items": items, "family_counts": counts}


@router.get("/events/{event_id}")
def event_detail(event_id: str, user: dict = Depends(current_user)):
    row = repo.event_row(event_id)
    if not row:
        raise ApiError(404, "NOT_FOUND", "No such event.")
    p = row["payload"] if isinstance(row["payload"], dict) else {}
    summ, parts, appr = logic.summary_from_row(row), repo.part_rows_for_event(row, repo.erp_snapshot()), repo.approval_from_row(row, user)
    rfqs = repo.rfq_lines(row)
    return {"story": logic.story_from_event(summ, parts, rfqs, appr, p), "summary": summ, "brief": logic.brief_text(row), "payload": p,
            "parts": parts, "rfqs": rfqs,
            "contingency": list(p.get("contingency_actions") or []),
            "evidence": {"sources": [str(s) for s in p.get("sources") or []],
                         "citations": [{"document": c.get("document"), "page": c.get("page"), "clause": c.get("clause")}
                                       for c in p.get("policy_citations") or []]},
            "approval": appr, "timeline": repo.timeline(event_id)}


@router.post("/events/{event_id}/news/refresh")
def refresh_news(event_id: str, user: dict = Depends(current_user)):
    """Scrape the web again for this event, right now, with the saved queries. The saved record is never changed
    (the audit log is append-only); this shows what the news says today next to what the crew read."""
    from tools import news_fetch
    row = repo.event_row(event_id)
    if not row:
        raise ApiError(404, "NOT_FOUND", "No such event.")
    meta = (row["payload"] or {}).get("news_meta") or {}
    if not meta.get("queries") or not meta.get("must_any"):
        raise ApiError(409, "NO_QUERIES", "This record has no saved search, so there is nothing to repeat.")
    r = news_fetch.gather(meta["queries"], meta["must_any"], meta.get("boost"), max_age_days=meta.get("max_age_days", 90), limit=5, refresh=True)
    return {"scraped_at": r["scraped_at"], "method": r["method"], "queries": r["queries"], "confirmation": r["confirmation"],
            "items": r["items"]}


_HEALTH = {"at": 0.0, "ok": False}
_HEALTH_LOCK = threading.Lock()


def n8n_up() -> bool:
    with _HEALTH_LOCK:
        if time.time() - _HEALTH["at"] < 20:
            return _HEALTH["ok"]
    try:
        ok = requests.get(n8n_health_url(), timeout=1.5).status_code < 500
    except Exception:
        ok = False
    with _HEALTH_LOCK:
        _HEALTH.update(at=time.time(), ok=ok)
    return ok


def db_up() -> bool:
    try:
        from sqlalchemy import text
        from tools.db import get_engine
        with get_engine("ro").connect() as c:
            c.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@router.get("/overview")
def overview(user: dict = Depends(current_user)):
    rows = repo.event_rows()
    summaries = _summaries(rows)
    erp = repo.erp_snapshot()
    risk: dict[str, dict] = {}
    for r, s in zip(rows, summaries):
        if s["status"] in logic.ACTIVE_EXCLUDED:
            continue
        for part in repo.part_rows_for_event(r, erp):
            if part["gap_days"] is not None and part["gap_days"] > 0 and (part["part_id"] not in risk or part["gap_days"] > risk[part["part_id"]]["gap_days"]):
                risk[part["part_id"]] = part
    at_risk = sorted(risk.values(), key=lambda p: p["days_of_cover"])
    active = [s for s in summaries if s["status"] not in logic.ACTIVE_EXCLUDED]
    ordered = sorted(active, key=lambda s: (s["status"] not in logic.AWAITING, s["seconds_left"] if s["seconds_left"] is not None else 10**9)) \
        + [s for s in summaries if s["status"] in logic.ACTIVE_EXCLUDED]
    last = (repo.runs(1) or [None])[0]
    return {"counts": {"active_disruptions": len(active),
                       "awaiting_decision": sum(1 for s in active if s["status"] in logic.AWAITING),
                       "parts_below_trigger": len(at_risk),
                       "earliest_stockout_days": math.floor(at_risk[0]["days_of_cover"]) if at_risk else None,
                       "earliest_stockout_part": at_risk[0]["part_id"] if at_risk else None},
            "banner": logic.banner_for(summaries), "events": ordered[:20], "parts_at_risk": at_risk,
            "last_run": last, "next_scan_at": None,
            "health": {"database": "ok", "workflows": "ok" if n8n_up() else "down",
                       "search": "ok" if os.getenv("SERPER_API_KEY") else "fallback"}}
