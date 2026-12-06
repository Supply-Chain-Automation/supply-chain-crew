"""Orchestrates the whole factory for one repository:
pin -> clone -> ideate (diverse, novel) -> [implement -> validate -> repair]* -> instruction + audit -> package -> Harbor nop/oracle -> mutation -> evidence.
Everything is automated; a failed task is logged and dropped, never hand-patched."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from . import edits as edits_mod
from . import gitrepo, harborrun, ideate, implement, instruction, package, repos, sandbox, validate
from .llm import LLM, LLMError
from .models import FeatureSpec, ValidationReport


@dataclass
class Options:
    count: int = 5
    max_repairs: int = 3
    mutants: int = 12
    run_harbor: bool = True
    out_root: Path = repos.ROOT / "out"
    min_mutation_score: float = 0.5


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str) + "\n" if not isinstance(data, str) else data, "utf-8")


def build_one(llm: LLM, spec: repos.RepoSpec, repo: Path, commit: str, image: str, feature: FeatureSpec, opt: Options) -> ValidationReport:
    out = opt.out_root / spec.key
    ev_dir = out / "evidence" / feature.slug
    files = implement.pick_files(llm, spec, repo, feature)
    impl = None
    feedback = None
    attempts = 0
    history: list[dict] = []
    solution = tests = ""
    evidence = None
    for attempts in range(1, opt.max_repairs + 2):
        try:
            impl = implement.propose(llm, spec, repo, feature, files, feedback, impl)
            solution, tests = implement.realise(spec, repo, commit, impl)
        except (edits_mod.EditError, LLMError, ValueError) as e:
            feedback = f"Your edits could not be applied: {e}"
            history.append({"attempt": attempts, "stage": "apply", "problem": str(e)[:400]})
            continue
        evidence = validate.validate_patches(image, spec, solution, tests)
        history.append({"attempt": attempts, "stage": "validate", "problems": evidence.problems,
                        "fail_to_pass": len(evidence.fail_to_pass), "pass_to_pass": len(evidence.pass_to_pass)})
        if not evidence.problems:
            break
        feedback = evidence.feedback
    _write(ev_dir / "attempts.json", history)
    if evidence is None or evidence.problems:
        rep = ValidationReport(slug=feature.slug, repo=spec.slug, base_commit=commit, attempts=attempts,
                               problems=(evidence.problems if evidence else [history[-1].get("problem", "no valid implementation")]) + ["gave up after repairs"])
        _write(ev_dir / "report.json", rep.model_dump())
        return rep

    rep = validate.to_report(feature.slug, spec, commit, evidence, attempts)
    test_files = {p: (repo / p).read_text("utf-8") if (repo / p).exists() else "" for p in validate.changed_test_files(tests)}
    gitrepo.reset(repo, commit)
    # the hidden test files must be the post-change file contents; rebuild them from the edits
    edits_mod.apply_edits(repo, impl.test_edits)
    test_files = {p: (repo / p).read_text("utf-8") for p in validate.changed_test_files(tests)}
    gitrepo.reset(repo, commit)

    text = instruction.write_instruction(llm, feature, spec.slug, solution, test_files)
    for _ in range(2):
        gaps = instruction.audit(text, feature, solution, test_files)
        if not gaps:
            break
        text = llm.complete(instruction.SYSTEM, f"Revise this task statement. Fix these problems:\n" + "\n".join(f"- {g}" for g in gaps)
                            + f"\n\nCurrent statement:\n{text}", purpose=f"instruction-fix:{feature.slug}", max_tokens=4000).strip()
    rep.problems += [f"instruction: {g}" for g in instruction.audit(text, feature, solution, test_files)]

    task = package.write_task(out / "tasks", spec, feature, commit, text, solution, test_files, evidence.fail_to_pass, evidence.pass_to_pass)
    rep.problems += [f"package: {p}" for p in package.check_layout(task)]

    if opt.run_harbor and not rep.problems:
        rep.nop_reward, nop_log = harborrun.run_agent(task, "nop", out / "harbor" / feature.slug / "nop")
        rep.oracle_reward, oracle_log = harborrun.run_agent(task, "oracle", out / "harbor" / feature.slug / "oracle")
        _write(ev_dir / "harbor_nop.log", nop_log)
        _write(ev_dir / "harbor_oracle.log", oracle_log)
        if rep.nop_reward != 0.0:
            rep.problems.append(f"harbor nop reward is {rep.nop_reward}, expected 0.0")
        if rep.oracle_reward != 1.0:
            rep.problems.append(f"harbor oracle reward is {rep.oracle_reward}, expected 1.0")
    if opt.mutants and not rep.problems:
        rep.mutation = validate.run_mutation(image, spec, solution, tests, evidence.fail_to_pass, opt.mutants)
        s = rep.mutation.score
        if s is not None and s < opt.min_mutation_score:
            rep.problems.append(f"mutation score {s} is below {opt.min_mutation_score}: the tests are too weak")
    _write(ev_dir / "report.json", rep.model_dump())
    return rep


def run_repo(llm: LLM, key: str, opt: Options) -> list[ValidationReport]:
    spec = repos.get(key)
    commit = repos.pin(key)
    repo = gitrepo.ensure_clone(spec, commit)
    out = opt.out_root / key
    specs_file = out / "specs.json"
    if specs_file.exists():                                    # repeatable: a saved plan is reused, delete it to re-ideate
        features = [FeatureSpec(**x) for x in json.loads(specs_file.read_text("utf-8"))]
    else:
        features, log = ideate.ideate(llm, spec, repo, opt.count)
        _write(specs_file, [f.model_dump() for f in features])
        _write(out / "evidence" / "ideation.json", log)
    t0 = time.time()
    image = sandbox.build_image(spec, commit, f"tf-{key}:{commit[:12]}")
    reports = []
    for f in features[: opt.count]:
        try:
            reports.append(build_one(llm, spec, repo, commit, image, f, opt))
        except Exception as e:  # noqa: BLE001  one broken task must not stop the others
            reports.append(ValidationReport(slug=f.slug, repo=spec.slug, base_commit=commit, problems=[f"crashed: {str(e)[:300]}"]))
    _write(out / "summary.json", {"repo": spec.slug, "commit": commit, "seconds": round(time.time() - t0),
                                  "tasks": [r.model_dump() | {"ok": r.ok, "mutation_score": r.mutation.score} for r in reports]})
    return reports
