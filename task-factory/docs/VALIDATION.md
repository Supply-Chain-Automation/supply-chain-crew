# Validation evidence

Evidence is produced by the pipeline, not written by hand. After a run, look in `out/`:

| File | Content |
|---|---|
| `out/report.html` | One table: every task, nop and oracle reward, fail-to-pass count, mutation score, attempts, problems |
| `out/<repo>/summary.json` | Same data as JSON, plus pinned commit and run time |
| `out/<repo>/evidence/ideation.json` | Candidates proposed, schema rejects, novelty rejects, chosen five, pairwise similarity |
| `out/<repo>/evidence/<task>/attempts.json` | Every implement-validate-repair attempt and the problems found (the failure cases) |
| `out/<repo>/evidence/<task>/report.json` | Final validation report, including `manual_fixes` (empty unless someone edited a package) |
| `out/<repo>/evidence/<task>/harbor_{nop,oracle}.log` | Output of the two Harbor checks |
| `out/<repo>/harbor/<task>/{nop,oracle}/` | Harbor's own output folders (`--no-delete`), with verifier logs |
| `out/model_calls.jsonl` | Every model call: purpose, model, sizes |

## What "valid" means
A task is accepted only if all of these hold (see `ValidationReport.ok`):
1. Baseline is green at the recorded 40-character commit.
2. Hidden tests alone: new tests fail, existing tests still pass.
3. Hidden tests + reference solution: everything passes, twice, with identical results.
4. `harbor run -a nop` gives reward 0.0 and `-a oracle` gives 1.0.
5. Mutation score of at least 0.5 on the reference solution.
6. The instruction audit and Harbor schema check report no problems.

## Smoke run recorded during development (click, scripted model)
See `docs/SMOKE_RESULT.md`. This proves the machinery works; it is not a submission task.

## Not yet run
A full 5 x 3 run needs a model key and several hours of Docker time. The first one-repository run should be treated as the validation of the model prompts, which the smoke run cannot cover.
