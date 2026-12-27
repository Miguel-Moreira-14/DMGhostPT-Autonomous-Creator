from __future__ import annotations

import hashlib
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import uuid
import tkinter as tk
from tkinter import filedialog, ttk
from datetime import datetime
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageTk

import ctypes
from ctypes import wintypes

from obs_ws import ObsWebSocket
from match_recording import build_match_analyzer_command, run_match_analyzer


HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
OBSERVER = HERE / "observer.py"
PYTHON = HERE / ".venv" / "Scripts" / "python.exe"
CONFIG = Path(os.environ.get("APPDATA", str(Path.home()))) / "DMGhostClipperObserver" / "config.json"
RECENT_CLIPS_FILE = CONFIG.with_name("recent-clips.json")
EVENT_ICON_FILE = HERE / "assets" / "event-skull.png"
CLIP_THUMB_CACHE_DIR = CONFIG.parent / "clip-thumbnails"

BG = "#05070B"
SIDEBAR = "#080B12"
PANEL = "#0C111A"
PANEL_ALT = "#111925"
BORDER = "#263244"
TEXT = "#F4F6FA"
MUTED = "#8996A8"
GREEN = "#58F56B"
RED = "#FF263D"
RED_DARK = "#641421"
AMBER = "#F5B942"

CATEGORY_STYLE = {
    "enemy_downed": ("DOWNED", "#2A2117", "#F5B942"),
    "enemy_killed": ("ELIMINATION", "#32121D", "#FF5878"),
    "elimination": ("ELIMINATION", "#32121D", "#FF5878"),
    "double_kill": ("DOUBLE KILL", "#2B1740", "#C29BFF"),
    "triple_kill": ("TRIPLE KILL", "#3A2615", "#FFD166"),
    "squad_wipe": ("SQUAD WIPE", "#123B37", "#54E0C0"),
    "victory": ("VICTORY", "#153D2B", "#65E59A"),
    "headshot_elimination": ("HEADSHOT", "#16374A", "#68C8FF"),
    "headshot": ("HEADSHOT", "#16374A", "#68C8FF"),
    "combat_highlight": ("COMBAT", "#172E45", "#78B9FF"),
    "other_highlight": ("HIGHLIGHT", "#202B3A", "#B6C7DB"),
    "unknown": ("MOMENT", "#24202A", "#B6C7DB"),
}

EVENT_PRESENTATION = {
    "enemy_downed": ("DOWNED", "☠", "DOWN", "#2A2117", "#F5B942"),
    "enemy_killed": ("ELIMINATION", "☠", "KILL", "#32121D", "#FF5878"),
    "elimination": ("ELIMINATION", "☠", "KILL", "#32121D", "#FF5878"),
    "double_kill": ("DOUBLE KILL", "☠×2", "2 KILLS", "#2B1740", "#C29BFF"),
    "triple_kill": ("TRIPLE KILL", "☠×3", "3 KILLS", "#3A2615", "#FFD166"),
    "squad_wipe": ("SQUAD WIPE", "☠×4", "SQUAD", "#123B37", "#54E0C0"),
    "victory": ("VICTORY", "♛", "WIN", "#153D2B", "#65E59A"),
    "headshot_elimination": ("HEADSHOT", "☠", "HEADSHOT", "#16374A", "#68C8FF"),
    "headshot": ("HEADSHOT", "☠", "HEADSHOT", "#16374A", "#68C8FF"),
    "combat_highlight": ("COMBAT", "✦", "COMBAT", "#172E45", "#78B9FF"),
    "other_highlight": ("HIGHLIGHT", "✦", "MOMENT", "#202B3A", "#B6C7DB"),
    "unknown": ("MOMENT", "?", "AI", "#24202A", "#B6C7DB"),
}

CLIP_CATEGORY_LABELS = {
    "squad_wipe": "SQUAD WIPE",
    "triple_kill": "TRIPLE KILL",
    "double_kill": "DOUBLE KILL",
    "elimination": "ELIMINATION",
    "headshot": "HEADSHOT",
    "victory": "VICTORY",
    "intense_combat": "COMBAT",
    "enemy_downed": "DOWNED",
    "other": "HIGHLIGHT",
    "unknown": "HIGHLIGHT",
}
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".m4v", ".ts", ".avi"}
MAX_RECENT_CLIPS = 12


from obs_credentials import read_obs_password,write_obs_password,delete_obs_password

VIDEO_SOURCE_KIND_LABELS = {
    "game_capture": "Captura de jogo",
    "dshow_input": "Dispositivo de captura de vídeo (webcam/capturadora)",
    "monitor_capture": "Captura de ecrã",
    "window_capture": "Captura de janela",
    "browser_source": "Fonte de navegador",
    "image_source": "Fonte de imagem",
    "ffmpeg_source": "Fonte de vídeo/ficheiro",
}


def format_source_options(inputs: list[dict]) -> list[dict[str, str]]:
    """Build readable OBS source options while retaining exact source names."""
    options = []
    for item in inputs:
        name = str(item.get("inputName") or "").strip()
        if not name:
            continue
        kind = str(item.get("inputKind") or "").strip()
        kind_label = VIDEO_SOURCE_KIND_LABELS.get(kind, kind or "tipo não identificado")
        options.append({
            "label": f"{name}  |  {kind_label}",
            "name": name,
            "kind": kind,
        })
    return sorted(options, key=lambda item: item["label"].casefold())


def event_display_label(category: str) -> str:
    """Return only the short event name shown in the recent-events panel."""
    return EVENT_PRESENTATION.get(str(category or "unknown").lower(), EVENT_PRESENTATION["unknown"])[0]


def clip_display_label(value: str | Path) -> str:
    """Read the highlight category from the generated filename, not its AI explanation."""
    stem = Path(str(value)).stem.lower()
    wrapped = f"_{stem}_"
    for category in sorted(CLIP_CATEGORY_LABELS, key=len, reverse=True):
        if f"_{category}_" in wrapped:
            return CLIP_CATEGORY_LABELS[category]
    return "HIGHLIGHT"


def merge_recent_clip_paths(
    existing: list[str] | None,
    incoming: list[str] | None,
    limit: int = MAX_RECENT_CLIPS,
) -> list[str]:
    """Put new existing video files first, remove duplicates and cap the shelf."""
    merged: list[str] = []
    seen: set[str] = set()
    for raw in [*(incoming or []), *(existing or [])]:
        value = str(raw or "").strip()
        if not value:
            continue
        path = Path(os.path.expandvars(value)).expanduser()
        if path.suffix.lower() not in VIDEO_EXTENSIONS or not path.is_file():
            continue
        try:
            resolved = str(path.resolve())
        except OSError:
            resolved = str(path)
        key = os.path.normcase(resolved)
        if key in seen:
            continue
        seen.add(key)
        merged.append(resolved)
        if len(merged) >= max(1, int(limit)):
            break
    return merged


def clip_thumbnail_cache_path(value: str | Path) -> Path:
    path = Path(value).expanduser().resolve(strict=True)
    stat = path.stat()
    signature = f"{path}|{stat.st_size}|{stat.st_mtime_ns}"
    token = hashlib.sha1(signature.encode("utf-8")).hexdigest()
    return CLIP_THUMB_CACHE_DIR / f"{token}.jpg"


def load_recent_clip_paths(path: Path, limit: int = MAX_RECENT_CLIPS) -> list[str]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return []
    if not isinstance(payload, list):
        return []
    return merge_recent_clip_paths(None, [str(item) for item in payload], limit)


def save_recent_clip_paths(path: Path, clip_paths: list[str]) -> None:
    paths = merge_recent_clip_paths(None, clip_paths)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(paths, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def append_jsonl_record(path: Path, payload: dict) -> None:
    """Append one valid JSON object per line to an Observer audit file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False) + "\n")


def next_recording_mode(current: str, clicked: str) -> str:
    """Toggle one mode on/off; selecting the other mode switches exclusively."""
    if clicked not in {"backtrack", "full"}:
        raise ValueError(f"Modo de gravação inválido: {clicked}")
    if current not in {"off", "backtrack", "full"}:
        raise ValueError(f"Modo atual inválido: {current}")
    return "off" if current == clicked else clicked


def save_selected_source(config_path: Path, source_name: str) -> None:
    """Persist only the chosen OBS source without changing other settings."""
    source_name = str(source_name).strip()
    if not source_name:
        raise ValueError("A fonte OBS não pode ficar vazia.")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    obs_config = config.get("obs")
    if not isinstance(obs_config, dict):
        raise ValueError("A configuração não contém a secção OBS esperada.")
    obs_config["source_name"] = source_name
    temporary_path = config_path.with_name(config_path.name + ".tmp")
    try:
        temporary_path.write_text(
            json.dumps(config, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary_path, config_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def save_recording_directory(config_path: Path, directory: str | Path) -> None:
    """Persist only the Aitum recording directory without replacing other settings."""
    selected = Path(directory).expanduser().resolve(strict=True)
    if not selected.is_dir():
        raise ValueError(f"A pasta de gravação não existe: {selected}")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    recording = config.setdefault("recording", {})
    if not isinstance(recording, dict):
        raise ValueError("A configuração não contém a secção recording esperada.")
    recording["directory"] = str(selected)
    temporary_path = config_path.with_name(config_path.name + ".tmp")
    try:
        temporary_path.write_text(
            json.dumps(config, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary_path, config_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def parse_dashboard_line(line: str) -> tuple[str, dict] | None:
    for marker in (
        "DASHBOARD_READY",
        "DASHBOARD_STATUS",
        "DASHBOARD_EVENT",
        "DASHBOARD_BATCH",
        "DASHBOARD_CLIP",
        "DASHBOARD_STOPPED",
        "DASHBOARD_MATCH",
        "DASHBOARD_MATCH_ANALYSIS",
        "DASHBOARD_SOURCE",
    ):
        prefix = f"[{marker}] "
        if line.startswith(prefix):
            try:
                payload = json.loads(line[len(prefix):])
            except (json.JSONDecodeError, TypeError):
                return None
            if isinstance(payload, dict):
                return marker, payload
            return None
    return None


class ObserverDashboard:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("DMGhostPT | Observer Control")
        self.root.configure(bg=BG)
        self.event_icon_image: ImageTk.PhotoImage | None = None
        self.core_icon_image: ImageTk.PhotoImage | None = None
        self.clip_placeholder_image: ImageTk.PhotoImage | None = None
        self.hero_icon_image: ImageTk.PhotoImage | None = None
        try:
            with Image.open(EVENT_ICON_FILE) as icon_source:
                original_icon = icon_source.convert("RGBA")
                self.event_icon_image = ImageTk.PhotoImage(
                    original_icon.resize((40, 40), Image.Resampling.LANCZOS),
                    master=self.root,
                )
                self.core_icon_image = ImageTk.PhotoImage(
                    original_icon.resize((64, 64), Image.Resampling.LANCZOS),
                    master=self.root,
                )
                self.clip_placeholder_image = ImageTk.PhotoImage(
                    original_icon.resize((68, 68), Image.Resampling.LANCZOS),
                    master=self.root,
                )
                self.hero_icon_image = ImageTk.PhotoImage(
                    original_icon.resize((146, 146), Image.Resampling.LANCZOS),
                    master=self.root,
                )
        except (OSError, tk.TclError):
            self.event_icon_image = None
            self.core_icon_image = None
            self.clip_placeholder_image = None
            self.hero_icon_image = None
        self.root.geometry("1680x1000")
        self.root.minsize(1180, 800)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.messages: queue.Queue = queue.Queue()
        self.process: subprocess.Popen | None = None
        self.reader_thread: threading.Thread | None = None
        self.dialog: tk.Toplevel | None = None
        self.password_entry: tk.Entry | None = None
        self.remember_password_var = tk.BooleanVar(value=True)
        self.dialog_message: tk.Label | None = None
        self.load_sources_button: tk.Button | None = None
        self.start_button: tk.Button | None = None
        self.source_combo: ttk.Combobox | None = None
        self.source_options: dict[str, dict[str, str]] = {}
        self.source_caption: tk.Label | None = None
        self.active_source_combo: ttk.Combobox | None = None
        self.active_source_apply_button: tk.Button | None = None
        self.active_source_options: dict[str, dict[str, str]] = {}
        self.current_source_name = ""
        self.pending_source_name: str | None = None
        self.ready = False
        self.close_requested = False
        self.last_start_error = ""
        self.stop_file: Path | None = None
        self.clip_count = 0
        self.timer_deadline: float | None = None
        self.timer_waiting_for_finish = False
        self.last_log = tk.StringVar(value="À espera de ligação ao OBS.")
        self.status_widgets: dict[str, tuple[tk.Label, tk.Label, tk.Label]] = {}
        self.detection_counts = {
            "kills": 0, "double_kills": 0, "triple_kills": 0,
            "squad_wipes": 0, "intense": 0,
        }
        self.detection_count_labels: dict[str, tk.Label] = {}
        self.detection_bars: dict[str, tuple[tk.Canvas, int]] = {}
        self.stat_labels: dict[str, tk.Label] = {}
        self.manual_buttons: list[tk.Button] = []
        self.nav_buttons: dict[str, tk.Button] = {}
        self.active_page = "dashboard"
        self.dashboard_page: tk.Frame | None = None
        self.secondary_page: tk.Frame | None = None
        self.secondary_body: tk.Frame | None = None
        self.source_page_combo: ttk.Combobox | None = None
        self.source_page_apply_button: tk.Button | None = None
        self.session_dir: Path | None = None
        self.session_events: list[dict] = []
        self.match_records: list[dict] = []
        self.match_analysis_status: dict[str, dict] = {}
        self.live_match_status: dict[str, dict] = {}
        self.latest_ready: dict = {}
        self.latest_dashboard_status: dict = {}
        self.diagnostic_log: list[str] = []
        self.manual_analysis_active: set[str] = set()
        self.recent_clips = load_recent_clip_paths(RECENT_CLIPS_FILE)
        self.clip_canvas: tk.Canvas | None = None
        self.clip_inner: tk.Frame | None = None
        self.clip_window: int | None = None
        self.clip_count_label: tk.Label | None = None
        self.clip_thumbnail_images: dict[str, ImageTk.PhotoImage] = {}
        self.clip_thumbnail_pending: set[str] = set()
        self.feed_placeholder: tk.Widget | None = None
        self.recording_mode = "backtrack"
        self.backtrack_auto_start: bool | None = None
        self.backtrack_auto_start_source = ""
        self.mode_buttons: dict[str, tk.Button] = {}
        self.mode_caption: tk.Label | None = None
        self.center_status: tk.Label | None = None
        self.timer_title: tk.Label | None = None
        self.mode_file: Path | None = None
        self.recording_directory = ""
        self.recording_directory_source = ""
        self.pending_recording_mode: str | None = None
        self.recording_folder_label: tk.Label | None = None

        self._build_dashboard()
        self._refresh_recent_clips()
        self._show_password_dialog()
        self.root.after(100, self._poll_messages)
        self.root.after(100, self._update_timer)

    def _label(self, parent, text, size=10, color=TEXT, weight="normal", **kwargs):
        return tk.Label(
            parent,
            text=text,
            bg=kwargs.pop("bg", parent.cget("bg")),
            fg=color,
            font=("Segoe UI", size, weight),
            anchor=kwargs.pop("anchor", "w"),
            **kwargs,
        )

    def _neon_panel(
        self,
        parent,
        *,
        fill: str = "#0B1018",
        accent: str = "#682231",
        width: int | None = None,
        height: int = 120,
        padx: int = 12,
        pady: int = 10,
    ) -> tuple[tk.Frame, tk.Frame]:
        """Create a clipped-corner neon panel with a real Tk content frame."""
        shell = tk.Frame(parent, bg=BG, width=width or 180, height=height)
        shell.pack_propagate(False)
        canvas = tk.Canvas(
            shell,
            bg=BG,
            width=width or 180,
            height=height,
            highlightthickness=0,
            bd=0,
        )
        canvas.pack(fill="both", expand=True)
        inner = tk.Frame(canvas, bg=fill, padx=padx, pady=pady)
        inner.pack_propagate(False)
        window_id = canvas.create_window((10, 10), window=inner, anchor="nw")

        def redraw(event) -> None:
            w = max(40, event.width)
            h = max(40, event.height)
            cut = min(18, max(9, min(w, h) // 9))
            canvas.delete("panel-shape")
            canvas.create_polygon(
                cut, 1, w-cut, 1, w-1, cut, w-1, h-cut,
                w-cut, h-1, cut, h-1, 1, h-cut, 1, cut,
                fill=fill,
                outline=accent,
                width=1.4,
                tags="panel-shape",
            )
            canvas.create_line(
                15, 1, min(w * 0.42, 150), 1,
                fill=RED, width=2, tags="panel-shape",
            )
            canvas.create_line(
                1, cut + 10, 1, min(h * 0.42, 120),
                fill=accent, width=2, tags="panel-shape",
            )
            canvas.coords(window_id, 10, 10)
            canvas.itemconfigure(
                window_id,
                width=max(1, w - 20),
                height=max(1, h - 20),
            )
            canvas.tag_lower("panel-shape")

        canvas.bind("<Configure>", redraw)
        return shell, inner

    def _draw_banner_header(self, event) -> None:
        canvas = event.widget
        width, height = max(1, event.width), max(1, event.height)
        canvas.delete("all")
        canvas.configure(bg="#05070B")
        canvas.create_rectangle(0, 0, width, height, fill="#070A11", outline="")

        # Subtle angular red geometry, keeping the title readable.
        canvas.create_polygon(
            0, height-34, 150, height-34, 176, height,
            0, height, fill="#240D16", outline="",
        )
        canvas.create_polygon(
            width-245, 0, width, 0, width, height,
            width-180, height, fill="#0D1019", outline="",
        )
        for index in range(5):
            x = 26 + index * 23
            canvas.create_line(
                x, height-2, x+42, height-34,
                fill="#7B1C2D", width=4,
            )
        canvas.create_line(0, height-2, width, height-2, fill=RED, width=2)

        hero_x, hero_y = width-111, height/2
        canvas.create_oval(
            hero_x-81, hero_y-81, hero_x+81, hero_y+81,
            outline="#571624", width=3,
        )
        canvas.create_oval(
            hero_x-73, hero_y-73, hero_x+73, hero_y+73,
            outline=RED, width=2,
        )
        canvas.create_oval(
            hero_x-61, hero_y-61, hero_x+61, hero_y+61,
            outline="#3B1A28", width=1,
        )
        if self.hero_icon_image is not None:
            canvas.create_image(hero_x, hero_y, image=self.hero_icon_image)

        canvas.create_text(
            30, height*0.36, text="DMGHOSTPT",
            fill=TEXT, font=("Segoe UI", 26, "bold"), anchor="w",
        )
        canvas.create_text(
            32, height*0.61, text="CLIPPER  ///  THE HUNTER",
            fill=RED, font=("Segoe UI", 10, "bold"), anchor="w",
        )
        title_x = width*0.50
        canvas.create_text(
            title_x-205, height*0.36, text="{",
            fill=RED, font=("Segoe UI", 34, "bold"),
        )
        canvas.create_text(
            title_x+205, height*0.36, text="}",
            fill=RED, font=("Segoe UI", 34, "bold"),
        )
        canvas.create_text(
            title_x, height*0.36, text="O B S E R V E R",
            fill=TEXT, font=("Segoe UI", 26, "bold"),
        )
        canvas.create_text(
            title_x, height*0.62,
            text="MONITORIZAÇÃO   •   DETEÇÃO   •   CLIPES AUTOMÁTICOS",
            fill="#D5DCE7", font=("Segoe UI", 9, "bold"),
        )
        canvas.create_line(
            title_x-145, height-18, title_x+145, height-18,
            fill="#A82037", width=2,
        )

    def _build_dashboard(self) -> None:
        root_shell = tk.Frame(self.root, bg=BG)
        root_shell.pack(fill="both", expand=True)

        # Brand rail: only the Dashboard destination exists in this build.
        sidebar = tk.Frame(root_shell, bg=SIDEBAR, width=196, padx=15, pady=18)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        brand = tk.Frame(sidebar, bg=SIDEBAR)
        brand.pack(fill="x", pady=(3, 24))
        if self.event_icon_image is not None:
            tk.Label(
                brand, image=self.event_icon_image, bg=SIDEBAR,
            ).pack(anchor="w", pady=(0, 8))
        self._label(brand, "DMGHOSTPT", 18, TEXT, "bold", bg=SIDEBAR).pack(anchor="w")
        self._label(brand, "CLIPPER  ///", 10, RED, "bold", bg=SIDEBAR).pack(anchor="w")
        self._label(brand, "THE HUNTER", 8, MUTED, "bold", bg=SIDEBAR).pack(anchor="w", pady=(3, 0))
        tk.Frame(sidebar, bg=RED, height=2).pack(fill="x", pady=(0, 22))

        self._label(
            sidebar, "MÓDULOS", 8, MUTED, "bold", bg=SIDEBAR,
        ).pack(anchor="w", pady=(0, 8))
        navigation = (
            ("dashboard", "⌂", "DASHBOARD"),
            ("monitoring", "◎", "MONITORIZAÇÃO"),
            ("events", "✣", "EVENTOS"),
            ("clips", "▣", "CLIPS"),
            ("matches", "▶", "PARTIDAS / VODS"),
            ("statistics", "▥", "ESTATÍSTICAS"),
        )
        for key, glyph, label in navigation:
            button = tk.Button(
                sidebar,
                text=f"{glyph}   {label}",
                command=lambda selected=key: self._navigate_page(selected),
                anchor="w",
                bg="#351019" if key == "dashboard" else SIDEBAR,
                fg=TEXT if key == "dashboard" else MUTED,
                activebackground="#4A1420",
                activeforeground=TEXT,
                relief="flat",
                bd=0,
                padx=10,
                pady=9,
                font=("Segoe UI", 8, "bold"),
                cursor="hand2",
                highlightthickness=1 if key == "dashboard" else 0,
                highlightbackground=RED,
            )
            button.pack(fill="x", pady=(0, 3))
            self.nav_buttons[key] = button

        tk.Frame(sidebar, bg="#344052", height=1).pack(fill="x", pady=(10, 8))
        self._label(
            sidebar, "SISTEMA", 8, MUTED, "bold", bg=SIDEBAR,
        ).pack(anchor="w", pady=(0, 7))
        for key, glyph, label in (
            ("sources", "◉", "FONTES OBS"),
            ("ai", "✧", "ANÁLISE IA"),
            ("diagnostics", "⌁", "DIAGNÓSTICO"),
            ("settings", "⚙", "CONFIGURAÇÕES"),
        ):
            button = tk.Button(
                sidebar,
                text=f"{glyph}   {label}",
                command=lambda selected=key: self._navigate_page(selected),
                anchor="w",
                bg=SIDEBAR,
                fg=MUTED,
                activebackground="#202A38",
                activeforeground=TEXT,
                relief="flat",
                bd=0,
                padx=10,
                pady=8,
                font=("Segoe UI", 8, "bold"),
                cursor="hand2",
            )
            button.pack(fill="x", pady=(0, 2))
            self.nav_buttons[key] = button

        sidebar_spacer = tk.Frame(sidebar, bg=SIDEBAR)
        sidebar_spacer.pack(fill="both", expand=True)
        tk.Frame(sidebar, bg="#303846", height=1).pack(fill="x", pady=(0, 9))
        self._label(
            sidebar, "OBSERVER LOCAL", 8, GREEN, "bold", bg=SIDEBAR,
        ).pack(anchor="w")
        self._label(
            sidebar, "PROCESSAMENTO OFFLINE", 7, MUTED, bg=SIDEBAR,
        ).pack(anchor="w", pady=(3, 0))

        content = tk.Frame(root_shell, bg=BG, padx=14, pady=12)
        content.pack(side="left", fill="both", expand=True)
        self.dashboard_page = content

        # Cinematic hero banner. The source artwork is a local project asset.
        banner_shell = tk.Frame(content, bg=BG, height=165)
        banner_shell.pack(fill="x", pady=(0, 6))
        banner_shell.pack_propagate(False)
        self.banner_canvas = tk.Canvas(
            banner_shell, height=165, bg="#090B12",
            highlightthickness=1, highlightbackground="#5C202D", bd=0,
        )
        self.banner_canvas.pack(fill="both", expand=True)
        self.banner_canvas.bind("<Configure>", self._draw_banner_header)

        # Live controls remain visible below the banner, not hidden in a menu.
        source_bar = tk.Frame(content, bg=BG, height=36)
        source_bar.pack(fill="x", pady=(0, 6))
        source_bar.pack_propagate(False)
        source_left = tk.Frame(source_bar, bg=BG)
        source_left.pack(side="left", fill="y")
        self._label(
            source_left, "FONTE OBS", 8, RED, "bold", bg=BG,
        ).pack(side="left", pady=(10, 0))
        self.source_caption = self._label(
            source_left, "FONTE OBS: —", 8, MUTED, bg=BG,
        )
        self.source_caption.pack(side="left", padx=(12, 0), pady=(10, 0))

        source_controls = tk.Frame(source_bar, bg=BG)
        source_controls.pack(side="right", fill="y")
        source_style = ttk.Style(self.root)
        try:
            source_style.theme_use("clam")
        except tk.TclError:
            pass
        source_style.configure(
            "ActiveSource.TCombobox",
            fieldbackground="#111722",
            background="#111722",
            foreground=TEXT,
            arrowcolor=RED,
            bordercolor="#6A2331",
            lightcolor="#6A2331",
            darkcolor="#6A2331",
        )
        self.active_source_combo = ttk.Combobox(
            source_controls,
            state="readonly",
            style="ActiveSource.TCombobox",
            width=27,
            font=("Segoe UI", 9),
        )
        self.active_source_combo.pack(side="left", ipady=3, pady=(2, 0))
        self.active_source_apply_button = tk.Button(
            source_controls,
            text="APLICAR FONTE",
            command=self._apply_source_to_running_observer,
            bg="#27202A",
            fg=TEXT,
            activebackground="#4B1D2A",
            activeforeground="white",
            relief="flat",
            bd=0,
            padx=12,
            pady=7,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
            state="disabled",
        )
        self.active_source_apply_button.pack(side="left", padx=(6, 8))
        self.stop_button = tk.Button(
            source_controls,
            text="PARAR OBSERVER",
            command=self.stop_observer,
            bg=RED_DARK,
            fg="#FFE9EC",
            activebackground=RED,
            activeforeground="white",
            relief="flat",
            bd=0,
            padx=16,
            pady=8,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
            state="disabled",
        )
        self.stop_button.pack(side="left")

        # Top signal cards.
        status_row = tk.Frame(content, bg=BG, height=76)
        status_row.pack(fill="x", pady=(0, 7))
        status_row.pack_propagate(False)
        for column in range(4):
            status_row.grid_columnconfigure(column, weight=1, uniform="status")
        status_specs = (
            ("observer", "OBS", "Ligação WebSocket", "◉"),
            ("backtrack", "BACKTRACK", "Buffer Aitum", "↶"),
            ("recording", "GRAVAÇÃO", "Canvas vertical", "●"),
            ("clips", "CLIPS", "Pedidos / gerados", "▣"),
        )
        for index, (key, title, subtitle, glyph) in enumerate(status_specs):
            shell, card = self._neon_panel(
                status_row, fill="#0B1018", accent="#632130",
                height=80, padx=12, pady=8,
            )
            shell.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 7, 0))
            top = tk.Frame(card, bg="#0B1018")
            top.pack(fill="x")
            self._label(
                top, glyph, 17, RED, "bold", bg="#0B1018",
            ).pack(side="left", padx=(0, 9))
            self._label(
                top, title, 8, MUTED, "bold", bg="#0B1018",
            ).pack(side="left", pady=(3, 0))
            if key == "clips":
                main = self._label(
                    top, "0", 18, TEXT, "bold", bg="#0B1018",
                )
                main.pack(side="right")
                dot = self._label(
                    top, "●", 10, MUTED, "bold", bg="#0B1018",
                )
                dot.pack(side="right", padx=(0, 8))
            else:
                dot = self._label(
                    top, "●", 10, "#596579", "bold", bg="#0B1018",
                )
                dot.pack(side="right", padx=(0, 7))
                main = self._label(
                    top, "A AGUARDAR", 11, MUTED, "bold", bg="#0B1018",
                )
                main.pack(side="right")
            detail = self._label(
                card, subtitle, 7, MUTED, bg="#0B1018",
            )
            detail.pack(anchor="w", pady=(2, 0))
            self.status_widgets[key] = (dot, main, detail)

        # Main command area: live counters, central Observer, recent events.
        middle = tk.Frame(content, bg=BG, height=390)
        middle.pack(fill="x", pady=(0, 7))
        middle.pack_propagate(False)

        detection_shell, detection = self._neon_panel(
            middle, fill="#090D15", accent="#702435",
            width=265, height=390, padx=13, pady=12,
        )
        detection_shell.pack(side="left", fill="y")
        self._label(
            detection, "♧  DETEÇÃO EM TEMPO REAL",
            10, TEXT, "bold", bg="#090D15",
        ).pack(anchor="w")
        tk.Frame(detection, bg=RED, height=2).pack(fill="x", pady=(9, 13))
        detection_specs = (
            ("kills", "KILLS", "☠"),
            ("double_kills", "DOUBLE KILLS", "☠×2"),
            ("triple_kills", "TRIPLE KILLS", "☠×3"),
            ("squad_wipes", "SQUAD WIPES", "♟"),
            ("intense", "AÇÃO INTENSA", "⌖"),
        )
        for key, label, glyph in detection_specs:
            row = tk.Frame(detection, bg="#090D15")
            row.pack(fill="x", pady=(0, 12))
            top = tk.Frame(row, bg="#090D15")
            top.pack(fill="x")
            self._label(
                top, glyph, 13, RED, "bold", bg="#090D15",
            ).pack(side="left", padx=(0, 8))
            self._label(
                top, label, 8, TEXT, "bold", bg="#090D15",
            ).pack(side="left")
            count = self._label(
                top, "0", 10, TEXT, "bold", bg="#090D15",
            )
            count.pack(side="right")
            self.detection_count_labels[key] = count
            bar = tk.Canvas(
                row, height=7, bg="#202833",
                highlightthickness=0, bd=0,
            )
            bar.pack(fill="x", pady=(5, 0))
            rect = bar.create_rectangle(0, 0, 0, 7, fill=GREEN, outline="")
            self.detection_bars[key] = (bar, rect)
        self._label(
            detection, "CONTAGEM DA SESSÃO", 7, RED, "bold", bg="#090D15",
        ).pack(anchor="w", side="bottom")

        center_shell, center = self._neon_panel(
            middle, fill="#080C14", accent="#8A2739",
            height=390, padx=14, pady=10,
        )
        center_shell.pack(side="left", fill="both", expand=True, padx=8)
        self._label(
            center, "NÚCLEO DE MONITORIZAÇÃO",
            8, MUTED, "bold", bg="#080C14",
        ).pack(anchor="n")
        orb = tk.Canvas(
            center, height=138, bg="#080C14",
            highlightthickness=0, bd=0,
        )
        orb.pack(fill="x", pady=(0, 1))
        self.center_status = tk.Label(
            orb, text="À AGUARDAR", bg="#080C14", fg=AMBER,
            font=("Segoe UI", 11, "bold"),
        )
        orb.bind("<Configure>", self._draw_observer_orb)

        mode_shell, mode_box = self._neon_panel(
            center, fill="#111722", accent="#56202C",
            height=118, padx=8, pady=6,
        )
        mode_shell.pack(fill="x", pady=(0, 6))
        self._label(
            mode_box, "MODO DE CAPTURA",
            7, MUTED, "bold", bg="#111722",
        ).pack(anchor="w")
        mode_row = tk.Frame(mode_box, bg="#111722")
        mode_row.pack(fill="x", pady=(4, 2))
        backtrack_mode = tk.Frame(
            mode_row, bg="#351019", highlightthickness=1,
            highlightbackground=RED, padx=7, pady=4,
        )
        backtrack_mode.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self.mode_buttons["backtrack"] = tk.Button(
            backtrack_mode,
            text="BACKTRACK  |  INICIAR",
            command=lambda: self._select_recording_mode("backtrack"),
            bg="#351019", fg=TEXT, activebackground="#4A1420",
            activeforeground="white", relief="flat", bd=0,
            font=("Segoe UI", 8, "bold"), cursor="hand2",
        )
        self.mode_buttons["backtrack"].pack(fill="x")
        full_mode = tk.Frame(
            mode_row, bg="#171D27", highlightthickness=1,
            highlightbackground="#344052", padx=7, pady=4,
        )
        full_mode.pack(side="left", fill="x", expand=True, padx=(5, 0))
        self.mode_buttons["full"] = tk.Button(
            full_mode,
            text="JOGO COMPLETO  |  INICIAR",
            command=lambda: self._select_recording_mode("full"),
            bg="#171D27", fg=MUTED, activebackground="#202A38",
            activeforeground=TEXT, relief="flat", bd=0,
            font=("Segoe UI", 8, "bold"), cursor="hand2",
        )
        self.mode_buttons["full"].pack(fill="x")
        self.mode_caption = self._label(
            mode_box,
            "Escolhe Backtrack ou Jogo Completo.",
            7, MUTED, bg="#111722", wraplength=620, justify="left",
        )
        self.mode_caption.pack(anchor="w", pady=(0, 3))

        folder_row = tk.Frame(mode_box, bg="#111722")
        folder_row.pack(fill="x", pady=(0, 0))
        self.recording_folder_label = self._label(
            folder_row, "PASTA AITUM: a detetar automaticamente...",
            6, MUTED, bg="#111722", wraplength=360, justify="left",
        )
        self.recording_folder_label.pack(side="left", fill="x", expand=True)
        self.recording_folder_button = tk.Button(
            folder_row, text="PASTA", command=self._choose_recording_folder,
            bg="#263143", fg=TEXT, activebackground="#394A62",
            activeforeground="white", relief="flat", bd=0,
            padx=8, pady=2, font=("Segoe UI", 6, "bold"), cursor="hand2",
        )
        force_end = tk.Button(
            folder_row, text="FORÇAR FIM",
            command=lambda: self._send_match_action("force_end"),
            bg="#48202A", fg="#FFE5E8", activebackground="#642B38",
            activeforeground="white", relief="flat", bd=0,
            padx=7, pady=2, font=("Segoe UI", 6, "bold"), cursor="hand2",
            state="disabled",
        )
        force_end.pack(side="right", padx=(4, 0))
        force_start = tk.Button(
            folder_row, text="FORÇAR INÍCIO",
            command=lambda: self._send_match_action("force_start"),
            bg="#193324", fg="#BFFFC5", activebackground="#28543A",
            activeforeground="white", relief="flat", bd=0,
            padx=7, pady=2, font=("Segoe UI", 6, "bold"), cursor="hand2",
            state="disabled",
        )
        force_start.pack(side="right", padx=(4, 0))
        self.recording_folder_button.pack(side="right", padx=(7, 0))
        self.manual_buttons = [force_start, force_end]

        timer_shell, timer_card = self._neon_panel(
            center, fill="#101722", accent="#3E2730",
            height=60, padx=8, pady=4,
        )
        timer_shell.pack(fill="x", pady=(4, 0))
        timer_top = tk.Frame(timer_card, bg="#101722")
        timer_top.pack(fill="x")
        timer_left = tk.Frame(timer_top, bg="#101722")
        timer_left.pack(side="left", fill="x", expand=True)
        self.timer_title = self._label(
            timer_left, "PRÓXIMO CLIP  /  JANELA DE SILÊNCIO",
            7, MUTED, "bold", bg="#101722",
        )
        self.timer_title.pack(anchor="w")
        self.timer_caption = self._label(
            timer_left, "À espera do primeiro evento",
            8, TEXT, bg="#101722",
        )
        self.timer_caption.pack(anchor="w", pady=(2, 0))
        self.timer_value = self._label(
            timer_top, "—", 18, TEXT, "bold", bg="#101722",
        )
        self.timer_value.pack(side="right", padx=(8, 2))

        recent_shell, recent = self._neon_panel(
            middle, fill="#090D15", accent="#702435",
            width=315, height=390, padx=11, pady=11,
        )
        recent_shell.pack(side="right", fill="y")
        recent_header = tk.Frame(recent, bg="#090D15")
        recent_header.pack(fill="x", pady=(0, 7))
        self._label(
            recent_header, "◎  EVENTOS RECENTES",
            9, TEXT, "bold", bg="#090D15",
        ).pack(side="left")
        self.event_total = self._label(
            recent_header, "0", 8, MUTED, bg="#090D15",
        )
        self.event_total.pack(side="right")
        tk.Frame(recent, bg=RED, height=2).pack(fill="x", pady=(0, 7))

        feed_shell = tk.Frame(recent, bg="#090D15")
        feed_shell.pack(fill="both", expand=True)
        self.feed_canvas = tk.Canvas(
            feed_shell, bg="#090D15",
            highlightthickness=0, bd=0,
        )
        scrollbar = tk.Scrollbar(
            feed_shell, orient="vertical", command=self.feed_canvas.yview,
        )
        self.feed_canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.feed_canvas.pack(side="left", fill="both", expand=True)
        self.feed_inner = tk.Frame(self.feed_canvas, bg="#090D15")
        self.feed_window = self.feed_canvas.create_window(
            (0, 0), window=self.feed_inner, anchor="nw",
        )
        self.feed_inner.bind(
            "<Configure>",
            lambda _event: self.feed_canvas.configure(
                scrollregion=self.feed_canvas.bbox("all")
            ),
        )
        self.feed_canvas.bind(
            "<Configure>",
            lambda event: self.feed_canvas.itemconfigure(
                self.feed_window, width=event.width,
            ),
        )
        self.feed_canvas.bind_all("<MouseWheel>", self._mousewheel)
        self.feed_placeholder = self._label(
            self.feed_inner, "À espera do primeiro evento confirmado.",
            8, MUTED, bg="#090D15", wraplength=250, justify="left",
        )
        self.feed_placeholder.pack(anchor="w", padx=9, pady=12)

        # Five actual session counters, matching the reference composition.
        stats = tk.Frame(content, bg=BG, height=72)
        stats.pack(fill="x", pady=(0, 7))
        stats.pack_propagate(False)
        stat_specs = (
            ("clips", "CLIPS HOJE", "▣"),
            ("kills", "KILLS", "☠"),
            ("double_kills", "DOUBLE KILLS", "☠×2"),
            ("triple_kills", "TRIPLE KILLS", "☠×3"),
            ("squad_wipes", "SQUAD WIPES", "♟"),
        )
        for column in range(5):
            stats.grid_columnconfigure(column, weight=1, uniform="session")
        for index, (key, label, glyph) in enumerate(stat_specs):
            shell, tile = self._neon_panel(
                stats, fill="#0B1018", accent="#662332",
                height=73, padx=11, pady=7,
            )
            shell.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 6, 0))
            self._label(
                tile, label, 7, MUTED, "bold", bg="#0B1018",
            ).pack(anchor="w")
            value_row = tk.Frame(tile, bg="#0B1018")
            value_row.pack(fill="x", pady=(1, 0))
            self._label(
                value_row, glyph, 17, RED, "bold", bg="#0B1018",
            ).pack(side="left", padx=(0, 8))
            value = self._label(
                value_row, "0", 22, TEXT, "bold", bg="#0B1018",
            )
            value.pack(side="left")
            self.stat_labels[key] = value

        # Recent individual MP4s: real extracted thumbnails, whole card opens the file.
        clips_shell, clips_panel = self._neon_panel(
            content, fill="#090D15", accent="#702435",
            height=160, padx=12, pady=7,
        )
        clips_shell.pack(fill="x", pady=(0, 7))
        clips_header = tk.Frame(clips_panel, bg="#090D15")
        clips_header.pack(fill="x", pady=(0, 5))
        self._label(
            clips_header, "▣  CLIPES RECENTES",
            9, TEXT, "bold", bg="#090D15",
        ).pack(side="left")
        self.clip_count_label = self._label(
            clips_header, "0 vídeos", 8, MUTED, bg="#090D15",
        )
        self.clip_count_label.pack(side="right")
        tk.Frame(clips_panel, bg=RED, height=2).pack(fill="x", pady=(0, 5))
        self.clip_canvas = tk.Canvas(
            clips_panel, height=104, bg="#090D15",
            highlightthickness=0, bd=0,
        )
        clip_scroll = tk.Scrollbar(
            clips_panel, orient="horizontal",
            command=self.clip_canvas.xview,
        )
        self.clip_canvas.configure(xscrollcommand=clip_scroll.set)
        self.clip_canvas.pack(fill="x", expand=False)
        clip_scroll.pack(fill="x", pady=(2, 0))
        self.clip_inner = tk.Frame(self.clip_canvas, bg="#090D15")
        self.clip_window = self.clip_canvas.create_window(
            (0, 0), window=self.clip_inner, anchor="nw",
        )
        self.clip_inner.bind(
            "<Configure>",
            lambda _event: self.clip_canvas.configure(
                scrollregion=self.clip_canvas.bbox("all")
            ),
        )

        footer = tk.Frame(content, bg=BG)
        footer.pack(fill="x", pady=(3, 0))
        tk.Frame(footer, bg="#45212C", height=1).pack(fill="x", pady=(0, 5))
        self._label(footer, "●", 11, GREEN, "bold", bg=BG).pack(side="left")
        self._label(
            footer, "OBSERVER EM EXECUÇÃO  •  IA LOCAL",
            7, MUTED, "bold", bg=BG,
        ).pack(side="left", padx=(6, 13))
        self.log_label = self._label(
            footer, "À espera de ligação ao OBS.", 8, MUTED, bg=BG,
        )
        self.log_label.pack(side="left", fill="x", expand=True)

        self.secondary_page = tk.Frame(
            root_shell, bg=BG, padx=18, pady=16,
        )
        self.secondary_page.pack_forget()
        self.secondary_canvas = tk.Canvas(
            self.secondary_page, bg=BG, highlightthickness=0, bd=0,
        )
        self.secondary_scrollbar = tk.Scrollbar(
            self.secondary_page, orient="vertical",
            command=self.secondary_canvas.yview,
        )
        self.secondary_canvas.configure(
            yscrollcommand=self.secondary_scrollbar.set,
        )
        self.secondary_canvas.pack(side="left", fill="both", expand=True)
        self.secondary_scrollbar.pack(side="right", fill="y")
        self.secondary_body = tk.Frame(self.secondary_canvas, bg=BG)
        self.secondary_window = self.secondary_canvas.create_window(
            (0, 0), window=self.secondary_body, anchor="nw",
        )
        self.secondary_body.bind(
            "<Configure>",
            lambda _event: self.secondary_canvas.configure(
                scrollregion=self.secondary_canvas.bbox("all")
            ),
        )
        self.secondary_canvas.bind(
            "<Configure>",
            lambda event: self.secondary_canvas.itemconfigure(
                self.secondary_window, width=event.width,
            ),
        )
        self.secondary_canvas.bind("<MouseWheel>", self._secondary_mousewheel)

    def _draw_observer_orb(self, event) -> None:
        canvas = event.widget
        canvas.delete("all")
        cx, cy = event.width / 2, 57
        for radius, color, width in (
            (53, "#4D1722", 2),
            (48, RED, 3),
            (41, "#8E1B2B", 1),
            (33, "#44202A", 2),
            (25, "#263244", 1),
        ):
            canvas.create_oval(
                cx-radius, cy-radius, cx+radius, cy+radius,
                outline=color, width=width,
            )
        for angle in range(0, 360, 12):
            radians = math.radians(angle)
            outer = 68 if angle % 36 == 0 else 64
            x1 = cx + 57 * math.cos(radians)
            y1 = cy + 57 * math.sin(radians)
            x2 = cx + outer * math.cos(radians)
            y2 = cy + outer * math.sin(radians)
            canvas.create_line(
                x1, y1, x2, y2,
                fill=RED if angle % 36 == 0 else "#79303D",
                width=2 if angle % 36 == 0 else 1,
            )
        if self.core_icon_image is not None:
            canvas.create_image(cx, cy-3, image=self.core_icon_image)
        else:
            canvas.create_text(
                cx, cy-3, text="☠", fill=TEXT,
                font=("Segoe UI Symbol", 30, "bold"),
            )
        canvas.create_text(
            cx, cy+35, text="OBSERVER", fill=TEXT,
            font=("Segoe UI", 13, "bold"),
        )
        canvas.create_window(cx, cy+58, window=self.center_status)

    def _secondary_mousewheel(self, event) -> None:
        if self.secondary_canvas is None:
            return
        try:
            self.secondary_canvas.yview_scroll(
                int(-1 * (event.delta / 120)), "units"
            )
        except tk.TclError:
            pass

    def _navigate_page(self, page: str) -> None:
        allowed = {
            "dashboard", "monitoring", "events", "clips", "matches",
            "statistics", "sources", "ai", "diagnostics", "settings",
        }
        if page not in allowed:
            return
        self.active_page = page
        if self.dashboard_page is None or self.secondary_page is None:
            return
        if page == "dashboard":
            self.secondary_page.pack_forget()
            self.dashboard_page.pack(side="left", fill="both", expand=True)
        else:
            self.dashboard_page.pack_forget()
            self.secondary_page.pack(side="left", fill="both", expand=True)
            self._render_secondary_page(page)
            if self.secondary_canvas is not None:
                self.secondary_canvas.yview_moveto(0.0)

        for key, button in self.nav_buttons.items():
            active = key == page
            button.configure(
                bg="#351019" if active else SIDEBAR,
                fg=TEXT if active else MUTED,
                highlightthickness=1 if active else 0,
                highlightbackground=RED,
            )

    def _read_jsonl(self, path: Path | None, limit: int = 500) -> list[dict]:
        if path is None or not path.is_file():
            return []
        rows: list[dict] = []
        try:
            with path.open("r", encoding="utf-8-sig", errors="replace") as stream:
                for line in stream:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(item, dict):
                        rows.append(item)
        except OSError:
            return []
        return rows[-max(1, limit):]

    def _refresh_session_data(self) -> None:
        if self.session_dir is None:
            return
        self.session_events = self._read_jsonl(self.session_dir / "events.jsonl")
        self.match_records = self._read_jsonl(self.session_dir / "matches.jsonl")
        discovered: dict[str, dict] = {}
        for record in self.match_records:
            match_id = str(record.get("match_id") or "").strip()
            event = str(record.get("event") or "")
            if not match_id or not event.startswith("analysis_"):
                continue
            status = event.removeprefix("analysis_")
            recovered = {
                "match_id": match_id,
                "status": status,
                "videos": record.get("videos") or [],
                "input_videos": record.get("input_videos") or record.get("videos") or [],
                "output_dir": record.get("output_dir") or "",
                "report": record.get("report"),
                "clip_files": record.get("clip_files") or [],
                "highlights": record.get("highlights", 0),
                "videos_analysed": record.get("videos_analysed", 0),
                "qwen_failed_sheets": record.get("qwen_failed_sheets", 0),
                "error": record.get("error"),
                "log": record.get("log"),
                "log_tail": record.get("log_tail", ""),
            }
            discovered[match_id] = recovered
        matches_root = self.session_dir / "matches"
        if matches_root.is_dir():
            try:
                folders = [item for item in matches_root.iterdir() if item.is_dir()]
            except OSError:
                folders = []
            for folder in folders:
                match_id = folder.name
                status: dict = {"match_id": match_id, "output_dir": str(folder)}
                manifest = folder / "analysis-job.json"
                if manifest.is_file():
                    try:
                        status["manifest"] = json.loads(manifest.read_text(encoding="utf-8"))
                    except (OSError, UnicodeError, json.JSONDecodeError):
                        status["manifest"] = {}
                manifests = sorted(
                    folder.rglob("analysis-job.json"),
                    key=lambda item: item.stat().st_mtime_ns,
                )
                if manifests:
                    try:
                        status["manifest"] = json.loads(
                            manifests[-1].read_text(encoding="utf-8")
                        )
                    except (OSError, UnicodeError, json.JSONDecodeError):
                        status["manifest"] = {}
                recorded_status = discovered.get(match_id, {})
                manifest_data = status.get("manifest") or {}
                report_root = Path(
                    str(manifest_data.get("output_directory") or folder)
                ).expanduser()
                if not report_root.is_absolute():
                    report_root = folder / report_root
                reports = sorted(
                    report_root.glob("analysis-*/report.json"),
                    key=lambda item: item.stat().st_mtime_ns,
                )
                if reports:
                    try:
                        report = json.loads(reports[-1].read_text(encoding="utf-8"))
                        status.update({
                            "status": "completed",
                            "report": str(reports[-1]),
                            "videos": report.get("videos", []),
                            "videos_analysed": len(report.get("videos", [])),
                            "input_videos": (status.get("manifest") or {}).get("input_videos", []),
                            "clip_files": [
                                str(value) for value in report.get("individual_clips", [])
                                if isinstance(value, str) and Path(value).is_file()
                            ],
                            "highlights": len(report.get("selected_highlights", [])),
                            "qwen_failed_sheets": int(report.get("qwen_failed_sheets", 0)),
                        })
                    except (OSError, UnicodeError, json.JSONDecodeError):
                        status["status"] = "report_error"
                elif recorded_status.get("status") == "failed":
                    status.update(recorded_status)
                    status["manifest"] = manifest_data
                    status["output_dir"] = str(folder)
                    status["input_videos"] = manifest_data.get("input_videos", [])
                elif status.get("manifest"):
                    status["status"] = "started"
                elif recorded_status:
                    status.update(recorded_status)
                if not status.get("input_videos"):
                    status["input_videos"] = (status.get("manifest") or {}).get("input_videos", [])
                discovered[match_id] = status
        self.match_analysis_status.update(discovered)

        recovered_clips: list[str] = []
        for result in discovered.values():
            recovered_clips.extend(result.get("clip_files") or [])
        known_paths = {
            os.path.normcase(os.path.normpath(str(Path(path).resolve())))
            for path in self.recent_clips
            if Path(path).is_file()
        }
        missing_paths = []
        for value in recovered_clips:
            path = Path(value)
            if not path.is_file():
                continue
            key = os.path.normcase(os.path.normpath(str(path.resolve())))
            if key not in known_paths:
                known_paths.add(key)
                missing_paths.append(str(path.resolve()))
        if missing_paths:
            self._add_recent_clips(missing_paths)

    def _page_card(self, parent, title: str, subtitle: str = "") -> tk.Frame:
        shell = tk.Frame(
            parent, bg="#0B1018", padx=14, pady=12,
            highlightthickness=1, highlightbackground="#54212E",
        )
        shell.pack(fill="x", pady=(0, 9))
        tk.Frame(shell, bg=RED, height=2).pack(fill="x", pady=(0, 9))
        self._label(shell, title, 10, TEXT, "bold", bg="#0B1018").pack(anchor="w")
        if subtitle:
            self._label(
                shell, subtitle, 8, MUTED, bg="#0B1018",
                wraplength=1100, justify="left",
            ).pack(anchor="w", pady=(4, 0))
        return shell

    def _page_value(self, parent, label: str, value: str, color: str = TEXT) -> None:
        row = tk.Frame(parent, bg="#0B1018")
        row.pack(fill="x", pady=(5, 0))
        self._label(row, label, 8, MUTED, bg="#0B1018").pack(side="left")
        self._label(
            row, value or "—", 8, color, "bold", bg="#0B1018",
            wraplength=720, justify="right",
        ).pack(side="right")

    def _render_secondary_page(self, page: str) -> None:
        if self.secondary_body is None:
            return
        self._refresh_session_data()
        for child in self.secondary_body.winfo_children():
            child.destroy()

        page_meta = {
            "monitoring": ("MONITORIZAÇÃO", "Estado em tempo real da ligação, da fonte analisada e das saídas Aitum."),
            "events": ("EVENTOS", "Histórico de acontecimentos detetados, com categoria curta e estado de confirmação."),
            "clips": ("CLIPS", "Biblioteca local dos clips individuais produzidos pelo Observer e pela análise IA."),
            "matches": ("PARTIDAS / VODS", "Gravações completas encontradas, relatórios de análise e reprocessamento de vídeos."),
            "statistics": ("ESTATÍSTICAS", "Contagens desta sessão e resultados extraídos dos registos reais do Observer."),
            "sources": ("FONTES OBS", "Muda a fonte que o Observer analisa sem reiniciar o processo."),
            "ai": ("ANÁLISE IA", "Modelo local, amostragem OCR/Qwen e resultados da análise de partidas completas."),
            "diagnostics": ("DIAGNÓSTICO", "Estado dos serviços e registos técnicos recentes para localizar falhas."),
            "settings": ("CONFIGURAÇÕES", "Localizações e parâmetros atuais. As alterações avançadas continuam no ficheiro de configuração."),
        }
        title, subtitle = page_meta.get(page, ("OBSERVER", ""))
        header = tk.Frame(self.secondary_body, bg=BG)
        header.pack(fill="x", pady=(0, 14))
        self._label(header, title, 19, TEXT, "bold", bg=BG).pack(anchor="w")
        self._label(
            header, subtitle, 9, MUTED, bg=BG,
            wraplength=1100, justify="left",
        ).pack(anchor="w", pady=(4, 0))
        tk.Frame(self.secondary_body, bg=RED, height=2).pack(fill="x", pady=(0, 14))
        body = tk.Frame(self.secondary_body, bg=BG)
        body.pack(fill="both", expand=True)

        renderers = {
            "monitoring": self._render_monitoring_page,
            "events": self._render_events_page,
            "clips": self._render_clips_page,
            "matches": self._render_matches_page,
            "statistics": self._render_statistics_page,
            "sources": self._render_sources_page,
            "ai": self._render_ai_page,
            "diagnostics": self._render_diagnostics_page,
            "settings": self._render_settings_page,
        }
        renderer = renderers.get(page)
        if renderer is not None:
            renderer(body)

    def _render_monitoring_page(self, body) -> None:
        ready = self.latest_ready
        status = self.latest_dashboard_status
        observer_online = status.get("observer", ready.get("observer")) is True
        aitum_online = status.get("aitum_connected", ready.get("aitum_connected")) is True
        source = str(status.get("source_name") or ready.get("source_name") or self.current_source_name)
        cards = tk.Frame(body, bg=BG)
        cards.pack(fill="x")
        for key, label, value, good in (
            ("observer", "OBSERVER", "ONLINE" if observer_online else "OFFLINE", observer_online),
            ("aitum", "AITUM VERTICAL", "LIGADO" if aitum_online else "SEM LIGAÇÃO", aitum_online),
            ("backtrack", "BACKTRACK", "ATIVO" if status.get("backtrack", ready.get("backtrack")) is True else "INATIVO", status.get("backtrack", ready.get("backtrack")) is True),
            ("recording", "GRAVAÇÃO", "A GRAVAR" if status.get("recording", ready.get("recording")) is True else "PARADA", status.get("recording", ready.get("recording")) is True),
        ):
            card = tk.Frame(cards, bg="#0B1018", padx=12, pady=14, highlightthickness=1, highlightbackground="#54212E")
            card.pack(side="left", fill="x", expand=True, padx=(0, 8))
            self._label(card, label, 8, MUTED, "bold", bg="#0B1018").pack(anchor="w")
            self._label(card, value, 14, GREEN if good else RED, "bold", bg="#0B1018").pack(anchor="w", pady=(6, 0))

        source_card = self._page_card(body, "FONTE EM ANÁLISE", "A imagem é obtida diretamente da fonte OBS selecionada.")
        self._page_value(source_card, "Fonte atual", source, GREEN if source else AMBER)
        width = status.get("capture_width") or ready.get("capture_width") or "—"
        height = status.get("capture_height") or ready.get("capture_height") or "—"
        self._page_value(source_card, "Resolução da captura", f"{width} × {height}")
        self._page_value(source_card, "Modo de gravação", str(status.get("recording_mode") or ready.get("recording_mode") or self.recording_mode).upper())
        self._page_value(source_card, "Estado da partida", str(status.get("match_state") or ready.get("match_state") or "idle").upper())
        note = self._page_card(body, "COMPORTAMENTO", "A troca da fonte altera apenas a imagem analisada pelo Observer. Não muda a cena de saída do OBS nem reinicia o Backtrack.")
        tk.Button(
            note, text="GERIR FONTES OBS",
            command=lambda: self._navigate_page("sources"),
            bg="#641421", fg="white", activebackground=RED,
            relief="flat", bd=0, padx=12, pady=7,
            font=("Segoe UI", 8, "bold"), cursor="hand2",
        ).pack(anchor="w", pady=(9, 0))

    def _render_events_page(self, body) -> None:
        events = self.session_events[-100:]
        card = self._page_card(body, "HISTÓRICO DE EVENTOS", f"{len(events)} registo(s) encontrados nesta sessão.")
        if not events:
            self._label(
                card, "Ainda não existem eventos guardados nesta sessão.",
                9, MUTED, bg="#0B1018",
            ).pack(anchor="w", pady=(8, 2))
            return
        for item in reversed(events):
            category = str(item.get("category") or item.get("signals") or "EVENTO").upper()
            if isinstance(item.get("signals"), list):
                category = " / ".join(str(x).replace("_", " ").upper() for x in item["signals"])
            decision = str(item.get("decision") or item.get("event") or "detetado").upper()
            observed = str(item.get("observed_at") or item.get("timestamp") or "")
            row = tk.Frame(card, bg="#121A27", padx=9, pady=7, highlightthickness=1, highlightbackground="#27374A")
            row.pack(fill="x", pady=(0, 5))
            self._label(row, category[:70], 9, "#FF7188", "bold", bg="#121A27").pack(side="left", fill="x", expand=True)
            self._label(row, decision[:24], 7, AMBER if "UNCERTAIN" in decision else GREEN, "bold", bg="#121A27").pack(side="right", padx=(8, 0))
            if observed:
                self._label(row, observed[:30], 7, MUTED, bg="#121A27").pack(side="right", padx=(8, 0))

    def _render_clips_page(self, body) -> None:
        header = self._page_card(body, "BIBLIOTECA DE CLIPS", f"{len(self.recent_clips)} vídeo(s) válidos guardados no histórico.")
        actions = tk.Frame(header, bg="#0B1018")
        actions.pack(fill="x", pady=(7, 0))
        tk.Button(
            actions, text="ABRIR PASTA DOS CLIPS",
            command=lambda: self._open_directory(Path(self.recent_clips[0]).parent if self.recent_clips else RECENT_CLIPS_FILE.parent),
            bg="#263143", fg=TEXT, activebackground="#394A62",
            relief="flat", bd=0, padx=10, pady=6,
            font=("Segoe UI", 8, "bold"), cursor="hand2",
        ).pack(side="left")
        if not self.recent_clips:
            self._label(header, "Ainda não há clips individuais gerados.", 9, MUTED, bg="#0B1018").pack(anchor="w", pady=(10, 0))
            return
        for clip in self.recent_clips:
            path = Path(clip)
            row = tk.Frame(header, bg="#121A27", padx=9, pady=7)
            row.pack(fill="x", pady=(6, 0))
            self._label(row, f"{clip_display_label(path)}  •  {path.name}", 8, TEXT, "bold", bg="#121A27", wraplength=760).pack(side="left", fill="x", expand=True)
            tk.Button(
                row, text="ABRIR",
                command=lambda selected=clip: self._open_recent_clip(selected),
                bg="#641421", fg="white", activebackground=RED,
                relief="flat", bd=0, padx=10, pady=4,
                font=("Segoe UI", 7, "bold"), cursor="hand2",
            ).pack(side="right")

    def _collect_match_groups(self) -> dict[str, dict]:
        groups: dict[str, dict] = {}
        for record in self.match_records:
            match_id = str(record.get("match_id") or "").strip()
            if not match_id:
                continue
            group = groups.setdefault(match_id, {
                "match_id": match_id, "videos": [], "events": [],
                "status": "registada", "started_at": "", "stopped_at": "",
                "error": "",
            })
            event = str(record.get("event") or "")
            group["events"].append(record)
            for video in record.get("videos") or []:
                if isinstance(video, str) and video not in group["videos"]:
                    group["videos"].append(video)
            for video in record.get("input_videos") or []:
                if isinstance(video, str) and video not in group["videos"]:
                    group["videos"].append(video)
            if event == "recording_started":
                group["status"] = "GRAVADA"
                group["started_at"] = str(record.get("observed_at") or "")
            elif event in {"recording_stopped", "recording_stopped_on_observer_shutdown"}:
                group["status"] = "GRAVAÇÃO TERMINADA"
                group["stopped_at"] = str(record.get("stopped_at") or record.get("observed_at") or "")
                for video in record.get("videos") or []:
                    if isinstance(video, str) and video not in group["videos"]:
                        group["videos"].append(video)
            elif event == "recording_file_not_found":
                group["status"] = "FICHEIRO NÃO ENCONTRADO"
                group["error"] = str(record.get("error") or "A gravação terminou sem VOD detetado.")
            elif event.startswith("analysis_"):
                group["status"] = event.replace("analysis_", "").upper()
                group["error"] = str(record.get("error") or record.get("log_tail") or "")
        for match_id, live in self.live_match_status.items():
            group = groups.setdefault(match_id, {
                "match_id": match_id, "videos": [], "events": [],
                "status": "EM CURSO", "started_at": "", "stopped_at": "",
            })
            group["status"] = str(live.get("status") or group["status"]).upper()
            for video in live.get("videos") or []:
                if isinstance(video, str) and video not in group["videos"]:
                    group["videos"].append(video)
        return groups

    def _render_matches_page(self, body) -> None:
        actions = self._page_card(body, "GRAVAÇÕES COMPLETAS", "Os VODs do Aitum são mantidos como originais. A análise cria uma pasta separada com relatório e clips individuais.")
        tk.Button(
            actions, text="ADICIONAR VÍDEO(S) PARA ANALISAR",
            command=self._choose_video_files_for_analysis,
            bg="#641421", fg="white", activebackground=RED,
            relief="flat", bd=0, padx=12, pady=7,
            font=("Segoe UI", 8, "bold"), cursor="hand2",
        ).pack(anchor="w", pady=(8, 3))

        groups = self._collect_match_groups()
        for match_id, group in sorted(groups.items(), reverse=True):
            analysis = self.match_analysis_status.get(match_id, {})
            card = self._page_card(
                body, match_id,
                f"Estado: {analysis.get('status') or group.get('status') or 'REGISTADA'}",
            )
            videos = [path for path in group.get("videos", []) if Path(path).is_file()]
            if not videos:
                raw_inputs = (
                    analysis.get("input_videos")
                    or (analysis.get("manifest") or {}).get("input_videos", [])
                )
                videos = [
                    value for value in raw_inputs
                    if isinstance(value, str) and Path(value).is_file()
                ]
            if not videos:
                self._label(
                    card,
                    group.get("error") or "Ainda não foi associado um ficheiro de vídeo a esta partida.",
                    8, RED if group.get("error") else AMBER,
                    bg="#0B1018", wraplength=900,
                ).pack(anchor="w", pady=(6, 0))
            for video in videos:
                row = tk.Frame(card, bg="#121A27", padx=8, pady=6)
                row.pack(fill="x", pady=(5, 0))
                self._label(row, Path(video).name, 8, TEXT, "bold", bg="#121A27", wraplength=650).pack(side="left", fill="x", expand=True)
                tk.Button(
                    row, text="ABRIR",
                    command=lambda selected=video: self._open_recent_clip(selected),
                    bg="#263143", fg=TEXT, activebackground="#394A62",
                    relief="flat", bd=0, padx=8, pady=4,
                    font=("Segoe UI", 7, "bold"), cursor="hand2",
                ).pack(side="right", padx=(5, 0))
            if videos:
                tk.Button(
                    card, text="ANALISAR / REANALISAR",
                    command=lambda selected=list(videos), mid=match_id: self._start_manual_match_analysis(selected, mid),
                    bg="#193324", fg="#BFFFC5", activebackground="#28543A",
                    relief="flat", bd=0, padx=10, pady=6,
                    font=("Segoe UI", 8, "bold"), cursor="hand2",
                ).pack(anchor="w", pady=(8, 0))
            if analysis:
                self._page_value(card, "Vídeos analisados", str(analysis.get("videos_analysed", "—")))
                self._page_value(card, "Momentos aprovados", str(analysis.get("highlights", "—")))
                self._page_value(card, "Clips individuais", str(len(analysis.get("clip_files") or [])))
                self._page_value(card, "Folhas Qwen com erro", str(analysis.get("qwen_failed_sheets", "—")), AMBER if int(analysis.get("qwen_failed_sheets", 0) or 0) else MUTED)
                if analysis.get("status") == "completed" and int(analysis.get("highlights", 0) or 0) == 0:
                    self._label(
                        card,
                        "ANÁLISE CONCLUÍDA: o VOD foi processado, mas não foram encontrados momentos com pontuação suficiente. Não é uma falha de gravação.",
                        8, AMBER, bg="#0B1018", wraplength=900,
                    ).pack(anchor="w", pady=(7, 0))
                if analysis.get("error"):
                    self._label(card, str(analysis["error"]), 8, RED, bg="#0B1018", wraplength=900).pack(anchor="w", pady=(6, 0))
                file_actions = tk.Frame(card, bg="#0B1018")
                file_actions.pack(fill="x", pady=(8, 0))
                if analysis.get("report") and Path(str(analysis["report"])).is_file():
                    tk.Button(
                        file_actions, text="ABRIR REPORT.JSON",
                        command=lambda selected=Path(str(analysis["report"])): self._open_file(selected),
                        bg="#263143", fg=TEXT, activebackground="#394A62",
                        relief="flat", bd=0, padx=9, pady=5,
                        font=("Segoe UI", 7, "bold"), cursor="hand2",
                    ).pack(side="left", padx=(0, 6))
                if analysis.get("log") and Path(str(analysis["log"])).is_file():
                    tk.Button(
                        file_actions, text="ABRIR LOG",
                        command=lambda selected=Path(str(analysis["log"])): self._open_file(selected),
                        bg="#263143", fg=TEXT, activebackground="#394A62",
                        relief="flat", bd=0, padx=9, pady=5,
                        font=("Segoe UI", 7, "bold"), cursor="hand2",
                    ).pack(side="left", padx=(0, 6))
                if analysis.get("output_dir") and Path(str(analysis["output_dir"])).is_dir():
                    tk.Button(
                        file_actions, text="ABRIR PASTA DA ANÁLISE",
                        command=lambda selected=Path(str(analysis["output_dir"])): self._open_directory(selected),
                        bg="#263143", fg=TEXT, activebackground="#394A62",
                        relief="flat", bd=0, padx=9, pady=5,
                        font=("Segoe UI", 7, "bold"), cursor="hand2",
                    ).pack(side="left")
                if analysis.get("log_tail"):
                    log_box = tk.Frame(card, bg="#101722", padx=8, pady=7)
                    log_box.pack(fill="x", pady=(6, 0))
                    self._label(
                        log_box, str(analysis["log_tail"])[-3000:],
                        7, MUTED, bg="#101722", wraplength=1000, justify="left",
                    ).pack(anchor="w")
        if not groups:
            self._label(actions, "Ainda não há partidas completas registadas nesta sessão. Também podes selecionar aqui uma gravação antiga para a analisar.", 9, MUTED, bg="#0B1018", wraplength=900).pack(anchor="w", pady=(9, 0))

    def _render_statistics_page(self, body) -> None:
        self._refresh_session_data()
        counts = {
            "KILLS": 0, "DOUBLE KILLS": 0, "TRIPLE KILLS": 0,
            "SQUAD WIPES": 0, "VICTORIES": 0, "OUTROS EVENTOS": 0,
        }
        mapping = {
            "elimination": "KILLS", "enemy_killed": "KILLS",
            "headshot": "KILLS", "headshot_elimination": "KILLS",
            "double_kill": "DOUBLE KILLS", "triple_kill": "TRIPLE KILLS",
            "squad_wipe": "SQUAD WIPES", "victory": "VICTORIES",
        }
        for item in self.session_events:
            category = str(item.get("category") or "").lower()
            if not category:
                signals = item.get("signals") or []
                category = str(signals[0] if signals else "").lower()
            key = mapping.get(category, "OUTROS EVENTOS")
            counts[key] += 1
        clips = len(self.recent_clips)
        matches = len(self._collect_match_groups())
        card = self._page_card(body, "RESUMO DA SESSÃO", f"{len(self.session_events)} evento(s) persistidos • {matches} partida(s) registadas • {clips} clip(s) individuais na biblioteca.")
        for label, value in counts.items():
            self._page_value(card, label, str(value))
        self._page_value(card, "CLIPS IA DISPONÍVEIS", str(clips))
        self._page_value(card, "PARTIDAS COMPLETAS", str(matches))
        self._page_value(card, "PEDIDOS AITUM NESTA SESSÃO", str(self.clip_count))

    def _render_sources_page(self, body) -> None:
        card = self._page_card(body, "FONTE QUE O OBSERVER ANALISA", "A lista contém as fontes de imagem devolvidas pelo OBS WebSocket. A fonte pode ser alterada enquanto o Observer está em execução.")
        self._page_value(card, "Fonte ativa", self.current_source_name, GREEN if self.current_source_name else AMBER)
        controls = tk.Frame(card, bg="#0B1018")
        controls.pack(fill="x", pady=(12, 0))
        self.source_page_combo = ttk.Combobox(
            controls, state="readonly", width=52, font=("Segoe UI", 9),
        )
        self.source_page_combo.pack(side="left", padx=(0, 8), ipady=3)
        labels = list(self.active_source_options)
        self.source_page_combo.configure(values=labels)
        selected = next(
            (label for label, item in self.active_source_options.items() if item.get("name") == self.current_source_name),
            "",
        )
        if selected:
            self.source_page_combo.set(selected)
        self.source_page_apply_button = tk.Button(
            controls, text="APLICAR FONTE",
            command=lambda: self._apply_source_to_running_observer(self.source_page_combo),
            bg="#641421", fg="white", activebackground=RED,
            relief="flat", bd=0, padx=12, pady=7,
            font=("Segoe UI", 8, "bold"), cursor="hand2",
            state="normal" if labels and self.ready else "disabled",
        )
        self.source_page_apply_button.pack(side="left")
        if not labels:
            self._label(card, "A lista aparece depois de o Observer estabelecer ligação ao OBS.", 8, AMBER, bg="#0B1018").pack(anchor="w", pady=(10, 0))

    def _read_config_snapshot(self) -> dict:
        try:
            payload = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
            return payload if isinstance(payload, dict) else {}
        except (OSError, UnicodeError, json.JSONDecodeError):
            return {}

    def _render_ai_page(self, body) -> None:
        config = self._read_config_snapshot()
        model = str((config.get("ollama") or {}).get("model") or self.latest_ready.get("ollama_model") or "—")
        recording = config.get("recording") if isinstance(config.get("recording"), dict) else {}
        card = self._page_card(body, "MODELO LOCAL", "A análise é feita localmente através de Windows OCR e Ollama; os vídeos originais não são alterados.")
        self._page_value(card, "Modelo de visão", model, GREEN)
        self._page_value(card, "Servidor Ollama", str((config.get("ollama") or {}).get("url") or "http://127.0.0.1:11434"))
        settings = self._page_card(body, "AMOSTRAGEM E JANELA DE CLIPS")
        for label, key, default in (
            ("Intervalo OCR (s)", "analysis_interval_seconds", 1.0),
            ("Intervalo Qwen (s)", "qwen_interval_seconds", 30.0),
            ("Segundos antes do evento", "before_seconds", 8.0),
            ("Segundos depois do evento", "after_seconds", 6.0),
            ("Máximo de highlights por partida", "maximum_highlights", 30),
            ("Tempo máximo para finalizar VOD (s)", "file_wait_seconds", 30),
        ):
            self._page_value(settings, label, str(recording.get(key, default)))
        self._page_value(settings, "Modo de imagem", "Fotograma vertical completo")
        tk.Button(
            settings, text="ABRIR CONFIGURAÇÃO AVANÇADA",
            command=lambda: self._open_file(CONFIG),
            bg="#263143", fg=TEXT, activebackground="#394A62",
            relief="flat", bd=0, padx=10, pady=6,
            font=("Segoe UI", 8, "bold"), cursor="hand2",
        ).pack(anchor="w", pady=(10, 0))

    def _render_diagnostics_page(self, body) -> None:
        ready = self.latest_ready
        status = self.latest_dashboard_status
        card = self._page_card(body, "LIGAÇÕES E COMPONENTES")
        self._page_value(card, "OBS WebSocket", "LIGADO" if status.get("aitum_connected", ready.get("aitum_connected")) is True else "SEM CONFIRMAÇÃO", GREEN if status.get("aitum_connected", ready.get("aitum_connected")) is True else AMBER)
        self._page_value(card, "Fonte OBS", self.current_source_name)
        self._page_value(card, "Aitum Backtrack", str(status.get("backtrack", ready.get("backtrack", "—"))))
        self._page_value(card, "Modelo Ollama", str(ready.get("ollama_model") or self._read_config_snapshot().get("ollama", {}).get("model") or "—"))
        self._page_value(card, "Versão Ollama", str(ready.get("ollama_version") or "—"))
        self._page_value(card, "Windows OCR", str(ready.get("ocr_language") or "—"))
        self._page_value(card, "Captura OBS", f"{ready.get('capture_width', '—')} × {ready.get('capture_height', '—')}")
        self._page_value(card, "Intervalo OCR", f"{ready.get('capture_interval_seconds', '—')} s")
        self._page_value(card, "Intervalo Qwen", f"{ready.get('qwen_interval_seconds', '—')} s")
        self._page_value(card, "Diretório Aitum", self.recording_directory or self.recording_directory_source or "não identificado", GREEN if self.recording_directory else AMBER)
        self._page_value(card, "Sessão local", str(self.session_dir or "não identificada"))
        log_card = self._page_card(body, "REGISTOS RECENTES", "As últimas linhas emitidas pelo processo Observer.")
        if not self.diagnostic_log:
            self._label(log_card, "Ainda não foram recebidos registos.", 8, MUTED, bg="#0B1018").pack(anchor="w", pady=(7, 0))
        for line in self.diagnostic_log[-40:]:
            color = RED if "ERRO" in line.upper() or "FALH" in line.upper() else MUTED
            self._label(
                log_card, line[-260:], 7, color, bg="#0B1018",
                wraplength=1100, justify="left",
            ).pack(anchor="w", pady=(2, 0))

    def _render_settings_page(self, body) -> None:
        config = self._read_config_snapshot()
        storage = config.get("storage") if isinstance(config.get("storage"), dict) else {}
        recording = config.get("recording") if isinstance(config.get("recording"), dict) else {}
        card = self._page_card(body, "LOCALIZAÇÕES")
        self._page_value(card, "Ficheiro de configuração", str(CONFIG))
        self._page_value(card, "Pasta de sessões", str(storage.get("directory") or "—"))
        self._page_value(card, "Pasta de gravação Aitum", self.recording_directory or str(recording.get("directory") or "automática"))
        self._page_value(card, "Pasta de histórico de clips", str(RECENT_CLIPS_FILE))
        actions = tk.Frame(card, bg="#0B1018")
        actions.pack(fill="x", pady=(10, 0))
        tk.Button(
            actions, text="ABRIR CONFIG.JSON",
            command=lambda: self._open_file(CONFIG),
            bg="#641421", fg="white", activebackground=RED,
            relief="flat", bd=0, padx=10, pady=6,
            font=("Segoe UI", 8, "bold"), cursor="hand2",
        ).pack(side="left", padx=(0, 7))
        if self.session_dir is not None:
            tk.Button(
                actions, text="ABRIR PASTA DA SESSÃO",
                command=lambda: self._open_directory(self.session_dir),
                bg="#263143", fg=TEXT, activebackground="#394A62",
                relief="flat", bd=0, padx=10, pady=6,
                font=("Segoe UI", 8, "bold"), cursor="hand2",
            ).pack(side="left")

    def _open_file(self, path: Path) -> None:
        if not path.is_file():
            self._set_log(f"Ficheiro não encontrado: {path}", AMBER)
            return
        try:
            if hasattr(os, "startfile"):
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except OSError as exc:
            self._set_log(f"Não foi possível abrir {path}: {exc}", RED)

    def _open_directory(self, path: Path) -> None:
        try:
            path = path.expanduser()
            if not path.is_dir():
                self._set_log(f"Pasta não encontrada: {path}", AMBER)
                return
            if hasattr(os, "startfile"):
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except OSError as exc:
            self._set_log(f"Não foi possível abrir a pasta: {exc}", RED)

    def _append_match_record(self, payload: dict) -> None:
        if self.session_dir is None:
            return
        try:
            path = self.session_dir / "matches.jsonl"
            append_jsonl_record(path, payload)
        except OSError as exc:
            self._set_log(f"Não foi possível guardar o registo da análise manual: {exc}", AMBER)

    def _choose_video_files_for_analysis(self) -> None:
        selected = filedialog.askopenfilenames(
            parent=self.root,
            title="Selecionar gravações completas para analisar",
            filetypes=[
                ("Vídeos suportados", "*.mp4 *.mkv *.mov *.m4v *.ts *.avi"),
                ("Todos os ficheiros", "*.*"),
            ],
        )
        videos = [Path(value) for value in selected if value]
        if not videos:
            return
        match_id = "MANUAL-" + datetime.now().strftime("%Y%m%d-%H%M%S")
        self._start_manual_match_analysis(videos, match_id)

    def _start_manual_match_analysis(self, videos: list[str | Path], match_id: str) -> None:
        files = [Path(value).expanduser().resolve() for value in videos]
        files = [value for value in files if value.is_file()]
        if not files:
            self._set_log("Não foram encontrados vídeos válidos para analisar.", RED)
            return
        if match_id in self.manual_analysis_active:
            self._set_log(f"A partida {match_id} já está em análise.", AMBER)
            return
        config = self._read_config_snapshot()
        ollama = config.get("ollama") if isinstance(config.get("ollama"), dict) else {}
        recording = config.get("recording") if isinstance(config.get("recording"), dict) else {}
        model = str(ollama.get("model") or "qwen3-vl:4b-instruct")
        if self.session_dir is None:
            storage = config.get("storage") if isinstance(config.get("storage"), dict) else {}
            base = Path(os.path.expandvars(str(storage.get("directory") or (Path.home() / "Videos" / "DMGhostClipperObserver")))).expanduser()
            self.session_dir = base / "ManualAnalyses"
        output_dir = (
            self.session_dir / "matches" / match_id
            / ("manual-analysis-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
        )
        try:
            command = build_match_analyzer_command(
                sys.executable,
                HERE / "auto_highlights.py",
                files,
                output_dir,
                model,
                interval=float(recording.get("analysis_interval_seconds", 1.0)),
                qwen_interval=float(recording.get("qwen_interval_seconds", 30.0)),
                before=float(recording.get("before_seconds", 8.0)),
                after=float(recording.get("after_seconds", 6.0)),
                maximum_highlights=int(recording.get("maximum_highlights", 30)),
            )
        except Exception as exc:
            self._set_log(f"Não foi possível preparar a análise: {exc}", RED)
            return

        self.manual_analysis_active.add(match_id)
        self._append_match_record({
            "match_id": match_id,
            "event": "analysis_started",
            "observed_at": datetime.now().astimezone().isoformat(),
            "videos": [str(value) for value in files],
            "output_dir": str(output_dir),
        })
        self._set_log(f"A iniciar análise manual de {len(files)} vídeo(s) com {model}...", AMBER)
        self.messages.put(("manual_analysis_started", {"match_id": match_id, "videos": [str(value) for value in files]}))

        def worker() -> None:
            log_path = output_dir / "analysis-process.log"
            try:
                output_dir.mkdir(parents=True, exist_ok=True)
                (output_dir / "analysis-job.json").write_text(
                    json.dumps({
                        "match_id": match_id,
                        "created_at": datetime.now().astimezone().isoformat(),
                        "input_videos": [str(value) for value in files],
                        "command": command,
                        "model": model,
                        "recording_settings": recording,
                        "output_directory": str(output_dir),
                    }, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                code = run_match_analyzer(command, log_path)
                reports = sorted(
                    output_dir.glob("analysis-*/report.json"),
                    key=lambda item: item.stat().st_mtime_ns,
                )
                report_path = reports[-1] if reports else None
                if code != 0 or report_path is None:
                    try:
                        tail = "\n".join(log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-30:])
                    except OSError:
                        tail = ""
                    raise RuntimeError(f"Analisador terminou com código {code} ou sem report.json. {tail[-3500:]}")
                report = json.loads(report_path.read_text(encoding="utf-8"))
                clip_files = [
                    str(value) for value in report.get("individual_clips", [])
                    if isinstance(value, str) and Path(value).is_file()
                ]
                self.messages.put(("manual_analysis_result", {
                    "status": "completed",
                    "match_id": match_id,
                    "videos": [str(value) for value in files],
                    "clip_files": clip_files,
                    "highlights": len(report.get("selected_highlights", [])),
                    "videos_analysed": len(report.get("videos", [])),
                    "qwen_failed_sheets": int(report.get("qwen_failed_sheets", 0)),
                    "report": str(report_path),
                    "output_dir": str(output_dir),
                }))
            except Exception as exc:
                try:
                    failure_tail = "\n".join(
                        log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]
                    )[-3500:]
                except OSError:
                    failure_tail = ""
                self.messages.put(("manual_analysis_result", {
                    "status": "failed",
                    "match_id": match_id,
                    "videos": [str(value) for value in files],
                    "error": f"{type(exc).__name__}: {exc}",
                    "log": str(log_path),
                    "log_tail": failure_tail,
                    "output_dir": str(output_dir),
                }))

        threading.Thread(
            target=worker, daemon=False,
            name=f"manual-match-analysis-{match_id}",
        ).start()

    def _write_recording_control(
        self,
        action: str = "none",
        source_name: str | None = None,
    ) -> bool:
        if self.mode_file is None:
            self._set_log("O canal de controlo do modo ainda não está disponível.", AMBER)
            return False
        payload = {
            "mode": self.pending_recording_mode if self.pending_recording_mode is not None else self.recording_mode,
            "action": action,
            "command_id": uuid.uuid4().hex,
            "recording_directory": self.recording_directory,
            "source_name": (
                source_name
                if source_name is not None
                else self.pending_source_name or self.current_source_name
            ),
        }
        temporary = self.mode_file.with_name(self.mode_file.name + ".tmp")
        try:
            self.mode_file.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            os.replace(temporary, self.mode_file)
            return True
        except OSError as exc:
            self._set_log(f"Não foi possível enviar comando ao Observer: {exc}", RED)
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            return False

    def _refresh_mode_buttons(self, pending_mode: str | None = None) -> None:
        selected = pending_mode if pending_mode is not None else self.recording_mode
        backtrack_active = selected == "backtrack"
        full_active = selected == "full"
        self.mode_buttons["backtrack"].configure(
            text=("●  BACKTRACK  |  PARAR" if backtrack_active else "BACKTRACK  |  INICIAR"),
            bg=("#351019" if backtrack_active else "#171D27"),
            fg=(TEXT if backtrack_active else MUTED),
            activebackground=("#4A1420" if backtrack_active else "#202A38"),
        )
        self.mode_buttons["full"].configure(
            text=("●  JOGO COMPLETO  |  PARAR" if full_active else "JOGO COMPLETO  |  INICIAR"),
            bg=("#351019" if full_active else "#171D27"),
            fg=(TEXT if full_active else MUTED),
            activebackground=("#4A1420" if full_active else "#202A38"),
        )
        for button in self.manual_buttons:
            button.configure(state="normal" if full_active and pending_mode is None else "disabled")

        if pending_mode is not None:
            caption = f"Modo {pending_mode.upper()} pedido. A terminar o modo anterior em segurança."
            caption_color = AMBER
        elif selected == "full":
            directory_text = self.recording_directory or (
                self.recording_directory_source
                or "seleciona a pasta que coincide com Aitum Recording Path"
            )
            caption = (
                "Jogo Completo ativo: clica novamente para terminar a captura da partida. "
                "Pasta: " + directory_text
            )
            caption_color = TEXT
        elif selected == "backtrack":
            caption = (
                "Backtrack ativo: clica novamente para parar o buffer Aitum e desligar este modo."
            )
            caption_color = TEXT
        else:
            caption = "Modos desligados. Escolhe BACKTRACK ou JOGO COMPLETO para iniciar."
            caption_color = MUTED

        if self.backtrack_auto_start is True:
            caption += (
                "\nAVISO: o arranque automático do Aitum está ativo. "
                "Desativa 'Backtrack runs while streaming/recording' e Always On."
            )
            caption_color = AMBER
        self.mode_caption.configure(text=caption, fg=caption_color)

        if self.timer_title is not None:
            if self.recording_mode == "full":
                self.timer_title.configure(text="JOGO COMPLETO  /  ESTADO DA PARTIDA")
                if self.timer_deadline is None:
                    self.timer_caption.configure(text="À espera de detetar o início da partida")
                    self.timer_value.configure(text="READY", fg=TEXT)
            elif self.recording_mode == "backtrack":
                self.timer_title.configure(text="PRÓXIMO CLIP  /  JANELA DE SILÊNCIO")
                if self.timer_deadline is None:
                    self.timer_caption.configure(text="À espera do primeiro evento")
                    self.timer_value.configure(text="—", fg=TEXT)
            else:
                self.timer_title.configure(text="CAPTURA DESLIGADA")
                if self.timer_deadline is None:
                    self.timer_caption.configure(text="Backtrack e Jogo Completo estão parados.")
                    self.timer_value.configure(text="OFF", fg=MUTED)

    def _select_recording_mode(self, mode: str) -> None:
        if mode not in {"backtrack", "full"}:
            return
        target = next_recording_mode(self.recording_mode, mode)
        self.recording_mode = target
        self.pending_recording_mode = None
        self._refresh_mode_buttons()
        self._write_recording_control()
        if target == "off":
            message = f"Paragem do modo {mode.upper()} solicitada."
            color = AMBER
        else:
            message = f"Arranque do modo {target.upper()} solicitado."
            color = GREEN
        self._set_log(message, color)

    def _choose_recording_folder(self) -> None:
        initial = self.recording_directory or str(Path.home())
        selected = filedialog.askdirectory(
            parent=self.root,
            title="Selecionar pasta de gravação do Aitum Vertical",
            initialdir=initial,
            mustexist=True,
        )
        if not selected:
            return
        try:
            save_recording_directory(CONFIG, selected)
        except Exception as exc:
            self._set_log(f"Não foi possível guardar a pasta no config: {exc}", RED)
            return
        self.recording_directory = str(Path(selected).resolve())
        if self.recording_folder_label is not None:
            self.recording_folder_label.configure(
                text=f"PASTA AITUM / PASTA A ANALISAR: {self.recording_directory}", fg=GREEN
            )
        self._write_recording_control()
        self.mode_caption.configure(
            text=(
                "Pasta selecionada. Confirma que coincide com Aitum Vertical → Settings → Recording → Recording Path."
            ),
            fg=AMBER,
        )
        self._refresh_mode_buttons()
        self._set_log("Pasta de gravação do Aitum enviada ao Observer; confirma que coincide com o Aitum.", AMBER)

    def _send_match_action(self, action: str) -> None:
        if action not in {"force_start", "force_end"}:
            return
        if self.recording_mode != "full":
            self._set_log("Seleciona primeiro o modo Jogo completo.", AMBER)
            return
        self._write_recording_control(action)
        self._set_log(
            "Comando de início manual enviado." if action == "force_start"
            else "Comando de fim manual enviado.",
            AMBER,
        )

    def _update_detection_metrics(self) -> None:
        maximum = max(5, max(self.detection_counts.values(), default=0))
        for key, value in self.detection_counts.items():
            label = self.detection_count_labels.get(key)
            if label is not None:
                label.configure(text=str(value))
            bar_info = self.detection_bars.get(key)
            if bar_info is not None:
                canvas, item = bar_info
                width = max(1, canvas.winfo_width())
                fill = int((width - 1) * min(1.0, value / maximum))
                canvas.coords(item, 0, 0, fill, 7)

    def _mousewheel(self, event) -> None:
        try:
            self.feed_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        except tk.TclError:
            pass

    def _request_clip_thumbnail(self, clip_path: str) -> None:
        if clip_path in self.clip_thumbnail_pending:
            return
        self.clip_thumbnail_pending.add(clip_path)
        threading.Thread(
            target=self._generate_clip_thumbnail,
            args=(clip_path,),
            daemon=True,
            name="observer-clip-thumbnail",
        ).start()

    def _generate_clip_thumbnail(self, clip_path: str) -> None:
        temporary: Path | None = None
        try:
            source = Path(clip_path)
            if not source.is_file():
                raise FileNotFoundError(source)
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                raise RuntimeError("FFmpeg não está no PATH para criar miniaturas.")
            target = clip_thumbnail_cache_path(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(
                target.stem + "." + uuid.uuid4().hex + ".tmp.jpg"
            )
            error_text = ""
            for seek in ("00:00:01.000", "00:00:00.100"):
                command = [
                    ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
                    "-y", "-ss", seek, "-i", str(source),
                    "-frames:v", "1",
                    "-vf", "scale=320:180:force_original_aspect_ratio=increase,crop=320:180",
                    "-q:v", "5", str(temporary),
                ]
                result = subprocess.run(
                    command, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=35,
                    check=False,
                )
                if result.returncode == 0 and temporary.is_file() and temporary.stat().st_size:
                    os.replace(temporary, target)
                    self.messages.put(("clip_thumbnail_ready", (clip_path, str(target))))
                    return
                error_text = (result.stderr or f"FFmpeg terminou com código {result.returncode}")[-400:]
                temporary.unlink(missing_ok=True)
            raise RuntimeError(error_text or "Não foi possível extrair um fotograma do vídeo.")
        except Exception as exc:
            self.messages.put(("clip_thumbnail_error", (clip_path, str(exc))))
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def _refresh_recent_clips(self) -> None:
        if self.clip_inner is None:
            return
        for child in self.clip_inner.winfo_children():
            child.destroy()

        previous = list(self.recent_clips)
        self.recent_clips = merge_recent_clip_paths(self.recent_clips, [])
        if self.recent_clips != previous:
            try:
                save_recent_clip_paths(RECENT_CLIPS_FILE, self.recent_clips)
            except OSError:
                pass
        live_paths = set(self.recent_clips)
        self.clip_thumbnail_images = {
            key: value for key, value in self.clip_thumbnail_images.items()
            if key in live_paths
        }

        count = len(self.recent_clips)
        if self.clip_count_label is not None:
            self.clip_count_label.configure(
                text=f"{count} VÍDEO(S)" if count != 1 else "1 VÍDEO"
            )

        if not self.recent_clips:
            placeholder = tk.Frame(
                self.clip_inner, bg="#111722", width=250, height=90,
                padx=13, pady=11, highlightthickness=1,
                highlightbackground="#3B2730",
            )
            placeholder.pack(side="left", padx=(0, 8), pady=1)
            placeholder.pack_propagate(False)
            self._label(
                placeholder,
                "À espera dos primeiros clips individuais gerados pela análise IA.",
                8, MUTED, bg="#111722", wraplength=220, justify="left",
            ).pack(anchor="w")
            return

        for clip_path in self.recent_clips:
            path = Path(clip_path)
            title = clip_display_label(path)
            cache_path = clip_thumbnail_cache_path(path)
            photo = self.clip_thumbnail_images.get(clip_path)
            if photo is None and cache_path.is_file():
                try:
                    with Image.open(cache_path) as source:
                        thumb = source.convert("RGB").resize(
                            (198, 74), Image.Resampling.LANCZOS
                        )
                    photo = ImageTk.PhotoImage(thumb, master=self.root)
                    self.clip_thumbnail_images[clip_path] = photo
                except (OSError, tk.TclError):
                    photo = None
            if photo is None:
                self._request_clip_thumbnail(clip_path)

            clip_category = next(
                (
                    category for category in CLIP_CATEGORY_LABELS
                    if f"_{category}_" in f"_{path.stem.lower()}_"
                ),
                "unknown",
            )
            accent = CATEGORY_STYLE.get(
                clip_category, CATEGORY_STYLE["unknown"],
            )[2]
            tile = tk.Frame(
                self.clip_inner, bg="#111722", width=222, height=102,
                padx=8, pady=6, highlightthickness=1,
                highlightbackground=accent,
            )
            tile.pack(side="left", padx=(0, 8), pady=1)
            tile.pack_propagate(False)

            poster = tk.Frame(
                tile, bg="#090D15", width=198, height=74,
            )
            poster.pack(fill="x")
            poster.pack_propagate(False)
            if photo is not None:
                tk.Label(
                    poster, image=photo, bg="#090D15", bd=0,
                ).pack(fill="both", expand=True)
            else:
                if self.clip_placeholder_image is not None:
                    tk.Label(
                        poster, image=self.clip_placeholder_image,
                        bg="#090D15", bd=0,
                    ).pack(side="left", padx=(35, 10))
                self._label(
                    poster, "A PREPARAR\nPRÉ-VISUALIZAÇÃO",
                    7, MUTED, "bold", bg="#090D15",
                    justify="left",
                ).pack(side="left", fill="y", pady=(22, 0))

            details = tk.Frame(tile, bg="#111722")
            details.pack(fill="x", pady=(4, 0))
            self._label(
                details, title, 8, accent, "bold", bg="#111722",
            ).pack(side="left")
            self._label(
                details, "▶ ABRIR", 7, TEXT, "bold", bg="#111722",
            ).pack(side="right")

            for widget in (tile, poster, details):
                widget.configure(cursor="hand2")
                widget.bind(
                    "<Button-1>",
                    lambda _event, selected=clip_path: self._open_recent_clip(selected),
                )
            for widget in details.winfo_children() + poster.winfo_children():
                widget.configure(cursor="hand2")
                widget.bind(
                    "<Button-1>",
                    lambda _event, selected=clip_path: self._open_recent_clip(selected),
                )

        if self.clip_canvas is not None:
            self.clip_canvas.update_idletasks()
            self.clip_canvas.configure(scrollregion=self.clip_canvas.bbox("all"))

    def _add_recent_clips(self, clip_paths: list[str] | None) -> list[str]:
        previous = set(self.recent_clips)
        self.recent_clips = merge_recent_clip_paths(self.recent_clips, clip_paths or [])
        added = [path for path in self.recent_clips if path not in previous]
        try:
            save_recent_clip_paths(RECENT_CLIPS_FILE, self.recent_clips)
        except OSError as exc:
            self._set_log(
                f"Os vídeos foram gerados, mas não foi possível guardar a lista: {exc}",
                AMBER,
            )
        self._refresh_recent_clips()
        return added

    def _open_recent_clip(self, clip_path: str) -> None:
        path = Path(clip_path)
        if not path.is_file():
            self.recent_clips = [item for item in self.recent_clips if item != clip_path]
            try:
                save_recent_clip_paths(RECENT_CLIPS_FILE, self.recent_clips)
            except OSError:
                pass
            self._refresh_recent_clips()
            self._set_log("Este vídeo já não está na localização guardada.", RED)
            return
        try:
            if hasattr(os, "startfile"):
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
            self._set_log(f"A abrir vídeo: {path.name}", GREEN)
        except OSError as exc:
            self._set_log(f"Não foi possível abrir '{path.name}': {exc}", RED)

    def _show_password_dialog(self) -> None:
        dialog = tk.Toplevel(self.root)
        self.dialog = dialog
        dialog.title("Ligar ao OBS")
        dialog.configure(bg=PANEL)
        dialog.resizable(False, False)
        dialog.geometry("560x510")
        # The main root stays withdrawn until OBS is ready. On Windows,
        # making this dialog transient for a withdrawn owner can hide it.
        dialog.protocol("WM_DELETE_WINDOW", self.close)

        body = tk.Frame(dialog, bg=PANEL, padx=28, pady=24)
        body.pack(fill="both", expand=True)
        self._label(body, "LIGAÇÃO OBS WEBSOCKET", 15, TEXT, "bold").pack(anchor="w")
        self._label(
            body,
            "Introduz a palavra-passe e escolhe a fonte de imagem que o Observer deve analisar.",
            9,
            MUTED,
            wraplength=480,
            justify="left",
        ).pack(anchor="w", pady=(7, 16))
        self._label(body, "PALAVRA-PASSE", 8, "#B8C7D9", "bold").pack(anchor="w", pady=(0, 6))

        self.password_entry = tk.Entry(
            body,
            show="•",
            bg="#0A1423",
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            bd=0,
            font=("Segoe UI", 12),
        )
        self.password_entry.pack(fill="x", ipady=11)
        self.password_entry.bind("<Return>", lambda _event: self._load_obs_sources())

        self.remember_password_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            body,
            text="Guardar palavra-passe no Gestor de Credenciais do Windows",
            variable=self.remember_password_var,
            bg=PANEL,
            fg=MUTED,
            activebackground=PANEL,
            activeforeground=TEXT,
            selectcolor="#0A1423",
            font=("Segoe UI", 8),
            cursor="hand2",
        ).pack(anchor="w", pady=(8, 2))

        self.load_sources_button = tk.Button(
            body,
            text="CARREGAR FONTES DO OBS",
            command=self._load_obs_sources,
            bg="#243B59",
            fg="white",
            activebackground="#345477",
            activeforeground="white",
            relief="flat",
            bd=0,
            padx=16,
            pady=10,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        )
        self.load_sources_button.pack(fill="x", pady=(12, 16))

        self._label(body, "FONTE DE IMAGEM", 8, "#B8C7D9", "bold").pack(anchor="w", pady=(0, 6))
        style = ttk.Style(dialog)
        style.configure(
            "Observer.TCombobox",
            fieldbackground="#0A1423",
            background="#0A1423",
            foreground=TEXT,
            arrowcolor=TEXT,
        )
        self.source_combo = ttk.Combobox(
            body,
            state="readonly",
            style="Observer.TCombobox",
            font=("Segoe UI", 10),
        )
        self.source_combo.pack(fill="x", ipady=5)
        self._label(
            body,
            "PC: normalmente Game Capture. PS5: seleciona Dispositivo de captura de vídeo "
            "(dshow_input) ou o nome da tua capturadora.",
            8,
            MUTED,
            wraplength=480,
            justify="left",
        ).pack(anchor="w", pady=(7, 12))

        self.dialog_message = self._label(
            body,
            "A palavra-passe pode ser guardada de forma protegida pelo Windows. A fonte escolhida fica memorizada.",
            8,
            MUTED,
            wraplength=480,
            justify="left",
        )
        self.dialog_message.pack(anchor="w", pady=(0, 12))
        self.start_button = tk.Button(
            body,
            text="TESTAR FONTE E INICIAR OBSERVER",
            command=self._submit_password,
            bg=RED_DARK,
            fg="white",
            activebackground=RED,
            activeforeground="white",
            relief="flat",
            bd=0,
            padx=16,
            pady=11,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
            state="disabled",
        )
        self.start_button.pack(fill="x")
        dialog.update_idletasks()
        dialog.lift()
        dialog.grab_set()
        saved_password = read_obs_password()
        if saved_password:
            self.password_entry.insert(0, saved_password)
            self._dialog_status(
                "Credencial recuperada do Windows. A carregar as fontes do OBS...",
                GREEN,
            )
            dialog.after(150, self._load_obs_sources)
        else:
            self._dialog_status(
                "Introduz a palavra-passe. Podes guardá-la de forma protegida no Windows.",
                MUTED,
            )
            self.password_entry.focus_set()

    def _dialog_status(self, text: str, color: str = MUTED) -> None:
        if self.dialog_message is not None and self.dialog_message.winfo_exists():
            self.dialog_message.configure(text=text, fg=color)

    def _read_obs_connection(self) -> tuple[str, str]:
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        obs_config = config.get("obs")
        if not isinstance(obs_config, dict):
            raise ValueError("A configuração não contém a secção OBS esperada.")
        url = str(obs_config.get("url") or "ws://127.0.0.1:4455")
        current_source = str(obs_config.get("source_name") or "")
        return url, current_source

    def _load_obs_sources(self) -> None:
        if self.process is not None and self.process.poll() is None:
            return
        if not CONFIG.is_file():
            self._dialog_status("Falta config.json. Executa primeiro configure.ps1.", RED)
            return
        password = self.password_entry.get() if self.password_entry is not None else ""
        if not password:
            self._dialog_status("Introduz a palavra-passe do OBS.", AMBER)
            return
        try:
            url, current_source = self._read_obs_connection()
        except Exception as exc:
            self._dialog_status(f"Não foi possível ler a configuração OBS: {exc}", RED)
            return

        self.load_sources_button.configure(state="disabled", text="A CARREGAR FONTES...")
        self.start_button.configure(state="disabled")
        self._dialog_status("A ligar ao OBS e a consultar as fontes disponíveis...", AMBER)
        threading.Thread(
            target=self._fetch_obs_sources,
            args=(url, password, current_source),
            daemon=True,
            name="obs-source-list",
        ).start()

    def _fetch_obs_sources(self, url: str, password: str, current_source: str) -> None:
        try:
            with ObsWebSocket(url, password, timeout=10) as obs:
                version = obs.get_version()
                options = format_source_options(obs.get_inputs())
            if not options:
                raise RuntimeError("O OBS não devolveu fontes de entrada.")
            self.messages.put(("sources_loaded", {
                "options": options,
                "current_source": current_source,
                "obs_version": str(version.get("obsVersion") or "OBS"),
            }))
        except Exception as exc:
            self.messages.put(("sources_error", str(exc)))

    def _set_current_source_name(self, source_name: str) -> None:
        self.current_source_name = str(source_name or "").strip()
        selected_label = next(
            (
                label for label, item in self.active_source_options.items()
                if item.get("name") == self.current_source_name
            ),
            "",
        )
        if self.active_source_combo is not None:
            self.active_source_combo.set(selected_label or self.current_source_name)
        if self.source_caption is not None:
            self.source_caption.configure(
                text=f"FONTE OBS: {self.current_source_name or '—'}"
            )

    def _apply_live_source_options(self, inputs: list[dict], current_source: str) -> None:
        options = format_source_options(inputs if isinstance(inputs, list) else [])
        self.active_source_options = {
            str(item["label"]): item
            for item in options
            if item.get("label") and item.get("name")
        }
        labels = list(self.active_source_options)
        if self.active_source_combo is not None:
            self.active_source_combo.configure(values=labels)
        if self.source_page_combo is not None:
            self.source_page_combo.configure(values=labels)
        self.pending_source_name = None
        self._set_current_source_name(current_source)
        if self.active_source_apply_button is not None:
            self.active_source_apply_button.configure(
                state="normal" if labels else "disabled",
                text="APLICAR FONTE",
            )

    def _apply_source_to_running_observer(self, combo: ttk.Combobox | None = None) -> None:
        combo = combo or self.active_source_combo
        if self.process is None or self.process.poll() is not None:
            self._set_log("O Observer não está em execução.", AMBER)
            return
        if combo is None:
            self._set_log("O seletor de fonte ainda não está disponível.", AMBER)
            return
        selected = self.active_source_options.get(combo.get())
        if not selected:
            self._set_log("Escolhe uma fonte de imagem da lista do OBS.", AMBER)
            return
        source_name = str(selected.get("name") or "").strip()
        if not source_name:
            self._set_log("A fonte selecionada não tem um nome válido.", RED)
            return
        if source_name == self.current_source_name:
            self._set_log(f"O Observer já está a analisar '{source_name}'.", MUTED)
            return

        self.pending_source_name = source_name
        target_button = (
            self.source_page_apply_button
            if combo is self.source_page_combo
            else self.active_source_apply_button
        )
        if target_button is not None:
            target_button.configure(state="disabled", text="A APLICAR...")
        if self._write_recording_control(source_name=source_name):
            self._set_log(
                f"A validar e a mudar a análise para '{source_name}'...",
                AMBER,
            )
        else:
            self.pending_source_name = None
            self._set_current_source_name(self.current_source_name)
            if target_button is not None:
                target_button.configure(state="normal", text="APLICAR FONTE")

    def _apply_loaded_sources(self, payload: dict) -> None:
        options = payload.get("options") or []
        self.source_options = {
            str(item["label"]): item
            for item in options
            if isinstance(item, dict) and item.get("label") and item.get("name")
        }
        labels = list(self.source_options)
        self.source_combo.configure(values=labels)
        current_source = str(payload.get("current_source") or "")
        selected = next(
            (label for label, item in self.source_options.items() if item["name"] == current_source),
            "",
        )
        if not selected:
            preferred = ("game_capture", "dshow_input", "monitor_capture", "window_capture")
            selected = next(
                (
                    label for kind in preferred
                    for label, item in self.source_options.items()
                    if item.get("kind") == kind
                ),
                labels[0] if labels else "",
            )
        self.source_combo.set(selected)
        self.load_sources_button.configure(state="normal", text="ATUALIZAR FONTES")
        self.start_button.configure(
            state="normal" if selected else "disabled",
            text="TESTAR FONTE E INICIAR OBSERVER",
        )
        self._dialog_status(
            f"{payload.get('obs_version', 'OBS')} ligado. {len(labels)} fontes encontradas. "
            "Escolhe a fonte que contém o jogo.",
            GREEN,
        )

    def _validate_source_and_start(
        self, url: str, password: str, source_name: str, remember_password: bool
    ) -> None:
        try:
            with ObsWebSocket(url, password, timeout=10) as obs:
                inputs = obs.get_inputs()
                available_names = {str(item.get("inputName") or "") for item in inputs}
                if source_name not in available_names:
                    raise RuntimeError(f"A fonte '{source_name}' já não existe no OBS. Atualiza a lista.")
                image_data = obs.get_source_screenshot(source_name, 1280, 720, 78)
            with Image.open(BytesIO(image_data)) as image:
                image.load()
                dimensions = image.size
                if dimensions[0] < 2 or dimensions[1] < 2:
                    raise RuntimeError("O OBS devolveu uma imagem sem dimensões válidas.")
            save_selected_source(CONFIG, source_name)
            credential_saved = False
            credential_error = ""
            try:
                if remember_password:
                    write_obs_password(password)
                    credential_saved = True
                else:
                    delete_obs_password()
            except Exception as exc:
                credential_error = str(exc)
            self.messages.put(("source_validated", {
                "credential_saved": credential_saved,
                "credential_error": credential_error,
                "password": password,
                "source_name": source_name,
                "width": dimensions[0],
                "height": dimensions[1],
            }))
        except Exception as exc:
            self.messages.put(("source_validation_error", str(exc)))

    def _submit_password(self) -> None:
        if self.process is not None and self.process.poll() is None:
            return
        if not PYTHON.is_file():
            self._dialog_status("Ambiente Python não encontrado. Executa primeiro install.ps1.", RED)
            return
        if not OBSERVER.is_file() or not CONFIG.is_file():
            self._dialog_status("Falta observer.py ou config.json. Executa configure.ps1.", RED)
            return
        password = self.password_entry.get() if self.password_entry is not None else ""
        if not password:
            self._dialog_status("Introduz a palavra-passe do OBS.", AMBER)
            return
        selected_label = self.source_combo.get() if self.source_combo is not None else ""
        selected = self.source_options.get(selected_label)
        if not selected:
            self._dialog_status("Carrega as fontes do OBS e escolhe a fonte de imagem.", AMBER)
            return
        try:
            url, _current_source = self._read_obs_connection()
        except Exception as exc:
            self._dialog_status(f"Não foi possível ler a configuração OBS: {exc}", RED)
            return

        source_name = str(selected["name"])
        self.last_start_error = ""
        self.load_sources_button.configure(state="disabled")
        self.start_button.configure(state="disabled", text="A TESTAR A FONTE...")
        self._dialog_status(f"A testar a imagem de '{source_name}' antes de iniciar...", AMBER)
        threading.Thread(
            target=self._validate_source_and_start,
            args=(url, password, source_name, bool(self.remember_password_var.get())),
            daemon=True,
            name="obs-source-validation",
        ).start()

    def _start_observer_process(self, payload: dict) -> None:
        password = str(payload.get("password") or "")
        source_name = str(payload.get("source_name") or "")
        if payload.get("credential_saved"):
            status_detail = "Credencial guardada no Windows. A iniciar Observer..."
        elif payload.get("credential_error"):
            status_detail = (
                f"Não foi possível guardar a credencial: {payload.get('credential_error')}. "
                "A iniciar Observer..."
            )
        else:
            status_detail = "A iniciar Observer..."
        self._dialog_status(
            f"Fonte validada: {source_name} ({payload.get('width')}×{payload.get('height')}). "
            + status_detail,
            GREEN,
        )
        command = [
            str(PYTHON),
            "-u",
            str(OBSERVER),
            "run",
            "--config",
            str(CONFIG),
            "--password-stdin",
        ]
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self.password_entry.delete(0, "end")
            self.process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creation_flags,
                cwd=str(PROJECT_ROOT),
            )
            assert self.process.stdin is not None
            self.process.stdin.write(password + "\n")
            self.process.stdin.flush()
            self.process.stdin.close()
            self.reader_thread = threading.Thread(target=self._read_process_output, daemon=True)
            self.reader_thread.start()
        except Exception as exc:
            self.process = None
            self.load_sources_button.configure(state="normal")
            self.start_button.configure(state="normal", text="TENTAR NOVAMENTE")
            self._dialog_status(f"Não foi possível iniciar: {exc}", RED)

    def _read_process_output(self) -> None:
        process = self.process
        if process is None or process.stdout is None:
            return
        try:
            for raw_line in process.stdout:
                self.messages.put(("line", raw_line.rstrip("\r\n")))
            code = process.wait()
            self.messages.put(("exit", code))
        except Exception as exc:
            self.messages.put(("reader_error", str(exc)))

    def _poll_messages(self) -> None:
        try:
            while True:
                kind, value = self.messages.get_nowait()
                if kind == "line":
                    self._handle_line(value)
                elif kind == "exit":
                    self._handle_exit(int(value))
                elif kind == "reader_error":
                    self._set_log(f"Erro a ler o Observer: {value}", RED)
                elif kind == "clip_thumbnail_ready":
                    clip_path, _thumbnail_path = value
                    self.clip_thumbnail_pending.discard(str(clip_path))
                    self._refresh_recent_clips()
                elif kind == "clip_thumbnail_error":
                    clip_path, _error = value
                    self.clip_thumbnail_pending.discard(str(clip_path))
                elif kind == "manual_analysis_started":
                    match_id = str(value.get("match_id") or "")
                    self.match_analysis_status[match_id] = {
                        "status": "started",
                        "match_id": match_id,
                        "videos": value.get("videos") or [],
                        "input_videos": value.get("videos") or [],
                    }
                    self._set_log(
                        f"A analisar manualmente a gravação: {match_id}",
                        AMBER,
                    )
                    if self.active_page == "matches":
                        self._render_secondary_page("matches")
                elif kind == "manual_analysis_result":
                    match_id = str(value.get("match_id") or "")
                    self.manual_analysis_active.discard(match_id)
                    self.match_analysis_status[match_id] = dict(value)
                    self._append_match_record({
                        "match_id": match_id,
                        "event": "analysis_" + str(value.get("status") or "failed"),
                        "observed_at": datetime.now().astimezone().isoformat(),
                        "videos": value.get("videos") or [],
                        "output_dir": value.get("output_dir") or "",
                        "report": value.get("report"),
                        "clip_files": value.get("clip_files") or [],
                        "error": value.get("error"),
                        "log": value.get("log"),
                        "log_tail": value.get("log_tail", ""),
                        "highlights": value.get("highlights", 0),
                        "videos_analysed": value.get("videos_analysed", 0),
                        "qwen_failed_sheets": value.get("qwen_failed_sheets", 0),
                    })
                    if value.get("status") == "completed":
                        clip_files = value.get("clip_files") or []
                        added = self._add_recent_clips(clip_files)
                        self.clip_count += len(added)
                        self._set_clip_count()
                        self._set_log(
                            f"Análise manual concluída: {value.get('highlights', 0)} momento(s), "
                            f"{len(added)} clip(s) novo(s).",
                            GREEN,
                        )
                    else:
                        self._set_log(
                            f"Falha na análise manual: {value.get('error') or value.get('log') or 'ver log'}",
                            RED,
                        )
                    if self.active_page == "matches":
                        self._render_secondary_page("matches")
                elif kind == "sources_loaded":
                    self._apply_loaded_sources(value)
                elif kind == "sources_error":
                    self.load_sources_button.configure(state="normal", text="TENTAR CARREGAR FONTES")
                    self.start_button.configure(state="disabled")
                    self._dialog_status(f"Não foi possível carregar as fontes: {value}", RED)
                elif kind == "source_validated":
                    self._start_observer_process(value)
                elif kind == "source_validation_error":
                    self.load_sources_button.configure(state="normal", text="ATUALIZAR FONTES")
                    self.start_button.configure(state="normal", text="TENTAR NOVAMENTE")
                    self._dialog_status(f"Não foi possível usar esta fonte: {value}", RED)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_messages)

    def _handle_line(self, line: str) -> None:
        self.diagnostic_log.append(str(line))
        if len(self.diagnostic_log) > 180:
            self.diagnostic_log = self.diagnostic_log[-180:]
        parsed = parse_dashboard_line(line)
        if parsed is not None:
            event, payload = parsed
            if event == "DASHBOARD_READY":
                self.ready = True
                self.latest_ready = dict(payload)
                self.latest_dashboard_status = dict(payload)
                self.session_dir = (
                    Path(str(payload["run_directory"])).expanduser()
                    if payload.get("run_directory") else None
                )
                if self.session_dir is not None:
                    self._refresh_session_data()
                self.stop_file = Path(payload["stop_file"]) if payload.get("stop_file") else None
                self.mode_file = Path(payload["mode_file"]) if payload.get("mode_file") else None
                self.recording_mode = str(payload.get("recording_mode") or "backtrack")
                auto_start = payload.get("backtrack_auto_start")
                self.backtrack_auto_start = auto_start if isinstance(auto_start, bool) else None
                self.backtrack_auto_start_source = str(payload.get("backtrack_auto_start_source") or "")
                self.recording_directory = str(payload.get("recording_directory") or "")
                self.recording_directory_source = str(payload.get("recording_directory_source") or "")
                if self.recording_folder_label is not None:
                    folder_text = (
                        f"PASTA AITUM: {self.recording_directory}"
                        if self.recording_directory else
                        f"PASTA AITUM: {self.recording_directory_source or 'não encontrada — confirma as definições Aitum'}"
                    )
                    self.recording_folder_label.configure(
                        text=folder_text,
                        fg=GREEN if self.recording_directory else AMBER,
                    )
                self._apply_status(payload)
                self._refresh_mode_buttons()
                source_name = str(payload.get("source_name") or "")
                self._apply_live_source_options(
                    payload.get("source_inputs") or [],
                    source_name,
                )
                if self.dialog is not None and self.dialog.winfo_exists():
                    self.dialog.grab_release()
                    self.dialog.destroy()
                    self.dialog = None
                self.root.deiconify()
                self.stop_button.configure(state="normal")
                self._set_log("Observer iniciado e ligado ao OBS.", GREEN)
            elif event == "DASHBOARD_STATUS":
                self.latest_dashboard_status = dict(payload)
                self._apply_status(payload)
                if self.active_page in {"monitoring", "diagnostics"}:
                    self._render_secondary_page(self.active_page)
            elif event == "DASHBOARD_SOURCE":
                source_status = str(payload.get("status") or "")
                if source_status == "changed":
                    source_name = str(payload.get("source_name") or "")
                    self.pending_source_name = None
                    self._set_current_source_name(source_name)
                    try:
                        save_selected_source(CONFIG, source_name)
                    except Exception as exc:
                        self._set_log(
                            f"Fonte alterada para '{source_name}', mas não foi possível guardar a preferência: {exc}",
                            AMBER,
                        )
                    else:
                        self._set_log(
                            f"Observer agora analisa '{source_name}'. Backtrack e gravação mantidos.",
                            GREEN,
                        )
                    for button in (self.active_source_apply_button, self.source_page_apply_button):
                        if button is not None:
                            button.configure(state="normal", text="APLICAR FONTE")
                    if self.active_page == "sources":
                        self._render_secondary_page("sources")
                else:
                    self.pending_source_name = None
                    self._set_current_source_name(self.current_source_name)
                    for button in (self.active_source_apply_button, self.source_page_apply_button):
                        if button is not None:
                            button.configure(state="normal", text="APLICAR FONTE")
                    self._set_log(
                        str(payload.get("error") or "Não foi possível mudar a fonte OBS."),
                        RED,
                    )
                    if self.active_page == "sources":
                        self._render_secondary_page("sources")
            elif event == "DASHBOARD_EVENT":
                self._add_event(payload)
                if self.active_page == "events":
                    self._render_secondary_page("events")
            elif event == "DASHBOARD_BATCH":
                if payload.get("clear") is True:
                    self._clear_batch()
                else:
                    self._set_batch(payload)
            elif event == "DASHBOARD_CLIP":
                if payload.get("accepted") is True:
                    self.clip_count += 1
                    self._set_clip_count()
                    self._clear_batch()
                    self._set_log(
                        f"Pedido de clip aceite pelo Aitum ({payload.get('event_count', 1)} evento(s)).",
                        GREEN,
                    )
                else:
                    self._clear_batch()
                    self._set_log(f"Falha no pedido Aitum: {payload.get('error', 'erro desconhecido')}", RED)
            elif event == "DASHBOARD_MATCH":
                status = str(payload.get("status") or "")
                match_id = str(payload.get("match_id") or "")
                if match_id:
                    self.live_match_status[match_id] = dict(payload)
                if self.active_page == "matches":
                    self._render_secondary_page("matches")
                if status == "match_started":
                    self._set_status("recording", False, "INÍCIO DETETADO")
                    self._set_log(
                        f"Início da partida detetado: {payload.get('signal', 'sinal confirmado')}. "
                        "A confirmar o arranque da gravação Aitum.",
                        AMBER,
                    )
                elif status == "recording":
                    self._set_status("recording", True, "A GRAVAR JOGO")
                    self.timer_caption.configure(text="Aitum Vertical está a gravar a cena completa.")
                    self.timer_value.configure(text="REC", fg=GREEN)
                    self._set_log(
                        f"Partida {match_id}: Aitum Vertical está a gravar.",
                        GREEN,
                    )
                elif status in {"closing", "analysing", "match_ended"}:
                    self._set_status("recording", False, "A FECHAR / ANALISAR")
                    self.timer_caption.configure(text="A fechar a gravação e a preparar a análise local.")
                    self.timer_value.configure(text="AI", fg=AMBER)
                    self._set_log(
                        f"Partida terminada {match_id}. A preparar análise local.",
                        AMBER,
                    )
                elif status == "folder_ready":
                    self.recording_directory = str(payload.get("recording_directory") or "")
                    if self.recording_folder_label is not None:
                        self.recording_folder_label.configure(
                            text=f"PASTA AITUM: {self.recording_directory}", fg=GREEN
                        )
                    self._refresh_mode_buttons()
                elif status == "error":
                    error_event = str(payload.get("event") or "")
                    if error_event in {"start_failed", "file_not_found", "invalid_recording_directory", "aitum_path_not_configured"}:
                        self._set_status("recording", False, "FALHA GRAVAÇÃO")
                    elif error_event == "stop_failed":
                        self._set_status("recording", True, "PARAGEM PENDENTE")
                    detected_directory = str(payload.get("recording_directory") or "")
                    if detected_directory:
                        self.recording_directory = detected_directory
                        if self.recording_folder_label is not None:
                            self.recording_folder_label.configure(
                                text=f"PASTA AITUM DETETADA: {detected_directory}",
                                fg=GREEN,
                            )
                    self._set_log(
                        str(payload.get("error") or payload.get("message") or "Erro na gravação da partida."),
                        RED,
                    )
                elif status == "external_recording":
                    self._set_log(
                        str(payload.get("message") or "O Aitum já estava a gravar; não foi assumido controlo."),
                        AMBER,
                    )
            elif event == "DASHBOARD_MATCH_ANALYSIS":
                status = str(payload.get("status") or "")
                match_id = str(payload.get("match_id") or "")
                if match_id:
                    self.match_analysis_status[match_id] = dict(payload)
                if status == "started":
                    self.timer_title.configure(text="ANÁLISE IA  /  PARTIDA COMPLETA")
                    self.timer_caption.configure(text="Windows OCR e Qwen local a procurar os melhores momentos.")
                    self.timer_value.configure(text="AI", fg=AMBER)
                    self._set_log(
                        f"A analisar partida {payload.get('match_id')} com Windows OCR e Qwen local...",
                        AMBER,
                    )
                elif status == "completed":
                    self.timer_title.configure(text="ANÁLISE CONCLUÍDA")
                    self.timer_caption.configure(
                        text=f"{len(payload.get('clip_files') or [])} clip(s) individual(is) gerado(s)."
                    )
                    self.timer_value.configure(text="OK", fg=GREEN)
                    clip_files = payload.get("clip_files") or []
                    added_clips = self._add_recent_clips(
                        [str(path) for path in clip_files if isinstance(path, str)]
                    )
                    created = len(clip_files)
                    self.clip_count += created
                    self._set_clip_count()
                    self._set_log(
                        f"Análise concluída: {payload.get('highlights', 0)} momento(s) "
                        f"em {payload.get('videos_analysed', 0)} vídeo(s); "
                        f"{created} clip(s) individual(is) gerado(s).",
                        GREEN,
                    )
                elif status == "failed":
                    self._set_log(
                        f"Falha na análise da partida: {payload.get('error') or payload.get('log_tail') or payload.get('log') or 'ver log'}",
                        RED,
                    )
                if self.active_page == "matches":
                    self._render_secondary_page("matches")
            elif event == "DASHBOARD_STOPPED":
                self._set_log("Observer parado.", AMBER)
            return

        if line.startswith("ERRO:") or "[ERRO AITUM]" in line or "Traceback" in line:
            self.last_start_error = line[-260:]
            self._set_log(line[-220:], RED)
            if self.dialog is not None and self.dialog.winfo_exists():
                self._dialog_status(line[-220:], RED)
        elif line.startswith("[CLIP AGRUPADO]"):
            self._set_log(line, AMBER)
        elif line.startswith("[AVISO"):
            self._set_log(line, AMBER)

    def _apply_status(self, payload: dict) -> None:
        self.latest_dashboard_status = dict(payload)
        self._set_status("observer", payload.get("observer") is True, "ONLINE" if payload.get("observer") else "PARADO")
        if "backtrack_auto_start" in payload:
            auto_start = payload.get("backtrack_auto_start")
            self.backtrack_auto_start = auto_start if isinstance(auto_start, bool) else None
            self.backtrack_auto_start_source = str(payload.get("backtrack_auto_start_source") or "")
        reported_source = str(payload.get("source_name") or "").strip()
        if reported_source and self.pending_source_name is None and reported_source != self.current_source_name:
            self._set_current_source_name(reported_source)
        mode = payload.get("recording_mode")
        pending_mode = payload.get("pending_recording_mode")
        if mode in {"off", "backtrack", "full"}:
            self.recording_mode = str(mode)
            self.pending_recording_mode = (
                str(pending_mode) if pending_mode in {"off", "backtrack", "full"} else None
            )
            self._refresh_mode_buttons(self.pending_recording_mode)
        directory = str(payload.get("recording_directory") or "")
        if directory and directory != self.recording_directory:
            self.recording_directory = directory
            if self.recording_folder_label is not None:
                self.recording_folder_label.configure(text=f"PASTA AITUM: {directory}", fg=GREEN)
        if self.center_status is not None:
            self.center_status.configure(
                text="ATIVO" if payload.get("observer") is True else "OFFLINE",
                fg=GREEN if payload.get("observer") is True else RED,
            )
        if payload.get("aitum_connected") is True:
            self._set_status("backtrack", payload.get("backtrack") is True, "ATIVO" if payload.get("backtrack") else "INATIVO")
            self._set_status("recording", payload.get("recording") is True, "A GRAVAR" if payload.get("recording") else "PARADO")
            self.status_widgets["backtrack"][2].configure(
                text=(
                    f"60s definidos no Aitum • {payload.get('canvas_width', '—')}×{payload.get('canvas_height', '—')}"
                    if payload.get("canvas_width") else "60s definidos no Aitum (confirmar manualmente)"
                )
            )
        else:
            self._set_status("backtrack", False, "SEM LIGAÇÃO")
            self._set_status("recording", False, "SEM LIGAÇÃO")
        if payload.get("error"):
            self._set_log(str(payload["error"]), RED)

    def _set_status(self, key: str, active: bool, value: str) -> None:
        dot, main, _detail = self.status_widgets[key]
        color = GREEN if active else RED
        dot.configure(fg=color)
        main.configure(text=value, fg=color)

    def _set_clip_count(self) -> None:
        dot, main, detail = self.status_widgets["clips"]
        main.configure(text=str(self.clip_count), fg=TEXT)
        dot.configure(fg=GREEN)
        detail.configure(text="Pedidos Aitum + clips IA")
        if "clips" in self.stat_labels:
            self.stat_labels["clips"].configure(text=str(self.clip_count))

    def _set_batch(self, payload: dict) -> None:
        remaining = max(0.0, float(payload.get("remaining_seconds", 10.0)))
        self.timer_deadline = time.monotonic() + remaining
        self.timer_waiting_for_finish = False
        count = int(payload.get("event_count", 1))
        self.timer_caption.configure(
            text=f"{count} evento(s) agrupado(s) • A aguardar {int(payload.get('quiet_seconds', 10))}s sem novos eventos"
        )
        self._update_timer_display(remaining)

    def _clear_batch(self) -> None:
        self.timer_deadline = None
        self.timer_waiting_for_finish = False
        self.timer_value.configure(text="—", fg=TEXT)
        self.timer_caption.configure(text="Clip enviado ao Aitum • À espera do próximo evento")

    def _update_timer(self) -> None:
        if self.timer_deadline is not None:
            remaining = max(0.0, self.timer_deadline - time.monotonic())
            self._update_timer_display(remaining)
            if remaining <= 0.0:
                self.timer_caption.configure(text="Janela concluída • A finalizar análise e a enviar ao Aitum")
                self.timer_value.configure(fg=AMBER)
        self.root.after(100, self._update_timer)

    def _update_timer_display(self, remaining: float) -> None:
        self.timer_value.configure(text=f"{remaining:04.1f}s", fg=GREEN if remaining > 3 else AMBER)

    def _add_event(self, payload: dict) -> None:
        category = str(payload.get("category", "unknown")).lower()
        if category in {"elimination", "enemy_killed", "headshot", "headshot_elimination"}:
            self.detection_counts["kills"] += 1
        elif category == "double_kill":
            self.detection_counts["double_kills"] += 1
        elif category == "triple_kill":
            self.detection_counts["triple_kills"] += 1
        elif category == "squad_wipe":
            self.detection_counts["squad_wipes"] += 1
        elif category in {"combat_highlight", "other_highlight"}:
            self.detection_counts["intense"] += 1
        self._update_detection_metrics()

        for key in ("kills", "double_kills", "triple_kills", "squad_wipes"):
            if key in self.stat_labels:
                self.stat_labels[key].configure(
                    text=str(self.detection_counts[key])
                )

        title, glyph, stamp, card_bg, accent = EVENT_PRESENTATION.get(
            category, EVENT_PRESENTATION["unknown"]
        )
        decision = str(payload.get("decision", "uncertain")).lower()
        if decision == "ignore":
            state_text, state_color = "DESCARTADO", MUTED
        elif decision == "uncertain":
            state_text, state_color = "A REVER", AMBER
        else:
            state_text, state_color = "CONFIRMADO", GREEN

        timestamp = datetime.now().astimezone()
        observed_at = str(payload.get("observed_at") or "")
        if observed_at:
            try:
                timestamp = datetime.fromisoformat(
                    observed_at.replace("Z", "+00:00")
                ).astimezone()
            except ValueError:
                pass
        elapsed_seconds = max(0, int((datetime.now().astimezone() - timestamp).total_seconds()))
        if elapsed_seconds < 60:
            time_text = "AGORA"
        elif elapsed_seconds < 3600:
            time_text = f"HÁ {elapsed_seconds // 60} MIN"
        else:
            time_text = timestamp.strftime("%H:%M")

        if self.feed_placeholder is not None:
            try:
                self.feed_placeholder.destroy()
            except tk.TclError:
                pass
            self.feed_placeholder = None

        card_shell, card = self._neon_panel(
            self.feed_inner, fill="#111722", accent=accent,
            height=76, padx=5, pady=1,
        )
        children = self.feed_inner.winfo_children()
        card_shell.pack(
            fill="x", pady=(0, 6),
            before=children[0] if children else None,
        )
        icon_tile = tk.Frame(
            card, bg=card_bg, width=52, height=52,
            highlightthickness=1, highlightbackground=accent,
        )
        icon_tile.pack(side="left", padx=(0, 9))
        icon_tile.pack_propagate(False)
        if self.event_icon_image is not None:
            tk.Label(
                icon_tile, image=self.event_icon_image, bg=card_bg,
            ).pack(anchor="center", pady=(0, 0))
        else:
            self._label(
                icon_tile, glyph, 14, TEXT, "bold", bg=card_bg,
            ).pack(anchor="center", pady=(0, 0))
        self._label(
            icon_tile, stamp, 6, accent, "bold", bg=card_bg,
        ).pack(anchor="center", pady=(0, 0))
        details = tk.Frame(card, bg="#111722")
        details.pack(side="left", fill="both", expand=True)
        title_row = tk.Frame(details, bg="#111722")
        title_row.pack(fill="x")
        self._label(
            title_row, title, 9, accent, "bold", bg="#111722",
        ).pack(side="left")
        self._label(
            title_row, time_text, 7, MUTED, bg="#111722",
        ).pack(side="right")
        self._label(
            details, state_text, 7, state_color, "bold", bg="#111722",
        ).pack(anchor="w", pady=(5, 0))

        children = self.feed_inner.winfo_children()
        while len(children) > 20:
            children[-1].destroy()
            children = self.feed_inner.winfo_children()
        self.event_total.configure(text=str(len(children)))
        self.feed_canvas.update_idletasks()
        self.feed_canvas.yview_moveto(0.0)

    def _set_log(self, text: str, color: str = MUTED) -> None:
        self.log_label.configure(text=text, fg=color)

    def stop_observer(self) -> None:
        if self.process is None or self.process.poll() is not None:
            self._set_log("Observer já está parado.", MUTED)
            return
        if self.stop_file is None:
            self._set_log("Ainda não foi recebido o canal de paragem segura.", AMBER)
            return
        try:
            self.stop_file.touch(exist_ok=True)
            self.stop_button.configure(state="disabled")
            self._set_log("A terminar o Observer e a fechar o lote de clips pendente...", AMBER)
        except OSError as exc:
            self._set_log(f"Não foi possível pedir a paragem: {exc}", RED)

    def _handle_exit(self, code: int) -> None:
        self._set_status("observer", False, "PARADO")
        self.stop_button.configure(state="disabled")
        if self.dialog is not None and self.dialog.winfo_exists():
            self.load_sources_button.configure(state="normal", text="ATUALIZAR FONTES")
            self.start_button.configure(state="normal", text="TENTAR NOVAMENTE")
            detail = self.last_start_error or (
                "Não foi possível iniciar. Confirma a password OBS, OBS aberto e Aitum ativo."
            )
            self._dialog_status(f"{detail} (código de saída: {code})", RED)
        else:
            self._set_log(f"Observer terminou (código {code}).", AMBER if code == 0 else RED)
        if self.close_requested:
            try:
                self.root.destroy()
            except tk.TclError:
                pass

    def _wait_for_shutdown_before_close(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.root.after(250, self._wait_for_shutdown_before_close)
            return
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def close(self) -> None:
        if self.close_requested:
            return
        self.close_requested = True
        if self.process is not None and self.process.poll() is None:
            if self.stop_file is not None:
                try:
                    self.stop_file.touch(exist_ok=True)
                    self._set_log("A terminar o Observer de forma segura...", AMBER)
                    self.root.after(250, self._wait_for_shutdown_before_close)
                    return
                except OSError:
                    pass
            self.process.terminate()
            self.root.after(250, self._wait_for_shutdown_before_close)
            return
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    ObserverDashboard().run()
