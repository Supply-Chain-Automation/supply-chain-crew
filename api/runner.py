"""Run worker: starts `python main.py` as a child process (one at a time), mirrors its output into run_events and
records the final status. The crew itself writes structured events through tools/run_log.py using SCM_RUN_ID."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
from datetime import datetime, timezone

from api import logic, repo
from api.config import MAX_LOG_LINES_PER_RUN, REPLAY_REPORT, ROOT, log
from api.errors import ApiError

RUN_TIMEOUT_S = int(os.getenv("SCM_RUN_TIMEOUT_S", "1800"))
_EVENT_ID = re.compile(r"SCD-\d{8}-[0-9A-F]{6}")


def build_command(mode: str, focus: str, simulate: bool) -> list[str]:
    """Argument list only (no shell), so user text can never become a command."""
    cmd = [sys.executable, "-u", "main.py"]
    if focus:
        cmd += ["--focus", focus]
    if mode == "replay":
        cmd += ["--scout-report", REPLAY_REPORT]
    if simulate:
        cmd += ["--simulate-search-failure"]
    return cmd


class Runner:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._run_id: str | None = None
        self._stopped = False

    def active_id(self) -> str | None:
        with self._lock:
            return self._run_id

    def start(self, mode: str, focus: str, simulate: bool, user_id: int) -> dict:
        focus = " ".join((focus or "").split())[:300]
        with self._lock:
            if self._run_id:
                raise ApiError(409, "RUN_IN_PROGRESS", "A run is already in progress.", {"run": repo.run(self._run_id)})
            summary = repo.run_create(mode, focus, mode == "replay", simulate, user_id)     # the database also enforces one active run
            self._run_id, self._stopped = summary["id"], False
        threading.Thread(target=self._work, args=(summary["id"], build_command(mode, focus, simulate)), daemon=True,
                         name=f"run-{summary['id'][:8]}").start()
        return summary

    def stop(self, run_id: str) -> bool:
        with self._lock:
            if self._run_id != run_id or self._proc is None:
                return False
            self._stopped = True
            self._proc.terminate()
            return True

    # ------------------------------------------------------------------ worker thread
    def _work(self, run_id: str, cmd: list[str]) -> None:
        lines, tail, rc, error = 0, [], None, None
        timer = None
        try:
            env = {**os.environ, "SCM_RUN_ID": run_id, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
            proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace", bufsize=1)
            with self._lock:
                self._proc = proc
            repo.run_update(run_id, status="RUNNING")
            repo.run_event_add(run_id, "log", "Run started: " + " ".join(cmd[2:]) if len(cmd) > 2 else "Run started")
            timer = threading.Timer(RUN_TIMEOUT_S, proc.kill)
            timer.daemon = True
            timer.start()
            for raw in proc.stdout:
                line = logic.clean_line(raw)
                if not line:
                    continue
                tail = (tail + [line])[-5:]
                if lines < MAX_LOG_LINES_PER_RUN:
                    lines += 1
                    try:
                        repo.run_event_add(run_id, "log", line)
                    except Exception:
                        log.warning("could not store a log line for run %s", run_id[:8])
                elif lines == MAX_LOG_LINES_PER_RUN:
                    lines += 1
                    repo.run_event_add(run_id, "warn", "Output limit reached: further console lines are not stored.", level="warn")
            rc = proc.wait()
        except Exception as e:                                           # could not even start the child
            error = f"{type(e).__name__}: {str(e)[:200]}"
            log.exception("run %s failed to start", run_id[:8])
        finally:
            if timer:
                timer.cancel()
            self._finish(run_id, rc, error, tail)

    def _finish(self, run_id: str, rc: int | None, error: str | None, tail: list[str]) -> None:
        try:
            stopped = self._stopped
            cur = repo.run(run_id) or {}
            event_id = cur.get("event_id") or next((m for l in reversed(tail) for m in _EVENT_ID.findall(l)), None)
            if stopped:
                status, err = "STOPPED", "Stopped by a user."
            elif rc == 0 and not error:
                status, err = "SUCCEEDED", None
            else:
                status = "FAILED"
                err = error or (f"main.py exited with code {rc}" + (f": {tail[-1][:200]}" if tail else ""))
            summary = cur.get("summary") or ("Run completed; no action was recorded." if status == "SUCCEEDED" and not event_id
                                             else f"Action {event_id} recorded." if status == "SUCCEEDED" else None)
            repo.run_event_add(run_id, "done", summary or err or status.title(), level="ok" if status == "SUCCEEDED" else "error" if status == "FAILED" else "warn",
                               data={"status": status, "event_id": event_id})
            repo.run_update(run_id, status=status, finished_at=datetime.now(timezone.utc), event_id=event_id, summary=summary, error=err)
        except Exception:
            log.exception("could not finalise run %s", run_id[:8])
            try:
                repo.run_update(run_id, status="FAILED", finished_at=datetime.now(timezone.utc), error="could not record the final status")
            except Exception:
                pass
        finally:
            with self._lock:
                self._proc, self._run_id = None, None


runner = Runner()
