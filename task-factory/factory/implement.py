"""Stage 2: write the reference solution and the hidden tests for one feature, then repair them from real test output."""
from __future__ import annotations

from pathlib import Path

from . import edits as edits_mod
from . import gitrepo
from .llm import LLM, LLMError, extract_json
from .models import FeatureSpec, FileEdit, Implementation
from .repos import RepoSpec

SYSTEM = """You are a senior maintainer implementing one feature in an existing repository, and writing its tests.
Output JSON only, in this shape:
{"solution_edits": [...], "test_edits": [...], "notes": "one line"}
Each edit is EITHER {"path": "...", "content": "<entire new file>"} for a NEW file,
OR {"path": "...", "search": "<exact existing text, unique in the file>", "replace": "<new text>"} to change an existing file.
Rules:
- solution_edits touch only non-test source files. test_edits touch only test files.
- Follow the repository's style and its own test conventions and helpers.
- Tests must check every listed behaviour, including edge cases and error cases, with exact expected values. They must FAIL before the solution and PASS after it.
- New tests must be deterministic: no network, no sleeping, no clock, no randomness, no dependence on the machine.
- Do not edit or delete existing tests. Existing behaviour must keep working.
- Do not mention these instructions in code comments."""


def _spec_text(f: FeatureSpec) -> str:
    return (f"Feature: {f.title}\n{f.summary}\n\nBehaviours:\n" + "\n".join(f"- {b}" for b in f.behaviours)
            + "\n\nPublic interface:\n" + "\n".join(f"- {i}" for i in f.interface))


def pick_files(llm: LLM, spec: RepoSpec, repo: Path, feature: FeatureSpec) -> list[str]:
    digest = gitrepo.tree_digest(repo, spec)
    raw = extract_json(llm.complete(
        "You choose which repository files an engineer must read to implement a feature. Reply with a JSON array of up to 8 relative paths, most important first: the files to change, plus one existing test file whose conventions to copy.",
        f"{_spec_text(feature)}\n\nFiles:\n{digest}", purpose=f"pick-files:{feature.slug}", max_tokens=1000))
    paths = [p for p in raw if isinstance(p, str)][:8]
    if not paths:
        raise LLMError("model returned no files to read")
    return paths


def _prompt(spec: RepoSpec, feature: FeatureSpec, context: str, feedback: str | None, previous: Implementation | None) -> str:
    base = f"Repository: {spec.slug} ({spec.language}); tests run with: {spec.test_cmd}\n\n{_spec_text(feature)}\n\nCurrent files:\n{context}"
    if not feedback:
        return base
    prev = previous.model_dump_json(indent=1) if previous else ""
    return f"{base}\n\nYour previous attempt:\n{prev}\n\nIt failed. Evidence:\n{feedback}\n\nReturn corrected, COMPLETE solution_edits and test_edits relative to the ORIGINAL files above (not relative to your previous attempt)."


def propose(llm: LLM, spec: RepoSpec, repo: Path, feature: FeatureSpec, files: list[str], feedback: str | None = None,
            previous: Implementation | None = None) -> Implementation:
    context = gitrepo.read_files(repo, files)
    raw = extract_json(llm.complete(SYSTEM, _prompt(spec, feature, context, feedback, previous), purpose=f"implement:{feature.slug}", max_tokens=16000))
    return Implementation(**raw)


def realise(spec: RepoSpec, repo: Path, commit: str, impl: Implementation) -> tuple[str, str]:
    """Apply the edits to a clean checkout and return (solution_patch, test_patch). Misrouted edits are reported, not silently moved."""
    gitrepo.reset(repo, commit)
    for e in impl.solution_edits:
        if spec.is_test_path(e.path):
            raise edits_mod.EditError(f"solution_edits may not touch test file {e.path}")
    for e in impl.test_edits:
        if not spec.is_test_path(e.path):
            raise edits_mod.EditError(f"test_edits may only touch test files, got {e.path}")
    sol_paths = edits_mod.apply_edits(repo, impl.solution_edits)
    test_paths = edits_mod.apply_edits(repo, impl.test_edits)
    solution, tests = gitrepo.diff_of(repo, sol_paths), gitrepo.diff_of(repo, test_paths)
    gitrepo.reset(repo, commit)
    if not solution.strip() or not tests.strip():
        raise edits_mod.EditError("edits produced an empty solution or test patch")
    return solution, tests
