"""Pick N substantively different features out of many candidates. Rewording or renaming is not variation, so similarity is
measured on behaviours and touched areas, not on titles."""
from __future__ import annotations

import re

from .models import FeatureSpec

STOP = set("the a an of to in for and or is are be it its that this with on as by from when if then not no new add adds support supports value values".split())


def tokens(spec: FeatureSpec) -> set[str]:
    text = " ".join([spec.summary, *spec.behaviours, *spec.interface])
    return {w for w in re.findall(r"[a-z][a-z0-9_]{2,}", text.lower()) if w not in STOP}


def similarity(a: FeatureSpec, b: FeatureSpec) -> float:
    ta, tb = tokens(a), tokens(b)
    jac = len(ta & tb) / len(ta | tb) if ta | tb else 0.0
    area = len(set(a.areas) & set(b.areas)) / len(set(a.areas) | set(b.areas))
    same_cat = 1.0 if a.category == b.category else 0.0
    return round(0.6 * jac + 0.25 * area + 0.15 * same_cat, 4)


def select_diverse(cands: list[FeatureSpec], n: int, max_sim: float = 0.45) -> list[FeatureSpec]:
    """Greedy max-min: start from the first, then repeatedly add the candidate whose closest chosen neighbour is farthest away.
    Candidates closer than `max_sim` to something already chosen are never added, even if that leaves fewer than n."""
    if not cands:
        return []
    chosen = [cands[0]]
    pool = cands[1:]
    while pool and len(chosen) < n:
        scored = [(max(similarity(c, s) for s in chosen), c) for c in pool]
        scored.sort(key=lambda x: x[0])
        best_sim, best = scored[0]
        if best_sim > max_sim:
            break
        chosen.append(best)
        pool.remove(best)
    return chosen


def pairwise_report(specs: list[FeatureSpec]) -> list[dict]:
    return [{"a": a.slug, "b": b.slug, "similarity": similarity(a, b)} for i, a in enumerate(specs) for b in specs[i + 1:]]
