"""Build the walkthrough: scenes -> HTML -> PNG (headless Chrome) -> narration WAV (Windows speech) -> MP4 (ffmpeg) + captions.
    python video/build.py        (run from task-factory/; needs Windows, Chrome, ffmpeg)"""
import json, re, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from scenes import S  # noqa: E402
OUT = HERE / "build"; (OUT / "html").mkdir(parents=True, exist_ok=True); (OUT / "png").mkdir(exist_ok=True); (OUT / "wav").mkdir(exist_ok=True); (OUT / "seg").mkdir(exist_ok=True)
NODE_DIR = HERE.parent.parent / "web"   # has playwright-core

CSS = """
*{box-sizing:border-box}body{margin:0;width:1920px;height:1080px;background:#0f172a;color:#cbd5e1;font:30px/1.5 'Segoe UI',system-ui,sans-serif;display:flex;flex-direction:column;padding:70px 110px;overflow:hidden}
.tag{font:600 24px Consolas,monospace;letter-spacing:.14em;text-transform:uppercase;color:#0ea5e9}
h1{font-size:76px;line-height:1.08;margin:14px 0 40px;color:#fff;letter-spacing:-.02em}
.lead{font-size:40px;max-width:1500px;margin:0 0 50px}.sub{font-size:30px;color:#94a3b8;max-width:1500px;margin-top:36px}.sub.warn{color:#fbbf24}
.row{display:flex;align-items:center;gap:26px}.ar{font-size:54px;color:#0ea5e9}
.bx{background:#1e293b;border:2px solid #334155;border-radius:20px;padding:28px 34px;display:grid;gap:6px;min-width:300px}.bx b{color:#fff;font-size:36px}.bx span{color:#94a3b8;font-size:27px}
.bx.hi{border-color:#0ea5e9}.bx.gate{border-color:#fbbf24;background:rgba(251,191,36,.1)}
ul{margin:0;padding:0;list-style:none;display:grid;gap:20px;max-width:1650px}li{font-size:36px;padding-left:44px;position:relative}li:before{content:'';position:absolute;left:0;top:18px;width:16px;height:16px;border-radius:50%;background:#0ea5e9}
.six{display:grid;grid-template-columns:repeat(6,1fr);gap:18px}.st{background:#1e293b;border:2px solid #334155;border-radius:18px;padding:24px;display:grid;gap:10px;align-content:start;min-height:330px}
.st em{font:600 20px Consolas,monospace;letter-spacing:.12em;color:#0ea5e9;font-style:normal}.st b{font-size:38px;color:#fff}.st span{font-size:25px;color:#94a3b8}.st.hi{border-color:#0ea5e9}.st.gate{border-color:#fbbf24;background:rgba(251,191,36,.1)}
.term{background:#0b1220;border:2px solid #334155;border-radius:16px;overflow:hidden;font:28px/1.6 Consolas,'Cascadia Mono',monospace}.tb{display:flex;gap:10px;align-items:center;padding:14px 20px;background:#1e293b;border-bottom:2px solid #334155}
.tb i{width:14px;height:14px;border-radius:50%;background:#475569}.tb span{margin-left:14px;font-size:22px;color:#94a3b8}.tc{padding:22px 28px}.tc .p{color:#fff}.tc .ok{color:#34d399}.tc .w{color:#fbbf24}.tc div{white-space:pre-wrap}
.two{display:grid;grid-template-columns:1.05fr 1fr;gap:34px;align-items:start}.tree{margin:0;background:#0b1220;border:2px solid #334155;border-radius:16px;padding:26px;font:26px/1.55 Consolas,monospace;color:#cbd5e1}
.big{font-size:120px;font-weight:700;color:#fff;margin-top:34px}.big span{font-size:34px;color:#94a3b8;font-weight:400;margin-left:20px}
.card{background:#1e293b;border:2px solid #334155;border-radius:20px;padding:30px 34px}.card.warn{border-color:#fbbf24;background:rgba(251,191,36,.08)}.card h3{margin:0 0 18px;font-size:40px;color:#fff}.card li{font-size:30px}
table.tb2{border-collapse:collapse;width:100%;font-size:34px}.tb2 th{text-align:left;color:#94a3b8;font:600 24px Consolas,monospace;letter-spacing:.1em;text-transform:uppercase;padding:16px 20px;border-bottom:2px solid #475569}.tb2 td{padding:22px 20px;border-bottom:1px solid #334155}.tb2 .ok{color:#34d399}
.foot{margin-top:auto;display:flex;justify-content:space-between;color:#64748b;font:22px Consolas,monospace}
"""
def page(i, s):
    return f"<!doctype html><meta charset=utf-8><style>{CSS}</style><div class=tag>{s['tag']}</div><h1>{s['title']}</h1>{s['body']}<div class=foot><span>Task Factory · Innodata AI Hackathon · Track 1</span><span>{i}/{len(S)}</span></div>"

for i, s in enumerate(S, 1):
    (OUT / "html" / f"{i:02d}.html").write_text(page(i, s), "utf-8")
    (OUT / "wav" / f"{i:02d}.txt").write_text(s["narration"], "utf-8")

# screenshots
js = f"""const {{ chromium }} = require('playwright-core');(async()=>{{const b=await chromium.launch({{channel:'chrome'}});const p=await b.newPage({{viewport:{{width:1920,height:1080}}}});
for (let i=1;i<={len(S)};i++){{const n=String(i).padStart(2,'0');await p.goto('file:///'+{json.dumps(str(OUT / 'html').replace(chr(92), '/'))}+'/'+n+'.html');await p.waitForTimeout(150);await p.screenshot({{path:{json.dumps(str(OUT / 'png').replace(chr(92), '/'))}+'/'+n+'.png'}});}}
await b.close();}})();"""
(NODE_DIR / "_shots.cjs").write_text(js, "utf-8")
subprocess.run(["node", "_shots.cjs"], cwd=NODE_DIR, check=True); (NODE_DIR / "_shots.cjs").unlink()

# narration
ps = HERE / "build" / "tts.ps1"
ps.write_text(f"""Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice('Microsoft Zira Desktop'); $s.Rate = 0
1..{len(S)} | ForEach-Object {{ $n = '{{0:D2}}' -f $_; $s.SetOutputToWaveFile('{str(OUT / 'wav').replace(chr(92), '/')}/' + $n + '.wav'); $s.Speak([IO.File]::ReadAllText('{str(OUT / 'wav').replace(chr(92), '/')}/' + $n + '.txt')); $s.SetOutputToNull() }}
""", "utf-8")
subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps)], check=True)

# segments + concat + captions
srt, t0, lines = [], 0.0, []
def ts(x): h = int(x // 3600); m = int(x % 3600 // 60); sec = x % 60; return f"{h:02d}:{m:02d}:{int(sec):02d},{int((sec % 1) * 1000):03d}"
for i, s in enumerate(S, 1):
    n = f"{i:02d}"; wav = OUT / "wav" / f"{n}.wav"
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)], text=True)) + 1.2
    seg = OUT / "seg" / f"{n}.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(OUT / "png" / f"{n}.png"), "-i", str(wav), "-af", "apad", "-t", f"{dur:.2f}",
                    "-c:v", "libx264", "-tune", "stillimage", "-r", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(seg)], check=True)
    lines.append(f"file '{seg.as_posix()}'")
    sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+", s["narration"]) if x.strip()]
    total = sum(len(x) for x in sentences); at = t0
    for x in sentences:
        d = (dur - 1.2) * len(x) / total
        srt.append(f"{len(srt) + 1}\n{ts(at)} --> {ts(at + d)}\n{x}\n"); at += d
    t0 += dur
(OUT / "list.txt").write_text("\n".join(lines), "utf-8")
final = HERE.parent / "docs" / "walkthrough.mp4"
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(OUT / "list.txt"), "-c", "copy", str(final)], check=True)
(HERE.parent / "docs" / "walkthrough.srt").write_text("\n".join(srt), "utf-8")
print(f"done: {final}  {t0 / 60:.1f} min")
