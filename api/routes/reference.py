import csv
import io
import json
import os

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from api import logic, repo
from api.config import ROOT
from api.deps import current_user, require

router = APIRouter()
_KB = {"mtime": None, "rows": []}


@router.get("/inventory")
def inventory(user: dict = Depends(current_user)):
    erp = repo.erp_snapshot()
    parts = []
    for pid, p in sorted(erp["parts"].items()):
        row = logic.build_part_row(p, {"part_id": pid}, None, None, None, erp["backups"].get(pid, 0), "lane")
        parts.append(row)
    return {"parts": parts, **repo.inventory()}


@router.get("/suppliers")
def suppliers(user: dict = Depends(current_user)):
    return {"items": repo.suppliers()}


def _clauses() -> list[dict]:
    path = os.path.join(ROOT, "knowledge_base", "clauses.jsonl")
    m = os.path.getmtime(path)
    if _KB["mtime"] != m:
        with open(path, encoding="utf-8") as f:
            _KB.update(mtime=m, rows=[json.loads(l) for l in f if l.strip()])
    return _KB["rows"]


@router.get("/policy/clauses")
def clauses(q: str | None = None, user: dict = Depends(current_user)):
    rows = _clauses()
    if q:
        n = q.lower()
        rows = [r for r in rows if n in r.get("text", "").lower() or n in str(r.get("clause", "")).lower() or n in r.get("doc", "").lower()]
    return {"items": [{k: r.get(k) for k in ("doc", "page", "clause", "section", "kind", "text")} for r in rows]}


@router.get("/audit")
def audit(event_id: str | None = None, q: str | None = None, user: dict = Depends(require(*logic.AUDIT_ROLES))):
    return {"items": repo.timeline(event_id, q)}


@router.get("/audit/export.csv")
def audit_csv(event_id: str | None = None, q: str | None = None, user: dict = Depends(require(*logic.AUDIT_ROLES))):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["event_id", "ts", "kind", "actor", "text"])
    for i in repo.timeline(event_id, q):
        w.writerow([i["event_id"], i["ts"], i["kind"], i["actor"], i["text"]])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="audit_trail.csv"'})
