# Disruption Desk API

Binding spec: [`API_CONTRACT.md`](API_CONTRACT.md). FastAPI app in `api/`; interactive docs at `/api/docs`.

## Run
```bash
docker compose up -d erp-db          # Postgres (n8n optional for the API itself)
bash scripts/dev_api.sh              # or scripts/dev_api.ps1: applies migrations (V006), starts uvicorn on :8000
python -m pytest tests/test_api_logic.py tests/test_api_http.py -q
```
Fresh Docker volumes only mount V001-V005 from `docker-compose.yml`; `python -m tools.migrate` (run by the script) applies V006.

## Environment
| Variable | Purpose |
|---|---|
| `SCM_SESSION_SECRET` | HMAC key for the `scm_session` cookie. A development default is used (with a logged warning) when unset: set it for anything shared. |
| `SCM_SESSION_HOURS` (8), `SCM_COOKIE_SECURE` (false) | session lifetime; set `true` behind HTTPS |
| `SCM_RUN_TIMEOUT_S` (1800) | hard limit for one crew run |
| `SCM_API_HOST`, `SCM_API_PORT` | used by `dev_api.*` |
| `DATABASE_URL`, `AUDIT_DATABASE_URL`, `MIGRATE_DATABASE_URL`, `N8N_WEBHOOK_URL`, `SERPER_API_KEY` | as in the main README |

## Demo accounts (development only, password `demo`)
`analyst@aravalli.local`, `ops_manager@aravalli.local`, `head_scm@aravalli.local`, `cfo@aravalli.local`, `buyer@aravalli.local`, `planner@aravalli.local`, `admin@aravalli.local`, `auditor@aravalli.local`. Disable them before using a real database: `UPDATE users SET active = FALSE WHERE email LIKE '%@aravalli.local'`.

## Design notes
- Reads use the read-only login (`scm_ro`, no access to password hashes). Writes go through DB functions: `approval_decide_as` (calls `approval_decide` with the person's `approver_level`, records `decided_by_user`, idempotent by `idempotency_key`), `approval_release`, `approval_remind`, `notification_route_set/clear`, and the run log tables (column-restricted grants).
- Approval is never automatic: the API only relays a signed-in person's decision; the database enforces the ladder.
- Part maths (`gap = delay + 5 - cover`, `shortfall = max(0,gap) x daily`, `qty = ceil(shortfall x 1.2 / MOQ) x MOQ`) is computed from `schemas/policy_constants.py` and live ERP rows, using the event's worst-case delay for every part (as `policy_check` does). `erp_matched` is false when the part is unknown or the crew's stored cover/shortfall disagrees with the ERP.
- One run at a time (unique index + in-process lock). `POST /api/runs/{id}/stop` ends a run. After an API restart, orphaned runs are marked FAILED.
- Coverage (`/runs/{id}/coverage`) is derived from `search`/`recovery` run events by family (`data.sources`, optional `data.events`, `data.result`).
- `POST /api/admin/dlq/{id}/retry` only accepts OPEN retryable items; DEAD items need a new event.
- `next_scan_at` is always null (no scheduler is known to the API).
