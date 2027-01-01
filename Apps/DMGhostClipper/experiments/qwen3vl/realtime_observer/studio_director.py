"""Evidence-based, offline editorial planning. All timestamps use source seconds."""
from dataclasses import dataclass
from statistics import median
import json
import math
import re

from clip_render import Project, Cut

UNSAFE = re.compile(r"KILLCAM|SPECTATING|PRE.MATCH|WARM[ -]?UP|GAME STARTS IN", re.I)
MEDALS = {"double_kill": 2, "triple_kill": 3, "quad_kill": 4}
CONTACT = re.compile(r"ENEMY (?:NEARB|DOWN)|ARMOR BREAK|INIMIGO (?:PERTO|ABATIDO)", re.I)


@dataclass
class Decision:
    start: float
    end: float
    kind: str
    score: float
    confidence: float
    context: dict
    evidence: list
    reason: str
    selected: bool = False
    rejected: str = ""


def phrases(words):
    """Keep simultaneous mic and game speech separate."""
    result = []
    for track in (2, 3):
        current = None
        for a,b,text,k in sorted(words):
            if k != track or b <= a or not text.strip():
                continue
            if (not current or a-current[1] > .48 or
                    (current[2].endswith((".", "!", "?")) and a-current[1] > .12)):
                current = [a,b,text,k]
                result.append(current)
            else:
                current[1] = max(current[1],b)
                current[2] += " "+text
    return sorted(result)


def protect(left, right, speech, duration):
    # Expanding one lane can intersect the other. Resolve both before cutting.
    while True:
        old = left,right
        for a,b,_,_ in speech:
            if a < left < b:
                left = max(0,a-.12)
            if a < right < b:
                right = min(duration,b+.18)
        if old == (left,right):
            return left,right


def choose(pool, seconds, fps):
    """Chronological clips. Optional exact-frame budget with dominated states removed."""
    ordered = sorted((x for x in pool if not x.rejected), key=lambda x:x.end)
    if not seconds:
        return ordered
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Duração inválida")
    budget = int(seconds*fps)
    states = {0:(0,())}
    for i,c in enumerate(ordered):
        size = round(c.end*fps)-round(c.start*fps)
        options = dict(states)
        for used,(score,ids) in states.items():
            n = used+size
            if n<=budget and options.get(n,(-1,()))[0] < score+c.score:
                options[n] = score+c.score, ids+(i,)
        states = {}
        highest = -1
        for size in sorted(options):
            if options[size][0] > highest:
                states[size] = options[size]
                highest = options[size][0]
    ids = max(states.values())[1]
    return [ordered[i] for i in ids]


def card(e):
    if (e.get("source")!="HUD ordinal" or e.get("kind")!="elimination"
            or e.get("review") in ("unconfirmed","rejected")):
        return None
    try:
        h = json.loads(e.get("evidence","{}"))
        if not isinstance(h,dict) or not isinstance(h.get("ordinal"),int) or h["ordinal"]<=0:
            return None
        if h.get("score_confirmed"):
            if not (h.get("award") and h.get("score_at") and e.get("award_until")):
                return None
        elif not (h.get("counter_match") or len({t for t,r in h.get("readings",[])
                                                 if r.get("ordinal")==h["ordinal"]}) >= 2):
            return None
        return h
    except (ValueError,TypeError,KeyError):
        return None


def plan(duration, observations, events, words, game, mic, *, fps=60, seconds=0, finale=None):
    """Plan a single match. game and mic are independent 100 ms RMS envelopes."""
    if not math.isfinite(duration) or duration<=0 or fps<=0:
        raise ValueError("Fonte inválida")
    obs = sorted(observations,key=lambda x:x["at"])
    speech = phrases(words)
    base = max(.001,median(game)) if game else .001
    motion = median(o.get("motion",0) for o in obs) if obs else 0
    markers = sorted(events,key=lambda e:e["at"])
    decisions, hits, seen = [], [], set()

    def rms(series,a,b):
        return max(series[max(0,int(a*10)):max(0,math.ceil(b*10))],default=0)

    def boundary(t):
        # Snap to a quiet local valley, without losing the lead or a sentence.
        t=max(0,min(duration,t))
        if not game:
            return t
        def penalty(i):
            return game[i]/base + 2.2*abs(t-i/10) + 2*rms(mic,i/10-.1,i/10+.1)
        return min(range(max(0,round(t*10)-3),min(len(game),round(t*10)+4)),
                   key=penalty,default=round(t*10))/10

    def add(a,b,kind,score,confidence,evidence,reason,context):
        a,b = protect(max(0,min(a,duration)),min(duration,max(0,b)),speech,duration)
        a = max(0,math.floor(a*fps)/fps)
        b = min(math.floor(duration*fps),math.ceil(b*fps))/fps
        if b<=a:
            return
        context.update(game_peak=round(rms(game,a,b),4),mic_peak=round(rms(mic,a,b),4),
                       speech=[s for s in speech if s[0]<b and s[1]>a])
        decisions.append(Decision(a,b,kind,round(score,2),confidence,context,evidence,reason))

    def reject(e,why):
        t = min(duration,max(0,e["at"]))
        decisions.append(Decision(max(0,t-.5),min(duration,t+.5),e["kind"],0,
                                  e.get("confidence",0),{"at":t},[e],why,rejected=why))

    eligible_badges = set()
    for index,e in enumerate(markers):
        t = e["at"]
        h = card(e)
        if not math.isfinite(t):
            raise ValueError("Evento sem tempo válido")
        if not 0<=t<duration or e.get("review") in ("rejected","unconfirmed"):
            reject(e,"Fora da partida ou rejeitado")
        elif any(UNSAFE.search(o["text"]) for o in obs if abs(o["at"]-t)<.75):
            reject(e,"Repetição, espectador ou aquecimento")
        elif h:
            if h["ordinal"] in seen:
                reject(e,"Ordinal repetido")
                continue
            hits.append((e,h))
            seen.add(h["ordinal"])
        elif e["kind"] in MEDALS or e["kind"]=="squad_wipe":
            eligible_badges.add(index)
        else:
            reject(e,"Sinal isolado sem prova HUD ou reação transcrita")

    groups = []
    for e,h in hits:
        if not groups or e["at"]-groups[-1][-1][0]["at"]>6:
            groups.append([])
        groups[-1].append((e,h))
    used = set()
    for i,group in enumerate(groups):
        first,last = group[0][0]["at"],group[-1][0]["at"]
        following = groups[i+1][0][0]["at"] if i+1<len(groups) else duration
        evidence = [e for e,h in group]
        nearby = [o for o in obs if first-8<=o["at"]<=last+6]
        contacts = [o["at"] for o in nearby if o["at"]<=first and CONTACT.search(o["text"])]
        # Sound and motion tune the lead only for a proven engagement.
        active = [o["at"] for o in nearby if first-5<=o["at"]<=first
                  and o.get("motion",0)>=motion and rms(game,o["at"],o["at"]+1)>base*1.6]
        lead = min([first-3.1]+[t-1.1 for t in contacts]+[t-1 for t in active])
        # A burst before a double or delayed award can precede the first
        # card by several seconds. Require sustained sound, not a single peak.
        burst = None
        if len(group)>1 or any(h.get("score_confirmed") for _,h in group):
            for j in range(max(0,math.ceil((first-7)*10)),int(first*10)):
                if sum(x>1.45*base for x in game[j:j+5])>=3:
                    burst = j/10
                    lead = min(lead,burst-.25)
                    break
        finish = max([last+2.2]+[e.get(k,0) for e in evidence for k in ("award_until","double_until")])
        badges = {}
        for j,e in enumerate(markers):
            kind = e["kind"]
            if j not in eligible_badges:
                continue
            if first-.5<=e["at"]<min(following-.5,last+6) and j not in used:
                if kind in MEDALS and len(group)+sum(bool(x.get("paired_ordinal")) for x in evidence)<MEDALS[kind]:
                    continue
                if not str(e["source"]).startswith(("OCR","HUD")):
                    continue
                badges[kind] = e
                used.add(j)
        if badges:
            finish=max(finish,max(e["at"] for e in badges.values())+1)
            evidence.extend(badges.values())
        for a,b,_,track in speech:
            if last-.4<=a<=last+(3 if track==2 else 1.5):
                finish=max(finish,b+.35)
        reaction=any(k==2 and last-.6<=a<=last+3 for a,b,_,k in speech)
        score=55+22*(len(group)-1)+12*len(badges)+9*reaction+min(8,len(active)*2)
        start = boundary(lead)
        if burst is not None:
            start=min(start,burst)
        # A nearby tactical warning is useful only before a confirmed encounter.
        cues=[s for s in speech if s[3]==3 and 0<=start-s[1]<=1.2
              and first-s[0]<=12 and re.search(r"\b(enemies|enemy|inimigos?|danger)\b",s[2],re.I)]
        if cues:
            start=max(0,cues[-1][0]-.18)
        add(start,max(boundary(finish),finish-.1,last+1),"combat",score,
            min(e.get("confidence",.7) for e,h in group),evidence,
            "Combate confirmado · "+", ".join([str(h["ordinal"]) for e,h in group]+list(badges)),
            dict(burst=burst,warnings=cues,ordinals=[h["ordinal"] for e,h in group],contact=contacts,activity=active,
                 reaction=reaction,first=first,last=last))

    for j,e in enumerate(markers):
        if j in used or e["kind"] not in (*MEDALS,"squad_wipe"):
            continue
        if any(d.rejected and d.evidence[0] is e for d in decisions):
            continue
        reject(e,"Medalha sem combate confirmado próximo")

    # A wipe can matter even if a teammate got the final kill. Require repeated
    # HUD evidence or supporting contact and a spoken player reaction.
    wipes=[]
    for o in obs:
        t=o["at"]
        if (not re.search(r"SQUAD\W+WIP|TEAM\W+WIP|EQUIPA ELIMINADA",o["text"],re.I)
                or UNSAFE.search(o["text"]) or not 0<=t<duration):
            continue
        if not wipes or t-wipes[-1][-1]["at"]>2:
            wipes.append([])
        wipes[-1].append(o)
    for group in wipes:
        t=group[0]["at"]
        if any(abs(e["at"]-t)<6 for e,h in hits):
            continue
        proof=[dict(at=o["at"],kind="squad_wipe",source="OCR",text=o["text"]) for o in group]
        if len(set(o["at"] for o in group))>=2:
            add(t-4.5,group[-1]["at"]+1.6,"squad_wipe",48,.75,proof,
                "Equipa eliminada · leituras repetidas, sem atribuir kill",{})
        else:
            reject(proof[0],"Wipe isolado sem segunda leitura")
    for o in obs:
        t=o["at"]
        if (not re.search(r"ENEMY DOWN|INIMIGO ABATIDO",o["text"],re.I)
                or any(abs(e["at"]-t)<8 for e,h in hits)
                or any(UNSAFE.search(x["text"]) for x in obs if abs(x["at"]-t)<=3)):
            continue
        support=[x for x in obs if abs(x["at"]-t)<=4 and re.search(
            r"ARMOR BREAK|SQUAD\W+WIP|PLACA PARTIDA",x["text"],re.I)]
        if (support and rms(game,t-2,t+1)>base*1.6
                and any(x.get("motion",0)>motion for x in obs if abs(x["at"]-t)<2)):
            add(t-3.5,t+2.5,"combat",37,.65,[o,*support],
                "Combate com abatimento corroborado · sem kill atribuída",{})

    for a,b,text,k in speech:
        if k!=2:
            continue
        kind = ("funny" if re.search(r"\b(ahah+|hahaha|lol|que piada|so funny)",text,re.I) else
                "unexpected" if re.search(r"no way|não acredito|que foi isto|what just happened|como assim",text,re.I)
                else "reaction")
        signal = dict(at=a,kind=kind,source="ASR mic",text=text,end=b,confidence=.55)
        peak = rms(mic,a,b)
        if (peak < .009 or b-a<.3 or (kind=="reaction" and not any(
                -1<=a-e["at"]<=4 for e,_ in hits)) or any(
                UNSAFE.search(o["text"]) for o in obs if a-1<=o["at"]<=b)):
            reject(signal,"Voz sem contexto editorial suficiente")
            continue
        add(a-1.4,b+.6,kind,30,.55,[signal],"Reação vocal possível · rever",dict(text=text))

    if finale and any(e.get("source")=="HUD final" and e.get("kind")=="victory"
                      for e in finale.events):
        add(finale.start,finale.end,"victory",120,.95,finale.events,"Vitória verificada",{})

    merged=[]
    for c in sorted((d for d in decisions if not d.rejected),key=lambda d:d.start):
        if merged and c.start<=merged[-1].end:
            prev=merged[-1]
            prev.end=max(prev.end,c.end)
            prev.score+=c.score
            prev.confidence=min(c.confidence,prev.confidence)
            prev.context.setdefault("related",[]).append(c.context)
            prev.evidence.extend(c.evidence)
            prev.reason+=" · "+c.reason
            c.rejected="Incluído na sequência anterior"
        else:
            merged.append(c)
    chosen=choose(merged,seconds,fps)
    for c in merged:
        c.selected=c in chosen
        if not c.selected:
            c.rejected="Não cabe no resumo sem cortar a ação"
    return sorted(decisions,key=lambda d:d.start)


def timeline(path, decisions, words, fps=60):
    cuts=[]
    for c in decisions:
        if not c.selected:
            continue
        if cuts and cuts[-1].end>c.start:
            raise ValueError("Sobreposição na montagem")
        kept=[(a,b,text,k) for a,b,text,k in words if c.start<=a<b<=c.end]
        cuts.append(Cut(str(path),c.end,c.start,fade=.08,style="Realce",
                        captions=[[a,b,text] for a,b,text,k in kept],
                        upper_words=[[a,text] for a,b,text,k in kept if k==3]))
    if not cuts:
        raise ValueError("Nenhuma sequência completa elegível. Revê o limite e as provas.")
    return Project(cuts,"9:16",fps,size=15,resolution="1080p")
