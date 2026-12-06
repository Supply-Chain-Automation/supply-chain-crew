# Walkthrough video script (about 7 minutes)

Record on one repository (click is quickest), then show the other two reports.

| Time | On screen | Say |
|---|---|---|
| 0:00 | Title card | "Writing benchmark tasks by hand does not scale. This factory reads a real repository and produces validated, realistic feature tasks automatically, for click, zod and jsoncpp." |
| 0:30 | `task-factory doctor`, then `pin` | "First check: Docker, Git, Harbor and a model key. Then each repository is pinned to a release commit. Note click: its tag points at a tag object, so we resolve the real commit. Every task records the full 40-character hash." |
| 1:20 | Architecture diagram | "Six stages: ideate, implement, validate, write the instruction, package, and prove it with Harbor and mutation tests. Only the first four use a model. Validation and selection are plain code." |
| 2:00 | `task-factory run --repo click --count 5`, show output scrolling | "The model proposes fifteen candidates. We keep five that differ in behaviour, not in wording, and drop any whose new names already exist in the repository or upstream." |
| 3:00 | `out/click/evidence/ideation.json` | "Here is the pairwise similarity table, and the candidates that were dropped and why." |
| 3:30 | `attempts.json` of one task | "Each task is built in Docker. If the tests fail, the real test output goes back to the model for up to three repairs. This one needed two attempts. We never hand-patch." |
| 4:15 | Task folder tree, open `instruction.md` and `task.toml` | "Five parts. The instruction is the only file the evaluated system sees. task.toml carries the base commit. Hidden tests and the reference patch sit in tests and solution." |
| 5:00 | Two Harbor commands, reward 0.0 then 1.0 | "The two judge checks. Nothing applied: reward zero. Reference solution applied: reward one." |
| 5:40 | Mutation results | "We then break the solution on purpose, one line at a time. If the hidden tests still pass, they are weak, and the task is rejected below fifty percent." |
| 6:15 | `out/report.html` with all three repositories | "One page for all three repositories: pass or fail, rewards, mutation scores, attempts." |
| 6:45 | Close | "Everything declared: models, assumptions, limits. Judges can rerun it with the README commands." |

Before recording: run `task-factory doctor`, delete `out/` for a clean run, pre-pull the three base images so the build does not eat the video.
