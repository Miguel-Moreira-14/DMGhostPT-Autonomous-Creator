"""Local editing decisions after HUD detection. Never creates combat events."""
from statistics import median
from studio_core import HighlightCandidate


def editorial(picks, events, observations, matches, duration, config):
    hits = sorted((e for e in events if e.get("source") == "HUD ordinal"
                   and e.get("review") not in ("rejected", "unconfirmed")), key=lambda e: e["at"])
    if not hits:
        return picks
    length = config["duration"]
    lead, tail = config.get("event_margins", {}).get(
        "elimination", (length * config.get("lead_fraction", .6), None))
    if tail is not None:
        length = lead + tail
    groups = []
    for hit in hits:
        t = hit["at"]
        bounds = next(((m.start, m.end) for m in matches if m.start <= t < m.end),
                      (0, duration))
        if (not groups or bounds != groups[-1][0]
                or t - groups[-1][1][0]["at"] > length * .67):
            groups.append((bounds, []))
        groups[-1][1].append(hit)

    samples = [(o["at"], o.get("sound", 0)) for o in observations]
    pool = []
    for i, ((lo, hi), group) in enumerate(groups):
        first, last = group[0]["at"], group[-1]["at"]
        if i:
            lo = max(lo, (groups[i-1][1][-1]["at"] + first) / 2)
        if i+1 < len(groups):
            hi = min(hi, (last + groups[i+1][1][0]["at"]) / 2)
        post = min(length * .2, 5)
        # Leave time to read a delayed double/triple confirmation.
        banner = max((e["at"] for e in events if e["kind"] in ("double_kill", "triple_kill")
                      and last <= e["at"] <= last+6 and e.get("review") not in ("rejected", "unconfirmed")), default=last)
        finish = (last+tail if tail is not None else
                  min(first + .85*length, max(last+post, banner+2)))
        finish = min(first+length, finish)
        start = max(lo, min(hi-length, max(first-lead, finish-length)))
        end = min(hi, start + length)
        if end-start < .1:
            continue
        related = [p for p in picks if any(first-2 <= e["at"] <= last+6 for e in p.events)]
        extras = [e for p in related for e in p.events
                  if start <= e["at"] < end and e.get("source") != "HUD ordinal"]
        unique = {(e["kind"], e["at"]): e for e in extras}
        score = max((p.score for p in related), default=60) + 10*(len(group)-1)
        nearby = [v for t,v in samples if first-20 <= t < first-2]
        peak = max((v for t,v in samples if first-2 <= t <= last+3), default=0)
        audio = min(4, peak / max(.01, median(nearby))) if nearby else 0
        reason = f'{len(group)} HUD · {first:.1f}s · pico de áudio {audio:.1f}×'
        from studio_hud import kill_summary
        if len(group)>1 and all(e.get("evidence") for e in group):
            inferred=kill_summary(group)["inferred"]
            if inferred:
                reason+=f" · inferidas {inferred}"
                score+=10*len(inferred)
        pool.append((HighlightCandidate(start, end, score, reason,
                                        group + list(unique.values())), audio))
    chosen = []
    while pool:
        def priority(pair):
            p, audio = pair
            distance = min((abs(p.start-q.start) for q in chosen), default=duration)
            return p.score, min(distance, 2*length), audio, -p.start
        best = max(pool, key=priority)
        chosen.append(best[0])
        pool.remove(best)
    if not chosen:
        return picks
    for p in picks:
        if all(p.end <= q.start or p.start >= q.end for q in chosen):
            chosen.append(p)
    return chosen


def native_moments(media, live, config):
    """Match an Aitum replay by its unique token, or a recording by its capture clock."""
    from pathlib import Path
    path = Path(media["path"])
    duration = media["duration"]
    if media["height"] <= media["width"]:
        return []
    if media["role"] == "backtrack":
        shared = [x for x in live if x.get("token")==path.stem and not x.get("support_only")]
        if not shared:
            return []
        saved = max(x.get("saved_at",x["due"]) for x in shared)
        events = [dict(kind=x["kind"],at=max(0,duration-max(0,saved-x["at"])),
                       source="Aitum",evidence="{}") for x in sorted(shared,key=lambda x:x["at"])]
        start = 0 if any(x.get("review",True) for x in shared) else max(
            0,duration-saved+min(x["start"] for x in shared))
        return [HighlightCandidate(start,duration,100,"Backtrack Aitum",events)]
    st = path.stat()
    if abs(st.st_mtime-st.st_ctime-duration)>2:
        return []
    import json
    from studio_hud import burst_gap
    events = []
    previous=None
    for item in sorted(live,key=lambda x:x.get("utc",0)):
        if item.get("review")=="rejected" or not item.get("hit") or item.get("canvas") != [media["width"],media["height"]]:
            continue
        t = item["utc"] - st.st_ctime - (item["timeline_end"]-item["at"]) + (item.get("offset") or 0)
        if 0 <= t < duration:
            hit=dict(item["hit"],at=t)
            hit["inferred"]=burst_gap(previous,hit)
            previous=hit
            events.append(dict(at=t,kind="elimination",source="HUD ordinal",evidence=json.dumps(hit),
                               confidence=float(item["hit"].get("confidence",.8))))
    return editorial([],events,[],[],duration,config)


def combat_cuts(picks, observations, matches=(), duration=None):
    """Keep only fights anchored to confirmed kills."""
    import re
    result=[]
    for pick in picks:
        hits=[e for e in pick.events if e.get("source")=="HUD ordinal"
              and e.get("kind")=="elimination" and pick.start<=e["at"]<pick.end
              and e.get("review") not in ("rejected","unconfirmed")]
        if not hits:
            continue
        first=min(e["at"] for e in hits)
        last=max(e["at"] for e in hits)
        # Extend the old lead by two seconds, even for long bursts near
        # the edge of a candidate. Never cross a match boundary.
        floor=next((m.start for m in matches if m.start<=first<m.end),0)
        start=max(floor,max(pick.start,first-4.5)-2.0)
        end=min(pick.end,last+1.6)
        ceiling=next((m.end for m in matches if m.start<=last<m.end),float("inf"))
        if duration is not None:
            ceiling=min(ceiling,duration)
            end=max(end,last+3.5)
        end=min(ceiling,max(end,max(max(e.get("double_until",0),e.get("award_until",0)) for e in hits)))
        if first-start<.5 or end-last<.35:
            continue
        text=" ".join(o["text"].upper() for o in observations if start<=o["at"]<end)
        if re.search(r"GAME STARTS IN|WARM[ -]?UP|PRE.MATCH|SPECTATING|KILLCAM",text):
            continue
        bonus=sum(value for pattern,value in (
            (r"HEADSHOT|KNIFE ELIM",24),(r"SQUAD WIP|TEAM WIP",22),
            (r"ENEMY DOWN|DOWNED",14),(r"ELIMINAT",8))
            if re.search(pattern,text))
        result.append(HighlightCandidate(start,end,pick.score+bonus,pick.reason,
            [e for e in pick.events if start<=e["at"]<end]))
    return result


def montage_order(picks, budget=None):
    """Keep every validated interval, including requests from older versions."""
    result = []
    for p in sorted(picks, key=lambda x: x.start):
        if p.end <= p.start:
            continue
        if not result or p.start > result[-1].end:
            result.append(p)
            continue
        prev = result[-1]
        events = list(prev.events)
        for event in p.events:
            if event not in events:
                events.append(event)
        result[-1] = HighlightCandidate(prev.start, max(prev.end,p.end),
            max(prev.score,p.score), prev.reason+" · "+p.reason, events)
    return result


def victory_cut(media, observations, events, budget):
    """Confirm the finale even when the vertical crop hides the V and Y."""
    import re, subprocess
    from clip_render import FLAGS
    duration=media["duration"]
    if media.get("role")=="backtrack":
        return None
    tail=[x for x in observations if duration-120<=x["at"]<duration]
    def safe(t):
        return not any(re.search(r"ENEMY\s+VICTORY|SPECTATING|KILLCAM|DERROTA|DEFEAT",o["text"],re.I)
                       for o in tail if t-4<=o["at"]<=t+5)
    times=[x["at"] for x in events if x["kind"]=="victory" and x["at"]>=duration-120
           and x.get("review") not in ("rejected","unconfirmed") and safe(x["at"])]
    if not times and media["height"]>media["width"]:
        wipes=[o["at"] for o in tail if re.search(r"SQUAD WIP|EQUIPA ELIMINADA",o["text"],re.I)
               and safe(o["at"]) and any(o["at"]<s["at"]<=o["at"]+8 and
               re.search(r"SCOREBOARD|CLASSIFICAÇÃO",s["text"],re.I) for s in tail)]
        if wipes:
            start=max(wipes)
            cmd=["ffmpeg","-v","error","-nostdin","-ss",str(start),"-i",media["path"],
                 "-t","5","-an","-vf","fps=8,scale=216:384","-pix_fmt","gray","-f","rawvideo","-"]
            try:
                raw=subprocess.check_output(cmd,timeout=30,creationflags=FLAGS,stderr=subprocess.PIPE)
            except (OSError,subprocess.SubprocessError):
                return None
            size=216*384
            # Vertical strokes of C, T, O and R separated by dark gutters.
            for i in range(len(raw)//size):
                frame=raw[i*size:(i+1)*size]
                def stroke(x):
                    return max(sum(frame[y*216+j]>195 for y in range(237,282,3))
                               for j in range(x-3,x+4))
                if (all(stroke(x)>=12 for x in (24,95,139,167,200))
                        and all(stroke(x)<=3 for x in (37,67,113,153,184))):
                    times.append(start+i/8)
            if len(times)<2:
                return None
    if not times or budget<4:
        return None
    at=min(times)
    end=min(duration,at+min(4,budget*.4))
    return HighlightCandidate(max(0,at-min(6,budget-(end-at))),end,1000,"Vitória",
                              [dict(kind="victory",at=at,source="HUD final",evidence="{}")])
