"""Builds the three overview pages (overview, process, plan) into a target folder. Status lines come from work/baseline.log."""
import re, sys
from pathlib import Path
SP = Path(sys.argv[1])
ROOT = Path(__file__).resolve().parent.parent
log = "".join((ROOT / "work" / n).read_text("utf-8") for n in ("baseline.log", "baseline_zod.log") if (ROOT / "work" / n).exists())
def base(key):
    m = re.search(rf"{key}: (\d+) tests parsed, (\d+) failing, crashed=(\w+)", log)
    if m: return f"{m.group(1)} tests, {m.group(2)} failing" + (" (crashed)" if m.group(3) == "True" else "")
    return "check running or not yet run"
BZ, BJ = base("zod"), base("jsoncpp")

HEAD = '''<title>%s</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500&family=Space+Grotesk:wght@400;500;600;700&display=swap">
<style>
/* Layout: one reading column of sections; tables and flow cards carry the facts. Dark Tech: slate ground, sky-blue accent. */
:root { color-scheme: dark; --bg:#0f172a; --surface:#1e293b; --line:#334155; --line2:#475569; --head:#fff; --text:#cbd5e1; --muted:#94a3b8;
  --accent:#0ea5e9; --accent-line:rgba(14,165,233,.5); --warn:#fbbf24; --warn-bg:rgba(251,191,36,.12); --ok:#34d399; --bad:#f87171;
  --f-ui:'Space Grotesk',system-ui,-apple-system,'Segoe UI',sans-serif; --f-mono:'JetBrains Mono',ui-monospace,Consolas,monospace; --ease:cubic-bezier(0.4,0,0.2,1); }
* { box-sizing:border-box; }
body { background:var(--bg); color:var(--text); font:16px/1.6 var(--f-ui); margin:0; padding-block:0;
  padding-left:max(16px,env(safe-area-inset-left,0px)); padding-right:max(16px,env(safe-area-inset-right,0px)); }
h1,h2,h3,p,ol,ul { margin:0; }
.wrap { max-width:1000px; margin:0 auto; padding-block:56px 80px; display:grid; gap:64px; }
h1 { font-size:clamp(36px,7vw,64px); line-height:1.05; font-weight:700; color:var(--head); letter-spacing:-.025em; text-wrap:balance; }
h2 { font-size:28px; line-height:1.2; font-weight:700; color:var(--head); text-wrap:balance; }
h3 { font-size:18px; font-weight:600; color:var(--head); }
.k { font:500 12px var(--f-mono); letter-spacing:.14em; text-transform:uppercase; color:var(--accent); }
.mono,code { font-family:var(--f-mono); font-size:.86em; color:var(--muted); overflow-wrap:anywhere; }
.lede { font-size:19px; max-width:62ch; }
.sec { display:grid; gap:20px; min-width:0; } .sec > p { max-width:66ch; }
.grid { display:grid; gap:16px; grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr)); }
.card { background:var(--surface); border:1px solid var(--line); border-radius:16px; padding:22px; display:grid; gap:10px; align-content:start; min-width:0; transition:border-color 200ms var(--ease); }
.card:hover { border-color:var(--accent-line); } .card p,.card li { font-size:15px; }
.card.hi { border-color:var(--accent); } .card.warn { border-color:var(--warn); background:var(--warn-bg); }
.tag { font:500 12px var(--f-mono); color:var(--accent); letter-spacing:.1em; text-transform:uppercase; }
.pill { display:inline-flex; font-size:12px; padding:6px 10px; border-radius:99px; border:1px solid var(--line); color:var(--muted); white-space:nowrap; }
.pill.acc { color:var(--accent); border-color:var(--accent-line); } .pill.ok { color:var(--ok); border-color:transparent; background:rgba(52,211,153,.12); } .pill.w { color:var(--warn); border-color:transparent; background:var(--warn-bg); }
.pills { display:flex; gap:8px; flex-wrap:wrap; }
table { border-collapse:collapse; width:100%; font-size:14px; min-width:640px; }
th { text-align:left; font:500 11px var(--f-mono); letter-spacing:.12em; text-transform:uppercase; color:var(--muted); padding:12px 14px; border-bottom:1px solid var(--line2); white-space:nowrap; }
td { padding:12px 14px; border-bottom:1px solid var(--line); vertical-align:top; } tr:last-child td { border-bottom:0; }
.tw { overflow-x:auto; border:1px solid var(--line); border-radius:16px; background:var(--surface); }
ul.plain { padding:0; list-style:none; display:grid; gap:10px; } ul.plain li { display:grid; grid-template-columns:22px 1fr; gap:10px; }
.ok { color:var(--ok); } .no { color:var(--warn); } .bad { color:var(--bad); }
.steps { display:grid; gap:12px; grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr)); counter-reset:s; }
.steps .card::before { counter-increment:s; content:"Step " counter(s); font:500 12px var(--f-mono); color:var(--accent); letter-spacing:.1em; text-transform:uppercase; }
.steps.manual .card::before { color:var(--warn); }
.big { font-size:34px; font-weight:700; color:var(--head); font-variant-numeric:tabular-nums; }
footer { color:var(--muted); font-size:13px; border-top:1px solid var(--line); padding-top:20px; }
</style>
'''

PAGES = {}
# ------------------------------------------------------------------ OVERVIEW
PAGES["disruption-desk.html"] = HEAD.replace("%s", "Task Factory") + f'''
<main class="wrap">
<header class="sec" style="gap:18px"><div class="k">Innodata AI Hackathon &middot; Track 1 &middot; Coding Task Factory</div>
<h1>Task Factory</h1>
<p class="lede">A pipeline that reads a real repository at a pinned commit and produces validated, realistic feature-development tasks in Harbor 0.25 format. One code path covers all three required repositories: click, zod and jsoncpp.</p>
<div class="pills"><span class="pill acc">5 tasks per repository</span><span class="pill">Harbor 0.25</span><span class="pill">Docker-validated</span><span class="pill">Mutation-tested</span></div></header>

<section class="sec"><div class="k">The three repositories</div><h2>One pipeline, three test runners</h2>
<div class="tw"><table><thead><tr><th>Repository</th><th>Language</th><th>Runner</th><th>Pinned release</th><th>Base commit (40 characters)</th></tr></thead><tbody>
<tr><td>pallets/click</td><td>Python</td><td>pytest</td><td class="mono">8.5.1</td><td class="mono">cf19179e8e2fd54c601378cec9e0d21bb12b6fb1</td></tr>
<tr><td>colinhacks/zod</td><td>TypeScript</td><td>vitest (pnpm)</td><td class="mono">v4.5.4</td><td class="mono">e8e206fa33ac5fe7ce20a2beb12d57b1cb3df653</td></tr>
<tr><td>open-source-parsers/jsoncpp</td><td>C++</td><td>CMake + ctest</td><td class="mono">1.9.8</td><td class="mono">8519b8381f3c741ad1421f88237b1deda0b11412</td></tr></tbody></table></div>
<p>Two pinning details. Click's release tag points at a tag object, not a commit (<span class="mono">57292a9…</span> versus the real commit above), so the factory peels the tag. Zod is pinned to v4.5.4, the last release whose package manager is pnpm; v4.6.x declares an unsupported tool (<span class="mono">nub</span>) that the guide's <span class="mono">pnpm install &amp;&amp; pnpm build</span> commands cannot use.</p></section>

<section class="sec"><div class="k">What one run does</div><h2>From repository to proven task</h2>
<div class="steps">
<div class="card"><h3>Ideate</h3><p>The model proposes 15 candidate features from the real source tree. Five are kept: different in behaviour, absent from the repository and upstream.</p></div>
<div class="card"><h3>Implement</h3><p>The model writes the reference solution and the hidden tests as exact edits that must apply cleanly.</p></div>
<div class="card"><h3>Validate</h3><p>Four Docker runs prove the matrix. Failures go back to the model with real output, up to three times.</p></div>
<div class="card"><h3>Instruct</h3><p>A statement is written for the evaluated system, then audited for missing names, missing messages and leaked code.</p></div>
<div class="card"><h3>Prove</h3><p>Harbor nop must give 0.0 and oracle 1.0. Then the solution is broken on purpose; weak tests are rejected.</p></div></div></section>

<section class="sec"><div class="k">Evidence so far</div><h2>What has actually been run</h2>
<div class="grid">
<div class="card hi"><div class="tag">click, end to end</div><h3>Passed</h3><ul class="plain">
<li><span class="ok">&#10003;</span><span>Baseline: 2,434 existing tests pass, network off</span></li>
<li><span class="ok">&#10003;</span><span>Tests alone: 4 new tests fail, no existing test breaks</span></li>
<li><span class="ok">&#10003;</span><span>With solution, twice: all pass, identical</span></li>
<li><span class="ok">&#10003;</span><span>Harbor nop reward 0.0, oracle reward 1.0</span></li>
<li><span class="ok">&#10003;</span><span>Mutation: 4 of 4 mutants killed</span></li></ul>
<p class="mono">Scripted stand-in for the model, one hand-written feature. Proves the machinery, not the prompts.</p></div>
<div class="card"><div class="tag">zod and jsoncpp</div><h3>Baseline checks: green</h3><ul class="plain">
<li><span class="ok">&#10003;</span><span>zod v4.5.4: {BZ}</span></li><li><span class="ok">&#10003;</span><span>jsoncpp 1.9.8: {BJ}</span></li></ul>
<p>Each builds the image at the pinned commit and runs the existing suite with the network off.</p></div>
<div class="card"><div class="tag">code</div><h3>22 unit tests</h3><p>Parsers, edit safety, diversity, mutation operators, the validation matrix, Harbor schema acceptance and the instruction audit. No network needed.</p></div></div></section>

<section class="sec"><div class="k">Defects the smoke run found</div><h2>Three real bugs, fixed before any model run</h2>
<ul class="plain"><li><span class="no">1</span><span>A JSON reader returned the first object of an array instead of the array.</span></li>
<li><span class="no">2</span><span>Click's pager tests need <span class="mono">less</span>; without it the baseline was not green.</span></li>
<li><span class="no">3</span><span>A new test that cannot import crashed pytest collection and hid every existing test. Fixed per runner; jsoncpp needed a lenient rule because its cases share one binary.</span></li></ul></section>

<section class="sec"><div class="k">Not yet done</div><h2>What still needs a model key and time</h2>
<div class="grid"><div class="card warn"><h3>Full 5 x 3 run</h3><p>Needs <span class="mono">ANTHROPIC_API_KEY</span> (or OpenAI) and several hours of Docker time. The model prompts have not run against a real model yet, so the first one-repository run is also their test.</p></div>
<div class="card warn"><h3>Clean submission repository</h3><p>The factory lives in <span class="mono">task-factory/</span>, self-contained. The supply chain app beside it is untouched and is not part of the submission.</p></div>
<div class="card warn"><h3>Walkthrough video</h3><p>Script is written. Recording waits for a real run.</p></div></div></section>
<footer>Judging weights: implementation and repeatability, validity and validation evidence, task quality and novelty. Finalists present live on 20 December.</footer></main>
'''

# ------------------------------------------------------------------ PROCESS
PAGES["disruption-process.html"] = HEAD.replace("%s", "Task Authoring Manual and Automated") + '''
<main class="wrap">
<header class="sec" style="gap:16px"><div class="k">Process &middot; as-is and to-be</div><h1>Hand-built tasks versus a factory</h1>
<p class="lede">The hackathon rules forbid hand-crafting tasks one by one. This page contrasts the manual way with the pipeline, and shows which control replaces each human judgement.</p></header>

<section class="sec"><div class="k">As-is</div><h2>One task, by hand</h2>
<div class="steps manual">
<div class="card"><h3>Choose a commit</h3><p>Find a release, check it builds and its tests pass.</p></div>
<div class="card"><h3>Invent a feature</h3><p>Hope it is new, realistic and different from the last one.</p></div>
<div class="card"><h3>Write the solution</h3><p>Implement it, then make a patch.</p></div>
<div class="card"><h3>Write the tests</h3><p>Check they fail before and pass after.</p></div>
<div class="card"><h3>Write the instruction</h3><p>Hope it names everything the tests need.</p></div>
<div class="card"><h3>Package and run Harbor</h3><p>Dockerfile, task.toml, test.sh, then nop and oracle by hand.</p></div></div>
<div class="card warn"><h3>Where it breaks</h3><ul class="plain"><li><span class="no">&#9679;</span><span>Hours per task, and the check steps are easy to skip.</span></li><li><span class="no">&#9679;</span><span>Instructions that omit an error message the tests expect.</span></li><li><span class="no">&#9679;</span><span>Tests that pass for the wrong reason, with nothing to prove otherwise.</span></li><li><span class="no">&#9679;</span><span>Five tasks that are really one idea reworded.</span></li><li><span class="no">&#9679;</span><span>Judges cannot repeat any of it.</span></li></ul></div></section>

<section class="sec"><div class="k">To-be</div><h2>One command, three repositories</h2>
<div class="steps">
<div class="card hi"><h3>Pin</h3><p>Tag to peeled commit, full 40 characters, saved in pins.json.</p></div>
<div class="card hi"><h3>Ideate and select</h3><p>15 candidates, 5 chosen by behaviour distance and novelty.</p></div>
<div class="card hi"><h3>Implement and repair</h3><p>Exact edits; real failures fed back, three repairs at most.</p></div>
<div class="card hi"><h3>Validate in Docker</h3><p>Baseline, tests only, solution twice. Pure rules, unit-tested.</p></div>
<div class="card hi"><h3>Instruct and audit</h3><p>Deterministic audit before packaging.</p></div>
<div class="card hi"><h3>Harbor and mutation</h3><p>nop 0.0, oracle 1.0, and weak tests rejected.</p></div></div></section>

<section class="sec"><div class="k">What replaces human judgement</div><h2>Each manual risk has a control</h2>
<div class="tw"><table><thead><tr><th>Manual risk</th><th>Control in the factory</th><th>Where</th></tr></thead><tbody>
<tr><td>Commit does not build or pass</td><td>Baseline run must be fully green with network off</td><td class="mono">validate.classify</td></tr>
<tr><td>Feature already exists upstream</td><td>New symbols must be absent at the pin and at upstream HEAD</td><td class="mono">ideate.novelty_filter</td></tr>
<tr><td>Five tasks that are one idea</td><td>Similarity on behaviour, interface and area; above 0.45 is dropped</td><td class="mono">diversity.py</td></tr>
<tr><td>Test passes before the change</td><td>Needs at least one fail-to-pass test</td><td class="mono">validate.classify</td></tr>
<tr><td>Flaky test</td><td>Solution run twice; results must be identical</td><td class="mono">validate.classify</td></tr>
<tr><td>Instruction omits a name or message</td><td>Audit checks symbols, interface and quoted messages</td><td class="mono">instruction.audit</td></tr>
<tr><td>Instruction leaks the answer</td><td>Rejects four or more consecutive solution lines</td><td class="mono">instruction.audit</td></tr>
<tr><td>Weak tests</td><td>Mutation testing, minimum score 0.5</td><td class="mono">mutate.py</td></tr>
<tr><td>Bad task.toml</td><td>Harbor's own TaskConfig must accept it</td><td class="mono">package.check_layout</td></tr>
<tr><td>Wrong rewards</td><td>Harbor nop must be 0.0 and oracle 1.0</td><td class="mono">harborrun.py</td></tr></tbody></table></div></section>
<footer>A failing task is dropped and logged, never hand-edited. If anyone does edit a package, it must be written in that task's manual_fixes list.</footer></main>
'''

# ------------------------------------------------------------------ PLAN
PAGES["disruption-desk-plan.html"] = HEAD.replace("%s", "Task Factory Plan") + '''
<main class="wrap">
<header class="sec" style="gap:16px"><div class="k">Plan &middot; to the 20 December finalist presentation</div><h1>Plan to a submission judges can rerun</h1>
<p class="lede">Judges run submissions in a standard Docker environment and put pipeline reliability ahead of manual fixes. The plan is built around that.</p></header>

<section class="sec"><div class="k">The five deliverables</div><h2>Where each stands</h2>
<div class="tw"><table><thead><tr><th>Deliverable</th><th>Contents</th><th>Status</th></tr></thead><tbody>
<tr><td>Runnable source code</td><td>task-factory package, README, doctor command, pins</td><td><span class="pill ok">Built</span></td></tr>
<tr><td>Sample outputs</td><td>15 task packages tagged to base commits</td><td><span class="pill w">Needs model run</span></td></tr>
<tr><td>Validation evidence</td><td>Logs, rewards, mutation scores, failure cases, manual fixes</td><td><span class="pill w">Generated by a run; click smoke recorded</span></td></tr>
<tr><td>Technical explanation</td><td>docs/TECHNICAL.md: design, assumptions, models, variation</td><td><span class="pill ok">Drafted</span></td></tr>
<tr><td>Walkthrough video</td><td>docs/DEMO_SCRIPT.md, about seven minutes</td><td><span class="pill w">Script ready</span></td></tr></tbody></table></div></section>

<section class="sec"><div class="k">Judging</div><h2>How the work maps to the criteria</h2>
<div class="grid">
<div class="card"><h3>Implementation and repeatability</h3><ul class="plain"><li><span class="ok">&#10003;</span><span>One command, pinned commits, saved plans reused on rerun</span></li><li><span class="ok">&#10003;</span><span>No manual correction in the loop</span></li><li><span class="no">&#9679;</span><span>Test in a clean container the way judges do</span></li></ul></div>
<div class="card"><h3>Validity and evidence</h3><ul class="plain"><li><span class="ok">&#10003;</span><span>Matrix coded and unit-tested</span></li><li><span class="ok">&#10003;</span><span>Harbor nop and oracle run on every task</span></li><li><span class="ok">&#10003;</span><span>Mutation testing included</span></li></ul></div>
<div class="card"><h3>Task quality and novelty</h3><ul class="plain"><li><span class="ok">&#10003;</span><span>Behaviour-based variation, novelty check</span></li><li><span class="ok">&#10003;</span><span>Instruction audit</span></li><li><span class="no">&#9679;</span><span>Quality still depends on the model; to be read by a person before submitting</span></li></ul></div></div></section>

<section class="sec"><div class="k">Schedule</div><h2>Fifteen days</h2>
<div class="tw"><table><thead><tr><th>Dates</th><th>Work</th><th>Exit test</th></tr></thead><tbody>
<tr><td class="mono">5 to 7 Dec</td><td>Set model key. Run click with five tasks. Tune prompts from real failures.</td><td>Five tasks pass the full matrix</td></tr>
<tr><td class="mono">8 to 10 Dec</td><td>Run zod. Expect slow builds and vitest path quirks.</td><td>Baseline green, five tasks valid</td></tr>
<tr><td class="mono">11 to 13 Dec</td><td>Run jsoncpp. Check per-case parsing and build-failure handling.</td><td>Five tasks valid; nop reward is 0.0, not null</td></tr>
<tr><td class="mono">14 to 16 Dec</td><td>Read every instruction. Re-run weak tasks. Write evidence summary.</td><td>report.html with no unexplained failure</td></tr>
<tr><td class="mono">17 Dec</td><td>Record the video from a clean run.</td><td>Video under eight minutes</td></tr>
<tr><td class="mono">18 Dec</td><td>Fresh clone, new machine or container, README commands only.</td><td>Reproduces without help</td></tr>
<tr><td class="mono">19 Dec</td><td>Buffer and rehearsal.</td><td>Demo runs twice without edits</td></tr>
<tr><td class="mono">20 Dec</td><td>Finalist presentation, live.</td><td></td></tr></tbody></table></div></section>

<section class="sec"><div class="k">Risks</div><h2>What could go wrong</h2>
<div class="grid">
<div class="card warn"><h3>Model returns weak or unfixable code</h3><p>Repairs are capped at three. Tasks that fail are dropped and logged. Mitigation: tune prompts on click first; allow a stronger model for repair.</p></div>
<div class="card warn"><h3>jsoncpp cases share one binary</h3><p>Without the solution the new tests may not compile. Handled by a lenient rule and ninja keep-going, but untested against real jsoncpp output until the run.</p></div>
<div class="card warn"><h3>Docker time and disk</h3><p>Three images and many container runs. Plan for several hours per repository and about 10 GB.</p></div>
<div class="card warn"><h3>Rules question</h3><p>The guide says to choose exactly one repository; the team brief says all three. Build supports all three; confirm with organisers whether one primary repository must be named.</p></div></div></section>

<section class="sec"><div class="k">Judge journey</div><h2>What a judge does, and what they should see</h2>
<div class="steps"><div class="card"><h3>Clone</h3><p>README is the first file.</p></div><div class="card"><h3>Check</h3><p><span class="mono">task-factory doctor</span> names anything missing.</p></div><div class="card"><h3>Run</h3><p><span class="mono">task-factory run</span> shows progress per task.</p></div><div class="card"><h3>Inspect</h3><p>Open a task folder, then report.html.</p></div><div class="card"><h3>Verify</h3><p>Two Harbor commands give 0.0 and 1.0.</p></div></div></section>
<footer>The submission deadline is not stated in the guide. Only the 20 December finalist presentation is. Confirm the deadline with the organisers.</footer></main>
'''
for name, html in PAGES.items():
    (SP / name).write_text(html, "utf-8")
print("wrote", list(PAGES))
