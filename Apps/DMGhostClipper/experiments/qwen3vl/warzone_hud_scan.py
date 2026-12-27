from __future__ import annotations

import argparse
import hashlib
import json
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageEnhance

EXP = Path(__file__).resolve().parent
OUT_OVERRIDE = __import__("os").environ.get("DMGHOST_QWEN_OUT", "").strip()
OUT = Path(OUT_OVERRIDE).expanduser().resolve() if OUT_OVERRIDE else EXP / "output"
WORKER = EXP / "windows_ocr_worker.ps1"
FPS = 4
OCR_TIMEOUT_SECONDS = 45

# The four legacy/broad regions remain for compatibility and context.
# This targeted portrait ROI covers the right-side XP / ENEMY DOWNED banner
# in the 1080x1398 gameplay-only crop (the webcam has already been removed).
REGIONS = {
    "killfeed_top_right": (0.55, 0.02, 1.00, 0.43),  # legacy upper-right context
    "center_kill_card": (0.20, 0.22, 0.80, 0.92),    # legacy broad central HUD
    "kill_confirmation_bottom_center": (0.15, 0.88, 0.85, 0.995),
    "score_notifications_right": (0.72, 0.59, 0.995, 0.72),
    "downed_elimination_banner": (0.58, 0.41, 0.96, 0.56),
}
FULL_FRAME_EVERY = 4
EVENT_HINT = re.compile(
    r"\b(?:ENEMY\s+DOWNED|DOWNED|KILL|ELIMINAT\w*|KILLED\s+BY|"
    r"DOUBLE|TRIPLE|SQUAD|TEAM\s+WIPE|ASSIST|SPECTATING|RESPAWN)\b",
    re.IGNORECASE,
)


def scan_profile(profile: str) -> tuple[dict[str, tuple[float, float, float, float]], str | None, int]:
    """Return region set, optional source-video crop, and full-frame cadence."""
    if profile == "standard":
        return REGIONS, None, FULL_FRAME_EVERY
    if profile == "vertical_banner":
        return (
            {"downed_elimination_banner": REGIONS["downed_elimination_banner"]},
            "crop=1080:1398:0:522",
            0,
        )
    raise ValueError(f"Perfil de análise desconhecido: {profile}")


class WorkerUnavailableError(RuntimeError):
    """The PowerShell OCR worker exited or closed its output pipe."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().upper()


def crop_box(width: int, height: int, coords: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = coords
    left = max(0, min(width - 1, round(width * x0)))
    top = max(0, min(height - 1, round(height * y0)))
    right = max(left + 1, min(width, round(width * x1)))
    bottom = max(top + 1, min(height, round(height * y1)))
    return left, top, right, bottom


class WindowsOCR:
    def __init__(self, language: str, timeout_seconds: int = OCR_TIMEOUT_SECONDS) -> None:
        if not WORKER.is_file():
            raise FileNotFoundError(f"Worker OCR em falta: {WORKER}")
        self.timeout_seconds = timeout_seconds
        self.responses: queue.Queue[str | None] = queue.Queue()
        self.process = subprocess.Popen(
            [
                "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(WORKER), "-LanguageTag", language,
            ],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
            errors="replace", bufsize=1, shell=False,
        )
        self.reader = threading.Thread(target=self._read_stdout, daemon=True)
        self.reader.start()

    def _read_stdout(self) -> None:
        assert self.process.stdout is not None
        try:
            for line in iter(self.process.stdout.readline, ""):
                self.responses.put(line)
        except (OSError, ValueError):
            pass
        finally:
            self.responses.put(None)

    def request(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.process.poll() is not None:
            raise WorkerUnavailableError(
                f"Worker OCR terminou com código {self.process.returncode}."
            )
        assert self.process.stdin is not None
        try:
            self.process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
        except (BrokenPipeError, OSError, ValueError) as exc:
            raise WorkerUnavailableError(f"Falha ao enviar pedido ao OCR: {exc}") from exc

        try:
            line = self.responses.get(timeout=self.timeout_seconds)
        except queue.Empty as exc:
            raise TimeoutError(
                f"Windows OCR não respondeu em {self.timeout_seconds} segundos."
            ) from exc
        if line is None:
            raise WorkerUnavailableError("Worker OCR fechou a saída sem resposta.")
        try:
            result = json.loads(line)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Resposta inválida do worker OCR: {line[:500]}") from exc
        if "error" in result:
            raise RuntimeError(f"Erro devolvido pelo Windows OCR: {result['error']}")
        return result

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        for stream in (self.process.stdin, self.process.stdout):
            if stream:
                try:
                    stream.close()
                except OSError:
                    pass
        self.reader.join(timeout=1)


def request_with_recovery(
    worker: WindowsOCR, payload: dict[str, Any], language: str
) -> tuple[dict[str, Any], WindowsOCR]:
    try:
        return worker.request(payload), worker
    except (TimeoutError, WorkerUnavailableError) as first_error:
        worker.close()
        replacement = WindowsOCR(language)
        try:
            return replacement.request(payload), replacement
        except Exception as retry_error:
            replacement.close()
            raise RuntimeError(
                f"O OCR falhou mesmo após reiniciar o trabalhador. "
                f"Primeira falha: {first_error}; segunda falha: {retry_error}"
            ) from retry_error


def extract_frames(
    video: Path,
    folder: Path,
    fps: int,
    pre_filter: str | None = None,
) -> list[Path]:
    import imageio_ffmpeg

    frame_folder = folder / "frames"
    frame_folder.mkdir(parents=True, exist_ok=True)
    pattern = frame_folder / "frame-%04d.jpg"
    filter_prefix = f"{pre_filter}," if pre_filter else ""
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error",
        "-nostdin", "-y", "-i", str(video),
        "-vf", f"{filter_prefix}fps={fps},scale=min(1920\\,iw):-2",
        "-an", "-q:v", "3", "-start_number", "0", str(pattern),
    ]
    completed = subprocess.run(
        command, capture_output=True, text=True, timeout=600, shell=False
    )
    if completed.returncode:
        raise RuntimeError(f"FFmpeg falhou: {completed.stderr[-2000:]}")
    paths = sorted(frame_folder.glob("frame-*.jpg"))
    if not paths:
        raise RuntimeError("FFmpeg não extraiu frames.")
    return paths


def prepare_crop(source: Path, destination: Path, region: str) -> None:
    with Image.open(source) as image:
        image = image.convert("RGB")
        if region == "full_frame":
            crop = image.copy()
            scale = 1
        else:
            crop = image.crop(crop_box(*image.size, REGIONS[region]))
            scale = 2
        if scale > 1:
            crop = crop.resize((crop.width * scale, crop.height * scale), Image.Resampling.LANCZOS)
        crop = ImageEnhance.Contrast(crop).enhance(1.18)
        crop = ImageEnhance.Sharpness(crop).enhance(1.35)
        destination.parent.mkdir(parents=True, exist_ok=True)
        crop.save(destination, format="PNG", optimize=True)


def choose_english_language() -> str:
    worker = WindowsOCR("en-US")
    try:
        probe = worker.request({"probe": True})
    finally:
        worker.close()
    if not probe.get("available"):
        raise RuntimeError("O Windows OCR não está disponível neste computador.")
    available = probe.get("available_languages", [])
    english = next((tag for tag in available if tag.lower() == "en-us"), None)
    if english is None:
        english = next((tag for tag in available if tag.lower().startswith("en-")), None)
    if english is None:
        raise RuntimeError(
            "Não encontrei um motor OCR inglês. Idiomas disponíveis: "
            + ", ".join(available)
        )
    return english


def save_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def load_existing_records(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if not path.is_file():
        return records
    with path.open("r", encoding="utf-8") as stream:
        for line in stream:
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict) and "frame_index" in item and "region" in item:
                records.append(item)
    return records


def completed_tasks(records: list[dict[str, Any]]) -> set[tuple[int, str]]:
    return {
        (int(item["frame_index"]), str(item["region"]))
        for item in records
    }


def write_timeline(path: Path, records: list[dict[str, Any]]) -> None:
    timeline: list[str] = []
    last_text: dict[str, str] = {}
    for item in sorted(records, key=lambda value: (int(value["frame_index"]), str(value["region"]))):
        text = str(item.get("text", "")).strip()
        current = normalize(text)
        region = str(item["region"])
        previous = last_text.get(region)
        if text and current != previous:
            marker = " [SINAL HUD]" if item.get("event_hint") else ""
            timeline.append(
                f"{float(item['time_seconds']):7.3f}s | {region:20s} | "
                f"{text.replace(chr(10), ' / ')}{marker}"
            )
            last_text[region] = current
    path.write_text("\n".join(timeline) + ("\n" if timeline else ""), encoding="utf-8")


def scan(
    video: Path,
    fps: int = FPS,
    resume: bool = False,
    profile: str = "standard",
) -> Path:
    profile_regions, pre_filter, full_frame_every = scan_profile(profile)
    video = video.expanduser().resolve(strict=True)
    if not video.is_file():
        raise ValueError(f"Não é ficheiro: {video}")
    if fps != 4:
        raise ValueError("Este ensaio está fixado em 4 FPS.")
    if not OUT.exists():
        raise FileNotFoundError(f"Pasta de resultados não existe: {OUT}")

    folder = OUT / "hud-scan"
    source_hash = sha256(video)
    source_state_path = folder / "source.json"

    if resume:
        if not folder.is_dir():
            raise FileNotFoundError(f"Não existe uma análise para retomar: {folder}")
        if source_state_path.is_file():
            source_state = json.loads(source_state_path.read_text(encoding="utf-8"))
            if source_state.get("source_sha256") != source_hash:
                raise RuntimeError(
                    "O vídeo indicado não corresponde ao vídeo registado nesta análise. "
                    "Não vou misturar frames de fontes diferentes."
                )
            if int(source_state.get("fps", fps)) != fps:
                raise RuntimeError("A frequência de frames não corresponde à análise existente.")
            if source_state.get("profile", "standard") != profile:
                raise RuntimeError("O perfil não corresponde à análise existente.")
            if source_state.get("video_filter") != pre_filter:
                raise RuntimeError("O recorte do vídeo não corresponde à análise existente.")
            if source_state.get("extraction_complete") is False:
                raise RuntimeError(
                    "A extração FFmpeg foi interrompida antes de terminar. "
                    "Não é seguro retomar uma sequência parcial de frames; usa uma pasta de saída nova."
                )
        else:
            if profile != "standard":
                raise RuntimeError(
                    "Não é seguro retomar uma análise antiga sem metadados de perfil. "
                    "Usa uma pasta de saída nova para o perfil vertical."
                )
            # Compatibilidade com a análise parcial criada pela versão anterior,
            # que ainda não guardava source.json. O utilizador deve indicar o mesmo vídeo.
            source_state = {
                "source_video": str(video),
                "source_sha256": source_hash,
                "fps": fps,
                "profile": profile,
                "video_filter": pre_filter,
                "resume_origin": "legacy_partial_run; existing frames assumed to belong to the supplied video",
            }
            save_json(source_state_path, source_state)
        frames = sorted((folder / "frames").glob("frame-*.jpg"))
        if not frames:
            raise RuntimeError("Não existem frames extraídos para retomar.")
        expected_frames = source_state.get("frame_count")
        if expected_frames is not None and len(frames) != int(expected_frames):
            raise RuntimeError(
                f"Contagem de frames incompleta: esperados {expected_frames}, encontrados {len(frames)}."
            )
        print(
            f"RETOMA: {len(frames)} frames encontrados; "
            "não vou executar FFmpeg nem substituir os frames existentes.",
            flush=True,
        )
    else:
        if folder.exists():
            raise FileExistsError(
                f"A pasta já existe e não será sobrescrita: {folder}. "
                "Usa --resume para continuar a análise existente."
            )
        folder.mkdir(parents=True)
        source_state = {
            "source_video": str(video),
            "source_sha256": source_hash,
            "fps": fps,
            "profile": profile,
            "video_filter": pre_filter,
            "extraction_complete": False,
        }
        save_json(source_state_path, source_state)
        frames = extract_frames(video, folder, fps, pre_filter=pre_filter)
        source_state["extraction_complete"] = True
        source_state["frame_count"] = len(frames)
        save_json(source_state_path, source_state)

    language = choose_english_language()
    jsonl = folder / "ocr.jsonl"
    records = load_existing_records(jsonl)
    completed = completed_tasks(records)
    full_frame_tasks = (
        sum(1 for index in range(len(frames)) if index % full_frame_every == 0)
        if full_frame_every
        else 0
    )
    total_tasks = len(frames) * len(profile_regions) + full_frame_tasks
    print(
        f"Idioma OCR: {language}; leituras já guardadas: {len(completed)}/{total_tasks}.",
        flush=True,
    )

    worker = WindowsOCR(language)
    started = time.perf_counter()
    completed_scan = False
    last_frame = -1
    frame_hashes: dict[Path, str] = {}
    progress_interval = 8 if profile == "standard" else 40

    try:
        with jsonl.open("a", encoding="utf-8", buffering=1) as stream:
            for index, frame in enumerate(frames):
                last_frame = index
                timestamp = index / fps
                tasks = list(profile_regions)
                if full_frame_every and index % full_frame_every == 0:
                    tasks.append("full_frame")

                for region in tasks:
                    if (index, region) in completed:
                        continue
                    crop_path = folder / "crops" / f"{index:04d}-{region}.png"
                    if not crop_path.is_file():
                        prepare_crop(frame, crop_path, region)

                    frame_hash = frame_hashes.get(frame)
                    if frame_hash is None:
                        frame_hash = sha256(frame)
                        frame_hashes[frame] = frame_hash

                    response, worker = request_with_recovery(
                        worker,
                        {
                            "path": str(crop_path.resolve()),
                            "regions": [{"name": "all", "x": 0, "y": 0, "w": 1, "h": 1}],
                            "details": True,
                        },
                        language,
                    )
                    text = "\n".join(
                        item.get("text", "") for item in response.get("regions", [])
                    ).strip()
                    record = {
                        "frame_index": index,
                        "time_seconds": round(timestamp, 3),
                        "region": region,
                        "text": text,
                        "normalized_text": normalize(text),
                        "event_hint": bool(EVENT_HINT.search(text)),
                        "crop_file": str(crop_path.relative_to(folder)).replace("\\", "/"),
                        "crop_sha256": sha256(crop_path),
                        "source_frame": frame.name,
                        "source_frame_sha256": frame_hash,
                        "ocr_language": response.get("language"),
                        "word_boxes": (
                            response.get("regions", [{}])[0].get("words", [])
                            if response.get("regions") else []
                        ),
                    }
                    stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                    stream.flush()
                    records.append(record)
                    completed.add((index, region))

                if (index + 1) % 4 == 0 or index + 1 == len(frames):
                    write_timeline(folder / "timeline.txt", records)
                    save_json(
                        folder / "progress.json",
                        {
                            "status": "in_progress",
                            "processed_frames": index + 1,
                            "total_frames": len(frames),
                            "completed_ocr_tasks": len(completed),
                            "total_ocr_tasks": total_tasks,
                            "last_completed_frame": index,
                            "updated_at_epoch": time.time(),
                        },
                    )
                if (index + 1) % progress_interval == 0 or index + 1 == len(frames):
                    print(
                        f"OCR {index + 1}/{len(frames)} frames; "
                        f"{len(completed)}/{total_tasks} leituras guardadas",
                        flush=True,
                    )
    finally:
        worker.close()
        write_timeline(folder / "timeline.txt", records)
        save_json(
            folder / "progress.json",
            {
                "status": "completed" if completed_scan else "interrupted_or_error",
                "processed_frames": min(last_frame + 1, len(frames)),
                "total_frames": len(frames),
                "completed_ocr_tasks": len(completed),
                "total_ocr_tasks": total_tasks,
                "last_completed_frame": last_frame,
                "updated_at_epoch": time.time(),
            },
        )

    summary = {
        "source_video": str(video),
        "source_sha256": source_hash,
        "profile": profile,
        "video_filter": pre_filter,
        "duration_sampled_seconds": round(len(frames) / fps, 3),
        "fps": fps,
        "frame_count": len(frames),
        "ocr_calls": len(records),
        "ocr_language": language,
        "elapsed_seconds_this_run": round(time.perf_counter() - started, 3),
        "region_calls": {
            region: sum(item["region"] == region for item in records)
            for region in [*profile_regions, *(["full_frame"] if full_frame_every else [])]
        },
        "event_hint_records": sum(bool(item.get("event_hint")) for item in records),
        "timeline_entries": sum(
            1 for _ in (folder / "timeline.txt").open("r", encoding="utf-8")
        ),
        "interpretation": (
            "Leituras OCR brutas e sinais textuais candidatos; não são kills confirmadas. "
            "Rever timeline.txt e recortes para validar cada evento."
        ),
    }
    save_json(folder / "summary.json", summary)
    completed_scan = True
    save_json(
        folder / "progress.json",
        {
            "status": "completed",
            "processed_frames": len(frames),
            "total_frames": len(frames),
            "completed_ocr_tasks": len(completed),
            "total_ocr_tasks": total_tasks,
            "last_completed_frame": len(frames) - 1,
            "updated_at_epoch": time.time(),
        },
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\nTimeline: {folder / 'timeline.txt'}")
    print(f"OCR JSONL: {jsonl}")
    return folder


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Scan local e retomável do HUD de Warzone com Windows OCR."
    )
    parser.add_argument(
        "--video",
        default=str(OUT / "review-clips" / "W07.mp4"),
        help="Vídeo local a analisar.",
    )
    parser.add_argument("--fps", type=int, default=FPS)
    parser.add_argument(
        "--profile",
        choices=("standard", "vertical_banner"),
        default="standard",
        help="standard: todas as regiões; vertical_banner: recorta webcam e lê apenas o aviso de eliminações.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Retoma a análise existente sem voltar a extrair ou substituir frames.",
    )
    args = parser.parse_args()
    folder = scan(
        Path(args.video),
        args.fps,
        resume=args.resume,
        profile=args.profile,
    )
    return 0 if folder.is_dir() else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERRO: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1)
