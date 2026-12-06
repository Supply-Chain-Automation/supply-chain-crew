import json
from pathlib import Path

import pytest

from factory import diversity, edits, instruction, mutate, package, parsers, repos, validate
from factory.llm import LLMError, ScriptedLLM, extract_json
from factory.models import FeatureSpec, FileEdit, TestRun

H = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"


def feat(slug="opt-a", cat="new-option", behaviours=None, areas=None, symbols=None, summary=None):
    return FeatureSpec(slug=slug, title="A feature title here", category=cat,
                       summary=summary or "Adds a flag that changes how values are reported to the user in the output.",
                       behaviours=behaviours or ["when x is given the output is Y", "when z is empty an error is raised", "repeated use is idempotent"],
                       interface=["--frobnicate"], new_symbols=symbols or ["frobnicate"], areas=areas or ["core"])


# ---------------------------------------------------------------- pins / repos
def test_every_repo_has_a_runner_and_pin_is_a_full_hash():
    assert set(repos.REPOS) == {"click", "zod", "jsoncpp"}
    pins = json.loads((repos.ROOT / "pins.json").read_text())
    for k in repos.REPOS:
        assert repos.HASH.match(pins[k]["commit"]), k
    assert pins["click"]["commit"] != "57292a92a56908efe3fd1e5bfaaea4a658181aa8", "annotated tag object, not the commit"


def test_test_path_classification():
    c, z, j = repos.get("click"), repos.get("zod"), repos.get("jsoncpp")
    assert c.is_test_path("tests/test_x.py") and not c.is_test_path("src/click/core.py")
    assert z.is_test_path("packages/zod/src/v4/classic/tests/string.test.ts") and not z.is_test_path("packages/zod/src/v4/core/schemas.ts")
    assert j.is_test_path("src/test_lib_json/main.cpp") and not j.is_test_path("src/lib_json/json_value.cpp")


# ---------------------------------------------------------------- parsers
def test_junit_parser_skips_skipped_and_flags_failures():
    xml = '<testsuites><testsuite><testcase classname="tests.t" name="a"/><testcase classname="tests.t" name="b"><failure/></testcase><testcase classname="tests.t" name="c"><skipped/></testcase></testsuite></testsuites>'
    assert parsers.parse("junit", xml) == {"tests.t::a": True, "tests.t::b": False}


def test_vitest_parser_marks_unloadable_file_as_failure():
    data = {"testResults": [{"name": "/r/packages/zod/src/v4/x/tests/a.test.ts", "status": "passed", "assertionResults": [{"fullName": "a works", "status": "passed"}]},
                            {"name": "/r/packages/zod/src/v4/x/tests/b.test.ts", "status": "failed", "assertionResults": []}]}
    out = parsers.parse("vitest-json", json.dumps(data))
    assert out["packages/zod/src/v4/x/tests/a.test.ts::a works"] is True
    assert out["packages/zod/src/v4/x/tests/b.test.ts::<file failed to run>"] is False


def test_ctest_parser_reads_rows_and_per_case_lines():
    text = "1/3 Test #1: jsoncpp_readerwriter ........   Passed    0.1 sec\n2/3 Test #3: jsoncpp_test ..........***Failed    0.2 sec\n3: Testing ValueTest/checkNewThing: FAILED\n3: Testing ValueTest/old: OK\n"
    out = parsers.parse("ctest", text)
    assert out["ctest::jsoncpp_readerwriter"] is True and out["ctest::jsoncpp_test"] is False
    assert out["case::ValueTest/checkNewThing"] is False and out["case::ValueTest/old"] is True


# ---------------------------------------------------------------- edits
def test_edit_requires_unique_match_and_changes_nothing_on_error(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\nx = 1\n")
    with pytest.raises(edits.EditError, match="matched 2 times"):
        edits.apply_edits(tmp_path, [FileEdit(path="new.py", content="ok"), FileEdit(path="a.py", search="x = 1", replace="x = 2")])
    assert not (tmp_path / "new.py").exists()
    edits.apply_edits(tmp_path, [FileEdit(path="a.py", search="x = 1\nx = 1", replace="x = 2")])
    assert (tmp_path / "a.py").read_text().startswith("x = 2")


def test_edit_cannot_escape_repository(tmp_path):
    with pytest.raises(edits.EditError):
        edits.apply_edits(tmp_path, [FileEdit(path="../evil.py", content="x")])


# ---------------------------------------------------------------- diversity
def test_diversity_rejects_rewordings_and_keeps_distinct_features():
    a = feat("opt-a")
    reworded = feat("opt-b", summary="Adds a flag that alters how values are reported to the user in the output.")
    other = feat("opt-c", cat="validation-rule", areas=["parser"], symbols=["checkme"],
                 behaviours=["negative numbers raise BadParameter", "bounds are inclusive on both ends", "messages name the offending value"],
                 summary="Validates numeric ranges when parsing arguments and explains failures clearly.")
    assert diversity.similarity(a, reworded) > 0.45
    chosen = diversity.select_diverse([a, reworded, other], 3)
    assert [c.slug for c in chosen] == ["opt-a", "opt-c"]


# ---------------------------------------------------------------- mutation
PATCH = """diff --git a/src/x.py b/src/x.py
--- a/src/x.py
+++ b/src/x.py
@@ -1,2 +1,6 @@
 existing = 1
+def check(n, limit):
+    # comment line
+    if n >= limit and n != 0:
+        return True
+    return n + 2 == limit
"""


def test_mutants_change_exactly_one_added_line_and_keep_the_patch_shape():
    ms = mutate.generate_mutants(PATCH, cap=20)
    assert len(ms) >= 4
    base = PATCH.split("\n")
    for m in ms:
        lines = m.patch.split("\n")
        assert len(lines) == len(base)
        assert sum(1 for x, y in zip(base, lines) if x != y) == 1
        assert not any("comment line" in d for d in (a for a, b in zip(base, lines) if a != b))


def test_mutant_cap_is_respected():
    assert len(mutate.generate_mutants(PATCH, cap=2)) == 2


# ---------------------------------------------------------------- validation matrix (pure)
def run(d, crashed=False):
    return TestRun(results=d, crashed=crashed)


def test_classify_good_task():
    base = run({"a": True, "b": True}); wt = run({"a": True, "b": True, "n1": False})
    after = run({"a": True, "b": True, "n1": True})
    f2p, p2p, problems = validate.classify(base, wt, after, after)
    assert f2p == ["n1"] and p2p == ["a", "b"] and not problems


def test_classify_flags_regressions_flaky_and_missing_f2p():
    base = run({"a": True}); wt = run({"a": True, "n1": True}); after = run({"a": False, "n1": True})
    f2p, _, problems = validate.classify(base, wt, after, run({"a": True, "n1": True}))
    assert not f2p
    text = " ".join(problems)
    assert "breaks 1 existing" in text and "no fail-to-pass" in text and "flaky" in text


def test_classify_stops_when_baseline_is_not_green():
    _, _, problems = validate.classify(run({"a": False}), run({}), run({}), run({}))
    assert "baseline is not green" in problems[0]


# ---------------------------------------------------------------- packaging + Harbor schema
def test_package_is_accepted_by_harbor_and_has_every_required_part(tmp_path):
    spec = repos.get("click")
    f = feat()
    t = package.write_task(tmp_path, spec, f, H, "## Requirements\nx\n## Interface\ny", "diff --git a/x b/x\n", {"tests/test_new.py": "def test_a(): pass\n"}, ["tests.test_new::test_a"], ["tests.t::a"])
    assert package.check_layout(t) == []
    assert json.loads((t / "tests/fail_to_pass.json").read_text()) == ["tests.test_new::test_a"]
    assert (t / "tests/files/tests/test_new.py").exists()
    assert H in (t / "task.toml").read_text() and (t / "environment/Dockerfile").read_text().count(H) >= 1


def test_package_refuses_short_hash_and_empty_f2p(tmp_path):
    with pytest.raises(ValueError):
        package.task_toml(repos.get("click"), feat(), "abc123")
    with pytest.raises(ValueError):
        package.write_task(tmp_path, repos.get("click"), feat(), H, "x", "p", {}, [], [])


def test_layout_check_reports_missing_parts(tmp_path):
    (tmp_path / "instruction.md").write_text("x")
    assert any("task.toml" in p for p in package.check_layout(tmp_path))


# ---------------------------------------------------------------- instruction audit
GOOD = "## Background\n" + "context " * 40 + "\n## Requirements\n1. frobnicate returns 3 when asked.\n## Interface\n- `--frobnicate` option\n"


def test_instruction_audit_accepts_complete_statement():
    assert instruction.audit(GOOD, feat(), "+ nothing special here at all\n", {}) == []


def test_instruction_audit_catches_unstated_symbol_message_and_leak():
    f = feat(symbols=["frobnicate", "zorp_helper"])
    sol = "\n".join(f"+    value_{i} = compute_something({i})" for i in range(6))
    leaky = GOOD + "\n" + "\n".join(f"value_{i} = compute_something({i})" for i in range(6))
    tests = {"tests/t.py": "with pytest.raises(X, match='Bad frobnication detected')"}
    probs = " | ".join(instruction.audit(leaky, f, sol, tests))
    assert "zorp_helper" in probs and "Bad frobnication detected" in probs and "copies four or more" in probs


# ---------------------------------------------------------------- model plumbing
def test_extract_json_handles_fences_and_chatter():
    assert extract_json("Sure!\n```json\n{\"a\": [1, 2]}\n```\nDone") == {"a": [1, 2]}
    assert extract_json('[{"a": 1}, {"a": 2}]') == [{"a": 1}, {"a": 2}]
    with pytest.raises(LLMError):
        extract_json("no json here")


def test_scripted_llm_runs_out_loudly():
    l = ScriptedLLM(["one"])
    assert l.complete("s", "u", purpose="p") == "one"
    with pytest.raises(LLMError):
        l.complete("s", "u", purpose="p")


def test_lenient_mode_allows_tests_that_cannot_run_without_the_solution():
    base = run({"case::a": True, "ctest::jsoncpp_test": True}); wt = run({"ctest::jsoncpp_test": False})            # binary failed to build
    after = run({"case::a": True, "case::new": True, "ctest::jsoncpp_test": True})
    _, _, strict = validate.classify(base, wt, after, after)
    f2p, p2p, lenient = validate.classify(base, wt, after, after, lenient_missing=True, shared_row="ctest::jsoncpp_test")
    assert any("break" in p for p in strict)
    assert f2p == ["case::new"] and "case::a" in p2p and not [p for p in lenient if "break" in p]


def test_every_runner_tolerates_a_new_test_that_cannot_load():
    assert "--continue-on-collection-errors" in repos.get("click").test_cmd
    assert "-k 0" in repos.get("jsoncpp").test_cmd and repos.get("jsoncpp").lenient_missing
