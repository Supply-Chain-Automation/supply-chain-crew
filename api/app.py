"""FastAPI application factory. Start with:  uvicorn api.app:app --port 8000  (see scripts/dev_api.sh)."""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from api import errors, repo
from api.config import log
from api.routes import admin, approvals, auth, events, reference, runs


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        n = repo.fail_orphan_runs()
        if n:
            log.warning("marked %d orphaned run(s) as FAILED after restart", n)
    except Exception as e:
        log.warning("startup run cleanup skipped (%s)", type(e).__name__)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Disruption Desk API", version="1", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
    errors.install(app)

    @app.get("/api/health/live")
    def live():
        return {"ok": True}

    for module in (auth, events, approvals, runs, reference, admin):
        app.include_router(module.router, prefix="/api")
    return app


app = create_app()
