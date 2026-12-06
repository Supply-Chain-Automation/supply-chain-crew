"""Stage 3: prove the task behaves the way the Harbor validation matrix expects, using the repository's real test runner in Docker.
  base            -> existing tests all pass                         (we start from a green commit)
  base + tests    -> new tests fail, existing tests still pass       (nop agent => reward 0.0)
  base + tests + solution, twice -> everything passes, same result   (oracle agent => reward 1.0, and not flaky)
  mutants         -> hidden tests fail when the solution is broken   (tests actually check the behaviour)"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import mutate, sandbox
from .models import MutationReport, TestRun, ValidationReport
from .repos import RepoSpec


@dataclass
class Evidence:
    base: TestRun
    with_tests: TestRun
    after: TestRun
    after_again: TestRun
    fail_to_pass: list[str]
    pass_to_pass: list[str]
    problems: list[str]
    feedback: str


def classify(base: TestRun, with_tests: TestRun, after: TestRun, after_again: TestRun, lenient_missing: bool = False, shared_row: str = "") -> tuple[list[str], list[str], list[str]]:
    """Pure function over four runs -> (fail_to_pass, pass_to_pass, problems). Kept pure so it is unit-tested without Docker."""
    problems: list[str] = []
    if base.crashed or not base.results:
        problems.append("baseline run crashed: the repository does not build or test at this commit")
    elif not all(base.results.values()):
        bad = [t for t, ok in base.results.items() if not ok][:5]
        problems.append(f"baseline is not green; failing: {bad}")
    if with_tests.crashed:
        problems.append("tests-only run crashed (the new tests may not compile or load)")
    if after.crashed:
        problems.append("run with solution crashed (does the solution compile and do the tests load?)")
    if problems:
        return [], [], problems
    base_pass = {t for t, ok in base.results.items() if ok}
    # lenient: tests that did not run at all (shared binary failed to build without the solution) are not 'broken', only ones that ran and failed
    broke = [t for t in base_pass if (with_tests.results.get(t) is False and t != shared_row if lenient_missing else with_tests.results.get(t) is not True)]
    if broke:
        problems.append(f"new tests break {len(broke)} existing test(s), e.g. {broke[:3]}")
    regress = [t for t in base_pass if after.results.get(t) is not True]
    if regress:
        problems.append(f"solution breaks {len(regress)} existing test(s), e.g. {regress[:3]}")
    f2p = sorted(t for t, ok in after.results.items() if ok and with_tests.results.get(t) is not True and t not in base_pass)
    if not f2p:
        problems.append("no fail-to-pass tests: no new test fails without the solution and passes with it")
    failing_new = sorted(t for t, ok in after.results.items() if not ok and t not in base_pass)
    if failing_new:
        problems.append(f"{len(failing_new)} new test(s) still fail with the solution, e.g. {failing_new[:3]}")
    p2p = sorted(t for t in base_pass if after.results.get(t) is True and (lenient_missing or with_tests.results.get(t) is True))
    if after_again.crashed or after_again.results != after.results:
        problems.append("results differ between two identical runs: a test is flaky or order dependent")
    return f2p, p2p, problems


def build_feedback(problems: list[str], with_tests: TestRun, after: TestRun) -> str:
    parts = ["Problems:"] + [f"- {p}" for p in problems]
    if after.crashed or "failed" in " ".join(problems):
        parts.append("\nLast output with solution applied:\n" + after.log_tail[-2200:])
    elif "no fail-to-pass" in " ".join(problems):
        parts.append("\nOutput of tests alone:\n" + with_tests.log_tail[-1200:])
    return "\n".join(parts)


def validate_patches(image: str, spec: RepoSpec, solution: str, tests: str) -> Evidence:
    base = sandbox.run_suite(image, spec, [])
    with_tests = sandbox.run_suite(image, spec, [tests])
    after = sandbox.run_suite(image, spec, [tests, solution])
    again = sandbox.run_suite(image, spec, [tests, solution])
    f2p, p2p, problems = classify(base, with_tests, after, again, spec.lenient_missing, spec.shared_binary_row)
    return Evidence(base, with_tests, after, again, f2p, p2p, problems, build_feedback(problems, with_tests, after) if problems else "")


def changed_test_files(test_patch: str) -> list[str]:
    return sorted(set(re.findall(r"^\+\+\+ b/(.+)$", test_patch, re.M)))


def run_mutation(image: str, spec: RepoSpec, solution: str, tests: str, f2p: list[str], cap: int = 12) -> MutationReport:
    rep = MutationReport()
    files = changed_test_files(tests)
    for m in mutate.generate_mutants(solution, cap):
        run = sandbox.run_suite(image, spec, [tests, m.patch], focused=files)
        if run.crashed:
            rep.errored += 1            # mutant did not apply or compile: not evidence either way
            continue
        rep.total += 1
        if any(run.results.get(t) is not True for t in f2p):
            rep.killed += 1
        else:
            rep.survived.append(m.description)
    return rep


def to_report(slug: str, spec: RepoSpec, commit: str, ev: Evidence, attempts: int) -> ValidationReport:
    return ValidationReport(slug=slug, repo=spec.slug, base_commit=commit, base_green=bool(ev.base.results) and all(ev.base.results.values()),
                            fail_to_pass=ev.fail_to_pass, pass_to_pass_count=len(ev.pass_to_pass),
                            stable=not ev.after_again.crashed and ev.after_again.results == ev.after.results,
                            attempts=attempts, problems=list(ev.problems))
