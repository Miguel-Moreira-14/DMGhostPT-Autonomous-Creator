"""Persistent match requests. Only a positive decision can enqueue analysis."""
import time
import json
from pathlib import Path
from match_lifecycle import MatchLifecycleDetector, match_signal


class MatchWatch:
    def __init__(self):
        self.detector = MatchLifecycleDetector()
        self.start = None
        self.end_hits = 0

    def observe(self, text, utc):
        if self.detector.in_match and match_signal(text)[0] == "end":
            self.end_hits += 1
            if self.end_hits < 2:
                return
        else:
            self.end_hits = 0
        change = self.detector.observe(text)
        if change and change.event == "started":
            self.start = utc
            return "started", utc
        if change and change.event == "ended":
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
        elif now-req["ended"]>120 or len(vertical)>1:
            lib.change("update montages set state='review' where id=?",req["id"])


def manual(lib, asset):
    if not lib.rows("select 1 from items where id=? and type='MediaAsset'",asset):
        raise ValueError("Seleciona a gravação original.")
    lib.change("insert or ignore into montages(id,asset,state) values(?,?,'later')",
               "manual-"+asset,asset)
    return lib.rows("select * from montages where asset=?",asset)[0]


def decide(lib, key, action, seconds=60):
    if action not in ("later","declined","queued") or seconds not in (15,30,60,90):
        raise ValueError("Decisão inválida")
    with lib.db:
        changed = lib.db.execute("""update montages set state=?,budget=? where id=?
            and asset is not null and state in ('pending','later','declined')""",
            (action,seconds,key)).rowcount
        if changed and action=="queued":
            asset = lib.db.execute("select asset from montages where id=?",(key,)).fetchone()[0]
            lib.db.execute("""insert into jobs(id,kind,arg) values(?,'analyse',?)
                on conflict(id) do update set status='pending',kind='analyse',arg=excluded.arg,
                ready=0,cancel=0,retries=0,error='',checkpoint=0""",(asset,json.dumps(asset)))
    return changed
