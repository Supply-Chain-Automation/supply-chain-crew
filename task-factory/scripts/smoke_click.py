"""End-to-end smoke test of the machinery with NO model calls: a scripted 'model' supplies one hand-written click feature.
It exercises the real thing: Docker build at the pinned commit, patch application, baseline/tests/solution runs, instruction audit,
Harbor nop and oracle runs, and mutation testing. It proves the pipeline works; its output is NOT a submission task.
    python scripts/smoke_click.py [--no-harbor]"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from factory import pipeline  # noqa: E402
from factory.llm import ScriptedLLM  # noqa: E402

SPEC = [{"slug": "truncate-text", "title": "Add click.utils.truncate_text helper", "category": "new-api",
         "summary": "Adds a small public helper that shortens text to a maximum width and marks the cut with a placeholder.",
         "behaviours": ["text that already fits is returned unchanged", "longer text is cut so the result has exactly `width` characters including the placeholder",
                        "the placeholder defaults to three dots and can be changed", "a width smaller than the placeholder raises ValueError"],
         "interface": ["click.utils.truncate_text(text: str, width: int, placeholder: str = '...') -> str"], "new_symbols": ["truncate_text"],
         "areas": ["utils"], "difficulty": "easy"}]

SOLUTION = {"path": "src/click/utils.py", "search": "def get_app_dir(app_name: str, roaming: bool = True, force_posix: bool = False) -> str:",
            "replace": '''def truncate_text(text: str, width: int, placeholder: str = "...") -> str:
    """Shorten ``text`` to at most ``width`` characters, ending with ``placeholder`` when it was cut."""
    if width < len(placeholder):
        raise ValueError("width must be at least the length of the placeholder")
    if len(text) <= width:
        return text
    return text[: width - len(placeholder)] + placeholder


def get_app_dir(app_name: str, roaming: bool = True, force_posix: bool = False) -> str:'''}

TESTS = {"path": "tests/test_truncate_text.py", "content": '''import pytest

from click.utils import truncate_text


def test_short_text_is_unchanged():
    assert truncate_text("hello", 5) == "hello"
    assert truncate_text("", 3) == ""


def test_long_text_is_cut_to_exact_width():
    assert truncate_text("abcdefghij", 8) == "abcde..."
    assert len(truncate_text("abcdefghij", 8)) == 8


def test_custom_placeholder():
    assert truncate_text("abcdefghij", 6, placeholder="~") == "abcde~"
    assert truncate_text("abcdefghij", 4, placeholder="") == "abcd"


def test_width_smaller_than_placeholder_raises():
    with pytest.raises(ValueError, match="width must be at least"):
        truncate_text("abcdefghij", 2)
'''}

INSTRUCTION = """## Background
Click is a Python toolkit for building command line interfaces. Its `click.utils` module collects small public helpers used when formatting
text for the terminal. Applications often need to fit a label or file name into a fixed number of columns and show clearly that it was shortened.

## Requirements
1. Text that is already no longer than `width` characters is returned unchanged, including the empty string.
2. Longer text is cut so that the result is exactly `width` characters long, the last characters being the placeholder.
   For example `truncate_text("abcdefghij", 8)` returns `"abcde..."`.
3. The placeholder defaults to three dots and can be changed. `truncate_text("abcdefghij", 6, placeholder="~")` returns `"abcde~"`; an empty placeholder simply cuts the text.
4. If `width` is smaller than the length of the placeholder, raise `ValueError` with the message "width must be at least the length of the placeholder".

## Interface
- `click.utils.truncate_text(text: str, width: int, placeholder: str = "...") -> str` (new public function in `src/click/utils.py`).

## Notes
Existing behaviour must keep working. Do not edit existing tests.
"""

if __name__ == "__main__":
    replies = [json.dumps(SPEC), json.dumps(["src/click/utils.py", "tests/test_utils/test_normalization.py"]),
               json.dumps({"solution_edits": [SOLUTION], "test_edits": [TESTS], "notes": "smoke"}), INSTRUCTION]
    opt = pipeline.Options(count=1, max_repairs=0, mutants=6, run_harbor="--no-harbor" not in sys.argv, out_root=Path("work/smoke-out"))
    # one ideation call asks for count*oversample items; the scripted reply has one, which is enough for count=1
    reps = pipeline.run_repo(ScriptedLLM(replies), "click", opt)
    for r in reps:
        print(json.dumps(r.model_dump() | {"ok": r.ok, "mutation_score": r.mutation.score}, indent=1))
    sys.exit(0 if all(r.ok for r in reps) else 1)
