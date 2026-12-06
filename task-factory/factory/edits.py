"""Apply model-written edits to a working tree, strictly. An edit that does not match exactly once is an error the model
is shown and asked to fix, never guessed at."""
from __future__ import annotations

from pathlib import Path

from .models import FileEdit


class EditError(ValueError):
    pass


def _safe(root: Path, rel: str) -> Path:
    p = (root / rel).resolve()
    if root.resolve() not in p.parents and p != root.resolve():
        raise EditError(f"path escapes the repository: {rel}")
    if ".git" in Path(rel).parts:
        raise EditError("edits inside .git are not allowed")
    return p


def apply_edits(root: Path, edits: list[FileEdit]) -> list[str]:
    """Returns the paths touched. Raises EditError on the first problem, having changed nothing."""
    plan: dict[Path, str] = {}
    for e in edits:
        p = _safe(root, e.path)
        if e.content is not None:
            plan[p] = e.content
            continue
        if e.search is None or e.replace is None:
            raise EditError(f"{e.path}: give either full content, or both search and replace")
        cur = plan.get(p)
        if cur is None:
            if not p.exists():
                raise EditError(f"{e.path}: file does not exist; use full content to create it")
            cur = p.read_text("utf-8")
        n = cur.count(e.search)
        if n != 1:
            raise EditError(f"{e.path}: search text matched {n} times (needs exactly 1). Quote more surrounding lines.")
        plan[p] = cur.replace(e.search, e.replace, 1)
    for p, text in plan.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, "utf-8", newline="\n")
    return sorted(str(p.relative_to(root.resolve())).replace("\\", "/") for p in plan)
