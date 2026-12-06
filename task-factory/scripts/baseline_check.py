"""Build the Docker image for a repository at its pinned commit and confirm the existing suite is green with the network off.
    python scripts/baseline_check.py click|zod|jsoncpp"""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from factory import repos, sandbox  # noqa: E402

key = sys.argv[1]
spec, commit = repos.get(key), repos.pin(key)
t = time.time()
img = sandbox.build_image(spec, commit, f"tf-{key}:{commit[:12]}")
print(f"{key}: image built in {time.time()-t:.0f}s")
r = sandbox.run_suite(img, spec, [])
bad = [k for k, v in r.results.items() if not v]
print(f"{key}: {len(r.results)} tests parsed, {len(bad)} failing, crashed={r.crashed}, {time.time()-t:.0f}s total")
print("failing:", bad[:10])
if r.crashed or bad or not r.results:
    print(r.log_tail[-1500:])
sys.exit(0 if (r.results and not bad and not r.crashed) else 1)
