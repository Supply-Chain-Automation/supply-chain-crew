"""Turn each test runner's output into {test_id: passed}. Used by the pipeline AND copied into every task package
(tests/parsers.py) so the Harbor verifier grades exactly the way the factory validated."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET


def parse_junit(text: str) -> dict[str, bool]:
    out: dict[str, bool] = {}
    root = ET.fromstring(text)
    for tc in root.iter("testcase"):
        tid = f"{tc.get('classname', '')}::{tc.get('name', '')}"
        bad = any(c.tag in ("failure", "error") for c in tc)
        skipped = any(c.tag == "skipped" for c in tc)
        if skipped:
            continue
        out[tid] = not bad
    return out


def parse_vitest_json(text: str) -> dict[str, bool]:
    data = json.loads(text)
    out: dict[str, bool] = {}
    for f in data.get("testResults", []):
        name = f.get("name", "").replace("\\", "/")
        marker = "/packages/"
        rel = name[name.rfind(marker) + 1:] if marker in name else name.rsplit("/", 1)[-1]
        asserts = f.get("assertionResults", [])
        for a in asserts:
            if a.get("status") in ("pending", "skipped", "todo"):
                continue
            out[f"{rel}::{a.get('fullName') or a.get('title')}"] = a.get("status") == "passed"
        if not asserts and f.get("status") == "failed":
            out[f"{rel}::<file failed to run>"] = False      # a file that cannot even load must count as a failure
    return out


_CTEST = re.compile(r"^\s*\d+/\d+\s+Test\s+#\d+:\s+(\S+)\s+\.+\s*(Passed|\*\*\*Failed|\*\*\*Exception|\*\*\*Timeout|Failed)", re.M)
_CASE = re.compile(r"^\s*(?:\d+:\s+)?Testing\s+([A-Za-z0-9_./]+):\s*(OK|FAILED)", re.M)


def parse_ctest(text: str) -> dict[str, bool]:
    """ctest rows give one result per registered test. jsoncpp's unit binary prints `Testing <case>: OK|FAILED` per case in
    verbose mode, and those are the ids that matter for fail_to_pass, so both are recorded."""
    out: dict[str, bool] = {}
    for name, status in _CTEST.findall(text):
        out[f"ctest::{name}"] = status == "Passed"
    for name, status in _CASE.findall(text):
        out[f"case::{name}"] = status == "OK"
    return out


PARSERS = {"junit": parse_junit, "vitest-json": parse_vitest_json, "ctest": parse_ctest}


def parse(fmt: str, text: str) -> dict[str, bool]:
    if fmt not in PARSERS:
        raise ValueError(f"unknown result format {fmt}")
    return PARSERS[fmt](text)
