"""Static HTML report over out/*/summary.json: one page a judge can open to inspect every task and its validation evidence."""
from __future__ import annotations

import html
import json
from pathlib import Path


def build(out_root: Path) -> Path:
    rows, repos_seen = [], []
    for summ in sorted(out_root.glob("*/summary.json")):
        data = json.loads(summ.read_text("utf-8"))
        repos_seen.append(data)
        for t in data["tasks"]:
            ms = t.get("mutation_score")
            rows.append(
                f"<tr class={'ok' if t['ok'] else 'bad'}><td>{html.escape(data['repo'])}</td><td><code>{data['commit'][:12]}</code></td><td>{html.escape(t['slug'])}</td>"
                f"<td>{'pass' if t['ok'] else 'FAIL'}</td><td>{t.get('nop_reward')}</td><td>{t.get('oracle_reward')}</td><td>{len(t['fail_to_pass'])}</td>"
                f"<td>{t['pass_to_pass_count']}</td><td>{'n/a' if ms is None else ms}</td><td>{t['attempts']}</td><td>{html.escape('; '.join(t['problems']))[:300]}</td></tr>")
    body = "\n".join(rows) or "<tr><td colspan=11>No runs yet.</td></tr>"
    page = f"""<!doctype html><meta charset=utf-8><title>Task factory report</title>
<style>body{{font:14px system-ui;margin:24px;background:#0f172a;color:#cbd5e1}}table{{border-collapse:collapse;width:100%}}th,td{{border-bottom:1px solid #334155;padding:8px;text-align:left}}
tr.ok td:nth-child(4){{color:#34d399}}tr.bad td:nth-child(4){{color:#f87171}}code{{color:#94a3b8}}h1{{color:#fff}}</style>
<h1>Task factory report</h1><table><tr><th>Repo<th>Base commit<th>Task<th>Result<th>nop<th>oracle<th>F2P<th>P2P<th>Mutation<th>Attempts<th>Problems</tr>{body}</table>"""
    dest = out_root / "report.html"
    dest.write_text(page, "utf-8")
    return dest
