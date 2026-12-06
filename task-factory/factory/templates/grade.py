#!/usr/bin/env python3
"""Harbor verifier for this task. Runs inside the task container.
1. copy the hidden tests into the repository  2. run the repository's own test command  3. grade.
reward = 0.0 if any regression test (pass_to_pass) fails or a listed test is missing;
         else the share of fail_to_pass tests that pass (1.0 when all pass). No parseable results = reward 0.0 and exit 2 (environment crash)."""
import json, os, shutil, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parsers  # noqa: E402

T = "/tests"
cfg = json.load(open(f"{T}/config.json"))
f2p = json.load(open(f"{T}/fail_to_pass.json"))
p2p = json.load(open(f"{T}/pass_to_pass.json"))
repo = cfg["workdir"]
os.makedirs("/logs/verifier", exist_ok=True)


def write(reward, detail):
    open("/logs/verifier/reward.txt", "w").write(f"{reward}\n")
    json.dump(detail, open("/logs/verifier/details.json", "w"), indent=1)


# 1. install hidden tests (files live under /tests/files with the same relative paths as in the repository)
src = f"{T}/files"
for dp, _, names in os.walk(src):
    for n in names:
        s = os.path.join(dp, n)
        d = os.path.join(repo, os.path.relpath(s, src))
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.copyfile(s, d)

# 2. run
if os.path.exists(cfg["result_path"]):
    os.remove(cfg["result_path"])
subprocess.run(["bash", "-lc", cfg["test_cmd"]], cwd=repo, timeout=cfg["timeout"])

# 3. grade
if not os.path.exists(cfg["result_path"]):
    write(None, {"error": "test run produced no results file"})
    sys.exit(2)
res = parsers.parse(cfg["result_format"], open(cfg["result_path"], encoding="utf-8", errors="replace").read())
if not res:
    write(None, {"error": "no tests were parsed"})
    sys.exit(2)
reg_fail = [t for t in p2p if res.get(t) is not True]
f2p_pass = [t for t in f2p if res.get(t) is True]
reward = 0.0 if reg_fail else round(len(f2p_pass) / len(f2p), 4)
write(reward, {"regressions": reg_fail[:50], "fail_to_pass_passed": len(f2p_pass), "fail_to_pass_total": len(f2p)})
print(f"reward={reward} feature={len(f2p_pass)}/{len(f2p)} regressions={len(reg_fail)}")
