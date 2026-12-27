from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Callable, Iterable


VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".m4v", ".ts", ".avi"}


def local_path(value: str | Path) -> Path:
    expanded = os.path.expandvars(str(value).strip())
    return Path(expanded).expanduser()


def _canvas_record_path(config_file: Path, width: int, height: int) -> str | None:
    try:
        data = json.loads(config_file.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    canvases = data.get("canvas") if isinstance(data, dict) else None
    if not isinstance(canvases, list):
        return None
    for canvas in canvases:
        if not isinstance(canvas, dict):
            continue
        try:
            canvas_width = int(canvas.get("width", 0) or 0)
            canvas_height = int(canvas.get("height", 0) or 0)
        except (TypeError, ValueError):
            continue
        if canvas_width != int(width) or canvas_height != int(height):
            continue
        path = str(canvas.get("record_path") or "").strip()
        if path:
            return path
        if canvas.get("record_advanced_settings") is True:
            return "!AITUM_ADVANCED_PATH_REQUIRED!"
        return ""
    return None


def read_aitum_backtrack_auto_start(
    appdata: str | Path,
    width: int,
    height: int,
) -> tuple[bool | None, str]:
    """Read whether this Aitum canvas auto-starts Backtrack with OBS outputs.

    Aitum's persisted per-canvas key is "backtrack". When true, the plugin
    calls CheckReplayBuffer(true) after a replay-buffer stop; if OBS is
    streaming or recording, it starts the buffer again.
    """
    plugin_root = local_path(appdata) / "obs-studio" / "plugin_config"
    candidates: list[Path] = []
    if plugin_root.is_dir():
        preferred = (
            plugin_root / "vertical-canvas" / "config.json",
            plugin_root / "aitum-vertical-canvas" / "config.json",
            plugin_root / "VerticalCanvas" / "config.json",
        )
        candidates.extend(path for path in preferred if path.is_file())
        try:
            candidates.extend(
                path for path in plugin_root.rglob("config.json")
                if path not in candidates
            )
        except OSError:
            pass

    for config_file in candidates[:500]:
        try:
            data = json.loads(config_file.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        canvases = data.get("canvas") if isinstance(data, dict) else None
        if not isinstance(canvases, list):
            continue
        for canvas in canvases:
            if not isinstance(canvas, dict):
                continue
            try:
                canvas_width = int(canvas.get("width", 0) or 0)
                canvas_height = int(canvas.get("height", 0) or 0)
            except (TypeError, ValueError):
                continue
            if canvas_width != int(width) or canvas_height != int(height):
                continue
            value = canvas.get("backtrack", False)
            if isinstance(value, bool):
                return value, str(config_file)
            return None, str(config_file)

    return None, "configuração Aitum da canvas não encontrada"


def discover_aitum_recording_directory(
    appdata: str | Path,
    width: int,
    height: int,
    fallback: Callable[[], str] | None = None,
    override: str | Path | None = None,
) -> tuple[Path | None, str]:
    """Discover the actual Aitum canvas output folder without changing plugin settings."""
    plugin_root = local_path(appdata) / "obs-studio" / "plugin_config"
    candidates: list[Path] = []
    if plugin_root.is_dir():
        preferred = (
            plugin_root / "vertical-canvas" / "config.json",
            plugin_root / "aitum-vertical-canvas" / "config.json",
            plugin_root / "VerticalCanvas" / "config.json",
        )
        candidates.extend(path for path in preferred if path.is_file())
        try:
            candidates.extend(
                path for path in plugin_root.rglob("config.json")
                if path not in candidates
            )
        except OSError:
            pass

    matched_canvas = False
    for config_file in candidates[:500]:
        value = _canvas_record_path(config_file, width, height)
        if value is None:
            continue
        matched_canvas = True
        if value == "!AITUM_ADVANCED_PATH_REQUIRED!":
            return None, (
                "O Aitum está em definições avançadas, mas o campo Recording Path está vazio. "
                "Define a pasta no Aitum Vertical → Settings → Recording."
            )
        if value:
            directory = local_path(value)
            if directory.is_dir():
                return directory.resolve(), str(config_file)
            return None, f"A pasta Aitum configurada não existe: {directory}"
        # Empty record_path with advanced settings disabled means the plugin
        # inherits the OBS profile's recording directory.
        if fallback is not None:
            try:
                value = fallback()
                directory = local_path(value)
                if directory.is_dir():
                    return directory.resolve(), "OBS profile fallback"
                return None, f"A pasta do perfil OBS não existe: {directory}"
            except Exception as exc:
                return None, f"Não foi possível descobrir a pasta OBS: {exc}"
        return None, "O Aitum usa a pasta do perfil OBS, mas não foi possível lê-la."

    if override is not None and str(override).strip():
        candidate = local_path(override)
        if candidate.is_dir():
            return candidate.resolve(), "config/manual override"
        return None, f"Pasta configurada não existe: {candidate}"

    if fallback is not None:
        try:
            value = fallback()
            directory = local_path(value)
            if directory.is_dir():
                return directory.resolve(), "OBS profile fallback"
            return None, f"A pasta do perfil OBS não existe: {directory}"
        except Exception as exc:
            return None, f"Não foi possível descobrir a pasta Aitum/OBS: {exc}"
    if matched_canvas:
        return None, "A canvas existe, mas a pasta de gravação não foi identificada."
    return None, "Não foi encontrada a pasta de gravação do Aitum."


def snapshot_video_files(directory: Path) -> set[str]:
    if not directory.is_dir():
        raise NotADirectoryError(directory)
    return {
        str(path.resolve()).casefold()
        for path in directory.rglob("*")
        if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
    }


def deduplicate_remuxed_recordings(files: list[Path]) -> list[Path]:
    """Prefer a remuxed MP4 if Aitum/OBS leaves both files with the same base name."""
    priority = {
        ".mp4": 0, ".m4v": 1, ".mov": 2, ".mkv": 3, ".ts": 4, ".avi": 5,
    }
    selected: dict[tuple[str, str], Path] = {}
    for path in files:
        key = (str(path.parent.resolve()).casefold(), path.stem.casefold())
        current = selected.get(key)
        if current is None or priority.get(path.suffix.lower(), 99) < priority.get(current.suffix.lower(), 99):
            selected[key] = path
    return sorted(selected.values(), key=lambda item: (item.stat().st_mtime_ns, item.name.casefold()))


def wait_for_new_recordings(
    directory: Path,
    baseline: set[str],
    started_at: float,
    stopped_at: float,
    timeout_seconds: float = 30.0,
    stable_polls: int = 3,
    poll_interval: float = 1.0,
) -> list[Path]:
    """Wait for new Aitum output files to stop changing after the recording closes."""
    if not directory.is_dir():
        raise NotADirectoryError(directory)
    deadline = time.monotonic() + max(1.0, float(timeout_seconds))
    last_signature: tuple[tuple[str, int, int], ...] | None = None
    stable_count = 0
    selected: list[Path] = []
    while time.monotonic() < deadline:
        current: list[tuple[str, int, int]] = []
        # Aitum/OBS can place outputs in date/session subfolders. Search the
        # whole configured recording tree, not only its top level.
        for path in directory.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in VIDEO_EXTENSIONS:
                continue
            resolved = str(path.resolve()).casefold()
            if resolved in baseline:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            # On Windows st_ctime is the creation time; on POSIX st_mtime is
            # the most useful approximation. The pre-recording snapshot is the
            # primary guard against old files. Do not impose an arbitrary
            # post-stop cutoff: large recordings/remux operations can appear
            # later, while the configured file_wait timeout bounds this scan.
            created = stat.st_ctime if os.name == "nt" else stat.st_mtime
            if created < started_at - 5.0:
                continue
            if stat.st_size <= 0:
                continue
            current.append((str(path.resolve()), int(stat.st_size), int(stat.st_mtime_ns)))
        current.sort()
        signature = tuple(current)
        if signature and signature == last_signature:
            stable_count += 1
        else:
            stable_count = 0
        if signature and stable_count >= stable_polls:
            selected = deduplicate_remuxed_recordings([Path(item[0]) for item in current])
            break
        last_signature = signature
        time.sleep(max(0.1, float(poll_interval)))
    return selected


def build_match_analyzer_command(
    python: str | Path,
    script: str | Path,
    videos: Iterable[Path],
    output_dir: Path,
    model: str,
    interval: float = 1.0,
    qwen_interval: float = 30.0,
    before: float = 8.0,
    after: float = 6.0,
    maximum_highlights: int = 30,
) -> list[str]:
    video_list = [Path(video).resolve(strict=True) for video in videos]
    if not video_list:
        raise ValueError("Não foram recebidas gravações para analisar.")
    for video in video_list:
        if video.suffix.lower() not in VIDEO_EXTENSIONS:
            raise ValueError(f"Formato de gravação não suportado: {video.suffix}")
    command = [
        str(python), "-u", str(script),
        "--input-dir", str(video_list[0].parent),
        "--output-dir", str(output_dir),
        "--model", str(model),
        "--interval", str(float(interval)),
        "--qwen-every-seconds", str(float(qwen_interval)),
        "--gameplay-region", "full",
        "--before", str(float(before)),
        "--after", str(float(after)),
        "--minimum-score", "3",
        "--maximum-highlights", str(int(maximum_highlights)),
        "--timeout", "240",
        "--individual-clips",
        "--no-montage",
    ]
    for video in video_list:
        command.extend(["--input-video", str(video)])
    return command


def run_match_analyzer(command: list[str], log_path: Path, timeout: int = 43200) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8", errors="replace") as log:
        completed = subprocess.run(
            command,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=max(60, int(timeout)),
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    return int(completed.returncode)

