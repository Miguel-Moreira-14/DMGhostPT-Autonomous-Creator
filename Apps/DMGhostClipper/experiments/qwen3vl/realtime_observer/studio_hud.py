"""Warzone horizontal HUD. Only independent, repeated readings establish a kill."""
from collections import deque
from pathlib import Path
import io, re, subprocess
from PIL import Image, ImageOps, ImageChops


def read(worker, im):
    from observer import build_ocr_request, extract_ocr_text
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return extract_ocr_text(worker.request(build_ocr_request(buf.getvalue()), timeout=6))


def regions(im):
    x = im.convert("L")
    return x.crop((905,890,1015,914)), x.crop((1836,65,1890,97))


def enlarged(im, factor=5):
    return ImageOps.expand(im.resize((im.width*factor, im.height*factor), Image.Resampling.BICUBIC), 30)


def inspect_hud(worker, box, count):
    # The small white lettering contains several vertical strokes on a darker ribbon.
    edge = ImageChops.subtract(box, ImageChops.offset(box, 2, 0))
    if sum(edge.histogram()[55:]) < 50:
        return None
    raw = read(worker, enlarged(box))
    m = re.search(r"\b(\d{1,2})\s*(ST|ND|RD|TH)\b", raw.upper())
    if not m and "KILL" not in raw.upper():
        return None
    counter = read(worker, enlarged(ImageOps.autocontrast(count)))
    n = int(m[1]) if m else None
    value = int(counter.strip()) if re.fullmatch(r"\d{1,2}",counter.strip()) else None
    if value is None and n:
        digit = count.crop((18,3,38,26))
        tiled = Image.new("L",(80,23))
        for i in range(4):
            tiled.paste(digit,(20*i,0))
        counter = read(worker,enlarged(tiled))
        if "".join(counter.split()) == str(n)*4:
            value = n
    return dict(raw=raw, ordinal=n, counter=value, digits=counter)


def frames(path, rate=6):
    graph = ("fps=%s,scale=1920:1080,format=gray,split[a][b];"
             "[a]crop=110:24:905:890[u];[b]crop=110:32:1808:65[l];[u][l]vstack" % rate)
    with subprocess.Popen(["ffmpeg","-v","error","-nostdin","-i",str(path),
                           "-filter_complex",graph,"-f","rawvideo","-pix_fmt","gray","-"],
                          stdout=subprocess.PIPE) as p:
        try:
            index = 0
            while data := p.stdout.read(110*56):
                image = Image.frombytes("L",(110,56),data)
                yield index/rate, image.crop((0,0,110,24)), image.crop((28,24,82,56))
                index += 1
            if p.wait():
                raise RuntimeError("Erro ao descodificar HUD")
        finally:
            if p.poll() is None:
                p.kill()


class Tracker:
    def __init__(self):
        self.hits = deque(maxlen=32)
        self.last = None
        self.last_at = -100
        self.confirmed = []

    def observe(self, t, result):
        n = result.get("ordinal")
        if not n or n > 99 or (self.last and n <= self.last):
            return
        if self.hits and self.hits[-1][0] >= t:
            return
        self.hits.append((t,result))
        group = [(s,r) for s,r in self.hits if t-s <= 2 and r["ordinal"] == n]
        strong = any("KILL" in "".join(r["raw"].upper().split()) for _,r in group)
        corroborated = any(r.get("counter")==n for _,r in group)
        partial = (len(group)>=3 and self.last == n-1 and
                   sum(bool(re.search(r"\bK",r["raw"])) for _,r in group)>=2)
        if not ((strong and (len(group)>=2 or corroborated)) or partial):
            return
        if self.last and n-self.last>4 and not corroborated:
            return
        hit = dict(at=group[0][0], ordinal=n, readings=group, counter_match=corroborated,
                   gap=list(range(self.last+1,n)) if self.last else [],
                   confidence=0.95 if strong else 0.75, focus=50)
        self.last, self.last_at = n,t
        self.confirmed.append(hit)
        return hit


def scan(worker, path, directory, observations, check=lambda:None):
    directory = Path(directory)
    directory.mkdir(exist_ok=True,parents=True)
    tracker = Tracker()
    previous = None
    blocked_until = -1
    for t,box,count in frames(path):
        sec = int(t)
        if sec != previous:
            check()
            previous = sec
            text = observations.get(sec,"")
            if re.search(r"\b(KILLCAM|ENEMY VICTORY|SPECTATING|PRE.MATCH)\b",text,re.I):
                blocked_until = sec+1
            if re.search(r"\b(ENEMY VICTORY|PLAY AGAIN|RETURN TO LOBBY)\b",text,re.I):
                tracker = Tracker()
        if t < blocked_until:
            continue
        r = inspect_hud(worker, box, count)
        if r:
            stem = directory / str(round(t*1000))
            box.save(stem.with_suffix(".png"))
            r["region"] = str(stem.with_suffix(".png"))
            count.save(str(stem)+"-counter.png")
            import json
            stem.with_suffix(".json").write_text(json.dumps(dict(r,at=t,quality="OCR bruto")),encoding="utf8")
            hit = tracker.observe(t,r)
            if hit:
                yield hit


def eligible(events, observations):
    excluded = {int(o["at"]) for o in observations if re.search(
        r"\b(KILLCAM|SPECTATING|ENEMY VICTORY|PRE.MATCH)\b",o["text"],re.I)}
    return [e for e in events if int(e["at"]) not in excluded]


def record_states(lib,asset,observations):
    import json
    previous = None
    for o in sorted(observations,key=lambda x:x["at"]):
        state = next((name for pattern,name in [
            ("enemy victory|warzone victory|play again","fim"),
            ("killcam|spectating","repetição"),("gulag","gulag"),
            ("warm.up|pre.match","aquecimento"),("lobby|searching","menu"),
            ("enemy downed|kill|circle clos|safe zone|armor plates","partida")]
            if re.search(pattern,o["text"],re.I)),None)
        if state and state != previous:
            lib.change("insert or ignore into items(id,asset,type,v,payload) values(?,?,?,?,?)",
                f"{asset}:state:{o['at']}",asset,"HudState",1,json.dumps(dict(
                at=o["at"],state=state,previous=previous,evidence=o["text"],
                confidence="heurística",source="OCR")))
            previous = state


def persist_queue(lib,asset,picks,c,ai):
    from dataclasses import asdict
    import json
    limit = min(c["limit"],c.get("candidate_budget",60))
    for i,p in enumerate(picks):
        lib.change("insert or ignore into items(id,asset,type,v,payload) values(?,?,?,?,?)",
            f"{asset}:rank:{i}",asset,"CandidateQueue",1,json.dumps(dict(
            rank=i, candidate=asdict(p), status="selected" if i<limit else "pending",
            profile=c, threshold=ai.get("visual_threshold"),weights=ai.get("weights",{}))))
    return picks[:limit]


def kill_summary(events):
    """Treat counter jumps as unlocated evidence, never individual combat events."""
    import json
    ordered = sorted(events,key=lambda e:e["at"])
    hits = [dict(json.loads(e["evidence"]),at=e["at"]) for e in ordered if
            e.get("source")=="HUD ordinal" and e.get("review")!="rejected"]
    inferred = []
    for prev,hit in zip(hits,hits[1:]):
        if not (prev["counter_match"] and hit["counter_match"]):
            continue
        if hit["ordinal"] != prev["ordinal"]+2 or hit["gap"]!=[prev["ordinal"]+1]:
            continue
        if any(e["kind"]=="double_kill" and 0<=e["at"]-hit["at"]<=8
               and e.get("review")!="rejected" for e in ordered):
            inferred.extend(hit["gap"])
    return dict(direct=[h["ordinal"] for h in hits],inferred=inferred,
                total=len(hits)+len(inferred))
