"""Read-only technical quality audit of the active 6MFluent audio curriculum.
Requires mutagen and (for passage decode and silence checks) ffmpeg.
No acoustic score here can establish accent, lexical stress, or semantic fidelity.
"""
import collections
import concurrent.futures
import json
import pathlib
import re
import shutil
import statistics
import subprocess

from mutagen.mp3 import MP3

ROOT = pathlib.Path(__file__).resolve().parents[1]
AUDIO = ROOT / "audio"
PREFIX = "Object.assign(window.FLUENT_DATA.lessons, "
curriculum = json.loads((ROOT / "curriculum.js").read_text(encoding="utf-8").split("=", 1)[1].strip().removesuffix(";"))
# Match the active page, rather than accidentally including archived lesson modules.
html = (ROOT / "index.html").read_text(encoding="utf-8")
modules = re.findall(r'<script src="(month06-[^"]+\.js)"', html)
for name in modules:
    raw = (ROOT / name).read_text(encoding="utf-8").strip()
    assert raw.startswith(PREFIX) and raw.endswith(");"), name
    curriculum["lessons"].update(json.loads(raw[len(PREFIX):-2]))
quality_file=ROOT / "curriculum-quality.js"
if quality_file.exists():
    quality=json.loads(quality_file.read_text(encoding="utf-8").strip().removeprefix("window.FLUENT_QUALITY = ").removesuffix(";"))
    for day, patch in quality["lessons"].items():
        curriculum["lessons"][day].update(patch)
assert set(curriculum["lessons"]) == {str(i) for i in range(1,181)}
manifest = json.loads((AUDIO / "manifest-en-US.json").read_text(encoding="utf-8"))
required = set()
passages = []
for day, lesson in curriculum["lessons"].items():
    t = lesson["transcript"]
    p = lesson["paragraph"][1]
    passages.extend([(int(day), "listening", t), (int(day), "translation", p)])
    required.update([t,p])
    required.update(s.strip() for s in re.findall(r"[^.!?]+[.!?]+", t))
    required.update(s[2] for s in lesson["structures"])
    required.update(x for v in lesson["vocab"] for x in (v[0],v[2]))
    required.update(x for e in lesson["exercises"] for x in (e[2],e[3]))
required.discard("")
missing = sorted(t for t in required if t not in manifest)
names = {manifest[t] for t in required if t in manifest}
metadata = {}
errors = []
for name in sorted(names):
    path = AUDIO / name
    try:
        assert pathlib.Path(name).name == name and name.endswith(".mp3")
        assert path.stat().st_size > 500, "File too small"
        info = MP3(path).info
        assert info.length > 0.08, "Unusually short or invalid audio"
        assert info.sample_rate > 0 and info.bitrate > 0
        metadata[name] = dict(seconds=round(info.length,3), sample_rate=info.sample_rate,
                              bitrate=info.bitrate, channels=info.channels)
    except Exception as exc:
        errors.append({"file":name,"error":str(exc)})
ffmpeg = shutil.which("ffmpeg")
def check_passage(row):
    day, kind, text = row
    name = manifest.get(text)
    if name not in metadata:
        return None
    meta = metadata[name]
    words = len(text.split())
    seconds = meta["seconds"]
    wpm = round(60*words/seconds,1)
    result = dict(day=day, kind=kind, file=name, words=words, seconds=seconds, wpm=wpm,
                  rate_flag=not 85<=wpm<=220)
    if ffmpeg:
        # Decode the complete file and inspect silence, not just the first MP3 header.
        proc = subprocess.run([ffmpeg,"-hide_banner","-nostats","-v","info","-xerror",
            "-i",str(AUDIO/name),"-af","silencedetect=noise=-45dB:d=3",
            "-f","null","-"],capture_output=True,text=True,timeout=120)
        result["decode_ok"] = proc.returncode==0
        result["long_silences"] = [round(float(x),2) for x in re.findall(r"silence_duration:\s*([\d.]+)",proc.stderr)]
        if proc.returncode:
            result["decode_error"] = proc.stderr[-500:]
    return result
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    checked = [x for x in pool.map(check_passage,passages) if x is not None]
monthly=[]
for month in range(1,7):
    rows=[x for x in checked if (x["day"]-1)//30+1==month and x["kind"]=="listening"]
    monthly.append(dict(month=month,passages=len(rows),
        median_wpm=round(statistics.median(x["wpm"] for x in rows),1) if rows else None,
        min_wpm=min((x["wpm"] for x in rows),default=None),
        max_wpm=max((x["wpm"] for x in rows),default=None),
        minutes=round(sum(x["seconds"] for x in rows)/60,2)))
summary=dict(
    unique_required=len(required),manifest_matches=len(required)-len(missing),
    unique_files=len(names),valid_mp3_headers=len(metadata),
    missing_count=len(missing),file_error_count=len(errors),
    sample_rates=dict(collections.Counter(x["sample_rate"] for x in metadata.values())),
    channels=dict(collections.Counter(x["channels"] for x in metadata.values())),
    bitrate_kbps=dict(collections.Counter(round(x["bitrate"]/1000) for x in metadata.values())),
    passages_expected=len(passages),passages_measured=len(checked),
    ffmpeg_available=bool(ffmpeg),passages_decoded=sum(x.get("decode_ok") is True for x in checked),
    rate_flags=[x for x in checked if x["rate_flag"]],
    silence_flags=[x for x in checked if x.get("long_silences")],
    decode_errors=[x for x in checked if x.get("decode_ok") is False],
    monthly=monthly,
    limitation="Technical audit only; intelligibility, pronunciation, stress, accent, and perceived naturalness require listening tests.")
report=dict(summary=summary,errors=errors,missing=missing,passages=checked)
(ROOT / "audio-quality-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print(json.dumps(summary,ensure_ascii=False,indent=2))
if missing or errors or summary["decode_errors"] or not ffmpeg or len(checked)!=len(passages):
    raise SystemExit("Audio integrity check failed.")
