# Task Factory

An automated pipeline that reads a public repository at a pinned commit and produces **validated feature-development task packages in Harbor 0.25 format**.
It supports all three required repositories with one code path:

| Repository | Language | Test runner | Result format parsed |
|---|---|---|---|
| `pallets/click` | Python | pytest | JUnit XML |
| `colinhacks/zod` (pinned v4.5.4) | TypeScript | vitest (pnpm) | vitest JSON |
| `open-source-parsers/jsoncpp` | C++ | CMake + ctest | verbose ctest, per test case |

Each run produces **5 substantively different tasks per repository**. Every task runs with the repository's own language, dependencies and test runner, inside Docker.

## Requirements
- Python 3.11+, Git, **Docker running**
- Harbor: `pip install "harbor==0.25.*"` (installed by `pip install -e .`)
- A model key in an environment variable: `ANTHROPIC_API_KEY` (default) or `OPENAI_API_KEY` with `FACTORY_PROVIDER=openai`. See `.env.example`.
- About 10 GB of disk for the three Docker images; a first jsoncpp or zod build takes several minutes.

## Run it
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
export ANTHROPIC_API_KEY=...                            # never write keys into files
task-factory doctor                                     # checks Docker, git, Harbor, key
task-factory pin                                        # tag -> full 40-character commit hash (writes pins.json)
task-factory run --repo all --count 5                   # generate, validate, package
task-factory report                                     # out/report.html
```
Outputs land in `out/<repo>/tasks/<repo>-<feature>/` (the Harbor packages), `out/<repo>/evidence/` (logs, attempts, mutation results) and `out/report.html`.

Check any package yourself with the two commands judges run:
```bash
harbor run -p out/click/tasks/<task> -a nop    -k 1 -o /tmp/nop    --no-delete -y     # expect reward 0.0
harbor run -p out/click/tasks/<task> -a oracle -k 1 -o /tmp/oracle --no-delete -y     # expect reward 1.0
```

## Without a model or Docker: the checks that run anywhere
`pytest` runs 20 unit tests (parsers, edit safety, diversity, mutation operators, the validation matrix, Harbor schema acceptance, instruction audit). No network needed.
`python scripts/smoke_click.py` runs the full machinery on one hand-written click feature using a scripted stand-in for the model. It proves the pipeline end to end; its output is not a submission task.

## What is in a task package
```
click-<feature>/
  instruction.md            the only file the evaluated system sees
  task.toml                 repository, base_commit (full hash), license, language, category
  environment/Dockerfile    clones the repository at base_commit and builds it
  solution/                 solution.patch (reference implementation) + solve.sh
  tests/                    test.sh, grade.py, parsers.py, config.json,
                            fail_to_pass.json, pass_to_pass.json, files/ (hidden test files)
```
Grading (`tests/grade.py`): reward is 0.0 if any regression test fails; otherwise the share of fail-to-pass tests that pass (1.0 when all pass); a crash writes no reward.

See `docs/TECHNICAL.md` for design decisions, assumptions, models and variation strategy, and `docs/VALIDATION.md` for how evidence is gathered.
