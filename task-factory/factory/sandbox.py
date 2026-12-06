"""Docker execution. Harbor builds and runs the final grading in Docker, so the factory validates in the same kind of
container: one image per task (repository at the pinned commit), one throwaway container per run."""
from __future__ import annotations

import subprocess
import tempfile
import uuid
from pathlib import Path

from . import parsers
from .models import TestRun
from .repos import RepoSpec


def sh(args: list[str], timeout: int = 3600, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:4])}... failed ({r.returncode}): {(r.stderr or r.stdout)[-800:]}")
    return r


def dockerfile(spec: RepoSpec, commit: str) -> str:
    apt = f"RUN apt-get update && apt-get install -y --no-install-recommends {' '.join(spec.apt_packages)} ca-certificates && rm -rf /var/lib/apt/lists/*\n" if spec.apt_packages else ""
    setup = "\n".join(f"RUN {c}" for c in spec.setup_cmds)
    return (f"FROM {spec.base_image}\n{apt}"
            f"WORKDIR {spec.workdir}\n"
            f"RUN git clone --quiet {spec.url} {spec.workdir} && git -C {spec.workdir} checkout --quiet {commit}\n"
            f"RUN git -C {spec.workdir} config user.email factory@example.invalid && git -C {spec.workdir} config user.name factory\n"
            f"{setup}\n")


def build_image(spec: RepoSpec, commit: str, tag: str) -> str:
    with tempfile.TemporaryDirectory() as d:
        Path(d, "Dockerfile").write_text(dockerfile(spec, commit), "utf-8")
        sh(["docker", "build", "-q", "-t", tag, d], timeout=3600)
    return tag


class Box:
    """One container. Copy files in, run a command, read the result file out."""
    def __init__(self, image: str):
        self.name = f"tf-{uuid.uuid4().hex[:10]}"
        self.image = image

    def __enter__(self) -> "Box":
        sh(["docker", "run", "-d", "--name", self.name, "--network", "none", self.image, "sleep", "infinity"], timeout=120)
        return self

    def __exit__(self, *a) -> None:
        sh(["docker", "rm", "-f", self.name], check=False, timeout=120)

    def put(self, host: Path, dest: str) -> None:
        sh(["docker", "cp", str(host), f"{self.name}:{dest}"], timeout=300)

    def run(self, cmd: str, timeout: int = 3000) -> subprocess.CompletedProcess:
        return sh(["docker", "exec", "-w", "/app", self.name, "bash", "-lc", cmd], timeout=timeout, check=False)

    def read(self, path: str) -> str:
        r = sh(["docker", "exec", self.name, "cat", path], check=False, timeout=120)
        return r.stdout if r.returncode == 0 else ""

    def apply_patch(self, patch: str) -> subprocess.CompletedProcess:
        with tempfile.NamedTemporaryFile("w", suffix=".patch", delete=False, encoding="utf-8", newline="\n") as f:
            f.write(patch)
        try:
            self.put(Path(f.name), "/tmp/change.patch")
        finally:
            Path(f.name).unlink(missing_ok=True)
        return self.run("git apply --whitespace=nowarn /tmp/change.patch")


def run_suite(image: str, spec: RepoSpec, patches: list[str], focused: list[str] | None = None, timeout: int = 3000) -> TestRun:
    """Fresh container -> apply each patch in order -> run the suite -> parse results. The network is off, as it is for graders."""
    with Box(image) as box:
        for p in patches:
            if not p.strip():
                continue
            r = box.apply_patch(p)
            if r.returncode != 0:
                return TestRun(crashed=True, log_tail=f"patch failed to apply: {(r.stderr or r.stdout)[-1500:]}")
        cmd = spec.focused_cmd.format(files=" ".join(focused)) if focused else spec.test_cmd
        r = box.run(cmd, timeout=timeout)
        raw = box.read(spec.result_path)
        tail = ((r.stdout or "") + (r.stderr or ""))[-3000:]
        if not raw.strip():
            return TestRun(crashed=True, log_tail=tail)
        try:
            res = parsers.parse(spec.result_format, raw)
        except Exception as e:  # noqa: BLE001
            return TestRun(crashed=True, log_tail=f"could not parse results: {e}\n{tail}")
        return TestRun(results=res, crashed=not res, log_tail=tail)
