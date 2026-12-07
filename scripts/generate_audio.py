"""Generate consistent American English neural audio for the curriculum.
Optional Azure Speech credentials use the official paid service.
Without credentials, edge-tts uses an unofficial online endpoint and may be unavailable.
No credentials are stored in generated files.
"""
import asyncio, hashlib, json, os, re, pathlib, urllib.request, html
ROOT=pathlib.Path(__file__).resolve().parents[1]
OUT=ROOT/"audio"
OUT.mkdir(exist_ok=True)
VOICE="en-US-JennyNeural"
data=json.loads((ROOT/"curriculum.js").read_text(encoding="utf-8").split("=",1)[1].strip().removesuffix(";"))
# Month 06 is stored separately to avoid rewriting the large base curriculum.
for module in sorted(ROOT.glob("month06-*.js")):
    raw=module.read_text(encoding="utf-8")
    prefix="Object.assign(window.FLUENT_DATA.lessons, "
    if not raw.startswith(prefix) or not raw.strip().endswith(");"):
        raise ValueError(f"Unexpected lesson module: {module.name}")
    data["lessons"].update(json.loads(raw.strip()[len(prefix):-2]))
# Apply the active Phase 3 patch after all original lesson modules.
quality_file=ROOT/"curriculum-quality.js"
if quality_file.exists():
    quality=json.loads(quality_file.read_text(encoding="utf-8").strip().removeprefix("window.FLUENT_QUALITY = ").removesuffix(";"))
    for day, patch in quality["lessons"].items():
        data["lessons"][day].update(patch)
# Validate the complete merged curriculum, including the C1 overlay modules.
assert set(data["lessons"]) == {str(d) for d in range(1,181)}, "Missing or unexpected lesson IDs"
for day, lesson in data["lessons"].items():
    assert lesson["transcript"] and len(lesson["objectives"]) >= 3, day
    for field, width in (("structures",5),("questions",2),("vocab",8),("exercises",5)):
        assert all(len(row) == width for row in lesson[field]), (day,field)
    assert len(lesson["paragraph"]) == 3, day
    if int(day) >= 151:
        assert 450 <= len(lesson["transcript"].split()) <= 650, (day,"listening length")
        assert 5 <= len(lesson["structures"]) <= 7, (day,"structures")
        assert 15 <= len(lesson["vocab"]) <= 20, (day,"vocabulary")
        assert 8 <= len(lesson["questions"]) <= 12, (day,"listening questions")
        assert 15 <= len(lesson["exercises"]) <= 20, (day,"translation exercises")
        assert lesson.get("speaking"), (day,"speaking")
        assert len({v[0].lower() for v in lesson["vocab"]}) == len(lesson["vocab"]), (day,"duplicate vocabulary")
        if int(day) >= 169:
            assert not any(e[1] for e in lesson["exercises"]), (day,"independent practice")
print("Validated all 180 lessons, including C1-oriented Month 06.")
texts=set()
passages=set()
for lesson in data["lessons"].values():
    t=lesson["transcript"]
    texts.add(t)
    passages.add(t)
    if lesson.get("paragraph"):
        texts.add(lesson["paragraph"][1])
        passages.add(lesson["paragraph"][1])
    texts.update(x.strip() for x in re.findall(r"[^.!?]+[.!?]+",t))
    texts.update(s[2] for s in lesson["structures"])
    texts.update(v[0] for v in lesson["vocab"])
    texts.update(v[2] for v in lesson["vocab"])
    texts.update(e[2] for e in lesson["exercises"])
    texts.update(e[3] for e in lesson["exercises"])
scope=os.environ.get('AUDIO_SCOPE','all')
texts=sorted(t for t in (passages if scope=='passages' else texts) if t)
manifest_path=OUT/"manifest-en-US.json"
try:
    old=json.loads(manifest_path.read_text(encoding="utf-8"))
except (OSError,ValueError):
    old={}
key=os.environ.get("AZURE_SPEECH_KEY","")
region=os.environ.get("AZURE_SPEECH_REGION","")
backend="azure" if key and region else "edge"
def azure(t, path):
    ssml=f'<speak version="1.0" xml:lang="en-US"><voice name="{VOICE}"><prosody rate="-5%">{html.escape(t)}</prosody></voice></speak>'
    req=urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",data=ssml.encode(),headers={"Ocp-Apim-Subscription-Key":key,"Content-Type":"application/ssml+xml","X-Microsoft-OutputFormat":"audio-24khz-96kbitrate-mono-mp3","User-Agent":"6MFluent"})
    with urllib.request.urlopen(req,timeout=90) as r:
        path.write_bytes(r.read())
async def generate(t):
    name=hashlib.sha256((VOICE+"|"+backend+"|"+t).encode()).hexdigest()[:24]+".mp3"
    target=OUT/name
    if target.exists() and target.stat().st_size>500:
        return t,name
    tmp=OUT/(name+".tmp")
    for attempt in range(3):
        try:
            if backend=="azure":
                await asyncio.to_thread(azure,t,tmp)
            else:
                import edge_tts
                await edge_tts.Communicate(t,VOICE,rate="-5%").save(str(tmp))
            if tmp.stat().st_size<=500:
                raise RuntimeError("Empty or too-short audio")
            tmp.replace(target)
            return t,name
        except Exception as e:
            tmp.unlink(missing_ok=True)
            print(f"Retry {attempt+1} for {name}: {type(e).__name__}",flush=True)
            await asyncio.sleep(2**attempt)
    return t,None
async def main():
    manifest={t:name for t,name in old.items() if (OUT/name).is_file() and (OUT/name).stat().st_size>500}
    # Preserve existing valid clips; prioritise full passages.
    order=sorted((t for t in texts if t not in manifest),key=lambda t:(t in passages,len(t)),reverse=True)
    completed=0
    for i in range(0,len(order),3):
        results=await asyncio.gather(*(generate(t) for t in order[i:i+3]))
        for t,name in results:
            if name:
                manifest[t]=name
            elif t in old and (OUT/old[t]).exists():
                manifest[t]=old[t]
        completed+=len(results)
        print(f"{completed}/{len(order)} processed; {len(manifest)} available",flush=True)
        manifest_path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    missing=sum(t not in manifest for t in texts)
    if missing:
        print(f"WARNING: {missing} requested clips missing; webapp falls back to device speech.")
    if missing==len(texts):
        raise RuntimeError('No requested audio available; check speech service availability.')
if __name__=="__main__":
    asyncio.run(main())
