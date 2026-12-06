from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api import logic, repo
from api.deps import current_user, require
from api.errors import ApiError

router = APIRouter()


class DecisionIn(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    note: str | None = Field(default=None, max_length=500)
    idempotency_key: str = Field(min_length=1, max_length=128)


def _item(row: dict, user: dict) -> dict:
    return {**logic.summary_from_row(row), "approval": repo.approval_from_row(row, user)}


@router.get("/approvals")
def list_approvals(mine: int = 1, user: dict = Depends(current_user)):
    rows = [r for r in repo.event_rows() if r["approval_status"] in logic.OPEN_APPROVAL]
    items = [_item(r, user) for r in rows]
    if mine:
        items = [i for i in items if i["approval"]["can_decide"]]
    items.sort(key=lambda i: (i["seconds_left"] is None, i["seconds_left"] or 0))
    return {"items": items}


@router.post("/approvals/{event_id}/decision")
def decide(event_id: str, body: DecisionIn, user: dict = Depends(require(*logic.DECIDE_ROLES))):
    note = (body.note or "").strip()
    if body.decision == "REJECT" and len(note) < 10:
        raise ApiError(422, "NOTE_REQUIRED", "A rejection needs a note of at least 10 characters.")
    row = repo.event_row(event_id)
    if not row or not row["approval_status"]:
        raise ApiError(404, "NOT_FOUND", "No approval record for this event.")
    if row["approval_status"] in logic.OPEN_APPROVAL and row["delivery_status"] != "DELIVERED":
        raise ApiError(409, "DELIVERY_PENDING", "The workflow has not confirmed delivery of this record yet.")
    # approval_decide() (inside approval_decide_as) is the final authority: it checks the person's level against the required level.
    outcome = repo.decide(event_id, user["id"], body.decision, note or None, body.idempotency_key)
    if outcome == "KEY_REUSED":
        raise ApiError(422, "IDEMPOTENCY_KEY_REUSED", "This idempotency key was already used for a different request.")
    if outcome in ("UNKNOWN_EVENT",):
        raise ApiError(404, "NOT_FOUND", "No approval record for this event.")
    if outcome in ("UNKNOWN_ACTOR", "BAD_KEY", "BAD_DECISION"):
        raise ApiError(422, "BAD_REQUEST", f"Decision refused: {outcome}.")
    approval = repo.approval_from_row(repo.event_row(event_id), user)
    code = {"APPROVED": 200, "REJECTED": 200, "ALREADY_DECIDED": 409, "DENIED": 403}.get(outcome, 500)
    return JSONResponse({"outcome": outcome, "approval": approval}, status_code=code)


@router.post("/approvals/{event_id}/remind")
def remind(event_id: str, user: dict = Depends(require(*logic.REMIND_ROLES))):
    out = repo.remind(event_id, user["id"])
    if out == "UNKNOWN_EVENT":
        raise ApiError(404, "NOT_FOUND", "No approval record for this event.")
    if out == "NOT_OPEN":
        raise ApiError(409, "NOT_OPEN", "This approval is no longer waiting for a decision.")
    return {"ok": True}
