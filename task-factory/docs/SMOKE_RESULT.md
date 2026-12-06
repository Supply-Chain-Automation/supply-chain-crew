# Smoke run result (machinery check, not a submission)

Command: `python scripts/smoke_click.py` on pallets/click at commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (release 8.5.1), using a scripted stand-in for the model and one hand-written feature (`click.utils.truncate_text`).

| Check | Result |
|---|---|
| Docker image built at the pinned commit | ok |
| Baseline suite (network off) | 2434 passed, 0 failing |
| Tests only | 4 new tests fail, existing tests all pass |
| Tests + solution, run twice | all pass, identical results |
| `harbor run -a nop` | reward 0.0 |
| `harbor run -a oracle` | reward 1.0 |
| Mutation testing | 4 of 4 mutants killed (score 1.0) |
| Instruction audit, Harbor `TaskConfig` check | no problems |
| `manual_fixes` | none |

## Defects this run found in the factory (all fixed)
1. `extract_json` returned the first object of an array instead of the array.
2. click's pager tests need `less`; without it the baseline was not green. `less` is now installed in the image.
3. A new test that cannot import crashed pytest collection and hid all existing tests. click now runs with `--continue-on-collection-errors`, and jsoncpp builds with `-k 0` and a lenient matrix rule, because its cases share one binary.

## Baseline checks on the other two repositories (image at pinned commit, network off)
| Repository | Pinned | Result |
|---|---|---|
| colinhacks/zod | v4.5.4 | 5145 tests parsed, 0 failing |
| open-source-parsers/jsoncpp | 1.9.8 | 130 results parsed (ctest rows and per-case), 0 failing |

zod was first pinned to v4.6.7, whose `packageManager` is `nub@0.8.3`; `pnpm install` refuses it. It is pinned to v4.5.4, the last release using pnpm.

Not covered: the model prompts (ideation, implementation, repair, instruction) and a full task on zod and jsoncpp.
