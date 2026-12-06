"""Local clone handling: clone once, check out the pinned commit, read files for the model, diff changes into patches."""
from __future__ import annotations

import subprocess
from pathlib import Path

from . import repos

WORK = repos.ROOT / "work"


def git(args: list[str], cwd: Path, check: bool = True, input_: str | None = None) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", input=input_, timeout=900)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()[:500]}")
    return r.stdout


def ensure_clone(spec: repos.RepoSpec, commit: str) -> Path:
    """work/<key>/repo checked out at `commit` (detached). The full history is kept so upstream novelty checks work."""
    dest = WORK / spec.key / "repo"
    if not (dest / ".git").exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        git(["clone", "--quiet", spec.url, str(dest)], cwd=dest.parent)
    git(["checkout", "--quiet", "--force", commit], cwd=dest)
    git(["clean", "-fdxq"], cwd=dest)
    head = git(["rev-parse", "HEAD"], cwd=dest).strip()
    if head != commit:
        raise RuntimeError(f"checkout mismatch: wanted {commit}, got {head}")
    return dest


def reset(repo: Path, commit: str) -> None:
    git(["checkout", "--quiet", "--force", commit], cwd=repo)
    git(["clean", "-fdxq"], cwd=repo)


def tree_digest(repo: Path, spec: repos.RepoSpec, limit: int = 220) -> str:
    files = git(["ls-files", *spec.src_dirs, *spec.test_dirs], cwd=repo).splitlines()
    lines = []
    for f in files[:limit]:
        p = repo / f
        try:
            n = sum(1 for _ in p.open("rb"))
        except OSError:
            n = 0
        lines.append(f"{f}  ({n} lines)")
    more = f"\n... and {len(files) - limit} more files" if len(files) > limit else ""
    return "\n".join(lines) + more


def read_files(repo: Path, paths: list[str], budget: int = 60_000) -> str:
    out, used = [], 0
    for rel in paths:
        p = (repo / rel).resolve()
        if repo.resolve() not in p.parents or not p.is_file():
            continue
        text = p.read_text("utf-8", errors="replace")
        if used + len(text) > budget:
            text = text[: max(0, budget - used)] + "\n... [truncated]"
        out.append(f"=== {rel}\n{text}")
        used += len(text)
        if used >= budget:
            break
    return "\n\n".join(out)


def symbol_exists(repo: Path, symbol: str, ref: str | None = None) -> bool:
    """True if `symbol` appears as a whole word. With ref=origin/HEAD this also catches features added upstream after our pin."""
    args = ["grep", "-w", "-l", "-F", symbol]
    if ref:
        args.append(ref)
    return bool(git(args, cwd=repo, check=False).strip())


def diff_of(repo: Path, paths: list[str]) -> str:
    git(["add", "-N", "--", *paths], cwd=repo, check=False)
    return git(["diff", "--no-color", "--binary", "--", *paths], cwd=repo)
