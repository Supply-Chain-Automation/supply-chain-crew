# Technical explanation

## What it does
`task-factory run --repo all` takes each of the three required repositories (click, zod, jsoncpp) at a pinned release commit and produces five distinct
feature-development tasks per repository as Harbor 0.25 task packages, each validated in Docker with the repository's own test runner.

## Pipeline
| Stage | Module | What it does | What stops a bad task |
|---|---|---|---|
| Pin | `repos.py` | Resolves a release tag to the **commit** hash (annotated tags are peeled: for click 8.5.1 the tag object `57292a9…` differs from the commit `cf19179…`) | Hash must be 40 hex characters |
| Ideate | `ideate.py` | Model proposes 3x as many candidates as needed, from a digest of the real source tree | Schema check; novelty check; diversity selection |
| Implement | `implement.py`, `edits.py` | Model writes solution and tests as exact search/replace edits | Edits that do not match exactly once are rejected with the reason |
| Validate | `validate.py`, `sandbox.py` | Four Docker runs: baseline, tests only, tests + solution, again | The validation matrix below; failures go back to the model as feedback, up to N repairs |
| Instruction | `instruction.py` | Model writes `instruction.md` from the spec and signatures | Deterministic audit: names, messages, no leaked solution |
| Package | `package.py` | Writes the Harbor layout | Harbor's own `TaskConfig` must accept `task.toml` |
| Harbor check | `harborrun.py` | `harbor run -a nop` and `-a oracle` | nop must be 0.0, oracle 1.0 |
| Mutation | `mutate.py` | Breaks the solution one line at a time and re-runs the hidden tests | Score below 0.5 rejects the task |

## The validation matrix, in code
`validate.classify()` is a pure function over four test runs, so every rule is unit-tested without Docker.
- Baseline must be fully green (the task starts from a commit where all tests pass).
- Tests-only: every existing test still passes; at least one new test fails. Those are the **fail_to_pass** tests.
- Tests + solution: everything passes; no existing test breaks. Tests passing in both the baseline and the final state are **pass_to_pass**.
- A second identical run must give identical results (flaky tests are rejected).
Reward in `tests/grade.py` follows the guide exactly: any regression gives 0.0; otherwise the share of fail_to_pass tests that pass; no parseable results is a crash (null reward).

## Variation strategy (5 distinct tasks per repository)
1. Each repository has hints on different areas (e.g. for click: option behaviour, help formatting, completion, context/groups, validation, testing utilities).
2. The model proposes 15 candidates, each tagged with a category, areas touched, behaviours and interface.
3. `diversity.py` scores pairs on **behaviour and interface vocabulary (60%), touched areas (25%), category (15%)**; titles are ignored, so renaming does not count. A greedy max-min pick keeps five; any candidate closer than 0.45 to one already chosen is dropped. The pairwise table is saved in `evidence/ideation.json`.
4. Novelty: every `new_symbol` must be absent from the pinned commit **and** from upstream `origin/HEAD`, so the generated feature does not exist upstream.

## Automated pipeline over manual correction
No step involves a human. A failing task gets machine-generated feedback (compiler or test output, matrix violations) and up to three repairs; if it still fails it is **dropped and logged**, not hand-edited. `manual_fixes` in each report is empty by design and stays empty unless someone edits a package, in which case it must be recorded there.

## Guarantees about the tests
- Network is switched off in validation containers (`--network none`).
- Hidden tests are copied in by the verifier, so the evaluated system never sees them. Only `instruction.md` is visible.
- The instruction audit rejects a statement that omits a new symbol, omits an error message the tests match on, or copies four or more consecutive lines of the solution.

## Assumptions and limits (read these)
- The model quality sets the ceiling. Tasks that cannot be made valid within the repair budget are dropped, so a run can return fewer than five for a repository; the report says so.
- Mutation operators are textual (comparison, logic, boolean, arithmetic, constants, negation). Some mutants are equivalent, so a score of 1.0 is not expected. The threshold is 0.5.
- jsoncpp's unit cases live in one binary. They are parsed per case from `ctest -V` output (`Testing <case>: OK`). If a future jsoncpp changes that output format the parser must change.
- zod runs the whole workspace test suite, which is slow. Harbor timeouts are 1800 s.
- The guide says to choose exactly one repository as a foundation; the team brief required all three. The factory handles all three, and the submission can designate a primary repository if judges want one.

## Reused components
Harbor 0.25 (task runner and schema), Docker, git, pytest/vitest/CMake+ctest (the repositories' own tools), `httpx`, `pydantic`. No other framework.

## Models
Default `claude-sonnet-5-5` through the Anthropic Messages API, or any OpenAI-compatible model via `FACTORY_PROVIDER=openai`. Every call is logged to `out/model_calls.jsonl` (purpose, model, sizes) so the model list in the submission is generated, not remembered. The model is used for: ideation, file selection, solution + test writing and repair, instruction writing. It is not used for validation, grading or selection of the final five (those are deterministic).

## Pinned commits
| Repository | Release | Commit |
|---|---|---|
| pallets/click | 8.5.1 | `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (tag object is `57292a9…`; peeled) |
| colinhacks/zod | v4.5.4 | `e8e206fa33ac5fe7ce20a2beb12d57b1cb3df653` (last release with a pnpm `packageManager`; v4.6.x uses `nub@0.8.3`, which the guide's pnpm commands cannot run) |
| open-source-parsers/jsoncpp | 1.9.8 | `8519b8381f3c741ad1421f88237b1deda0b11412` |
