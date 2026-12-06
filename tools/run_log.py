"""Run log hook shared by the crew and the API worker (contract: docs/API_CONTRACT.md).

emit() is a no-op unless the environment variable SCM_RUN_ID is set, and it never raises, so tools can call it freely.
Rows go into run_events (migration V006) through the audit login; the API streams them to the browser.
"""
from __future__ import annotations

import json
import os

_KINDS = {"preflight", "search", "recovery", "sql", "clause", "agent", "n8n", "warn", "done", "log"}
_LEVELS = {"ok", "info", "warn", "error"}
_FAMILIES = {"PORT_SHIPPING", "WEATHER_DISASTER", "TRADE_GEOPOLITICS", "LABOUR", "SUPPLIER_SPECIFIC",
             "MATERIALS_PRICE", "INFRASTRUCTURE", "HEALTH_SAFETY"}


def current_run_id() -> str | None:
    return os.getenv("SCM_RUN_ID") or None


def emit(kind: str, text: str, *, level: str = "info", agent: str | None = None,
         family: str | None = None, data: dict | None = None) -> None:
    rid = current_run_id()
    if not rid:
        return
    try:
        from sqlalchemy import text as sql
        from tools.db import get_engine
        with get_engine("audit").begin() as c:
            c.execute(sql("INSERT INTO run_events (run_id, kind, level, agent, family, text, data) "
                          "VALUES (:r, :k, :l, :a, :f, :t, CAST(:d AS jsonb))"),
                      {"r": rid, "k": kind if kind in _KINDS else "log", "l": level if level in _LEVELS else "info",
                       "a": agent, "f": family if family in _FAMILIES else None, "t": str(text)[:4000],
                       "d": json.dumps(data, default=str) if data is not None else None})
    except Exception:
        return


def set_result(event_id: str | None, summary: str | None) -> None:
    """Tell the API which action record this run produced and a one-line outcome. Never raises."""
    rid = current_run_id()
    if not rid:
        return
    try:
        from sqlalchemy import text as sql
        from tools.db import get_engine
        with get_engine("audit").begin() as c:
            c.execute(sql("UPDATE runs SET event_id = COALESCE(:e, event_id), summary = COALESCE(:s, summary) WHERE id = :r"),
                      {"e": event_id, "s": (summary or None) and summary[:500], "r": rid})
    except Exception:
        return
