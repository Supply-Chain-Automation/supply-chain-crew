"""Run Harbor itself on a finished task package: the two checks judges run (nop => 0.0, oracle => 1.0)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def harbor_exe() -> str:
    exe = shutil.which("harbor")
    if exe:
        return exe
    cand = Path(sys.executable).parent / ("harbor.exe" if sys.platform == "win32" else "harbor")
    if cand.exists():
        return str(cand)
    raise RuntimeError('Harbor CLI not found. Install it with: pip install "harbor==0.25.*"')


def read_reward(out_dir: Path) -> float | None:
    """Find the verifier reward Harbor left behind. None means the trial crashed (the guide's 'null reward')."""
    for p in sorted(out_dir.rglob("reward.txt")):
        try:
            return float(p.read_text().strip())
        except ValueError:
            continue
    for p in sorted(out_dir.rglob("result.json")):
        try:
            data = json.loads(p.read_text("utf-8"))
        except json.JSONDecodeError:
            continue
        stack = [data]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                if isinstance(cur.get("rewards"), dict) and "reward" in cur["rewards"] and cur["rewards"]["reward"] is not None:
                    return float(cur["rewards"]["reward"])
                stack.extend(cur.values())
            elif isinstance(cur, list):
                stack.extend(cur)
    return None


def run_agent(task_dir: Path, agent: str, out_dir: Path, timeout: int = 5400) -> tuple[float | None, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [harbor_exe(), "run", "-p", str(task_dir), "-a", agent, "-k", "1", "-o", str(out_dir), "--no-delete", "-y"]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return read_reward(out_dir), ((r.stdout or "") + (r.stderr or ""))[-2500:]
