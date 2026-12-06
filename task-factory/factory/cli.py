"""task-factory pin | doctor | run | report"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from . import repos


def doctor() -> int:
    ok = True
    for name, why in (("docker", "Harbor builds and runs every task in Docker"), ("git", "clones repositories and makes patches"), ("harbor", 'pip install "harbor==0.25.*"')):
        found = shutil.which(name)
        print(f"{'ok     ' if found else 'MISSING'} {name:8} {why}")
        ok &= bool(found) or name == "harbor"
    try:
        from . import harborrun
        print(f"ok      harbor   {harborrun.harbor_exe()}")
    except RuntimeError as e:
        print(f"MISSING harbor   {e}")
        ok = False
    import os
    key = "ANTHROPIC_API_KEY" if os.environ.get("FACTORY_PROVIDER", "anthropic") == "anthropic" else "OPENAI_API_KEY"
    print(f"{'ok     ' if os.environ.get(key) else 'MISSING'} {key} (environment variable)")
    ok &= bool(os.environ.get(key))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="task-factory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="check Docker, git, Harbor and the model key")
    p = sub.add_parser("pin", help="resolve each repository's release tag to a full 40-character commit hash")
    p.add_argument("--repo", default="all"); p.add_argument("--refresh", action="store_true")
    r = sub.add_parser("run", help="generate, validate and package tasks")
    r.add_argument("--repo", default="all", help="click | zod | jsoncpp | all")
    r.add_argument("--count", type=int, default=5)
    r.add_argument("--repairs", type=int, default=3)
    r.add_argument("--mutants", type=int, default=12)
    r.add_argument("--no-harbor", action="store_true", help="skip the harbor nop/oracle runs (not for submission evidence)")
    r.add_argument("--out", default=str(repos.ROOT / "out"))
    sub.add_parser("report", help="build out/report.html").add_argument("--out", default=str(repos.ROOT / "out"))
    a = ap.parse_args(argv)

    if a.cmd == "doctor":
        return doctor()
    keys = list(repos.REPOS) if getattr(a, "repo", "all") == "all" else [a.repo]
    if a.cmd == "pin":
        for k in keys:
            print(k, repos.pin(k, a.refresh))
        return 0
    if a.cmd == "report":
        from . import report
        print(report.build(Path(a.out)))
        return 0
    from . import pipeline, report
    from .llm import HttpLLM
    out = Path(a.out)
    llm = HttpLLM(ledger=out / "model_calls.jsonl")
    opt = pipeline.Options(count=a.count, max_repairs=a.repairs, mutants=a.mutants, run_harbor=not a.no_harbor, out_root=out)
    bad = 0
    for k in keys:
        print(f"== {k}")
        for rep in pipeline.run_repo(llm, k, opt):
            print(f"  {'PASS' if rep.ok else 'FAIL'}  {rep.slug}  f2p={len(rep.fail_to_pass)} mutation={rep.mutation.score} attempts={rep.attempts} {'; '.join(rep.problems)[:140]}")
            bad += 0 if rep.ok else 1
    print(report.build(out))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
