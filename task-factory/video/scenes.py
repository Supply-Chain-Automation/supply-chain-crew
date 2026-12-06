"""Scene definitions for the walkthrough: on-screen HTML plus the narration read over it. Every number shown comes from a real
run recorded in this repository (work/smoke-out, work/baseline*.log, pins.json)."""
import html

def esc(s): return html.escape(s)
def term(lines, title="terminal"):
    out = []
    for l in lines:
        cls = "p" if l.startswith("$ ") else "ok" if l.startswith("OK ") else "w" if l.startswith("!! ") else ""
        t = esc(l[3:] if cls in ("ok", "w") else l)
        out.append(f'<div class="{cls}">{t if t else "&nbsp;"}</div>')
    return f'<div class="term"><div class="tb"><i></i><i></i><i></i><span>{title}</span></div><div class="tc">{"".join(out)}</div></div>'
def box(t, s="", cls=""): return f'<div class="bx {cls}"><b>{esc(t)}</b><span>{s}</span></div>'
def arrow(): return '<div class="ar">&rarr;</div>'
def bullets(items): return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"

S = []
def add(tag, title, body, narration, note=""): S.append(dict(tag=tag, title=title, body=body, narration=narration, note=note))

add("Track 1 · Coding Task Factory", "Task Factory",
    '<p class="lead">Reads a real repository at a pinned commit and produces validated feature-development tasks in Harbor 0.25 format.</p>'
    '<div class="row">' + box("pallets/click", "Python · pytest") + box("colinhacks/zod", "TypeScript · vitest") + box("open-source-parsers/jsoncpp", "C++ · CMake + ctest") + '</div>',
    "This is the Task Factory, our entry for Track 1 of the Innodata AI Hackathon. It reads a real repository at a fixed commit, and produces validated feature development tasks in Harbor format, automatically. One pipeline covers all three required repositories: pallets click, zod, and jsoncpp.")

add("The problem", "Hand-built tasks do not scale or repeat",
    bullets(["Feature tasks only: new behaviour, never bug fixes",
             "Every task starts from a real commit where all existing tests pass",
             "Five substantively different tasks per repository",
             "Harbor checks: nothing applied gives reward 0.0, the reference solution gives 1.0",
             "Judges rerun it in Docker, so the pipeline must be repeatable"]),
    "Writing benchmark tasks by hand does not scale, and nobody can repeat it. The rules ask for feature tasks only, starting from a commit where every existing test passes, five really different tasks per repository, and two Harbor checks: with nothing applied the reward must be zero, and with the reference solution it must be one. Judges will rerun the pipeline in Docker, so repeatability comes first.")

add("Zoom 1", "A repository goes in. Proven tasks come out.",
    '<div class="row">' + box("Real repository", "at a pinned commit") + arrow() + box("Task Factory", "invents, builds, tests, proves", "hi") + arrow() + box("Task packages", "5 per repository") + arrow() + box("Harbor check", "nop 0.0 · oracle 1.0", "gate") + '</div>'
    '<p class="sub">No human edits anything between the first arrow and the last. A task that fails is dropped and logged.</p>',
    "At the highest level, a repository goes in, and proven tasks come out. The one rule behind the design is repeatability. A task that fails validation is dropped and logged. It is never patched by hand.")

add("Zoom 2", "Six stages, each with one check",
    '<div class="six">' + "".join(f'<div class="st {c}"><em>{k}</em><b>{n}</b><span>{g}</span></div>' for n, g, k, c in [
        ("Pin", "Full 40-character commit; tag peeled", "CODE", ""), ("Ideate", "15 ideas, 5 kept, new and different", "MODEL", "hi"),
        ("Implement", "Edits must match exactly once", "MODEL", "hi"), ("Validate", "Docker: baseline, tests, solution twice", "CODE", "gate"),
        ("Instruct", "Audit names, messages, no leaks", "MODEL", "hi"), ("Prove", "Harbor nop and oracle, mutation", "CODE", "")]) + '</div>'
    '<p class="sub">Failures go back to the model with real test output, three repairs at most. Selection, validation and grading are plain code.</p>',
    "There are six stages. Pin the commit. A model proposes ideas, and we keep five. A model writes the solution and tests. Then we stop trusting the model: everything is validated in Docker by fixed rules. A model writes the instruction, which is audited by code. Finally, Harbor and mutation testing prove the task. When a stage fails, the real test output goes back to the model, up to three times.")

add("Setup · real output", "Pinned commits, and the checks that run anywhere",
    term(["$ task-factory pin",
          "click   cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
          "zod     e8e206fa33ac5fe7ce20a2beb12d57b1cb3df653",
          "jsoncpp 8519b8381f3c741ad1421f88237b1deda0b11412", "",
          "$ pytest -q",
          "OK ......................                [100%]",
          "OK 22 passed in 0.70s"]) +
    '<p class="sub">click: the release tag points at a tag object, not a commit, so the code peels it. zod: pinned to v4.5.4, the last release that uses pnpm.</p>',
    "First, pin each repository to a release commit. Every task records the full forty character hash. Two details matter. Click's release tag points at a tag object, so the code peels it to the real commit. And zod is pinned to version four point five point four, because the newer releases declare a package manager that the guide's pnpm commands cannot run. Twenty two unit tests cover the parsers, edit safety, diversity, mutation, and the validation matrix.")

add("Variation", "Five tasks that really differ",
    bullets(["Model proposes 15 candidates tagged with category, areas, behaviours and interface",
             "Similarity = 60% behaviour and interface vocabulary + 25% touched areas + 15% category",
             "Titles are ignored, so renaming does not count as variation",
             "Greedy pick: any candidate closer than 0.45 to one already chosen is dropped",
             "Novelty: every new name must be absent at the pinned commit and at upstream HEAD"]) +
    '<p class="sub">Design shown from the code. A full model-driven run has not been done yet.</p>',
    "To get five tasks that really differ, the model proposes fifteen candidates. Similarity is measured on behaviour, interface and touched areas, never on titles, so a rewording scores as a duplicate. Anything too close to a chosen task is dropped. And every new name must be absent from the pinned commit and from upstream, so the feature does not already exist. This part is shown from the code. A full model run has not happened yet.")

add("Smoke run · real result", "One task proven end to end on click",
    term(["$ python scripts/smoke_click.py",
          "OK baseline        2434 existing tests pass, network off",
          "OK tests alone     4 new tests fail, no existing test breaks",
          "OK with solution   all pass, identical on a second run",
          "OK harbor nop      reward 0.0",
          "OK harbor oracle   reward 1.0",
          "OK mutation        4 of 4 mutants killed",
          "OK manual fixes    none"], "pallets/click @ cf19179e8e2f") +
    '<p class="sub warn">Scripted stand-in for the model and one hand-written feature. It proves the machinery, not the model prompts.</p>',
    "Here is a real run. This smoke test uses a scripted stand-in for the model, with one hand-written feature, so it proves the machinery, not the prompts. On click, the baseline of two thousand four hundred and thirty four existing tests passes with the network off. With only the new tests, four fail and nothing existing breaks. With the solution, everything passes, twice, identically. Harbor gives zero for nothing applied and one for the reference solution. All four mutants were killed.")

add("The package", "What one task contains",
    '<div class="two"><pre class="tree">click-truncate-text/\n├─ instruction.md\n├─ task.toml\n├─ environment/\n│   └─ Dockerfile\n├─ solution/\n│   ├─ solution.patch\n│   └─ solve.sh\n└─ tests/\n    ├─ test.sh   grade.py   parsers.py\n    ├─ fail_to_pass.json   pass_to_pass.json\n    └─ files/tests/test_truncate_text.py</pre>'
    + term(["[metadata]", 'repository  = "pallets/click"', 'base_commit = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"',
            'language    = "python"', 'license     = "BSD-3-Clause"', 'task_type   = "feature-development"', 'category    = "new-api"'], "task.toml") + '</div>',
    "Each task is one folder with the five parts Harbor expects. The instruction is the only file the evaluated system sees. Task dot toml carries the repository, license, and the full base commit. The Dockerfile builds the repository at that commit. The reference patch and its apply script sit in solution. Hidden tests, the two test lists, and the grader sit in tests.")

add("The instruction", "Audited before it is packaged",
    '<div class="two">' + term(["## Requirements",
        '1. Text that fits is returned unchanged,', '   including the empty string.',
        '2. Longer text is cut to exactly `width`', '   characters, ending with the placeholder.',
        '   truncate_text("abcdefghij", 8) -> "abcde..."',
        '4. If width < len(placeholder), raise ValueError:', '   "width must be at least the length of', '    the placeholder"', "",
        "## Interface",
        '- click.utils.truncate_text(text: str, width: int,', '    placeholder: str = "...") -> str'], "instruction.md")
    + bullets(["Every new name is stated", "Every error message the tests match on is quoted", "Required sections present", "Rejects four or more consecutive lines copied from the solution"]) + '</div>',
    "The instruction is written by a model and then audited by code. The audit rejects a statement that leaves out a new name, leaves out an error message the hidden tests match on, or copies four or more consecutive lines of the solution. Here, the error message the tests expect is quoted in requirement four, so a solver can match it.")

add("Harbor · real result", "The two checks judges run",
    term(["$ harbor run -p click-truncate-text -a nop -k 1 --no-delete -y", "OK reward 0.0   (feature tests fail, regressions pass)", "",
          "$ harbor run -p click-truncate-text -a oracle -k 1 --no-delete -y", "OK reward 1.0   (reference solution applied)"], "harbor 0.25.0") +
    bullets(["Any regression: reward 0.0", "Otherwise: share of fail-to-pass tests that pass", "No parseable results: a crash, not a zero"]),
    "These are the two commands judges run, executed here with Harbor zero point twenty five. With nothing applied, the reward is zero. With the reference solution, it is one. The grader follows the guide exactly: any regression gives zero, otherwise the share of fail to pass tests that pass, and a run with no results is a crash, never a silent zero.")

add("Mutation testing", "Do the tests notice a broken solution?",
    bullets(["The solution patch is edited one added line at a time", "Operators: == and !=, comparisons, and/or, true/false, + and -, constants, negation",
             "Hidden tests re-run against each mutant", "Mutant survives: the tests are not checking that behaviour", "Score below 0.5: the task is rejected"]) +
    '<div class="big">4 / 4 <span>mutants killed on the click task</span></div>',
    "Passing tests do not prove they check anything. So we break the reference solution on purpose, one line at a time, and rerun the hidden tests. If a mutant survives, the tests are not checking that behaviour. A task below fifty percent is rejected. On the click task, all four mutants were killed.")

add("All three repositories", "Baselines checked in Docker, network off",
    '<table class="tb2"><tr><th>Repository</th><th>Pinned</th><th>Existing suite at the pinned commit</th></tr>'
    '<tr><td>pallets/click</td><td>8.5.1</td><td class="ok">2,434 tests, 0 failing</td></tr>'
    '<tr><td>colinhacks/zod</td><td>v4.5.4</td><td class="ok">5,145 tests, 0 failing</td></tr>'
    '<tr><td>open-source-parsers/jsoncpp</td><td>1.9.8</td><td class="ok">130 results, 0 failing</td></tr></table>'
    '<p class="sub">Tasks on zod and jsoncpp have not been generated yet. jsoncpp keeps its cases in one binary, so it parses per-case results and tolerates the build failing before the solution is applied.</p>',
    "All three repositories were built at their pinned commits, and their existing suites ran clean, with the network off. Click, two thousand four hundred thirty four tests. Zod, five thousand one hundred forty five. Jsoncpp, one hundred thirty results. To be clear, tasks on zod and jsoncpp have not been generated yet. Jsoncpp keeps all its cases in one binary, so the factory reads per case results, and tolerates the build failing before the solution is applied.")

add("Found by running it", "Three real bugs, fixed before any model run",
    bullets(["A JSON reader returned the first object of an array instead of the array",
             "click's pager tests need less; without it the baseline was not green",
             "A new test that cannot import crashed collection and hid every existing test"]) +
    '<p class="sub">The third is why click runs with --continue-on-collection-errors and jsoncpp builds with keep-going.</p>',
    "Running the machinery found three real bugs, all fixed. A JSON reader returned the first object of an array. Click's pager tests need the less program, so without it the baseline was not green. And a new test that could not import crashed test collection, hiding every existing test. That is why click now runs with continue on collection errors, and jsoncpp builds in keep going mode.")

add("Where it stands", "What is done, and what is not",
    '<div class="two"><div class="card"><h3>Done</h3>' + bullets(["Pipeline for all three repositories", "Harbor nop and oracle verified on one click task", "Baselines green on all three", "22 unit tests", "Technical write-up, validation guide"]) + '</div>'
    '<div class="card warn"><h3>Not yet</h3>' + bullets(["Full run: 5 tasks x 3 repositories with a real model", "Model prompts untested against a real model", "Clean submission repository and fresh-machine dry run", "Mutation and Harbor evidence for zod and jsoncpp tasks"]) + '</div></div>',
    "To be honest about where it stands. Done: the pipeline for all three repositories, Harbor checks verified on one click task, green baselines on all three, twenty two unit tests, and the written documentation. Not yet: the full run of five tasks on each repository with a real model, which also tests the prompts, a clean submission repository, and evidence for zod and jsoncpp tasks.")

add("Run it yourself", "Everything is in the README",
    term(["$ pip install -e \".[dev]\"", "$ export ANTHROPIC_API_KEY=...", "$ task-factory doctor", "$ task-factory run --repo all --count 5", "$ task-factory report", "",
          "out/<repo>/tasks/        Harbor packages", "out/<repo>/evidence/     attempts, rewards, mutation", "out/report.html          one table for all tasks"], "README") +
    '<p class="sub">Thank you.</p>',
    "To run it yourself: install, set a model key in an environment variable, run doctor, then run all three repositories. Packages, evidence and a single report page land in the out folder. Everything is declared in the technical write-up, including models, assumptions, and limits. Thank you for watching.")
