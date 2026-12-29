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
BG = "#10141e"
PANEL = "#1b2332"
FG = "#f0f5ff"
MUTED = "#a2b3ce"
ACCENT = "#5de0b0"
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
    b = tk.Button(
        parent,
        text=label,
        command=fn,
        bg=ACCENT if primary else PANEL,
        fg=BG if primary else FG,
        activebackground=MUTED,
        relief="flat",
        cursor="hand2",
        font=("Segoe UI", 10, "bold"),
        padx=11,
        pady=7,
    )
    b.pack(side="left", padx=(0, 5))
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


class App(tk.Tk):
    def __init__(self, home=HOME, live=True):
        super().__init__()
        self.title(TITLE)
        icon = base / "assets/DMGhostPT.ico"
        if icon.is_file():
            self.iconbitmap(default=str(icon))

        self.geometry("1240x780")
        self.minsize(1000, 680)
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
        self.preview_frame = None
        self.status = "A iniciar"
        self.threads = []
        self.page = ""
        self.buttons = {}
        side = tk.Frame(self, bg=PANEL, padx=12, pady=12)
        side.pack(side="left", fill="y")
        label(side, "DMGhostPT", 19, ACCENT)
        label(side, "AUTONOMOUS CREATOR", 9, MUTED)
        for name in NAV:
            b = tk.Button(
                side,
                text="AI Provider Manager" if name == "IA" else name,
                command=lambda n=name: self.show(n),
                anchor="w",
                bg=PANEL,
                fg=FG,
                relief="flat",
                font=("Segoe UI", 10),
                padx=10,
                pady=6,
                cursor="hand2",
            )
            b.pack(fill="x")
            self.buttons[name] = b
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
            "Treeview.Heading", background="#28354b", foreground=FG, relief="flat"
        )
        style.map("Treeview", background=[("selected", "#245969")])
        self.show("Dashboard")
        self.protocol("WM_DELETE_WINDOW", self.close)
        # Tk interpreters and Variables must be finalized on their owning thread.
        # Cyclic references left by closed editors can otherwise be collected by OCR.
        self.restore_gc = gc.isenabled()
        gc.disable()
        if live:
            for fn in (self.observe, self.process):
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
        backup = time.time()
        try:
            while not self.stop.is_set():
                try:
                    c = l.settings()["Configurações"]
                    cap.poll(c)
                    self.status = cap.status+" · "+cap.plan
                    if last != self.status:
                        l.log("OBS · " + self.status)
                        last = self.status
                    if not self.commands.empty():
                        cap.command(self.commands.get(), c)
                    try:
                        cap.live(c)
                    finally:
                        self.preview_frame = cap.preview
                    if time.time() - backup > 86400:
                        l.backup()
                        backup = time.time()
                except Exception as e:
                    self.status = str(e)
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
                    if not l.step(pipe.handlers):
                        self.stop.wait(2)
                except Exception as exc:
                    l.log(str(exc), "error")
                    self.stop.wait(10)
        finally:
            l.db.close()

    def close(self):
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
                gc.collect(1)
        finally:
            self.timer = self.after(2500, self.tick)

    def show(self, name):
        self.page = name
        self.snapshot = None
        gc.collect()
        for n, b in self.buttons.items():
            b.config(
                bg="#2b4052" if n == name else PANEL, fg=ACCENT if n == name else FG
            )
        for w in self.content.winfo_children():
            w.destroy()
        label(self.content, "AI Provider Manager" if name == "IA" else name, 21)
        bar = tk.Frame(self.content, bg=BG)
        bar.pack(fill="x", pady=10)
        if name in DEFAULTS:
            button(bar, "Guardar", self.save, True)
            if name == "IA":
                from studio_ai import availability

                button(
                    bar,
                    "Testar serviços locais",
                    lambda: messagebox.showinfo(
                        "Serviços locais",
                        "\n".join(f"{k} · {v}" for k, v in availability().items()),
                    ),
                )
            if name == "Configurações":
                button(bar, "Pasta OBS", lambda: self.folder("recordings"))
                button(bar, "Pasta Aitum", lambda: self.folder("backtrack"))
                button(bar, "Senha OBS", self.secret)
                button(bar, "Arranque Windows", self.startup)
            helptext = {
                "IA": "OCR do Windows • ollama ou llama.cpp • cpu / gpu • modelos vazios desativam inferência opcional",
                "Content DNA": "Usa caminhos absolutos para elementos autorizados. A cor aplica-se à marca.",
                "Configurações": "Duração 15 / 30 / 60 / 90 s     ·     24 / 30 / 60 fps     ·     cpu / amf",
            }[name]
            label(self.content, helptext, 10, MUTED)
            self.form(self.lib.settings()[name])
            return
        if name in ("Dashboard", "Gravações", "Biblioteca"):
            button(bar, "Importar gravação", self.import_media, True)
            button(
                bar,
                "Pedir Backtrack",
                lambda: (
                    self.commands.put("backtrack"),
                    self.show("Diagnóstico e logs"),
                ),
            )
        if name == "Dashboard":
            button(bar, "Ver fonte", self.show_source)
            button(bar, "Gravar Aitum", lambda: self.commands.put("StartRecord"))
            button(bar, "Parar gravação", lambda: self.commands.put("StopRecord"))
        if name in PAGES:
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
        if name == "Dashboard":
            self.counts = label(self.content, "", 12)
            self.models = label(self.content, "", 10, MUTED)
            label(self.content, "Atividade recente", 12)
        self.tree = ttk.Treeview(
            self.content,
            columns=("a", "b", "c"),
            show="headings",
            selectmode="browse",
            height=10,
        )
        for col, title, width in zip(
            "abc", ("Estado / tipo", "Referência", "Resumo"), (145, 190, 420)
        ):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, stretch=col == "c")
        scroll = ttk.Scrollbar(self.content, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.detail = tk.Text(
            self.content,
            height=8,
            bg=BG,
            fg=MUTED,
            font=("Consolas", 10),
            relief="flat",
            wrap="word",
        )
        self.detail.pack(side="bottom", fill="x", pady=10)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.details)
        if name in PAGES:
            self.tree.bind("<Double-1>", lambda e: self.editor())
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
        self.statusbar.config(
            text=f"Observer   •   OBS {self.status[:75]}     |     {space:.1f} GB livres"
            + storage
            + ("   •   Fila suspensa" if space < c["Configurações"]["free_gb"] else ""),
            fg=ACCENT if space >= c["Configurações"]["free_gb"] else "#ff976f",
        )
        page = self.page
        if page in DEFAULTS:
            return
        data = {}
        if page == "Dashboard":
            counts = dict(l.rows("select status,count(*) from jobs group by status"))
            totals = dict(l.rows("select type,count(*) from items group by type"))
            self.counts.config(
                text=f"Gravações  {totals.get('MediaAsset',0)}     Pendentes  {counts.get('pending',0)}     Em curso  {counts.get('running',0)}     Prontos  {totals.get('PublishedPackage',0)}     Erros  {counts.get('failed',0)}"
            )
            ai = c["IA"]
            self.models.config(
                text=f"OCR {ai['ocr'] or 'desligado'}   ·   {ai['backend']} / {ai['multimodal'] or ai['vision'] or 'sem modelo visual'}   ·   Voz {ai['speech'] or 'desligada'}"
            )
        if page in PAGES:
            typ = PAGES[page]
            for r in l.rows(
                "select * from items where type=coalesce(?,type) and type!='Observation' order by rowid desc",
                typ,
            ):
                obj = json.loads(r["payload"])
                a = r["type"]
                if a == "MediaAsset":
                    a = "Backtrack" if obj.get("role") == "backtrack" else "Gravação"
                if a == "PublishedPackage":
                    a = "Aprovado" if r["approved"] else "Em revisão"
                summary = (
                    (
                        str(obj.get("kind",obj.get("state","HUD"))) + " · " + str(obj.get("status",obj.get("review",obj.get("at","pending"))))
                        if "evidence" in obj
                        else ""
                    )
                    or (f'{obj["status"]} · {obj["candidate"]["reason"]}' if a=="CandidateQueue" else "")
                    or obj.get("reason")
                    or obj.get("kind")
                    or Path(obj.get("path", "")).name
                    or dump(obj)
                )
                if "platforms" in obj:
                    summary = " · ".join(obj["platforms"])
                data[r["id"]] = (
                    a,
                    r["asset"][:16],
                    summary,
                    dict(asset=r["asset"], **obj),
                )
        elif page == "Fila de processamento":
            for r in l.rows("select * from jobs order by rowid desc"):
                data[r["id"]] = (
                    r["status"],
                    r["kind"],
                    r["error"] or f'{r["checkpoint"]:.1f}s · {r["id"]}',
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
        self.snapshot = data
        sel = self.tree.selection()
        pos = self.tree.yview()[0]
        self.tree.delete(*self.tree.get_children())
        for id, row in data.items():
            self.tree.insert("", "end", iid=id, values=row[:3])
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
        self.detail.insert(
            "end", json.dumps(self.snapshot[sel[0]][3], ensure_ascii=False, indent=2)
        )

    def selected(self):
        if not self.tree.selection():
            raise ValueError("Seleciona uma linha.")
        return self.tree.selection()[0]

    def show_kills(self):
        from studio_hud import kill_summary, eligible
        from tkinter import messagebox
        asset = self.snapshot[self.selected()][3]["asset"]
        def items(kind):
            return [json.loads(row[0]) for row in self.lib.rows(
                "select payload from items where type=? and asset=?",kind,asset)]
        summary = kill_summary(eligible(items("CombatEvent"),items("Observation")))
        messagebox.showinfo("HUD · gravação selecionada",
            f"Total estimado: {summary['total']}\n"
            f"Ordinais lidos: {summary['direct']}\n"
            f"Inferidos por salto e medalha: {summary['inferred']}")

    def editor(self):
        id = self.selected()
        item = self.snapshot[id][3]
        if item.get("asset")=="live":
            self.statusbar.config(text=item["status"])
            return
        if "rank" in item and isinstance(item.get("candidate"),dict):
            from studio_core import HighlightCandidate
            from studio_pipeline import timeline
            asset=item["asset"]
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
        self.fields = {}
        canvas = tk.Canvas(self.content, bg=BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self.content, command=canvas.yview)
        scrollbar.pack(side="right", fill="y")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(fill="both", expand=True)
        body = tk.Frame(canvas, bg=BG)
        body.columnconfigure(1, weight=1)
        window = canvas.create_window(0, 0, anchor="nw", window=body)
        body.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.bind(
            "<Configure>", lambda e: canvas.itemconfigure(window, width=e.width)
        )
        for i, (k, v) in enumerate(settings.items()):
            tk.Label(
                body,
                text=titles.get(k, k.capitalize()),
                fg=MUTED,
                bg=BG,
                anchor="w",
                font=("Segoe UI", 10, "bold"),
                width=24,
            ).grid(row=i, column=0, pady=7, sticky="w")
            var = tk.StringVar(value=v if isinstance(v, str) else dump(v))
            self.fields[k] = var
            choices = ["true", "false"] if isinstance(v, bool) else opts.get(k)
            if choices:
                widget = ttk.Combobox(
                    body, values=choices, textvariable=var, state="readonly"
                )
            else:
                widget = tk.Entry(
                    body,
                    textvariable=var,
                    bg=PANEL,
                    fg=FG,
                    insertbackground=FG,
                    relief="flat",
                    font=("Segoe UI", 10),
                )
            widget.grid(row=i, column=1, sticky="ew", ipady=4)
            if k in (
                "logo",
                "music",
                "sfx",
                "intro",
                "outro",
                "mask_model",
                "speech_dir",
                "worker_python",
                "recordings",
                "backtrack",
                "archive_root",
            ):
                tk.Button(
                    body,
                    text="…",
                    bg=PANEL,
                    fg=FG,
                    relief="flat",
                    command=lambda key=k: self.folder(key),
                ).grid(row=i, column=2, padx=6)

    def folder(self, k):
        f = (
            filedialog.askdirectory()
            if k in ("recordings", "backtrack", "speech_dir", "archive_root")
            else filedialog.askopenfilename()
        )
        if f:
            self.fields[k].set(f)

    def save(self):
        values = {
            k: (
                v.get()
                if isinstance(DEFAULTS[self.page][k], str)
                else json.loads(v.get())
            )
            for k, v in self.fields.items()
        }
        self.lib.configure(self.page, values)
        self.runtime()
        self.lib.log("Configuração guardada · " + self.page)
        self.show("Dashboard")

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
            self.show("Diagnóstico e logs")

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
