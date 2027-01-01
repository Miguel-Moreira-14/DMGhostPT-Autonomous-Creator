"""Persistent match requests. Only a positive decision can enqueue analysis."""
import re
import json
from pathlib import Path
from match_lifecycle import MatchLifecycleDetector, match_signal


def results_screen(text):
    """Match results can retain the network overlay during automatic requeue."""
    s=" ".join(text.upper().split())
    if re.search(r"KILLCAM|SPECTATING|SELECT CLASS|REDEPLOY",s):
        return False
    stats=(re.search(r"\b\d{1,3} KILLS\b",s) and "E/D RATIO" in s and
           "WINSTR" in s and ("DAMAGE" in s or "CONTRACT" in s))
    placement=(re.search(r"\b\d{1,3}(ST|ND|RD|TH) PLACE\b",s) and
               "SCOREBOARD" in s and re.search(r"MATCH SU[A-Z]{4,7}",s))
    progression=("DISMISS" in s and "WEAPON" in s and (
        ("LEVEL" in s and "NEXT UNLOCK" in s and "SKIP" in s) or
        ("TOP PERFORM" in s and ("SEARCHING FOR" in s or "CONNECTING" in s))))
    report=("AFTER ACTION REPORT" in s and re.search(r"PLACED \d{1,3}(?:ST|ND|RD|TH)",s)
            and ("SCOREBOARD" in s or "TOTAL XP" in s))
    return bool(stats or placement or progression or report)


def requeue_lobby(text):
    """The AAR control is available even when Find a Match is replaced by Cancel."""
    s=" ".join(text.upper().split())
    return bool(re.search(r"\bAAR SUM",s) and "CHALLENGE" in s and "COMPLETE" in s
                and ("WARZONE" in s or "XP BOOST" in s)
                and not re.search(r"SPECTATING|KILLCAM|PACKET (?:LOSS|TOSS)|SELECT CLASS",s))


def menu_context(text):
    """Only request the extra OCR pass on likely home screens."""
    return bool(re.search(r"\b(?:WARZ[O0]NE?|INVITE PLAYER|VIEW ALL FRIENDS|PLAYER LIST|XP BOOST|CHALLENGES|SQUAD.FIL|CAMOS)\b",text,re.I))


def incompatible_screen(text):
    return bool(re.search(
        r"SEARCHING|HING FOR A MATCH|CANCEL|LAUNCHING|MATCH START|SPECTATING|"
        r"KILLCAM|DEPLOYING|PACKET (?:LOSS|TOSS)|SELECT CLASS",text,re.I))


def idle_controls(text, controls):
    combined=(text+" "+controls).upper()
    if incompatible_screen(combined):
        return False
    # The play tile is independent from the rotating challenges and social list.
    compact=re.sub("[^A-Z0-9]","",controls.upper())
    if not re.search("F[I1]NDAMATC",compact):
        return False
    anchors=(r"WARZ[O0]NE?",r"INVITE PLAYER|VIEW ALL FRIENDS|PLAYER LIST|ONLINE",
             r"CHALLENGES|CAMOS|CALLING CAR",r"SQUAD.FIL|OPEN.AAR|AAR SUMMARY|MAP ROTAT",
             r"XP BOOST")
    return sum(bool(re.search(p,combined)) for p in anchors)>=2


def play_tile(im):
    from PIL import ImageOps
    area=im.crop((0,745,580,1050)).convert("L")
    return ImageOps.autocontrast(area).resize((1160,610))


class MatchWatch:
    def __init__(self):
        self.detector = MatchLifecycleDetector()
        self.start = None
        self.await_deployment = False
        self.end_hits = 0

    def observe(self, text, utc, controls=""):
        results=results_screen(text) or requeue_lobby(text+" "+controls)
        if not self.detector.in_match:
            if results or re.search(r"PLAY AGAIN|LEAVE MATCH|MATCH SUMMARY|AFTER ACTION REPORT|[0-9]+(?:ST|ND|RD|TH) PLACE",text,re.I):
                self.await_deployment=True
                self.detector=MatchLifecycleDetector()
                return
            if self.await_deployment:
                kind,signal=match_signal(text)
                if kind!="start" and not (kind=="active" and re.search(
                        r"CIRCLE|GAS IS MOVING|RESURGENCE COUNTDOWN|CONTRACT STARTED",signal or "",re.I)):
                    return
                self.await_deployment=False
        if self.detector.in_match and not results and incompatible_screen(text+" "+controls):
            self.end_hits = 0
            return
        if self.detector.in_match and (results or match_signal(text)[0] == "end" or idle_controls(text,controls)):
            self.end_hits += 1
            if self.end_hits < 2:
                return
            self.end_hits = 0
            change = self.detector.force_end("MATCH RESULTS" if results else "WARZONE MAIN MENU")
        else:
            self.end_hits = 0
            change = self.detector.observe(text)
        if change and change.event == "started":
            self.start = utc
            return "started", utc
        if change and change.event == "ended":
            self.await_deployment=True
            return "ended", self.start


def ended(lib, start, end):
    lib.change("insert or ignore into montages(id,started,ended,state) values(?,?,?,?)",
               f"match-{start:.3f}",start,end,"waiting")


def resolve(lib, now):
    waiting = lib.rows("select * from montages where state='waiting'")
    if not waiting:
        return
    files = []
    for row in lib.rows("select id,payload from items where type='MediaAsset'"):
        m = json.loads(row["payload"])
        if m["role"] != "game":
            continue
        try:
            st = Path(m["path"]).stat()
        except OSError:
            continue
        if abs(st.st_mtime-st.st_ctime-m["duration"]) <= 2:
            files.append((row["id"],m,st.st_ctime))
    for req in waiting:
        candidates = [(a,m,t) for a,m,t in files if req["started"]-45 <= t <= req["started"]+8
                      and req["ended"]-8 <= t+m["duration"] <= req["ended"]+45]
        vertical = [x for x in candidates if x[1]["height"]>x[1]["width"]]
        horizontal = [x for x in candidates if x not in vertical]
        if len(vertical)==1 and len(horizontal)<=1:
            asset,m,t = vertical[0]
            other = horizontal[0] if horizontal else None
            if other and (abs(other[2]-t)>2 or abs(other[1]["duration"]-m["duration"])>3):
                other = None
            if lib.rows("select 1 from montages where asset=?",asset):
                lib.change("update montages set state='linked' where id=?",req["id"])
                continue
            lib.change("""update or ignore montages set asset=?,partner=?,shift=?,state='pending'
                          where id=? and state='waiting'""",
                       asset,other[0] if other else None,other[2]-t if other else 0,req["id"])
        elif len(vertical)>1 or (now-req["ended"]>120 and not lib.rows(
                "select 1 from jobs where kind='import' and status in ('pending','running') limit 1")):
            lib.change("update montages set state='review' where id=?",req["id"])


def manual(lib, asset):
    if not lib.rows("select 1 from items where id=? and type='MediaAsset'",asset):
        raise ValueError("Seleciona a gravação original.")
    lib.change("insert or ignore into montages(id,asset,state) values(?,?,'later')",
               "manual-"+asset,asset)
    return lib.rows("select * from montages where asset=?",asset)[0]


def decide(lib, key, action, seconds=0):
    if action not in ("later","declined","queued"):
        raise ValueError("Decisão inválida")
    with lib.db:
        changed = lib.db.execute("""update montages set state=?,budget=? where id=?
            and asset is not null and state in ('pending','later','declined')""",
            (action,0,key)).rowcount
        if changed and action=="queued":
            asset = lib.db.execute("select asset from montages where id=?",(key,)).fetchone()[0]
            lib.db.execute("""insert into jobs(id,kind,arg) values(?,'analyse',?)
                on conflict(id) do update set status='pending',kind='analyse',arg=excluded.arg,
                ready=0,cancel=0,retries=0,error='',checkpoint=0""",(asset,json.dumps(asset)))
    return changed
