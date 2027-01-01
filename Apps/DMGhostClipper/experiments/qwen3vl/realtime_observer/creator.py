"""DMGhostPT Autonomous Creator desktop entry point."""

import gc
import os, sys, threading, queue, traceback, winreg, msvcrt
from pathlib import Path

HOME = Path(
    os.getenv("DMG_HOME", Path(os.environ["LOCALAPPDATA"]) / "DMGhostPT/Library")
).resolve()
os.environ["DMG_HOME"] = str(HOME)
base = Path(__file__).resolve().parent
if (base / "vendor").exists():
    sys.path.insert(0, str(base / "vendor"))
import shutil

local = Path(os.environ["LOCALAPPDATA"])
if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
    for ff in (local / "Microsoft/WinGet/Packages").glob(
        "Gyan.FFmpeg_*/ffmpeg*/bin/ffmpeg.exe"
    ):
        if ff.with_name("ffprobe.exe").exists():
            os.environ["PATH"] = str(ff.parent) + os.pathsep + os.environ["PATH"]
            break
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox, filedialog
from studio_pipeline import *
from studio_capture import Capture, protect
from clip_editor import Editor

TITLE = "DMGhostPT Autonomous Creator"
import studio_ui as ui
from studio_ui import BG,PANEL,FG,MUTED
ACCENT=ui.RED
PAGES = {
    "Biblioteca": None,
    "Gravações": "MediaAsset",
    "Partidas": "MatchSession",
    "Eventos detetados": "CombatEvent",
    "Clips candidatos": "HighlightCandidate",
    "Editor": "EditProject",
    "Conteúdos prontos": "PublishedPackage",
    "Publicação": "PublishedPackage",
}
NAV = [
    "Dashboard",
    *list(PAGES)[:6],
    "Fila de processamento",
    *list(PAGES)[6:],
    "Content DNA",
    "IA",
    "Configurações",
    "Diagnóstico e logs",
]


def button(parent, label, fn, primary=False):
    b=ui.btn(parent,label,fn,primary)
    b.pack(side="left",padx=(0,5))
    return b


def label(parent, text, size=11, color=FG):
    w = tk.Label(
        parent,
        text=text,
        font=("Segoe UI", size, "bold"),
        fg=color,
        bg=parent["bg"],
        anchor="w",
    )
    w.pack(fill="x", pady=4)
    return w


def play_video(path):
    """Use the Windows file association and never hand a project to the shell."""
    from clip_render import media, VIDEO
    os.startfile(media(path,VIDEO))


def play_interval(path,start,end,cache):
    """An unexported suggestion has no standalone file. Cache only its short interval."""
    from clip_render import media,VIDEO
    src=Path(media(path,VIDEO))
    if not 0 <= start < end:
        raise ValueError("Intervalo inválido")
    st=src.stat()
    key=hashlib.sha256(dump([str(src),st.st_size,st.st_mtime_ns,start,end]).encode()).hexdigest()
    cache.mkdir(parents=True,exist_ok=True)
    target=cache/(key+".mp4")
    if not target.is_file():
        temp=cache/(uuid.uuid4().hex+".mp4")
        try:
            run("ffmpeg","-v","error","-nostdin","-ss",start,"-protocol_whitelist","file,pipe",
                "-i",src,"-t",end-start,"-map","0:v:0","-map","0:a:0?","-c","copy",temp)
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    play_video(target)


class App(tk.Tk):
    def __init__(self, home=HOME, live=True):
        super().__init__()
        self.title(TITLE)
        icon = base / "assets/DMGhostPT.ico"
        if icon.is_file():
            self.iconbitmap(default=str(icon))

        self.geometry(f"{min(1360,self.winfo_screenwidth()-30)}x{min(860,self.winfo_screenheight()-70)}")
        self.minsize(1020, 680)
        self.configure(bg=BG)
        self.lib = Library(home)
        self.lock = open(self.lib.home / "data/app.lock", "a+b")
        try:
            msvcrt.locking(self.lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("Já existe uma sessão aberta.")
        self.lib.backup()
        self.lib.recover()
        try:
            self.detect_models()
        except OSError as exc:
            self.lib.log("Pesquisa de modelos · " + str(exc), "warning")
        self.runtime()
        self.stop = threading.Event()
        self.commands = queue.Queue()
        from studio_preview import Preview
        self.player=Preview(self.lib.home,self.stop)
        self.preview_mode=self.lib.home/"data"/"preview-mode.txt"
        if self.preview_mode.is_file():
            saved=self.preview_mode.read_text().strip()
            if saved in ("0","15","30","60"):
                self.player.mode=int(saved)
        self.preview_frame = None
        self.match_state = {}
        self.status = "A iniciar"
        self.threads = []
        self.page = ""
        self.buttons = {}
        ui.sidebar(self,base)
        self.main = tk.Frame(self, bg=BG, padx=24, pady=15)
        self.main.pack(fill="both", expand=True)
        self.statusbar = label(self.main, "", 10, ACCENT)
        self.content = tk.Frame(self.main, bg=BG)
        self.content.pack(fill="both", expand=True)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Treeview",
            background=PANEL,
            fieldbackground=PANEL,
            foreground=FG,
            rowheight=32,
            borderwidth=0,
            font=("Segoe UI", 10),
        )
        style.configure(
            "Treeview.Heading", background=ui.CARD, foreground=FG, relief="flat"
        )
        style.map("Treeview", background=[("selected", "#6d192b")])
        style.configure("TCombobox",fieldbackground=BG,foreground=FG,arrowcolor=FG,background=ui.CARD,padding=7,bordercolor=ui.LINE)
        style.map("TCombobox",fieldbackground=[("readonly",BG)],foreground=[("readonly",FG)])
        style.configure("Vertical.TScrollbar",background=ui.LINE,troughcolor=BG,bordercolor=BG,arrowcolor=MUTED)
        self.show("Dashboard")
        self.protocol("WM_DELETE_WINDOW", self.close)
        # Tk interpreters and Variables must be finalized on their owning thread.
        # Cyclic references left by closed editors can otherwise be collected by OCR.
        self.restore_gc = gc.isenabled()
        gc.disable()
        if live:
            for fn in (self.observe, self.process,self.player.run):
                t = threading.Thread(target=fn, daemon=True)
                t.start()
                self.threads.append(t)
        self.timer = self.after(1500, self.tick)

    def show_source(self):
        import io
        from PIL import Image, ImageTk
        win = tk.Toplevel(self.main)
        win.title("Fonte horizontal · confirma minimapa, contador e HUD completo")
        panel = tk.Label(win)
        panel.pack()
        def refresh():
            if self.preview_frame:
                panel.image = ImageTk.PhotoImage(Image.open(io.BytesIO(self.preview_frame)).resize((960,540)))
                panel.configure(image=panel.image)
            else:
                panel.configure(image="",text="Sem imagem horizontal disponível")
            win.after(500,refresh)
        refresh()

    def detect_models(self):
        if self.lib.rows("select 1 from config where name=?", "IA"):
            return
        c = self.lib.settings()["IA"]
        for root in sorted((local / "DMGhostPT").glob("Clipper-*"), reverse=True):
            speech = root / "DMGhostClipper/models/faster-whisper-base"
            mask = root / "Editor/models/selfie_segmentation.onnx"
            worker = root / "Python/python.exe"
            if worker.exists() and (speech / "model.bin").exists():
                c.update(
                    worker_python=str(worker),
                    speech_dir=str(speech),
                    speech="faster-whisper-base",
                )
                if mask.exists():
                    c["mask_model"] = str(mask)
                self.lib.configure("IA", c)
                break

    def runtime(self):
        import clip_render, portrait_mask

        c = self.lib.settings()["IA"]
        py = Path(c["worker_python"] or sys.executable).with_name("python.exe")
        clip_render.PYTHON = portrait_mask.PYTHON = py
        clip_render.SPEECH_MODEL = Path(
            c["speech_dir"] or self.lib.home / "models/faster-whisper-base"
        )
        portrait_mask.MODEL = Path(
            c["mask_model"] or self.lib.home / "models/selfie_segmentation.onnx"
        )
        os.environ["DMG_MASK_MODEL"] = str(portrait_mask.MODEL)

    def report_callback_exception(self, cls, e, tb):
        self.lib.log("".join(traceback.format_exception(cls, e, tb)), "error")
        messagebox.showerror(TITLE, str(e), parent=self)

    def observe(self):
        l = Library(self.lib.home)
        cap = Capture(l)
        last = ""
        last_sources = -100
        backup = time.time()
        try:
            while not self.stop.is_set():
                try:
                    c = l.settings()["Configurações"]
                    cap.poll(c)
                    self.player.url=c["obs"]
                    self.player.source=c["live_source"]
                    self.recording,self.owned=cap.recording,cap.owned
                    if cap.obs and time.monotonic()-last_sources>5:
                        last_sources=time.monotonic()
                        try:
                            scene=cap.obs.request("GetCurrentProgramScene")["currentProgramSceneName"]
                            items=cap.obs.request("GetSceneItemList",{"sceneName":scene})["sceneItems"]
                            self.sources=[r["sourceName"] for r in items if r["sceneItemEnabled"]]+[scene]
                        except Exception:
                            self.sources=[]
                    self.buffer="Backtrack ativo" in cap.status
                    self.status = cap.status+" · "+cap.plan
                    if last != self.status:
                        l.log("OBS · " + self.status)
                        last = self.status
                    if not self.commands.empty():
                        action=self.commands.get()
                        self.notice=""
                        cap.command(action,c)
                        self.notice={"StartRecord":"Gravação pedida.","StopRecord":"Paragem pedida.","backtrack":"Backtrack pedido. Verifica a pasta de clips."}.get(action,"")
                    try:
                        cap.live(c)
                        self.player.ready=bool(cap.preview and not cap.no_signal and c["source_confirmed"])
                    finally:
                        self.preview_frame = cap.preview
                        self.match_state = cap.dashboard_state()
                    if time.time() - backup > 86400:
                        l.backup()
                        backup = time.time()
                except Exception as e:
                    self.player.ready=False
                    self.match_state = dict(cap.dashboard_state(),fault=True)
                    self.status = str(e)
                    self.notice = str(e)[:95]
                    if last != self.status:
                        l.log(last := self.status, "error")
                self.stop.wait(0.16 if c.get("live_source") and c.get("source_confirmed") else 2)
        finally:
            cap.close()
            l.db.close()

    def process(self):
        l = Library(self.lib.home)
        pipe = Pipeline(l, self.stop)
        try:
            while not self.stop.is_set():
                try:
                    if self.player.streaming or self.player.recording or self.recording or self.player.guard.limit<60:
                        self.stop.wait(1)
                        continue
                    if not l.step(pipe.handlers):
                        self.stop.wait(2)
                except Exception as exc:
                    l.log(str(exc), "error")
                    self.stop.wait(10)
        finally:
            l.db.close()

    def close(self):
        if getattr(self,"dirty_check",False) and self.form_changed() and not messagebox.askyesno(TITLE,"Fechar sem guardar as alterações?"):
            return
        self.dirty_check=False
        for w in self.winfo_children():
            if isinstance(w, Editor) and not w.close():
                return
        self.stop.set()
        if any(t.is_alive() for t in self.threads):
            self.statusbar.config(text="A concluir a etapa atual antes de sair…")
            self.after(500, self.close)
            return
        self.after_cancel(self.timer)
        self.lib.db.close()
        self.lock.close()
        self.destroy()
        gc.collect()
        if self.restore_gc:
            gc.enable()

    def tick(self):
        try:
            if not self.stop.is_set():
                self.refresh()
                ui.check_montages(self)
                gc.collect(1)
        finally:
            self.timer = self.after(2500, self.tick)

    def show(self, name):
        if self.page in DEFAULTS and getattr(self,"dirty_check",False) and self.form_changed():
            if not messagebox.askyesno(TITLE,"Há alterações por guardar. Queres sair sem as guardar?"):
                return
        self.dirty_check=False
        self.player.target=None
        self.page = name
        self.snapshot = None
        gc.collect()
        for w in self.content.winfo_children():
            w.destroy()
        ui.header(self,name)
        if name=="Dashboard":
            ui.dashboard(self)
            self.refresh()
            return
        if name in DEFAULTS:
            self.form(self.lib.settings()[name])
            return
        bar=tk.Frame(self.content,bg=BG)
        bar.pack(fill="x",pady=(0,12))
        if name in ("Gravações","Biblioteca"):
            button(bar,"Importar vídeo",self.import_media,True)
            button(bar,"Criar edição",self.create_montage)
        first=len(bar.winfo_children())
        if name in PAGES:
            if name!="Editor":
                button(bar,"Reproduzir",self.play_selected)
            button(bar, "Abrir no editor", self.editor)
            button(bar, "Abrir pasta", self.reveal)
        if name == "Eventos detetados":
            button(bar, "Contagem HUD", self.show_kills)
            for title, state in [("Confirmar", "accepted"), ("Rejeitar", "rejected")]:
                button(
                    bar,
                    title,
                    lambda s=state: (
                        self.lib.review_event(self.selected(), s),
                        self.refresh(),
                    ),
                )
        if name == "Publicação":
            button(bar, "Aprovar pacote", self.approve, True)
        if name == "Fila de processamento":
            button(bar, "Retomar", self.retry, True)
            button(
                bar,
                "Priorizar",
                lambda: (self.lib.prioritise(self.selected()), self.refresh()),
            )
            button(bar, "Cancelar", self.cancel_job)
        if name == "Diagnóstico e logs":
            button(bar, "Testar OBS e Aitum", lambda: self.commands.put("diagnose"))
            button(bar, "Backup", self.backup)
            button(bar, "Limpar cache antiga", self.clean)
            button(bar, "Medir armazenamento", self.usage)
        self.row_buttons=bar.winfo_children()[first:] if name!="Diagnóstico e logs" else []
        self.tree = ttk.Treeview(
            self.content,
            columns=("a", "b", "c"),
            show="headings",
            selectmode="browse",
            height=10,
        )
        for col, title, width in zip(
            "abc", ("Tipo / estado", "Origem", "Descrição"), (145, 190, 420)
        ):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, stretch=col == "c")
        scroll = ttk.Scrollbar(self.content, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.detail = tk.Text(
            self.content,
            height=3,
            bg=PANEL,
            fg=MUTED,
            font=("Segoe UI", 10),
            relief="flat",
            wrap="word",
        )
        self.detail.pack(side="bottom", fill="x", pady=10)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.empty=ui.empty_view(self)
        self.tree.bind("<<TreeviewSelect>>", self.details)
        if name in PAGES:
            def open_row(event):
                key=self.tree.identify_row(event.y)
                if key:
                    self.tree.selection_set(key)
                    self.play_selected()
            self.tree.bind("<Double-1>", open_row)
            self.tree.bind("<Return>",lambda e:self.play_selected())
        self.refresh()

    def refresh(self):
        l = self.lib
        c = l.settings()
        space = shutil.disk_usage(l.home).free / 1e9
        archive = c["Configurações"]["archive_root"]
        storage = ""
        if archive:
            try:
                storage = f" · {Path(archive).drive} {shutil.disk_usage(archive).free/1e9:.1f} GB"
            except OSError:
                storage = " · Arquivo indisponível"
        self.statusbar.config(text=("●  "+self.status[:75]+storage+
            ("    •    Fila suspensa por falta de espaço" if space<c["Configurações"]["free_gb"] else "")),
            fg=ui.GOLD if "pausad" in self.status.lower() or "offline" in self.status.lower() else MUTED)
        page=self.page
        if page in DEFAULTS:
            return
        if page=="Dashboard":
            ui.update_home(self,c["Configurações"])
            return
        data={}
        if page in PAGES:
            typ = PAGES[page]
            for r in l.rows(
                "select * from items where type=coalesce(?,type) and type not in ('Observation','SpeechCache') order by rowid desc",
                typ,
            ):
                obj = json.loads(r["payload"])
                a = r["type"]
                if a == "MediaAsset":
                    a = "Backtrack" if obj.get("role") == "backtrack" else "Gravação"
                if a == "PublishedPackage":
                    a = "Aprovado" if r["approved"] else "Em revisão"
                summary=ui.describe(obj,a)
                if r["type"]=="PublishedPackage":
                    qc=obj.get("qc",{})
                    w,h=qc.get("width"),qc.get("height")
                    if w and h and w*16==h*9:
                        summary=f"Vertical 9:16 · {w} × {h} · {summary}"
                if r["type"]=="MediaAsset":
                    requests=l.rows("select state,stage from montages where asset=?",r["id"])
                    if requests:
                        state,stage=requests[0]
                        summary={"later":"Mais tarde · Criar edição","pending":"Aguarda confirmação",
                                 "declined":"Recusada","ready":"Pronta para revisão"}.get(state,stage or "Na fila")
                data[r["id"]]=(ui.WORDS.get(a,a),Path(obj.get("path","")).name or ui.WORDS.get(obj.get("kind"),"Sessão"),
                               summary,dict(asset=r["asset"],**obj))
        elif page == "Fila de processamento":
            for r in l.rows("select * from jobs order by rowid desc"):
                data[r["id"]] = (
                    r["status"],
                    r["kind"],
                    r["error"] or (f'Analisados {r["checkpoint"]:.1f} segundos' if r["checkpoint"] else ui.WORDS.get(r["status"],r["status"])),
                    dict(
                        r,
                        history=[
                            dict(x)
                            for x in l.rows(
                                "select * from job_history where job=? order by rowid desc limit 10",
                                r["id"],
                            )
                        ],
                    ),
                )
        else:
            for r in l.rows("select * from requests order by at desc limit 10"):
                data[r["token"]] = (
                    r["status"],
                    "Backtrack",
                    r["path"] or r["token"],
                    dict(r),
                )
            for r in l.rows("select rowid,* from log order by rowid desc limit 120"):
                data[str(r["rowid"])] = (
                    r["level"],
                    time.strftime("%d/%m %H:%M:%S", time.localtime(r["at"])),
                    r["message"],
                    dict(r),
                )
        if self.snapshot == data:
            return
        for control in self.row_buttons:
            control.configure(state="normal" if data else "disabled")
        if data:
            self.empty.place_forget()
        else:
            self.empty.place(relx=.5,rely=.5,anchor="center")
            self.detail.delete("1.0","end")
        self.snapshot = data
        sel = self.tree.selection()
        pos = self.tree.yview()[0]
        self.tree.delete(*self.tree.get_children())
        for id, row in data.items():
            self.tree.insert("", "end", iid=id, values=[ui.WORDS.get(v,v) for v in row[:3]])
        self.tree.yview_moveto(pos)
        if sel and sel[0] in data:
            self.tree.selection_set(sel[0])
        elif data:
            self.tree.selection_set(next(iter(data)))

    def details(self, event):
        sel = self.tree.selection()
        if not sel:
            return
        self.detail.delete("1.0", "end")
        if not self.snapshot or sel[0] not in self.snapshot:
            return
        a,b,c,obj=self.snapshot[sel[0]]
        text=obj.get("path") or obj.get("message") or obj.get("error") or c
        self.detail.insert("end",str(text))

    def selected(self):
        if not self.tree.selection():
            raise ValueError("Seleciona uma linha.")
        return self.tree.selection()[0]

    def create_montage(self):
        from studio_matches import manual
        ui.montage_prompt(self,manual(self.lib,self.selected()))

    def show_kills(self):
        from studio_hud import kill_summary, eligible
        from tkinter import messagebox
        asset = self.snapshot[self.selected()][3]["asset"]
        def items(kind):
            return [json.loads(row[0]) for row in self.lib.rows(
                "select payload from items where type=? and asset=?",kind,asset)]
        events=eligible(items("CombatEvent"),items("Observation"))
        if not any(e.get("source")=="HUD ordinal" for e in events):
            from studio_editorial import native_moments
            media=self.lib.get(asset)
            live=[json.loads(r[0]) for r in self.lib.rows("select payload from items where type='LiveCandidate'")]
            picks=native_moments(media,live,self.lib.settings()["Configurações"])
            events.extend(e for p in picks for e in p.events if e["source"]=="HUD ordinal")
        if not any(e.get("source")=="HUD ordinal" for e in events):
            from studio_hud import recorded_cards
            events.extend(recorded_cards(items("Observation")))
        from studio_hud import include_recovered
        summary = kill_summary(include_recovered(events,items("CandidateQueue")))
        messagebox.showinfo("HUD · gravação selecionada",
            f"Total estimado: {summary['total']}\n"
            f"Ordinais lidos: {summary['direct']}\n"
            f"Confirmadas por marcador e medalha: {summary.get('score',[])}\n"
            f"Inferidos por sequência ou medalha: {summary['inferred']}")

    def play_selected(self):
        key=self.selected()
        obj=self.snapshot[key][3]
        if self.page=="Editor" or str(obj.get("path","")).lower().endswith(".dmgclip"):
            return self.editor()
        if obj.get("asset")=="live":
            rows=self.lib.rows("select path from requests where token=? and status='verified'",obj.get("token",""))
            if not rows:
                return messagebox.showinfo("Backtrack","O ficheiro ainda não foi verificado.",parent=self)
            return play_video(rows[0][0])
        if obj.get("path"):
            return play_video(obj["path"])
        candidate=obj.get("candidate") if isinstance(obj.get("candidate"),dict) else obj
        source=self.lib.get(obj["asset"])
        original=source["path"]
        if "events" in candidate:
            start,end=candidate["start"],candidate["end"]
            folder=Path(source.get("clips") or Path(original).parent)/".preview"
            result=queue.Queue()
            def worker():
                try:
                    play_interval(original,start,end,folder)
                    result.put(None)
                except Exception as exc:
                    result.put(str(exc))
            def poll():
                try:
                    error=result.get_nowait()
                except queue.Empty:
                    self.after(150,poll)
                    return
                if error:
                    messagebox.showerror("Reproduzir",error,parent=self)
            threading.Thread(target=worker,daemon=True).start()
            poll()
            return
        play_video(original)

    def editor(self):
        id = self.selected()
        item = self.snapshot[id][3]
        if item.get("asset")=="live":
            linked = self.lib.rows("select path from requests where token=? and status='verified'",item.get("token",""))
            if linked and Path(linked[0][0]).is_file():
                from clip_render import probe
                path = linked[0][0]
                w,h,*_ = probe(path)
                if h>w:
                    Editor(self,[path]).add([path])
                    return
            self.statusbar.config(text=item["status"])
            return
        if "rank" in item and isinstance(item.get("candidate"),dict):
            from studio_core import HighlightCandidate
            from studio_pipeline import timeline
            asset=item["asset"]
            media=self.lib.get(asset)
            if media["height"] <= media["width"]:
                messagebox.showinfo("Aitum","Esta sugestão usa a análise horizontal. Abre a gravação ou o Backtrack vertical do Aitum.")
                return
            profile=self.lib.profile(asset)
            candidate=HighlightCandidate(**item["candidate"])
            project=timeline(profile["Configurações"],profile["Content DNA"],self.lib.get(asset),candidate,"9:16",[])
            win=Editor(self,[self.lib.get(asset)["path"]])
            path=self.lib.home/"projects"/(uuid.uuid4().hex+".dmgclip")
            path.write_text(project.dumps(),encoding="utf8")
            win.open_project(str(path))
            return
        if id.endswith(":package"):
            item = self.lib.get(id.split(":")[0])
        if "events" in item:
            for r in self.lib.rows(
                "select payload from items where asset=? and type='EditProject'",
                item["asset"],
            ):
                if json.loads(r[0])["candidate"] == id:
                    item = json.loads(r[0])
                    break
        path = item.get("path") or self.lib.get(item["asset"])["path"]
        win = Editor(
            self,
            [
                json.loads(r[0])["path"]
                for r in self.lib.rows(
                    "select payload from items where type='MediaAsset'"
                )
            ],
        )
        if path.endswith(".dmgclip"):
            win.open_project(path)
        else:
            win.add([path])

    def enqueue_edit(self, p):
        row = self.lib.rows(
            "select asset from files where path=? and asset is not null", p.cuts[0].path
        )
        if not row:
            row = self.lib.rows(
                "select asset from files where path in ("
                + ",".join("?" for x in p.cuts)
                + ") and asset is not null",
                *[x.path for x in p.cuts],
            )
        if not row:
            raise ValueError("Importa a gravação antes de enviar o projeto.")
        Pipeline(self.lib).queue(row[0][0], "", p)

    def reveal(self):
        obj = self.snapshot[self.selected()][3]
        if obj.get("asset")=="live":
            ui.open_folder(self)
            return
        path = obj.get("path") or self.lib.get(obj["asset"])["path"]
        os.startfile(Path(path).parent)

    def approve(self):
        id = self.selected()
        if messagebox.askyesno(
            TITLE,
            "\n".join(
                self.lib.get(id)["qc"].get("warnings", [])
                + ["Aprovar este pacote para publicação manual? Não será enviado."]
            ),
        ):
            self.lib.approve(id)
            self.refresh()

    def retry(self):
        self.lib.retry(self.selected())
        self.refresh()

    def cancel_job(self):
        if not self.lib.cancel(self.selected()):
            raise ValueError(
                "Só é possível cancelar trabalhos pendentes ou análises em curso."
            )
        self.refresh()

    def import_media(self):
        for path in filedialog.askopenfilenames(
            filetypes=[("Vídeos", " ".join("*" + s for s in VIDEO))]
        ):
            p = Path(path).resolve()
            s = p.stat()
            if self.lib.home in p.parents:
                raise ValueError("Escolhe uma gravação original.")
            self.lib.change(
                "insert into files values(?,?,?,?,NULL) on conflict(path) do update set size=excluded.size,mtime=excluded.mtime,since=excluded.since,asset=NULL where files.size!=excluded.size or files.mtime!=excluded.mtime",
                str(p),
                s.st_size,
                s.st_mtime_ns,
                time.time(),
            )
            self.lib.enqueue(
                f"{p}:{s.st_mtime_ns}:{s.st_size}",
                "import",
                [str(p), s.st_mtime_ns, s.st_size],
            )
        self.show("Fila de processamento")

    def form(self, settings):
        opts = dict(
            duration=[15, 30, 60, 90],
            fps=[24, 30, 60],
            resolution=["720p", "1080p", "1440p", "4K"],
            encoder=["cpu", "amf"],
            device=["cpu", "gpu"],
            backend=["ollama", "llama.cpp", "lmstudio"],
            vision_backend=["default", "ollama", "llama.cpp", "lmstudio"],
            font=list(layers.FONTS),
            color=list(layers.TINTS),
            animation=layers.ANIMATIONS,
            transition=list(fx.TRANSITIONS),
            look=["Natural", "Cinema", "Vivo", "Preto e branco"],
        )
        titles = dict(
            recordings="Pasta de gravações",
            backtrack="Entrada Backtrack",
            archive_root="Pasta diária do OBS",
            live_source="Fonte horizontal OBS",
            source_confirmed="Confirmei a fonte sem cortes",
            scan_since="Importar desde (Unix, 0 = tudo)",
            buffer_seconds="Buffer Aitum (s)",
            before_seconds="Antes do evento (s)",
            after_seconds="Depois do evento (s)",
            sync_samples="Desfasamentos medidos Aitum − OBS (s)",
            mode="Modo (Resurgence / Battle Royale)",
            candidate_budget="Candidatos por lote",
            lead_fraction="Fração anterior ao pico",
            event_margins="Margens por evento [antes, depois]",
            visual_threshold="Limiar editorial visual",
            adaptive_hud="OCR adaptativo Warzone",
            obs="OBS WebSocket",
            canvas="Canvas Aitum [L, A]",
            free_gb="Reserva livre (GB)",
            stable_seconds="Estabilidade (s)",
            duration="Duração (s)",
            limit="Máximo de clips",
            fps="FPS",
            resolution="Resolução",
            encoder="Codificador",
            budgets_gb="Orçamentos (GB)",
            worker_python="Python de inferência",
            speech_dir="Pasta Faster-Whisper",
            mask_model="Máscara ONNX",
            ocr="Idioma OCR",
            interval="Amostragem (s)",
            vision="Visão",
            multimodal="Multimodal",
            llm="Modelo de texto",
            languages="Ordem dos idiomas",
            style="Estilo editorial",
            hashtags="Hashtags (JSON)",
            backend="Motor local",
            vision_backend="Motor visual",
            weights="Pesos (JSON)",
            dedup_seconds="Deduplicação (s)",
            memory_mb="Modelo Ollama (MiB, 0 livre)",
            context="Contexto Ollama",
            timeout="Tempo HTTP (s)",
            fallback="Permitir alternativa",
            speech="Transcrição",
            analyse_voice="Analisar reações",
            device="Dispositivo",
            cloud_text_url="URL de títulos",
            allow_cloud_text="Autorizar títulos cloud",
            brand="Marca",
            font="Tipo de letra",
            color="Cor",
            animation="Animação",
            logo="Logótipo",
            look="Imagem",
            transition="Transição",
            music="Música autorizada",
            sfx="Efeito sonoro",
            voice="Tom de voz",
            fill="Preencher e recortar",
            subtitles="Legendas",
            cover_time="Posição da capa (0–1)",
        )
        ui.form(self,settings,opts,titles)
        self.initial_values={k:get() for k,get in self.getters.items()}
        self.dirty_check=True

    def form_changed(self):
        try:
            return self.initial_values != {k:get() for k,get in self.getters.items()}
        except (ValueError,TypeError):
            return True

    def folder(self, k):
        f = (
            filedialog.askdirectory()
            if k in ("recordings", "backtrack", "speech_dir", "archive_root")
            else filedialog.askopenfilename()
        )
        if f:
            self.fields[k].set(f)

    def save(self):
        ui.save(self)

    def secret(self):
        value = simpledialog.askstring(
            TITLE,
            "Senha WebSocket · guardada para esta conta Windows.\nDeixa em branco para voltar à credencial do Observer.",
            show="*",
        )
        if value is not None:
            path = self.lib.home / "data/obs.dpapi"
            if value:
                atomic(path, protect(value))
            else:
                path.unlink(missing_ok=True)
            self.lib.log("Preferência de autenticação OBS atualizada")
            self.commands.put("diagnose")
            self.notice="Preferência de acesso ao OBS guardada."

    def startup(self):
        with winreg.CreateKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"
        ) as k:
            try:
                winreg.QueryValueEx(k, TITLE)
                enabled = True
            except FileNotFoundError:
                enabled = False
            if messagebox.askyesno(
                TITLE,
                ("Desativar" if enabled else "Ativar") + " arranque ao iniciar sessão?",
            ):
                if enabled:
                    winreg.DeleteValue(k, TITLE)
                else:
                    host = base.parents[2] / "DMGhostPT.exe"
                    cmd = (
                        [str(host)]
                        if host.is_file()
                        else [
                            str(Path(sys.executable).with_name("pythonw.exe")),
                            str(Path(__file__).resolve()),
                        ]
                    )
                    winreg.SetValueEx(
                        k,
                        TITLE,
                        0,
                        winreg.REG_SZ,
                        subprocess.list2cmdline(cmd),
                    )

    def backup(self):
        self.lib.backup()
        self.lib.log("Backup concluído")

    def clean(self):
        root = self.lib.home / "cache"
        if self.lib.rows("select 1 from jobs where status='running'"):
            raise ValueError("Aguarda o fim da tarefa.")
        for p in root.glob("frames-*"):
            if (
                p.is_dir()
                and not p.is_symlink()
                and not p.is_junction()
                and p.stat().st_mtime < time.time() - 86400
            ):
                shutil.rmtree(p)
        self.lib.log("Cache de amostras antigas limpa")

    def usage(self):
        for k, b in self.lib.settings()["Configurações"]["budgets_gb"].items():
            if k not in ("recordings", "exports", "models", "cache", "data"):
                continue
            n = (
                self.lib.rows("select coalesce(sum(size),0) from files")[0][0]
                if k == "recordings"
                else sum(
                    x.stat().st_size
                    for x in (self.lib.home / k).rglob("*")
                    if x.is_file()
                )
            )
            if k == "exports":
                paths = {
                    Path(json.loads(r[0])["path"]).parent
                    for r in self.lib.rows(
                        "select payload from items where type='PublishedPackage'"
                    )
                }
                n += sum(
                    f.stat().st_size
                    for p in paths
                    if not p.is_relative_to(self.lib.home / "exports") and p.is_dir()
                    for f in p.iterdir()
                    if f.is_file()
                )
            self.lib.log(
                f"{k} · {n/1e9:.2f} / {b} GB", "warning" if n > b * 1e9 else "info"
            )


if __name__ == "__main__":
    try:
        App().mainloop()
    except Exception as e:
        messagebox.showerror(TITLE, str(e))
