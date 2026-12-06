"""Stage 4: write instruction.md, the only file the evaluated AI system sees, then audit it.
A good instruction states the exact interface the hidden tests call, every behaviour, and nothing about the implementation."""
from __future__ import annotations

import re

from .llm import LLM
from .models import FeatureSpec

SYSTEM = """You write the task statement for a software engineer who will implement a feature in an existing repository.
Write plain, direct prose in Markdown with these sections: "## Background" (2-4 sentences of context), "## Requirements" (numbered, each one
precise and testable, with concrete examples of inputs and exact outputs or messages), "## Interface" (the exact names, signatures, option
spellings and error types to use), and "## Notes" (compatibility: existing behaviour must keep working; do not edit existing tests).
Do not describe how to implement it. Do not include code that implements the feature (short usage examples are fine). Do not mention hidden
tests, grading, or that this is a benchmark."""


def write_instruction(llm: LLM, feature: FeatureSpec, repo_slug: str, solution_patch: str, test_files: dict[str, str]) -> str:
    sig = "\n".join(l[1:] for l in solution_patch.splitlines() if l.startswith("+") and not l.startswith("+++") and re.search(r"\b(def|class|function|export|const|Json::|auto|void|bool|std::)\b", l))[:3000]
    tests = "\n\n".join(f"--- {p}\n{t[:2500]}" for p, t in test_files.items())[:6000]
    user = (f"Repository: {repo_slug}\nFeature: {feature.title}\n{feature.summary}\n\nBehaviours to specify:\n" + "\n".join(f"- {b}" for b in feature.behaviours)
            + "\n\nInterface that must be stated verbatim:\n" + "\n".join(f"- {i}" for i in feature.interface)
            + f"\n\nSignature lines from the finished solution (so names are exact; do not copy bodies):\n{sig}\n\nThe hidden tests call things like this (make sure every name and message they rely on is specified):\n{tests}")
    return llm.complete(SYSTEM, user, purpose=f"instruction:{feature.slug}", max_tokens=4000).strip()


def audit(instruction: str, feature: FeatureSpec, solution_patch: str, test_files: dict[str, str]) -> list[str]:
    """Deterministic quality gate. Returns problems; empty means the instruction is clear enough and leaks nothing."""
    problems: list[str] = []
    if len(instruction) < 400:
        problems.append("instruction is too short to specify the feature")
    for section in ("Requirements", "Interface"):
        if section.lower() not in instruction.lower():
            problems.append(f"missing section: {section}")
    for sym in feature.new_symbols:
        if sym not in instruction:
            problems.append(f"new symbol '{sym}' is used by the solution but never named in the instruction")
    for item in feature.interface:
        token = re.findall(r"[A-Za-z_][\w.:-]{2,}", item)
        if token and not any(t in instruction for t in token[:2]):
            problems.append(f"interface entry not stated: {item[:60]}")
    # tests may only rely on messages the instruction states: any quoted literal in the tests must appear in the instruction
    literals = set()
    for text in test_files.values():
        literals |= {m for m in re.findall(r"match=[\"']([^\"']{6,60})[\"']|toThrow\([\"']([^\"']{6,60})[\"']\)", text) for m in m if m}
    for lit in sorted(literals)[:20]:
        if lit not in instruction:
            problems.append(f"tests expect the message '{lit}' but the instruction does not state it")
    added = [l[1:].strip() for l in solution_patch.splitlines() if l.startswith("+") and not l.startswith("+++") and len(l.strip()) > 12]
    body = "\n".join(l.strip() for l in instruction.splitlines())
    run = 0
    for l in added:
        run = run + 1 if l in body else 0
        if run >= 4:
            problems.append("instruction copies four or more consecutive lines of the reference solution")
            break
    return problems
