"""Per-repository profiles. Everything that differs between click, zod and jsoncpp lives here, so the rest of the pipeline
is language-neutral. Every generated task runs with the repository's own language, dependencies and test runner."""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PINS_FILE = ROOT / "pins.json"


@dataclass(frozen=True)
class RepoSpec:
    key: str
    slug: str                    # owner/name
    language: str
    license: str
    tag: str                     # release tag we pin to; resolved to a full commit hash by `pin`
    base_image: str
    setup_cmds: tuple[str, ...]  # run once in the Dockerfile after checkout
    test_cmd: str                # full-suite command; must leave machine-readable results at RESULT_PATH
    focused_cmd: str             # same, restricted to {files}; used by mutation testing
    result_format: str           # junit | vitest-json | ctest
    result_path: str
    src_dirs: tuple[str, ...]
    test_dirs: tuple[str, ...]
    test_globs: tuple[str, ...]
    test_regex: str = r"(^|/)tests?/"
    lenient_missing: bool = False   # True when all unit cases share one binary (jsoncpp): without the solution the new tests may not compile
    shared_binary_row: str = ""     # the ctest row for that binary; it fails when the binary cannot be built, which is expected without the solution
    apt_packages: tuple[str, ...] = ()
    workdir: str = "/app"
    notes: str = ""
    ideation_hints: tuple[str, ...] = field(default_factory=tuple)

    def is_test_path(self, path: str) -> bool:
        return bool(re.search(self.test_regex, path.replace("\\", "/")))

    @property
    def url(self) -> str:
        return f"https://github.com/{self.slug}.git"


REPOS: dict[str, RepoSpec] = {
    "click": RepoSpec(
        key="click", slug="pallets/click", language="python", license="BSD-3-Clause", tag="8.5.1",
        base_image="python:3.12-slim-bookworm",
        apt_packages=("git", "less"),          # the pager tests need a real `less`
        setup_cmds=("pip install --no-cache-dir -e . pytest",),
        test_cmd="python -m pytest -q -p no:cacheprovider --continue-on-collection-errors --junitxml=/tmp/results.xml tests",
        focused_cmd="python -m pytest -q -p no:cacheprovider --continue-on-collection-errors --junitxml=/tmp/results.xml {files}",
        result_format="junit", result_path="/tmp/results.xml",
        src_dirs=("src/click",), test_dirs=("tests",), test_globs=("tests/test_*.py",), test_regex=r"^tests/",
        notes="Command-line interface toolkit.",
        ideation_hints=("new option or parameter-type behaviour", "help and usage formatting", "shell completion behaviour",
                        "context and command-group behaviour", "validation and error-message behaviour", "testing utilities (CliRunner)"),
    ),
    "zod": RepoSpec(
        key="zod", slug="colinhacks/zod", language="typescript", license="MIT", tag="v4.5.4",
        base_image="node:22-bookworm",
        apt_packages=("git", "python3"),
        setup_cmds=("corepack enable", "pnpm install --frozen-lockfile", "pnpm build"),
        test_cmd="pnpm exec vitest run --reporter=json --outputFile=/tmp/results.json",
        focused_cmd="pnpm exec vitest run --reporter=json --outputFile=/tmp/results.json {files}",
        result_format="vitest-json", result_path="/tmp/results.json",
        src_dirs=("packages/zod/src/v4",), test_dirs=("packages/zod/src/v4",), test_globs=("**/tests/*.test.ts",), test_regex=r"\.test\.ts$",
        notes="Schema-validation library (TypeScript monorepo, pnpm + vitest). Pinned to v4.5.4: v4.6.x switched packageManager to an unsupported tool (nub), while the hackathon commands are pnpm install && pnpm build.",
        ideation_hints=("new schema method or refinement", "string / number / date format validators", "object and record behaviour",
                        "error formatting and customisation", "parsing options and coercion", "composition of schemas (union, intersection, pipe)"),
    ),
    "jsoncpp": RepoSpec(
        key="jsoncpp", slug="open-source-parsers/jsoncpp", language="cpp", license="MIT", tag="1.9.8",
        base_image="gcc:13-bookworm",
        apt_packages=("git", "cmake", "ninja-build", "python3"),
        setup_cmds=("cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DJSONCPP_WITH_TESTS=ON "
                    "-DJSONCPP_WITH_POST_BUILD_UNITTEST=OFF -DBUILD_SHARED_LIBS=OFF -DBUILD_OBJECT_LIBS=OFF",
                    "cmake --build build -j2"),
        test_cmd="(cmake --build build -j2 -- -k 0 || true) && (ctest --test-dir build -V > /tmp/results.txt 2>&1 || true)",
        focused_cmd="(cmake --build build -j2 -- -k 0 || true) && (ctest --test-dir build -V > /tmp/results.txt 2>&1 || true)",
        result_format="ctest", result_path="/tmp/results.txt", lenient_missing=True, shared_binary_row="ctest::jsoncpp_test",
        src_dirs=("src/lib_json", "include/json"), test_dirs=("src/test_lib_json",), test_globs=("src/test_lib_json/*.cpp",), test_regex=r"^src/test_lib_json/",
        notes="C++ JSON library. Unit cases live in one binary, so results are parsed per case from verbose ctest output.",
        ideation_hints=("new Value accessor or conversion", "reader/writer option behaviour", "CharReaderBuilder / StreamWriterBuilder settings",
                        "path and lookup helpers", "error reporting detail", "comparison and ordering behaviour"),
    ),
}


def get(key: str) -> RepoSpec:
    if key not in REPOS:
        raise KeyError(f"unknown repo '{key}'. Choose from {', '.join(REPOS)}")
    return REPOS[key]


# ------------------------------------------------------------------ pinning
HASH = re.compile(r"^[0-9a-f]{40}$")


def resolve_tag(spec: RepoSpec) -> str:
    """Full 40-character COMMIT hash of the release tag. Annotated tags point at a tag object, so the peeled `^{}` entry wins."""
    out = subprocess.run(["git", "ls-remote", "--tags", spec.url, f"refs/tags/{spec.tag}", f"refs/tags/{spec.tag}^{{}}"],
                         capture_output=True, text=True, check=True, timeout=120).stdout
    refs = {line.split()[1]: line.split()[0] for line in out.splitlines() if line.strip()}
    h = refs.get(f"refs/tags/{spec.tag}^{{}}") or refs.get(f"refs/tags/{spec.tag}")
    if not h or not HASH.match(h):
        raise RuntimeError(f"could not resolve tag {spec.tag} of {spec.slug}")
    return h


def load_pins() -> dict[str, dict]:
    return json.loads(PINS_FILE.read_text("utf-8")) if PINS_FILE.exists() else {}


def pin(key: str, refresh: bool = False) -> str:
    pins = load_pins()
    if key in pins and not refresh:
        return pins[key]["commit"]
    spec = get(key)
    h = resolve_tag(spec)
    pins[key] = {"slug": spec.slug, "tag": spec.tag, "commit": h}
    PINS_FILE.write_text(json.dumps(pins, indent=2) + "\n", "utf-8")
    return h
