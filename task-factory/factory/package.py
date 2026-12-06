"""Write one Harbor 0.25 task package. Layout (required by Harbor and by the hackathon guide):
  <task>/instruction.md   only file the evaluated coding system sees
  <task>/task.toml        metadata incl. base_commit (full 40-char hash), repository, license
  <task>/environment/Dockerfile      builds the repository at base_commit
  <task>/solution/solve.sh + solution.patch   reference implementation (used by the oracle agent)
  <task>/tests/test.sh, grade.py, parsers.py, config.json, fail_to_pass.json, pass_to_pass.json, files/ (hidden tests)"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from . import repos, sandbox
from .models import FeatureSpec

TEMPLATES = Path(__file__).parent / "templates"
HASH = re.compile(r"^[0-9a-f]{40}$")

TEST_SH = """#!/bin/bash
# Harbor verifier entry point. Writes the reward to /logs/verifier/reward.txt (see grade.py).
mkdir -p /logs/verifier
python3 /tests/grade.py
code=$?
if [ ! -f /logs/verifier/reward.txt ]; then echo 0.0 > /logs/verifier/reward.txt; fi
exit $code
"""

SOLVE_SH = """#!/bin/bash
# Oracle: apply the reference implementation to the repository.
set -euo pipefail
cd {workdir}
git apply --whitespace=nowarn /solution/solution.patch
"""


def _toml_str(s: str) -> str:
    return json.dumps(s)


def task_toml(spec: repos.RepoSpec, feature: FeatureSpec, commit: str, timeout_sec: float = 1800.0) -> str:
    if not HASH.match(commit):
        raise ValueError("base_commit must be the full 40-character hash")
    return f"""schema_version = "1.4"

[metadata]
repository = {_toml_str(spec.slug)}
repository_url = {_toml_str(spec.url.removesuffix('.git'))}
base_commit = {_toml_str(commit)}
language = {_toml_str(spec.language)}
license = {_toml_str(spec.license)}
test_runner = {_toml_str(spec.result_format)}
task_type = "feature-development"
feature_slug = {_toml_str(feature.slug)}
category = {_toml_str(feature.category)}
difficulty = {_toml_str(feature.difficulty)}
title = {_toml_str(feature.title)}

[verifier]
timeout_sec = {timeout_sec}

[agent]
timeout_sec = {timeout_sec}

[environment]
build_timeout_sec = 1800.0
"""


def write_task(out_dir: Path, spec: repos.RepoSpec, feature: FeatureSpec, commit: str, instruction: str, solution_patch: str,
               test_patch_files: dict[str, str], fail_to_pass: list[str], pass_to_pass: list[str]) -> Path:
    """`test_patch_files` maps repository-relative path -> full file text for every hidden test file (new or modified)."""
    if not fail_to_pass:
        raise ValueError("fail_to_pass is empty: a task with no failing feature test cannot grade anything")
    task = out_dir / f"{spec.key}-{feature.slug}"
    if task.exists():
        shutil.rmtree(task)
    for d in ("environment", "solution", "tests/files"):
        (task / d).mkdir(parents=True)
    (task / "instruction.md").write_text(instruction.strip() + "\n", "utf-8", newline="\n")
    (task / "task.toml").write_text(task_toml(spec, feature, commit), "utf-8", newline="\n")
    (task / "environment" / "Dockerfile").write_text(sandbox.dockerfile(spec, commit), "utf-8", newline="\n")
    (task / "solution" / "solution.patch").write_text(solution_patch, "utf-8", newline="\n")
    (task / "solution" / "solve.sh").write_text(SOLVE_SH.format(workdir=spec.workdir), "utf-8", newline="\n")
    t = task / "tests"
    (t / "test.sh").write_text(TEST_SH, "utf-8", newline="\n")
    shutil.copyfile(TEMPLATES / "grade.py", t / "grade.py")
    shutil.copyfile(Path(__file__).parent / "parsers.py", t / "parsers.py")
    (t / "config.json").write_text(json.dumps({"workdir": spec.workdir, "test_cmd": spec.test_cmd, "result_path": spec.result_path,
                                               "result_format": spec.result_format, "timeout": 1500}, indent=1) + "\n", "utf-8")
    (t / "fail_to_pass.json").write_text(json.dumps(sorted(fail_to_pass), indent=1) + "\n", "utf-8")
    (t / "pass_to_pass.json").write_text(json.dumps(sorted(pass_to_pass), indent=1) + "\n", "utf-8")
    for rel, text in test_patch_files.items():
        p = t / "files" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, "utf-8", newline="\n")
    for sh_ in (t / "test.sh", task / "solution" / "solve.sh"):
        sh_.chmod(0o755)
    return task


REQUIRED = ["instruction.md", "task.toml", "environment/Dockerfile", "solution/solve.sh", "solution/solution.patch", "tests/test.sh",
            "tests/fail_to_pass.json", "tests/pass_to_pass.json"]


def check_layout(task: Path) -> list[str]:
    """Structural checks, plus Harbor's own TaskConfig parser, so a bad task.toml fails here and not in the judges' run."""
    problems = [f"missing {r}" for r in REQUIRED if not (task / r).exists()]
    if problems:
        return problems
    try:
        import tomllib
        from harbor.models.task.config import TaskConfig
        raw = tomllib.loads((task / "task.toml").read_text("utf-8"))
        TaskConfig.model_validate(raw)
        if not HASH.match(raw.get("metadata", {}).get("base_commit", "")):
            problems.append("task.toml metadata.base_commit is not a full 40-character hash")
    except Exception as e:  # noqa: BLE001
        problems.append(f"task.toml rejected by Harbor: {str(e)[:200]}")
    for name in ("fail_to_pass.json", "pass_to_pass.json"):
        try:
            data = json.loads((task / "tests" / name).read_text("utf-8"))
            if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
                problems.append(f"{name} must be a JSON list of test ids")
        except json.JSONDecodeError:
            problems.append(f"{name} is not valid JSON")
    return problems
