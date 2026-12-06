"""Mutation testing on the reference solution. A mutant is the solution with one deliberate defect. If the hidden tests still
pass, they are not checking that behaviour. Mutants are made by editing the '+' lines of the solution patch in place, so hunk
sizes stay valid and no repository file is touched."""
from __future__ import annotations

import re
from dataclasses import dataclass

_SKIP = re.compile(r"^\s*(#|//|/\*|\*|\"\"\"|'''|import |from |using |#include|@|\}|\{)\s*")

# (pattern, replacement, label). Each applies to the first match on a line, and only on whole operators with spaces.
RULES: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r" == "), " != ", "== to !="),
    (re.compile(r" != "), " == ", "!= to =="),
    (re.compile(r" >= "), " > ", ">= to >"),
    (re.compile(r" <= "), " < ", "<= to <"),
    (re.compile(r" > "), " >= ", "> to >="),
    (re.compile(r" < "), " <= ", "< to <="),
    (re.compile(r" && "), " || ", "&& to ||"),
    (re.compile(r" \|\| "), " && ", "|| to &&"),
    (re.compile(r"\band\b"), "or", "and to or"),
    (re.compile(r"\bor\b"), "and", "or to and"),
    (re.compile(r"\bTrue\b"), "False", "True to False"),
    (re.compile(r"\bFalse\b"), "True", "False to True"),
    (re.compile(r"\btrue\b"), "false", "true to false"),
    (re.compile(r"\bfalse\b"), "true", "false to true"),
    (re.compile(r" \+ "), " - ", "+ to -"),
    (re.compile(r" - "), " + ", "- to +"),
    (re.compile(r"(?<![\w.])([2-9]|[1-9]\d+)(?![\w.])"), "", "constant off by one"),
    (re.compile(r"\bnot "), "", "negation removed"),
    (re.compile(r"\bif \(!"), "if (", "negation removed"),
]


@dataclass
class Mutant:
    id: str
    description: str
    patch: str


def _mutate_line(line: str):
    for pat, rep, label in RULES:
        m = pat.search(line)
        if not m:
            continue
        if label == "constant off by one":
            new = line[:m.start()] + str(int(m.group(1)) + 1) + line[m.end():]
        else:
            new = line[:m.start()] + rep + line[m.end():]
        if new != line:
            yield new, label


def generate_mutants(patch: str, cap: int = 12) -> list[Mutant]:
    lines = patch.split("\n")
    cur_file = ""
    cand: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if ln.startswith("+++ "):
            cur_file = ln[6:] if ln.startswith("+++ b/") else ln[4:]
        elif ln.startswith("+") and not ln.startswith("+++"):
            body = ln[1:]
            if not body.strip() or _SKIP.match(body):
                continue
            seen = set()
            for new, label in _mutate_line(body):
                if label in seen:
                    continue
                seen.add(label)
                cand.append((i, "+" + new, f"{cur_file}: {label}", body.strip()[:70]))
    if len(cand) > cap:
        step = len(cand) / cap
        cand = [cand[int(k * step)] for k in range(cap)]
    out = []
    for n, (i, new, label, orig) in enumerate(cand, 1):
        mutated = lines[:i] + [new] + lines[i + 1:]
        out.append(Mutant(id=f"m{n:02d}", description=f"{label}  [{orig}]", patch="\n".join(mutated)))
    return out
