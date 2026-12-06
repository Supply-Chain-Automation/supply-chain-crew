# Start the Disruption Desk API on http://127.0.0.1:8000 (docs at /api/docs).
Set-Location (Join-Path $PSScriptRoot "..")
$py = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }
& $py -m tools.migrate
$h = if ($env:SCM_API_HOST) { $env:SCM_API_HOST } else { "127.0.0.1" }
$p = if ($env:SCM_API_PORT) { $env:SCM_API_PORT } else { "8000" }
& $py -m uvicorn api.app:app --host $h --port $p --reload
