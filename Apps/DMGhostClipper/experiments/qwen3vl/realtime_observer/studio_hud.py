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


def burst_gap(prev,hit):
    """Bound a missing ordinal between two independently confirmed cards."""
    if not prev or not 0 < hit["at"]-prev["at"] <= 5:
        return []
    n=prev.get("ordinal",0)
    if not n or hit.get("ordinal")!=n+2 or hit.get("gap")!=[n+1]:
        return []
    for card in (prev,hit):
        reads=card.get("readings",[])
        if any(r.get("counter") not in (None,card["ordinal"]) for _,r in reads):
            return []
        if len({t for t,r in reads if r.get("ordinal")==card["ordinal"]})<2:
            return []
        if not any("KILL" in "".join(r["raw"].upper().split()) for _,r in reads):
            return []
    return [n+1]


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
        if self.confirmed:
            hit["inferred"]=burst_gap(self.confirmed[-1],hit)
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


def recorded_cards(observations):
    """Fallback for an imported recording without linked live evidence."""
    from observer import ordinal_kill_number
    import json
    tracker=Tracker()
    for o in sorted(observations,key=lambda item:item["at"]):
        text=o["text"].upper()
        if re.search(r"KILLCAM|SPECTATING|PRE.MATCH|WARM[ -]?UP|GAME STARTS IN",text):
            tracker.hits.clear()
            continue
        n=ordinal_kill_number(text)
        if not n:
            continue
        hit=tracker.observe(o["at"],dict(ordinal=n,raw=text,counter=None))
        if hit:
            yield dict(at=hit["at"],kind="elimination",source="HUD ordinal",
                       evidence=json.dumps(hit),confidence=hit["confidence"])


def gap_frames(path, start, end, rate=4):
    """Read the central kill ribbon from an Aitum portrait game view."""
    graph = f"fps={rate},scale=1080:1920,crop=160:32:460:1688,format=gray"
    with subprocess.Popen(["ffmpeg","-v","error","-nostdin","-ss",str(start),
            "-i",str(path),"-t",str(end-start),"-vf",graph,"-f","rawvideo","-"],
            stdout=subprocess.PIPE) as proc:
        try:
            index=0
            while data:=proc.stdout.read(160*32):
                yield start+(index+.5)/rate,Image.frombytes("L",(160,32),data)
                index+=1
            if proc.wait():
                raise RuntimeError("Erro ao reler o HUD vertical")
        finally:
            if proc.poll() is None:
                proc.kill()


def results_frame(path,t):
    data=subprocess.check_output(["ffmpeg","-v","error","-nostdin","-ss",str(t),
        "-i",str(path),"-vf","scale=1080:1920,crop=1080:600:0:960",
        "-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=20)
    if len(data)==1080*600*3:
        return Image.frombytes("RGB",(1080,600),data)


def gold_text(im):
    r,g,b=im.split()
    mask=ImageChops.darker(ImageChops.subtract(r,b).point(lambda v:255 if v>45 else 0),
                           ImageChops.subtract(g,b).point(lambda v:255 if v>22 else 0))
    return ImageChops.darker(mask,r.point(lambda v:255 if v>135 else 0))


def score_kills(worker,im):
    # The local player's row is gold. Read the third numeric column, not eliminations.
    header=read(worker,enlarged(im.crop((310,80,1080,155)).convert("L"),2)).upper()
    if not re.search(r"ELIMINATIONS\s+KILLS\b",header):
        return
    row=read(worker,enlarged(gold_text(im.crop((0,160,1080,470))),2))
    values=re.findall(r"\b\d+\b",row)
    if len(values)==4:
        score,elims,kills,assists=map(int,values)
        if score>0 and 0<kills<=elims<=99 and kills+assists==elims:
            return kills


def closing_evidence(media,observations,worker_factory,check):
    from contextlib import closing
    candidates=[o["at"] for o in observations if o["at"]>=media["duration"]-45
                and "ELIMINATIONS" in o["text"].upper() and "ASSISTS" in o["text"].upper()]
    if not candidates:
        return
    with closing(worker_factory()) as worker:
        for t in reversed(candidates):
            check()
            im=results_frame(media["path"],t)
            total=score_kills(worker,im) if im else None
            if not total:
                continue
            other=results_frame(media["path"],t+.25)
            if other and score_kills(worker,other)==total:
                return total,t


def terminal_kill(media,observations,last,total,at,worker_factory,check):
    """Credit a delayed award only with a unique down, a medal and the final score."""
    import json
    from contextlib import closing
    if total!=last[1]+1:
        return
    recent=[o for o in observations if max(last[0]["at"],at-15)<o["at"]<at]
    down=sorted(o["at"] for o in recent if re.search(r"ENEMY DOWN",o["text"],re.I))
    if not down or down[-1]-down[0]>2 or any(re.search(
            r"SPECTATING|KILLCAM",o["text"],re.I) for o in recent):
        return
    with closing(worker_factory()) as worker:
        labels=[]
        for i in range(1,13):
            check()
            t=at-i*.25
            if t<=down[0]:
                break
            im=results_frame(media["path"],t)
            if not im:
                continue
            box=im.crop((710,154,1080,356))
            labels.extend([read(worker,enlarged(gold_text(box),3)),
                           read(worker,enlarged(box.convert("L"),3))])
            if (any("FEARLESS" in s.upper() for s in labels)
                    and any(re.search(r"\bKILL\b",s,re.I) for s in labels)):
                evidence=dict(ordinal=total,at=down[0],recovered=True,score_confirmed=True,
                              award=labels,score_at=at,gap=[],counter_match=False)
                return dict(kind="elimination",source="HUD ordinal",at=down[0],
                            confidence=.9,evidence=json.dumps(evidence),
                            award_until=min(media["duration"],at+1))


def recover_gaps(media,events,observations,worker_factory,check=lambda:None):
    """Only add missing ordinals seen on independent frames between known hits."""
    import json
    from contextlib import closing
    anchors=[]
    for e in sorted(events,key=lambda e:e["at"]):
        if e.get("source")!="HUD ordinal" or e.get("review") in ("rejected","unconfirmed"):
            continue
        hit=json.loads(e.get("evidence") or "{}")
        if hit.get("ordinal"):
            anchors.append((e,hit["ordinal"]))
    blocked={int(o["at"]) for o in observations if re.search(
        r"KILLCAM|SPECTATING|PRE.MATCH|WARM[ -]?UP|GAME STARTS IN",o["text"],re.I)}
    extra=[]
    if not anchors:
        return extra
    score=closing_evidence(media,observations,worker_factory,check)
    if score and score[0]>=anchors[-1][1]:
        tail=terminal_kill(media,observations,anchors[-1],*score,worker_factory,check)
        if tail:
            extra.append(tail)
        else:
            anchors.append((dict(at=score[1]),score[0]+1))
    if anchors[0][1]>1:
        warmup=max((o["at"]+1 for o in observations if o["at"]<anchors[0][0]["at"]
                    and re.search(r"WARM[ -]?UP|GAME STARTS IN|PRE.MATCH",o["text"],re.I)),default=0)
        anchors.insert(0,(dict(at=warmup),0))
    for (prev,n),(next_event,m) in zip(anchors,anchors[1:]):
        if m<=n+1 or next_event["at"]<=prev["at"]:
            continue
        tracker=Tracker()
        tracker.last=n or None
        with closing(worker_factory()) as worker, closing(gap_frames(
                media["path"],prev["at"],next_event["at"])) as frames:
            for t,box in frames:
                check()
                if int(t) in blocked:
                    tracker.hits.clear()
                    continue
                edge=ImageChops.subtract(box,ImageChops.offset(box,2,0))
                if sum(edge.histogram()[55:])<45:
                    continue
                text=read(worker,enlarged(box,4))
                match=re.search(r"\b(\d{1,2})\s*(ST|ND|RD|TH)\s*KILL\b",text.upper())
                if not match or not n<int(match[1])<m:
                    continue
                hit=tracker.observe(t,dict(raw=text,ordinal=int(match[1]),counter=None))
                if hit:
                    hit["recovered"]=True
                    extra.append(dict(at=hit["at"],kind="elimination",source="HUD ordinal",
                                      confidence=hit["confidence"],evidence=json.dumps(hit)))
                    if hit["ordinal"]==m-1:
                        break
        if not next_event.get("evidence") or tracker.last!=n or m!=n+2:
            continue
        # A simultaneous double can jump straight to the second number.
        badge=next((e for e in events if e["kind"]=="double_kill"
                    and e.get("review") not in ("rejected","unconfirmed")
                    and 0<=e["at"]-next_event["at"]<=8
                    and not any(next_event["at"]<a["at"]<=e["at"] for a,_ in anchors)),None)
        hit=json.loads(next_event["evidence"])
        if badge and hit.get("counter_match") and hit.get("gap")==[n+1]:
            next_event["double_until"]=min(media["duration"],badge["at"]+1.4)
            next_event["paired_ordinal"]=n+1
    return extra


def include_recovered(events,queue):
    """Combine the recording evidence with second-pass readings, once per card."""
    import json
    result=list(events)
    indexes={(e["at"],e["source"]):i for i,e in enumerate(result)
             if e.get("source")=="HUD ordinal"}
    for row in queue:
        if row.get("status")!="selected":
            continue
        for e in row["candidate"]["events"]:
            if e.get("source")!="HUD ordinal":
                continue
            key=e["at"],e["source"]
            if key in indexes:
                i=indexes[key]
                if e.get("paired_ordinal"):
                    result[i]=dict(result[i],paired_ordinal=e["paired_ordinal"])
            elif json.loads(e.get("evidence") or "{}").get("recovered"):
                indexes[key]=len(result)
                result.append(e)
    return result


def kill_summary(events):
    """Treat counter jumps as unlocated evidence, never individual combat events."""
    import json
    ordered = sorted(events,key=lambda e:e["at"])
    hits=[]
    for e in ordered:
        if e.get("source")!="HUD ordinal" or e.get("review") in ("rejected","unconfirmed"):
            continue
        try:
            hit=json.loads(e.get("evidence","{}"))
        except (ValueError,TypeError):
            continue
        if isinstance(hit,dict) and hit.get("ordinal"):
            hits.append(dict(hit,at=e["at"],paired=e.get("paired_ordinal")))
    inferred = []
    for prev,hit in zip(hits,hits[1:]):
        if hit.get("paired")==prev["ordinal"]+1 and hit["ordinal"]==prev["ordinal"]+2:
            inferred.append(hit["paired"])
            continue
        gap=burst_gap(prev,hit)
        if gap:
            inferred.extend(gap)
            continue
        if not (prev.get("counter_match") and hit.get("counter_match")):
            continue
        if hit["ordinal"] != prev["ordinal"]+2 or hit["gap"]!=[prev["ordinal"]+1]:
            continue
        if any(e["kind"]=="double_kill" and 0<=e["at"]-hit["at"]<=8
               and e.get("review")!="rejected" for e in ordered):
            inferred.extend(hit["gap"])
    summary=dict(direct=[h["ordinal"] for h in hits if not h.get("score_confirmed")],
                 inferred=inferred,total=len(hits)+len(inferred))
    score=[h["ordinal"] for h in hits if h.get("score_confirmed")]
    if score:
        summary["score"]=score
    return summary
