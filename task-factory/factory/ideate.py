"""Stage 1: propose many candidate features from what the repository really contains, then keep a diverse, novel subset."""
from __future__ import annotations

from pathlib import Path

from pydantic import ValidationError

from . import diversity, gitrepo
from .llm import LLM, LLMError, extract_json
from .models import CATEGORIES, FeatureSpec
from .repos import RepoSpec

SYSTEM = """You design realistic feature-development tasks for a benchmark of AI coding systems.
Rules for every feature you propose:
- It is NEW behaviour or a deliberate change to existing behaviour. Never a bug fix. Never a refactor.
- It could plausibly be a pull request a maintainer would accept: small enough for one change (30 to 150 changed lines), large enough to need design.
- Its behaviour is fully observable through the public API or command line, so it can be tested without network access or real credentials.
- Each feature differs from the others in BEHAVIOUR, rules or interactions. Different names for the same idea do not count.
- new_symbols lists identifiers (function, option, class, flag, method names) that do not exist in the repository today. Use distinctive names.
- Nothing security-sensitive beyond ordinary validation; nothing that creates or exploits vulnerabilities.
Reply with JSON only."""


def _prompt(spec: RepoSpec, digest: str, n: int) -> str:
    return f"""Repository: {spec.slug} ({spec.language}). {spec.notes}
Areas worth considering: {'; '.join(spec.ideation_hints)}.

Source files (path, size):
{digest}

Propose {n} candidate features. Return a JSON array. Each item:
{{"slug": "kebab-case-id", "title": "...", "category": one of {list(CATEGORIES)},
  "summary": "what a user can do afterwards, 2-4 sentences",
  "behaviours": ["observable rule 1", "rule 2", "rule 3", ...] (at least 4, concrete, with example inputs and outputs),
  "interface": ["exact signature or option/flag spelling the user will call", ...],
  "new_symbols": ["identifier that must not exist yet", ...],
  "areas": ["src area or module touched", ...],
  "difficulty": "easy" | "medium" | "hard"}}
Spread the items across different categories and different areas."""


def parse_candidates(raw) -> tuple[list[FeatureSpec], list[str]]:
    items = raw if isinstance(raw, list) else raw.get("features", []) if isinstance(raw, dict) else []
    ok, bad = [], []
    for it in items:
        try:
            ok.append(FeatureSpec(**it))
        except (ValidationError, TypeError) as e:
            bad.append(f"{(it or {}).get('slug', '?') if isinstance(it, dict) else '?'}: {str(e).splitlines()[0][:120]}")
    return ok, bad


def novelty_filter(repo: Path, specs: list[FeatureSpec], upstream_ref: str | None) -> tuple[list[FeatureSpec], list[str]]:
    """Drop any feature whose new symbols already exist at the pinned commit, or upstream (generated features must not exist upstream)."""
    keep, dropped = [], []
    for s in specs:
        clash = [sym for sym in s.new_symbols if gitrepo.symbol_exists(repo, sym) or (upstream_ref and gitrepo.symbol_exists(repo, sym, upstream_ref))]
        if clash:
            dropped.append(f"{s.slug}: symbol already exists ({', '.join(clash)})")
        else:
            keep.append(s)
    return keep, dropped


def ideate(llm: LLM, spec: RepoSpec, repo: Path, count: int = 5, oversample: int = 3, upstream_ref: str | None = "origin/HEAD") -> tuple[list[FeatureSpec], dict]:
    digest = gitrepo.tree_digest(repo, spec)
    raw = extract_json(llm.complete(SYSTEM, _prompt(spec, digest, count * oversample), purpose=f"ideate:{spec.key}", max_tokens=12000))
    cands, invalid = parse_candidates(raw)
    novel, clashes = novelty_filter(repo, cands, upstream_ref)
    chosen = diversity.select_diverse(novel, count)
    log = {"proposed": len(cands), "invalid": invalid, "novelty_dropped": clashes, "chosen": [c.slug for c in chosen],
           "pairwise_similarity": diversity.pairwise_report(chosen)}
    if len(chosen) < count:
        raise LLMError(f"only {len(chosen)} distinct novel features survived of {count} needed; rerun to propose more. {log}")
    return chosen, log
