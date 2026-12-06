import json
import time
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from api import logic, repo
from api.deps import current_user, require
from api.errors import ApiError
from api.runner import runner

router = APIRouter()
_DONE = ("SUCCEEDED", "FAILED", "STOPPED")


class RunIn(BaseModel):
    focus: str | None = Field(default=None, max_length=300)
    mode: Literal["live", "replay"]
    simulate_search_failure: bool = False


def _get(run_id: str) -> dict:
    r = repo.run(run_id)
    if not r:
        raise ApiError(404, "NOT_FOUND", "No such run.")
    return r


@router.post("/runs")
def start(body: RunIn, user: dict = Depends(require(*logic.RUN_ROLES))):
    return runner.start(body.mode, body.focus or "", body.simulate_search_failure, user["id"])


@router.get("/runs")
def list_runs(user: dict = Depends(current_user)):
    return repo.runs()


@router.get("/runs/{run_id}")
def get_run(run_id: str, user: dict = Depends(current_user)):
    return _get(run_id)


@router.post("/runs/{run_id}/stop")
def stop(run_id: str, user: dict = Depends(require(*logic.RUN_ROLES))):
    _get(run_id)
    if not runner.stop(run_id):
        raise ApiError(409, "NOT_RUNNING", "This run is not active.")
    return {"ok": True}


@router.get("/runs/{run_id}/events")
def events(run_id: str, after: int = 0, user: dict = Depends(current_user)):
    _get(run_id)
    return repo.run_events(run_id, after, 1000)


@router.get("/runs/{run_id}/coverage")
def coverage(run_id: str, user: dict = Depends(current_user)):
    _get(run_id)
    return logic.coverage_rows(repo.run_events(run_id, 0, 5000))


def _sse(event: str, data, eid: int | None = None) -> str:
    return (f"id: {eid}\n" if eid is not None else "") + f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@router.get("/runs/{run_id}/stream")
def stream(run_id: str, request: Request, after: int = 0, user: dict = Depends(current_user)):
    _get(run_id)
    try:
        after = max(after, int(request.headers.get("last-event-id", 0)))
    except ValueError:
        pass

    def gen():
        cursor, idle, deadline = after, 0, time.time() + 3600
        while time.time() < deadline:
            batch = repo.run_events(run_id, cursor, 200)
            for e in batch:
                cursor = e["seq"]
                yield _sse("step", e, e["seq"])
            cur = repo.run(run_id)
            if not batch and cur and cur["status"] in _DONE:
                if not repo.run_events(run_id, cursor, 1):          # drain anything written just before the status flipped
                    yield _sse("end", cur)
                    return
            if batch:
                idle = 0
                continue
            idle += 1
            if idle % 25 == 0:
                yield ": keep-alive\n\n"
            time.sleep(0.4)
        yield _sse("end", repo.run(run_id))

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})
