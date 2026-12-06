"""Environment-driven settings. Nothing here prints a secret."""
import logging
import os

from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("scm.api")

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
COOKIE_NAME = "scm_session"
SESSION_HOURS = int(os.getenv("SCM_SESSION_HOURS", "8"))
COOKIE_SECURE = os.getenv("SCM_COOKIE_SECURE", "false").lower() == "true"
_DEV_SECRET = "dev-only-secret-change-me"
REPLAY_REPORT = "samples/scout_typhoon.md"
MAX_LOG_LINES_PER_RUN = 4000


def session_secret() -> bytes:
    s = os.getenv("SCM_SESSION_SECRET")
    if not s:
        if not getattr(session_secret, "_warned", False):
            log.warning("SCM_SESSION_SECRET is not set: using the development secret. Set it before exposing the API.")
            session_secret._warned = True
        s = _DEV_SECRET
    return s.encode()


def n8n_health_url() -> str:
    base = os.getenv("N8N_WEBHOOK_URL", "http://localhost:5678/webhook/supply-chain-rfq")
    return base.split("/webhook", 1)[0].rstrip("/") + "/healthz"
