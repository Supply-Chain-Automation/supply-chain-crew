import os
import threading
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text

from api import logic, repo
from api.config import ROOT
from api.deps import current_user, require
from api.errors import ApiError
from api.routes.events import db_up, n8n_up
from tools.db import describe, get_engine

router = APIRouter()
_admin = require(*logic.ADMIN_ROLES)


class RouteIn(BaseModel):
    recipient: str
    email: str


def _checks() -> list[dict]:
    now = logic.iso(datetime.now(timezone.utc))
    out = []

    def add(name, status, detail):
        out.append({"name": name, "status": status, "detail": detail, "checked_at": now})

    if not db_up():
        add("database", "down", f"cannot connect ({describe('ro')})")
        return out
    add("database", "ok", f"connected ({describe('ro')})")
    with get_engine("ro").connect() as c:
        def one(sql):
            return c.execute(text(sql)).scalar()
        try:
            add("schema", "ok", f"latest migration {one('SELECT max(version) FROM schema_migrations')}")
        except Exception:
            add("schema", "warn", "schema_migrations is not readable")
        dlq = one("SELECT count(*) FROM dead_letter WHERE status IN ('OPEN', 'RETRYING') AND retryable")
        dead = one("SELECT count(*) FROM dead_letter WHERE status = 'DEAD'")
        add("delivery queue", "warn" if dlq or dead else "ok", f"{dlq} waiting for retry, {dead} dead")
        late = one("SELECT count(*) FROM approvals WHERE status IN ('PENDING', 'ESCALATED') AND deadline_at < now() - interval '10 minutes'")
        add("approval clock", "warn" if late else "ok",
            f"{late} approval(s) overdue by more than 10 minutes: the 5-minute tick may not be running" if late else "no overdue approvals")
        pend = one("SELECT count(*) FROM notification_outbox WHERE status <> 'LOGGED'")
        add("notifications", "warn" if pend > 50 else "ok", f"{pend} not yet dispatched")
    add("n8n workflows", "ok" if n8n_up() else "down", "answers /healthz" if n8n_up() else "n8n is not reachable")
    kb = os.path.join(ROOT, "knowledge_base", "clauses.jsonl")
    add("knowledge base", "ok" if os.path.exists(kb) else "down", "clauses.jsonl present" if os.path.exists(kb) else "clauses.jsonl missing")
    add("web search", "ok" if os.getenv("SERPER_API_KEY") else "warn",
        "Serper key configured" if os.getenv("SERPER_API_KEY") else "no Serper key: DuckDuckGo fallback is used")
    return out


@router.get("/admin/health")
def health(user: dict = Depends(_admin)):
    return {"checks": _checks()}


@router.get("/admin/routes")
def routes(user: dict = Depends(_admin)):
    return {"items": repo.routes()}


@router.put("/admin/routes")
def put_route(body: RouteIn, user: dict = Depends(_admin)):
    out = repo.set_route(body.recipient, body.email)
    if out != "OK":
        raise ApiError(422, out, {"UNKNOWN_RECIPIENT": "That recipient is not used by the system.",
                                  "BAD_EMAIL": "That email address is not valid."}.get(out, out))
    return {"items": repo.routes()}


@router.delete("/admin/routes")
def delete_route(recipient: str, user: dict = Depends(_admin)):
    if recipient not in repo.RECIPIENTS:
        raise ApiError(422, "UNKNOWN_RECIPIENT", "That recipient is not used by the system.")
    repo.clear_route(recipient)
    return {"items": repo.routes()}


@router.get("/admin/dlq")
def dlq(user: dict = Depends(_admin)):
    return {"items": repo.dlq_items()}


def _replay_now() -> None:
    try:
        from tools.dlq import replay
        replay()
    except Exception:
        pass


@router.post("/admin/dlq/{item_id}/retry")
def retry(item_id: int, user: dict = Depends(_admin)):
    out = repo.dlq_prepare_retry(item_id)
    if out == "MISSING":
        raise ApiError(404, "NOT_FOUND", "No such dead-letter item.")
    if out == "NOT_RETRYABLE":
        raise ApiError(409, "NOT_RETRYABLE", "Only retryable items that are still OPEN can be retried; dead items need a new event.")
    threading.Thread(target=_replay_now, daemon=True, name="dlq-retry").start()
    return {"ok": True}


@router.api_route("/signals", methods=["GET", "POST"])
def signals(user: dict = Depends(current_user)):
    raise ApiError(501, "NOT_IMPLEMENTED", "Signals arrive in phase 2.")
