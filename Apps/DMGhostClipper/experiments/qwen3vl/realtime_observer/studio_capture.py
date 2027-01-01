from studio_core import run, time, uuid, Path
from obs_ws import ObsWebSocket
from obs_credentials import read_obs_password
import subprocess, base64, json, statistics, io
from PIL import Image
from studio_hud import Tracker, inspect_hud, regions


COMBAT = {"elimination","double_kill","triple_kill","quad_kill","multi_kill","squad_wipe"}


def protect(text, decode=False):
    # DPAPI CurrentUser through the Windows PowerShell framework. Secret only on stdin.
    op = "Unprotect" if decode else "Protect"
    script = (
        "Add-Type -AssemblyName System.Security; $b=[Convert]::FromBase64String([Console]::ReadLine());[Convert]::ToBase64String([Security.Cryptography.ProtectedData]::"
        + op
        + "($b,$null,'CurrentUser'))"
    )
    raw = text if decode else base64.b64encode(text.encode()).decode()
    p = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        input=raw.encode(),
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=15,
    )
    if p.returncode or not p.stdout.strip():
        raise RuntimeError("DPAPI indisponível")
    return base64.b64decode(p.stdout).decode() if decode else p.stdout.decode().strip()


def saved_password(secret):
    if secret.exists():
        return protect(secret.read_text(), True)
    try:
        return read_obs_password() or ""
    except OSError:
        return ""


def expire_requests(lib,now):
    # A stable Backtrack may be queued until the Aitum recording stops.
    lib.change(
        "update requests set status='expired' where status in ('unknown','accepted') and at<? "
        "and not exists (select 1 from jobs where kind='import' and status in ('pending','running') "
        "and instr(jobs.arg,requests.token)>0)",now-300)


class Capture:
    def __init__(self, lib):
        self.lib = lib
        from studio_matches import MatchWatch
        self.watch = MatchWatch()
        self.activity = ()
        self.awaiting_files = {}
        self.moment_count = 0
        self.finished_at = None
        self.auto_record = False
        self.obs = None
        self.status = "A ligar"
        self.url = None
        self.recording = None
        self.worker = None
        self.last_request = 0
        self.tracker = Tracker()
        self.pending = []
        self.scene = None
        self.last_full = -10
        self.preview = None
        self.plan = "HUD pausado"
        self.last_signal = {}
        self.render_count = None
        self.render_time = 0
        self.scan_time = 0
        self.no_signal = False
        self.external_recording = None
        self.restart_at = 0
        self.archive_scan = None
        self.archive_time = 0
        self.owned = False

    def recording_stopped(self):
        # A manual stop must not leave the old clock and HUD tracker running.
        self.auto_record=False
        if self.watch.detector.in_match and self.watch.start is not None:
            self.watch.detector.force_end("RECORDING STOPPED")
            self.watch.end_hits=0
            self.finished_at=time.time()
            self.activity_event("Fim de jogo","ok")
            from studio_matches import ended
            ended(self.lib,self.watch.start,self.finished_at)

    def activity_event(self, label, tone="info"):
        self.activity = ((time.time(),label,tone),) + self.activity[:7]

    def check_replays(self):
        for token in tuple(self.awaiting_files):
            rows=self.lib.rows("select status from requests where token=?",token)
            if not rows:
                continue
            status=rows[0][0]
            if status=="verified":
                self.activity_event("Backtrack guardado","ok")
                del self.awaiting_files[token]
            elif status=="expired":
                self.activity_event("Ficheiro por confirmar","warn")
                del self.awaiting_files[token]

    def dashboard_state(self):
        return dict(start=self.watch.start,end=self.finished_at,events=self.activity,
                    moments=self.moment_count,signal=not self.no_signal,
                    plan=self.plan,checking=bool(self.watch.end_hits),
                    due=min((i["due"] for i in self.pending),default=None),
                    waiting=len(self.awaiting_files),updated=time.monotonic())

    def command(self, command, c):
        if not self.obs:
            raise ValueError("OBS indisponível · confirma Configurações → Senha OBS")
        if command == "diagnose":
            folder = Path(self.obs.get_record_directory())
            self.lib.log("OBS autenticado · " + self.status + " · " + str(folder))
            if folder.resolve() != Path(c["recordings"]).resolve():
                self.lib.log(
                    "A pasta de gravações difere da pasta do OBS. Confirma em Configurações.",
                    "warning",
                )
            version = self.obs.get_aitum_version()
            active = self.obs.get_aitum_status(*c["canvas"]).get("backtrack")
            self.lib.log(
                f"Aitum {version} · Backtrack {active} · pasta válida {bool(c['backtrack']) and Path(c['backtrack']).is_dir()}"
            )
            return
        if command == "backtrack":
            return self.backtrack(c)
        self.ensure_vertical(c)
        state = self.obs.get_aitum_status(*c["canvas"])
        active = state["recording"]
        if command=="StartRecord" and not active:
            if c.get("capture_mode")=="Backtrack":
                raise ValueError("Seleciona Gravação no painel")
            if state.get("backtrack"):
                self.obs.stop_aitum_backtrack(*c["canvas"])
            reply = self.obs.start_aitum_recording(*c["canvas"])
        elif command=="StopRecord" and active and self.owned:
            reply = self.obs.stop_aitum_recording(*c["canvas"])
        else:
            raise ValueError("Gravação já ativa ou não iniciada nesta sessão")
        if reply.get("success") is not True:
            raise ValueError("Aitum recusou a gravação")
        self.auto_record = False
        self.owned = command=="StartRecord"
        if command=="StopRecord":
            self.recording_stopped()
        self.lib.log("Aitum vertical · "+command)

    @staticmethod
    def ensure_vertical(c):
        if c["canvas"][0]>=c["canvas"][1]:
            raise ValueError("Configura um canvas vertical do Aitum")

    def snapshot(self,c):
        source = c["live_source"]
        self.preview = None
        rendered = self.obs.request("GetStats")["renderTotalFrames"]
        now = time.monotonic()
        if self.render_count != rendered:
            self.render_count,self.render_time = rendered,now
        elif now-self.render_time>1:
            raise ValueError("OBS sem novos fotogramas · deteção pausada")
        if not self.obs.request("GetSourceActive",{"sourceName":source}).get("videoActive"):
            raise ValueError("Fonte horizontal inativa")
        scene = self.obs.request("GetCurrentProgramScene")["currentProgramSceneName"]
        if not c.get("source_confirmed"):
            self.scene = None
        if self.scene is not None and self.scene != (scene,source):
            raise ValueError("Cena alterada · confirma novamente a fonte horizontal")
        self.scene = (scene,source)
        if source != scene:
            items = self.obs.request("GetSceneItemList",{"sceneName":scene})["sceneItems"]
            current = next((s for s in items if s["sourceName"]==source and s["sceneItemEnabled"]),None)
            if not current:
                raise ValueError("Fonte fora da cena horizontal")
            tr = current["sceneItemTransform"]
            if tr["sourceHeight"]<=0 or abs(tr["sourceWidth"]/tr["sourceHeight"]-16/9)>0.03:
                raise ValueError("Fonte não horizontal ou sem vídeo")
        frame = self.obs.get_source_screenshot(source,1920,1080,91)
        im = Image.open(io.BytesIO(frame))
        if abs(im.width/im.height-16/9)>0.03:
            raise ValueError("Fonte inválida · espera-se o jogo completo em 16:9")
        self.preview = frame
        return im.resize((1920,1080)),frame

    def replay_allowed(self,c):
        return (c.get("capture_mode","Backtrack")=="Backtrack"
                and not self.recording and not self.owned and not self.external_recording)

    def flush_pending(self,c,now):
        if not self.replay_allowed(c):
            for item in self.pending:
                item["status"]="Momento marcado · sem Backtrack"
                self.log_candidate(item)
            self.pending.clear()
            self._fight_save=None
            return
        # Aitum can acknowledge a second save while the first is still writing
        # and produce only one file. Share a replay, never the kill evidence.
        ordered = sorted(self.pending, key=lambda x: x["due"])
        if not ordered or ordered[0]["due"] > now:
            return
        due = [x for x in ordered if x["due"] <= now]
        # Allow a second HUD reading to arrive before committing a lone kill.
        if (len(ordered)==1 and due[0].get("hit") and not self.finished_at
                and now < min(due[0]["due"]+3, due[0]["at"]+due[0]["buffer"]-10)):
            return
        if len(due) < len(ordered):
            following = ordered[len(due)]["due"]
            # Keep two seconds for keyframe rounding, plus one polling interval.
            # For a known fight keep at least seven seconds before the first
            # kill. Never wait beyond the safe replay window or for manual saves.
            group = due + [ordered[len(due)]]
            if (all(x.get("kind") in COMBAT for x in group)
                    and following <= ordered[0]["due"] + 13
                    and all(following + 2.5 <= min(x["at"]-7, x["start"]+10) + x["buffer"]
                            for x in due)):
                return
            if (following <= ordered[0]["due"] + 3
                    and all(following + 2.5 <= x["start"] + x["buffer"] for x in due)):
                return
        token = None
        recent = getattr(self, "_fight_save", None)
        for item in due:
            self.pending.remove(item)
            # A full pre-roll may have expired while the kill itself is still buffered.
            if now-item.get("at",item["start"])>=item["buffer"]:
                item["status"]="perdido por buffer"
            else:
                try:
                    if now-item["start"]>item["buffer"]:
                        item["review"]=True
                        item["short_preroll"]=True
                    # A late medal is supporting evidence, not another kill.
                    badge = item.get("kind") in COMBAT and not item.get("hit")
                    if badge and recent and 0 <= item["at"]-recent[0] <= 16:
                        item["token"] = recent[1]
                        item["support_only"] = True
                    else:
                        if token is None:
                            token = self.backtrack(c)
                        item["token"] = token
                        item["saved_at"] = now
                        if item.get("kind") in COMBAT:
                            self._fight_save = (item["at"], token)
                    item["status"]="pedido enviado · verificar ficheiro"
                except Exception as exc:
                    item["status"]="sem gravação · Aitum indisponível · "+str(exc)
            if not item.get("token"):
                self.activity_event("Backtrack não guardado","warn")
            self.log_candidate(item)
            ai = self.lib.settings()["IA"]
            if ai["multimodal"] or ai["vision"]:
                self.lib.enqueue("review-"+item["id"],"live_review",item["id"])

    def log_candidate(self,item):
        self.lib.log(item["status"]+" · "+item["kind"])
        self.lib.change("insert or replace into items(id,asset,type,v,payload) values(?,?,?,?,?)",
            item["id"],"live","LiveCandidate",1,json.dumps(item))

    def live(self,c):
        from studio_ai import WindowsOCR, signals, Observation, extract_ocr_text, build_ocr_request
        now = time.monotonic()
        self.flush_pending(c,now)
        if not self.obs or not c["live_source"]:
            self.scene = None
            self.preview = None
            self.plan = "HUD pausado · falta fonte ou OBS"
            return
        im,frame = self.snapshot(c)
        if not c.get("source_confirmed"):
            self.plan = "Confirma a pré-visualização horizontal"
            return
        if self.no_signal and now-self.last_full<1:
            return
        self.plan = "HUD horizontal ativo"
        if not self.worker:
            self.worker = WindowsOCR(self.lib.settings()["IA"]["ocr"] or "en-US")
        kinds = []
        if now-self.last_full>=1:
            self.last_full=now
            text=extract_ocr_text(self.worker.request(build_ocr_request(frame), timeout=5))
            self.no_signal = "NOSIGNAL" in "".join(text.upper().split())
            if self.no_signal:
                self.watch.end_hits=0
                self.plan = "Elgato sem sinal · deteção pausada"
                self.tracker = Tracker()
                return
            from studio_matches import menu_context,play_tile,incompatible_screen
            controls=""
            if self.watch.detector.in_match and menu_context(text) and not incompatible_screen(text):
                from studio_hud import read
                controls=read(self.worker,play_tile(im))
            transition = self.watch.observe(text,time.time(),controls)
            if transition:
                event, start = transition
                if event == "started":
                    self.finished_at = None
                    self.moment_count = 0
                    self.tracker=Tracker()
                    self.last_signal.clear()
                    self._fight_save = None
                    self.activity_event("Jogo iniciado","ok")
                if event == "started" and c.get("capture_mode")!="Backtrack" and not self.recording:
                    self.command("StartRecord",c)
                    self.auto_record = True
                elif event == "ended":
                    from studio_matches import ended
                    self.finished_at=time.time()
                    self.activity_event("Fim de jogo","ok")
                    if c.get("capture_mode")!="Backtrack" or self.recording:
                        ended(self.lib,start,self.finished_at)
                    if self.owned and self.auto_record:
                        for item in self.pending:
                            item.update(due=time.monotonic(),review=True)
                        self.flush_pending(c,time.monotonic())
                        self.command("StopRecord",c)
                    self.auto_record = False
            self.blocked = any(x in text.upper() for x in ("KILLCAM","SPECTATING","ENEMY VICTORY","LOBBY","WARM UP"))
            if "LOBBY" in text.upper() or "ENEMY VICTORY" in text.upper():
                self.tracker=Tracker()
            kinds = [k for k in signals(Observation(0,text,0,0,50))
                     if k in ("double_kill","triple_kill","quad_kill","multi_kill","squad_wipe","victory")]
        if getattr(self,"blocked",True):
            self.plan = "HUD · menu ou repetição"
            return
        r = inspect_hud(self.worker,*regions(im))
        hit = self.tracker.observe(now,r) if r else None
        if hit:
            kinds.insert(0,"elimination")
        if not kinds:
            return
        key = kinds[0]
        if not hit and now-self.last_signal.get(key,-100)<8:
            return
        self.last_signal[key]=now
        offsets = c.get("sync_samples",[])
        offset = statistics.median(offsets) if offsets else None
        review = len(offsets)<2 or max(offsets)-min(offsets)>0.5
        margin = 2 if review else 0
        before,after = c.get("event_margins",{}).get(key,[c["before_seconds"],c["after_seconds"]])
        uid = uuid.uuid4().hex
        proof = self.lib.home/"evidence"/"live"/(uid+".jpg")
        proof.parent.mkdir(parents=True,exist_ok=True)
        proof.write_bytes(frame)
        t = hit["at"] if hit else now
        item = dict(id=uid,kind=key,at=t,utc=time.time(),start=t-before-margin+(offset or 0),
            due=now+after+margin+(offset or 0),offset=offset,review=review,buffer=c["buffer_seconds"],
            evidence=str(proof),hit=hit,status="aguarda Backtrack",
            mode=c.get("mode"), source=c["live_source"], canvas=c["canvas"],
            margins=[before,after],ordinals=[h["ordinal"] for h in self.tracker.confirmed],
            timeline_end=now, sync_samples=list(offsets))
        latest=t+max(0,c["buffer_seconds"]-2)
        if item["due"]>latest:
            item.update(due=latest,review=True)
        if self.replay_allowed(c):
            self.pending.append(item)
        else:
            item["status"]="Momento marcado · sem Backtrack"
        self.log_candidate(item)
        self.moment_count+=1
        if hit and hit.get("inferred"):
            self.activity_event(f"Baixa {hit['inferred'][0]} inferida · mesma sequência","moment")
        name={"elimination":"Eliminação","double_kill":"Baixa dupla","triple_kill":"Baixa tripla",
              "quad_kill":"Baixa quádrupla","multi_kill":"Várias baixas","squad_wipe":"Equipa eliminada",
              "victory":"Vitória"}.get(key,"Momento")
        self.activity_event(name+" · detetado" if name=="Momento" else name,"moment")
        self.flush_pending(c,time.monotonic())

    def close(self):
        self.owned = False
        for item in self.pending:
            item["status"]="sem gravação · sessão interrompida"
            self.log_candidate(item)
        self.pending.clear()
        self.preview = None
        if self.worker:
            self.worker.close()
            self.worker = None
        if self.obs:
            self.obs.close()
        self.obs = None

    def poll(self, c):
        try:
            secret = self.lib.home / "data/obs.dpapi"
            key = (c["obs"], secret.stat().st_mtime_ns if secret.exists() else None)
            if self.obs is None or self.url != key:
                self.close()
                self.url = key
                self.obs = ObsWebSocket(
                    c["obs"],
                    saved_password(secret),
                    timeout=3,
                )
                self.obs.connect()
            try:
                s = self.obs.get_aitum_status(*c["canvas"])
                if self.owned and self.recording is True and s["recording"] is False:
                    self.recording_stopped()
                self.recording = s["recording"]
                self.external_recording = (self.obs.request("GetRecordStatus")["outputActive"] is not False
                    if c.get("capture_mode")=="Backtrack" else False)
                want = c.get("capture_mode")=="Backtrack" and not self.recording and not self.external_recording
                if not want:
                    self.flush_pending(dict(c,capture_mode="Gravação"),time.monotonic())
                # Aitum can couple its internal buffer to the recording. Only
                # reconcile it when idle. Saves remain gated in backtrack().
                if (self.recording is False and not self.external_recording
                        and bool(s.get("backtrack")) != want and time.monotonic()>=self.restart_at):
                    self.restart_at=time.monotonic()+3
                    toggle=self.obs.start_aitum_backtrack if want else self.obs.stop_aitum_backtrack
                    toggle(*c["canvas"])
                if not self.recording:
                    self.owned = False
                self.status = "Aitum · " + ("a gravar" if self.recording else "Backtrack ativo" if want and s.get("backtrack") else "buffer inativo")
            except Exception:
                self.status = "Aitum indisponível"
                self.recording = None
                self.obs.request("GetVersion")
        except Exception as exc:
            self.close()
            self.recording = None
            self.status = "Offline · " + str(exc)[:110]
        if time.monotonic()-self.scan_time<2:
            return
        self.scan_time=time.monotonic()
        if self.awaiting_files:
            self.check_replays()
        if self.recording is False:
            from studio_matches import resolve
            resolve(self.lib,time.time())
        if self.recording is False:
            expire_requests(self.lib,time.time())
        folders = {c["backtrack"]} if c["backtrack"] else set()
        if not self.recording:
            folders.add(c["recordings"])
        for f in folders:
            if f:
                shared_active = (
                    self.recording
                    and Path(f).resolve() == Path(c["recordings"]).resolve()
                )
                self.lib.scan(f, c["stable_seconds"], backtracks_only=shared_active)

        if c.get("archive_root"):
            from studio_archive import dated_folders

            root = Path(c["archive_root"])
            now = time.monotonic()
            full = self.archive_scan != root or now - self.archive_time >= 60
            for folder, role in dated_folders(root, full=full):
                if role == "game" and self.recording:
                    continue
                self.lib.scan(folder, c["stable_seconds"], kind=role)
            if full:
                self.archive_scan, self.archive_time = root, now

    def backtrack(self, c):
        self.ensure_vertical(c)
        if not self.obs or not Path(c["backtrack"]).is_dir() or not c["backtrack"]:
            raise ValueError("Verifica OBS e a pasta Backtrack")
        if not self.replay_allowed(c):
            raise ValueError("Backtrack desativado durante a gravação")
        state=self.obs.get_aitum_status(*c["canvas"])
        if state.get("recording") is not False or self.obs.request("GetRecordStatus").get("outputActive") is not False:
            raise ValueError("Gravação ativa ou estado desconhecido")
        if not state.get("backtrack"):
            raise ValueError("Backtrack inativo")
        from datetime import datetime
        token = datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f_Backtrack")
        self.lib.change(
            "insert into requests values(?,?,'unknown','')", token, time.time()
        )
        name = token
        if (
            c.get("archive_root")
            and Path(c["backtrack"]).resolve() == Path(c["archive_root"]).resolve()
        ):
            name = "%CCYY-%MM-%DD/" + token
        response = self.obs.save_aitum_backtrack(*c["canvas"], name)
        status = "accepted" if response.get("success") is True else "rejected"
        self.lib.change("update requests set status=? where token=?", status, token)
        self.lib.log(token + " · " + status)
        if status=="rejected":
            raise ValueError("Backtrack recusado")
        self.awaiting_files[token]=time.time()
        if status=="accepted":
            self.activity_event("Backtrack pedido")
        else:
            self.activity_event("Pedido por confirmar","warn")
        return token
