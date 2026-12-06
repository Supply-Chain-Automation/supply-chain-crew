#!/usr/bin/env bash
# Start the Disruption Desk API on http://127.0.0.1:8000 (docs at /api/docs). Run from anywhere.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=python
[ -x .venv/Scripts/python.exe ] && PY=.venv/Scripts/python.exe
[ -x .venv/bin/python ] && PY=.venv/bin/python
"$PY" -m tools.migrate || echo "migration skipped (is the database up?)"
exec "$PY" -m uvicorn api.app:app --host "${SCM_API_HOST:-127.0.0.1}" --port "${SCM_API_PORT:-8000}" --reload
