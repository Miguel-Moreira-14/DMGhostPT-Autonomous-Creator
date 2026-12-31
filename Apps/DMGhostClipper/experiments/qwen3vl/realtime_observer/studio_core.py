"""Versioned library, durable work queue and source discovery."""

from pathlib import Path
import sqlite3, json, hashlib, time, os, shutil, subprocess, uuid, math
from dataclasses import dataclass, asdict, field
from clip_render import probe, VIDEO, FLAGS

DEFAULTS = {
    "Configurações": dict(
        recordings=str(Path.home() / "Videos"),
        backtrack="",
        archive_root="",
        live_source="",
        source_confirmed=False,
        scan_since=0,
        buffer_seconds=30,
        before_seconds=15,
        after_seconds=4,
        sync_samples=[],
        mode="Resurgence",
        candidate_budget=60,
        lead_fraction=0.6,
        event_margins={},
        obs="ws://127.0.0.1:4455",
        capture_mode="Gravação",
        canvas=[1080, 1920],
        free_gb=20,
        stable_seconds=20,
        duration=30,
        limit=5,
        fps=30,
        resolution="1080p",
        encoder="cpu",
        budgets_gb=dict(recordings=250, exports=90, models=90, cache=40, data=10),
    ),
    "IA": dict(
        worker_python="",
        speech_dir="",
        mask_model="",
        ocr="en-US",
        interval=1,
        weights={},
        dedup_seconds=3,
        visual_threshold=0.55,
        adaptive_hud=True,
        context=4096,
        timeout=120,
        memory_mb=0,
        fallback=True,
        vision_backend="default",
        vision="",
        multimodal="",
        llm="",
        backend="ollama",
        speech="",
        analyse_voice=False,
        device="cpu",
        cloud_text_url="",
        allow_cloud_text=False,
    ),
    "Content DNA": dict(
        brand="DMGhostPT",
        hashtags=["#Warzone", "#DMGhostPT", "#Gaming"],
        languages=["en", "pt-PT"],
        style="auto",
        font="Segoe UI",
        color="Ciano",
        animation="Subir",
        logo="",
        zoom=1.1,
        look="Vivo",
        transition="Dissolver",
        music="",
        sfx="",
        intro="",
        outro="",
        voice="Português de Portugal · competitivo",
        fill=False,
        subtitles=True,
        cover_time=0.5,
    ),
}


@dataclass
class Contract:
    version = 1

    def __post_init__(self):
        for k, v in vars(self).items():
            if (
                v is None
                or isinstance(v, float)
                and not math.isfinite(v)
                or k in ("at", "start", "end", "duration")
                and v < 0
            ):
                raise ValueError(k)
        if hasattr(self, "end") and self.end <= self.start:
            raise ValueError("intervalo")
        if hasattr(self, "confidence") and not 0 <= self.confidence <= 1:
            raise ValueError("confiança")


@dataclass
class MediaAsset(Contract):
    path: str
    duration: float
    width: int
    height: int
    audio: int
    role: str = "game"
    source: str = ""
    clips: str = ""


@dataclass
class MatchSession(Contract):
    start: float
    end: float
    complete: bool


@dataclass
class Observation(Contract):
    at: float
    text: str
    motion: float
    sound: float
    focus: float


@dataclass
class CombatEvent(Contract):
    at: float
    kind: str
    evidence: str
    source: str
    confidence: float
    model: str = "Creator HUD"
    model_version: str = "2"
    reason: str = "Regra heurística de HUD"
    review: str = "pending"
    version = 2


@dataclass
class HighlightCandidate(Contract):
    start: float
    end: float
    score: float
    reason: str
    events: list


@dataclass
class EditProject(Contract):
    path: str
    candidate: str
    format: str
    sha256: str = ""
    dna: dict = field(default_factory=dict)
    version = 2


@dataclass
class RenderJob(Contract):
    project: str
    target: str


@dataclass
class PublishedPackage(Contract):
    path: str
    platforms: list
    metadata: dict
    qc: dict
    mode: str = "auto_prepare"


def dump(v):
    return json.dumps(v, ensure_ascii=False, allow_nan=False)


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(*args, timeout=3600):
    p = subprocess.run(
        list(map(str, args)), capture_output=True, creationflags=FLAGS, timeout=timeout
    )
    if p.returncode:
        raise RuntimeError(
            p.stderr.decode(errors="replace")[-800:] or str(p.returncode)
        )
    return p.stdout


def verify(path):
    run(
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-nostdin",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        path,
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-f",
        "null",
        "-",
        timeout=43200,
    )


def atomic(path, data):
    tmp = path.with_suffix(".tmp-" + uuid.uuid4().hex)
    tmp.write_text(data, "utf8")
    tmp.replace(path)


class Library:
    def __init__(self, home):
        self.home = Path(home).resolve()
        for sub in ("exports", "models", "cache", "data", "projects"):
            (self.home / sub).mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.home / "data/library.db", timeout=30)
        self.db.row_factory = sqlite3.Row
        schema = self.db.execute("pragma user_version").fetchone()[0]
        if schema > 2:
            raise RuntimeError("Esquema mais recente")
        if schema == 1:
            dest = sqlite3.connect(
                self.home / "data" / ("pre-v2-" + uuid.uuid4().hex + ".db")
            )
            try:
                self.db.backup(dest)
            finally:
                dest.close()
        self.db.executescript("""
        pragma journal_mode=WAL;
        create table if not exists montages(id text primary key,started real,ended real,
            asset text unique,partner text,shift real default 0,state text,budget int default 60,
            project text,stage text,notified int default 0);
        create table if not exists items(id text primary key,asset text,type text,v int,payload text,approved int default 0);
        create index if not exists byasset on items(asset,type);
        create table if not exists jobs(id text primary key,kind text,arg text,status text default 'pending',error text default '',checkpoint real default 0);
        create table if not exists files(path text primary key,size int,mtime int,since real,asset text);
        create table if not exists analysis_profiles(asset text primary key,profile text not null);
        create table if not exists config(name text primary key,value text);
        create table if not exists log(at real,level text,message text);
        create table if not exists requests(token text primary key,at real,status text,path text);
        create table if not exists reviews(source text primary key,payload text not null);
        """)
        if schema < 2:
            with self.db:
                self.db.execute("begin immediate")
                if self.db.execute("pragma user_version").fetchone()[0] < 2:
                    for col in (
                        "priority integer default 0",
                        "retries integer default 0",
                        "ready real default 0",
                        "cancel integer default 0",
                    ):
                        self.db.execute("alter table jobs add column " + col)
                    self.db.execute(
                        "create table job_history(job text, at real, status text, checkpoint real, error text)"
                    )
                    self.db.execute("create index job_trace on job_history(job)")
                    self.db.execute(
                        "create trigger job_state after update of status on jobs begin insert into job_history values(new.id,unixepoch(),new.status,new.checkpoint,new.error); end"
                    )
                    self.db.execute("pragma user_version=2")

    def rows(self, sql, *params):
        return self.db.execute(sql, params).fetchall()

    def change(self, sql, *params):
        with self.db:
            return self.db.execute(sql, params).rowcount

    def log(self, msg, level="info"):
        self.change("insert into log values(?,?,?)", time.time(), level, str(msg))

    def settings(self):
        c = {k: dict(v) for k, v in DEFAULTS.items()}
        for k, v in self.rows("select * from config"):
            c[k].update(json.loads(v))
        return c

    def profile(self, asset):
        current = self.settings()
        c = current["Configurações"]
        ai = dict(current["IA"], allow_cloud_text=False, cloud_text_url="")
        profile = {
            "IA": ai,
            "Content DNA": current["Content DNA"],
            "Configurações": {
                k: c[k] for k in ("fps", "duration", "resolution", "limit", "encoder", "mode", "event_margins", "candidate_budget", "lead_fraction")
            },
        }
        self.change(
            "insert or ignore into analysis_profiles values(?,?)", asset, dump(profile)
        )
        return json.loads(
            self.rows("select profile from analysis_profiles where asset=?", asset)[0][
                0
            ]
        )

    def configure(self, k, v):
        if set(v) != set(DEFAULTS[k]) or any(
            type(v[x]) != type(y)
            and not (type(y) in (float, int) and type(v[x]) in (float, int))
            for x, y in DEFAULTS[k].items()
        ):
            raise ValueError("Verifica os campos e tipos")
        if k == "Configurações":
            if v["archive_root"] and (
                not Path(v["archive_root"]).is_absolute()
                or Path(v["archive_root"]).parent == Path(v["archive_root"])
            ):
                raise ValueError("Seleciona uma pasta absoluta para o arquivo.")
            if (
                v["capture_mode"] not in ("Gravação","Backtrack")
                or v["duration"] not in (15, 30, 60, 90)
                or v["fps"] not in (24, 30, 60)
                or type(v["limit"]) != int
                or type(v["fps"]) != int
                or len(v["canvas"]) != 2
                or not all(type(x) == int and x > 0 for x in v["canvas"])
                or v["limit"] < 1
                or v["mode"] not in ("Resurgence","Battle Royale")
                or not 0 < v["lead_fraction"] < 1
                or type(v["candidate_budget"]) is not int or v["candidate_budget"] < 1
                or not 0 < v["buffer_seconds"] <= 3600
                or min(v["before_seconds"], v["after_seconds"]) < 0
                or any(type(x) not in (int,float) or not abs(x)<=60 for x in v["sync_samples"])
                or any(not isinstance(m,list) or len(m)!=2 or not all(type(x) in (float,int) and 0<=x<=3600 for x in m) or not sum(m) for m in v["event_margins"].values())
                or v["stable_seconds"] < 2
                or v["free_gb"] < 0
                or v["resolution"] not in ("720p", "1080p", "1440p", "4K")
                or v["encoder"] not in ("cpu", "amf")
            ):
                raise ValueError("Perfil inválido")
        if k == "Content DNA" and (
            not 1 <= v["zoom"] <= 3
            or not 0 <= v["cover_time"] <= 1
            or not v["brand"].strip()
            or v["languages"] not in (["en", "pt-PT"], ["pt-PT", "en"])
            or not v["style"].strip()
            or not v["hashtags"]
            or any(
                not isinstance(x, str)
                or not x.startswith("#")
                or len(x) < 2
                or not x[1:].isalnum()
                for x in v["hashtags"]
            )
        ):
            raise ValueError("Verifica a marca, o zoom e a posição da capa")
        if k == "IA" and (
            not 0.25 <= v["interval"] <= 10
            or v["backend"] not in ("ollama", "llama.cpp", "lmstudio")
            or v["vision_backend"] not in ("default", "ollama", "llama.cpp", "lmstudio")
            or not 1 <= v["timeout"] <= 1800
            or not 0 <= v["visual_threshold"] <= 1
            or not 0 <= v["dedup_seconds"] <= 60
            or type(v["context"]) != int
            or not 256 <= v["context"] <= 131072
            or type(v["memory_mb"]) != int
            or v["memory_mb"] < 0
            or any(type(n) != int or not 0 <= n <= 1000 for n in v["weights"].values())
            or v["device"] not in ("cpu", "gpu")
        ):
            raise ValueError("Modelo ou intervalo inválido")
        self.change("insert or replace into config values(?,?)", k, dump(v))

    def put(self, id, asset, obj):
        self.change(
            "insert or ignore into items(id,asset,type,v,payload) values(?,?,?,?,?)",
            id,
            asset,
            type(obj).__name__,
            obj.version,
            dump(asdict(obj)),
        )

    def get(self, id):
        return json.loads(self.rows("select payload from items where id=?", id)[0][0])

    def enqueue(self, id, kind, arg):
        self.change(
            "insert or ignore into jobs(id,kind,arg) values(?,?,?)", id, kind, dump(arg)
        )

    def recover(self):
        self.change(
            "update jobs set status=case when cancel then 'cancelled' else 'pending' end where status='running'"
        )

    def cancel(self, id):
        return self.change(
            """update jobs set cancel=1,status=case when status='pending' then 'cancelled' else status end
            where id=? and (status='pending' or (status='running' and kind='analyse'))""",
            id,
        )

    def retry(self, id):
        return self.change(
            "update jobs set status='pending',cancel=0,ready=0,retries=0,error='' where id=? and status in ('failed','cancelled')",
            id,
        )

    def prioritise(self, id):
        return self.change(
            "update jobs set priority=priority+1 where id=? and status='pending'", id
        )

    def checkpoint(self, id):
        if self.rows("select 1 from jobs where id=? and cancel=1", id):
            raise InterruptedError()

    def backup(self):
        tmp = self.home / "data" / (uuid.uuid4().hex + ".tmp")
        dest = sqlite3.connect(tmp)
        try:
            self.db.backup(dest)
        finally:
            dest.close()
        tmp.replace(self.home / "data/backup.db")

    def scan(self, folder, delay, now=None, kind=None, backtracks_only=False):
        now = now or time.time()
        since = self.settings()["Configurações"]["scan_since"]
        for p in Path(folder).iterdir():
            if (
                p.suffix.lower() not in VIDEO
                or p.is_symlink()
                or not p.is_file()
                or self.home in p.resolve().parents
            ):
                continue
            if backtracks_only:
                from studio_archive import classify

                if classify(p, None, self.settings()["Configurações"]) != "backtrack":
                    continue
            s = p.stat()
            if s.st_mtime < since:
                continue
            path = str(p.resolve())
            row = self.rows("select * from files where path=?", path)
            if not row or (row[0]["size"], row[0]["mtime"]) != (
                s.st_size,
                s.st_mtime_ns,
            ):
                self.change(
                    "insert or replace into files values(?,?,?,?,NULL)",
                    path,
                    s.st_size,
                    s.st_mtime_ns,
                    now,
                )
            elif not row[0]["asset"] and now - row[0]["since"] >= delay:
                self.enqueue(
                    f"{path}:{s.st_mtime_ns}:{s.st_size}",
                    "import",
                    [path, s.st_mtime_ns, s.st_size, kind],
                )

    def ingest(self, arg):
        path, mtime, size = arg[:3]
        p = Path(path)

        def unchanged():
            s = p.stat()
            if (s.st_mtime_ns, s.st_size) != (mtime, size):
                raise ValueError("Gravação alterada durante leitura")

        unchanged()
        asset = digest(p)
        w, h, d, a = probe(path)
        if not math.isfinite(d) or d < 0.2:
            raise ValueError("Duração inválida")
        if not self.rows("select 1 from items where id=?", asset):
            verify(path)
        unchanged()
        from studio_archive import locate, classify

        c = self.settings()["Configurações"]
        role = classify(p, arg[3] if len(arg) > 3 else None, c)
        clips = ""
        if c["archive_root"]:
            role, clips = locate(p, c["archive_root"], role)
            from studio_archive import daily_recording, game_paths, DAY
            if (role == "backtrack" and h > w and DAY.fullmatch(p.parent.name)
                    and p.parent.parent == Path(c["archive_root"]).resolve()
                    and daily_recording(p, d)):
                role = "game"
                target,folder=game_paths(p)
                unchanged()
                # Windows rename never replaces a conflicting destination.
                p.rename(target)
                try:
                    self.change("delete from files where path=? and mtime=?",path,mtime)
                except Exception:
                    target.rename(p)
                    raise
                path,p,clips=str(target),target,str(folder)
        media = MediaAsset(path, d, w, h, a, role, path, clips)
        self.put(asset, asset, media)
        if not Path(self.get(asset)["path"]).exists():
            self.change(
                "update items set payload=? where id=?", dump(asdict(media)), asset
            )
        if clips:
            self.change("insert or replace into files values(?,?,?,?,?)",
                        path,size,mtime,time.time(),asset)
        # Index only. Analysis is enqueued by studio_matches.decide.
        self.change(
            "update files set asset=? where path=? and mtime=?", asset, path, mtime
        )
        for token, at in self.rows(
            "select token,at from requests where status in ('accepted','unknown','expired')"
        ):
            if h > w and token == p.stem and mtime / 1e9 >= at - 2:
                self.change(
                    "update requests set status='verified',path=? where token=?",
                    path,
                    token,
                )
        return asset

    def step(self, handlers):
        rows = self.rows(
            "select * from jobs where status='pending' and ready<=? order by priority desc,rowid limit 1",
            time.time(),
        )
        if not rows:
            return False
        j = rows[0]
        id = j["id"]
        if (
            shutil.disk_usage(self.home).free
            < self.settings()["Configurações"]["free_gb"] * 1e9
        ):
            return False
        if not self.change(
            "update jobs set status='running' where id=? and status='pending'", id
        ):
            return False
        try:
            handlers[j["kind"]](json.loads(j["arg"]))
            self.change("update jobs set status='done',error='' where id=?", id)
            self.log(j["kind"] + " concluído · " + id)
        except InterruptedError:
            self.change(
                "update jobs set status=case when cancel then 'cancelled' else 'pending' end where id=?",
                id,
            )
            self.log("Pausa segura · " + id)
        except (
            TimeoutError,
            ConnectionError,
            subprocess.TimeoutExpired,
            PermissionError,
        ) as e:
            count = j["retries"]
            state = "pending" if count < 3 else "failed"
            self.change(
                "update jobs set status=case when cancel then 'cancelled' else ? end,retries=retries+1,ready=?,error=? where id=?",
                state,
                time.time() + 10 * 2**count,
                str(e),
                id,
            )
            self.log(str(e), "warning")
        except Exception as e:
            self.change(
                "update jobs set status='failed',error=? where id=?", str(e), id
            )
            self.log(str(e), "error")
        return True

    def review_event(self, id, state):
        if state not in ("accepted", "rejected", "pending"):
            raise ValueError(state)
        self.change(
            "update items set payload=json_set(payload,'$.review',?) where id=? and type='CombatEvent'",
            state,
            id,
        )

    def approve(self, id):
        package = self.get(id)
        folder = Path(package["path"]).parent
        files = package["qc"].get("files", {})
        if (
            not files
            or "cover.jpg" not in files
            or (folder / "package.json").read_bytes() != dump(package).encode()
            or set(files)
            != {"cover.jpg", *(x.name for x in folder.glob("captions*.srt"))}
            or any(digest(folder / name) != value for name, value in files.items())
            or package.get("mode") != "auto_prepare"
            or digest(package["path"]) != package["qc"]["sha256"]
        ):
            raise ValueError("Pacote inválido ou alterado")
        self.change(
            "update items set approved=1 where id=? and type='PublishedPackage'", id
        )
