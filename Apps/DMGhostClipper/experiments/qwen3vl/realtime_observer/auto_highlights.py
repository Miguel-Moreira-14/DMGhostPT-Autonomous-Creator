from __future__ import annotations

import argparse
import base64
import json
import math
import queue
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

OLLAMA = "http://127.0.0.1:11434"
MODEL = "qwen3-vl:4b-instruct"
DEFAULT_BEFORE_SECONDS = 6.0
DEFAULT_AFTER_SECONDS = 4.0
TW_GAME, TH_GAME = 544, 484
TW_OVERLAY, TH_OVERLAY = 500, 484
TW_FULL, TH_FULL = 432, 768
OCR_GAME_W, OCR_GAME_H = 1080, 960
OCR_OVERLAY_W, OCR_OVERLAY_H = 990, 960
OCR_FULL_W, OCR_FULL_H = 1080, 1920
LABEL = 36
COLS, ROWS = 2, 2
PER_SHEET = COLS * ROWS
OCR_WORKER = Path(__file__).resolve().parent.parent / "windows_ocr_worker.ps1"
CATEGORIES = {
    "victory": 100, "squad_wipe": 95, "triple_kill": 90,
    "double_kill": 85, "elimination": 70, "headshot": 65,
    "intense_combat": 55, "enemy_downed": 40, "other": 20, "unknown": 0,
}
HUD_PATTERNS = {
    "squad_wipe": re.compile(r"\b(?:SQUAD|TEAM)\s+WIPE(?:D)?\b", re.IGNORECASE),
    "triple_kill": re.compile(r"\bTRIPLE\s+KILL\b", re.IGNORECASE),
    "double_kill": re.compile(r"\bDOUBLE\s+KILL\b", re.IGNORECASE),
    "victory": re.compile(r"\bVICTORY\b|\bWARZONE\s+WIN\b", re.IGNORECASE),
    "enemy_killed": re.compile(r"\bENEMY\s+KILLED\b", re.IGNORECASE),
    "ordinal_kill": re.compile(r"\b(\d{1,3})\s*(?:ST|ND|RD|TH)\s*[:.,;|]?\s*KILL\b", re.IGNORECASE),
    "one_shot_one_kill": re.compile(r"\bONE\s+SHOT\s*[,;:]?\s*ONE\s+KILL\b", re.IGNORECASE),
    # The word ELIMINATED is common in scoreboard/legend UI; do not treat it as a kill toast.
    "elimination": re.compile(r"\bELIMINATION\b", re.IGNORECASE),
    "headshot": re.compile(r"\bHEADSHOT\b", re.IGNORECASE),
    "enemy_downed": re.compile(r"\bENEMY\s+DOWN(?:ED)?\b", re.IGNORECASE),
}
HUD_CATEGORY = {
    "squad_wipe": "squad_wipe", "triple_kill": "triple_kill",
    "double_kill": "double_kill", "victory": "victory",
    "enemy_killed": "elimination", "ordinal_kill": "elimination",
    "one_shot_one_kill": "elimination", "elimination": "elimination",
    "headshot": "headshot",
    "enemy_downed": "enemy_downed",
}
HUD_SCORE = {
    "squad_wipe": 5, "triple_kill": 5, "victory": 5,
    "double_kill": 4, "enemy_killed": 4, "ordinal_kill": 4,
    "one_shot_one_kill": 4, "elimination": 4,
    "headshot": 3, "enemy_downed": 3,
}
SCHEMA = {
    "type": "object",
    "properties": {"highlights": {
        "type": "array", "maxItems": 3,
        "items": {"type": "object", "properties": {
            "frame_id": {"type": "string", "maxLength": 12},
            "category": {"type": "string", "enum": list(CATEGORIES)},
            "score": {"type": "integer", "minimum": 1, "maximum": 5},
            "reason": {"type": "string", "maxLength": 240},
            "visible_evidence": {"type": "string", "maxLength": 240},
        }, "required": ["frame_id", "category", "score", "reason", "visible_evidence"],
            "additionalProperties": False},
    }},
    "required": ["highlights"], "additionalProperties": False,
}
PROMPT = """És um analista conservador de highlights de Call of Duty Warzone.
A imagem é uma folha de contacto 2x2 do mesmo vídeo: lê as células por linhas, da esquerda para a direita. Cada célula contém um ID e o tempo relativo.
As amostras estão centradas no evento que originou o Backtrack quando existe associação por timestamp; nesse caso, não escolhas momentos fora dessa janela.
O mapa inclui texto detectado pelo Windows OCR local. Usa-o como pista, mas confirma sempre na imagem.
Escolhe momentos com evidência visual real: ELIMINATION, 2ND/3RD/4TH KILL, DOUBLE KILL, TRIPLE KILL, SQUAD WIPE, vitória verdadeira ou combate excepcionalmente intenso.
REGRA IMPORTANTE PARA MEDALHAS HUD: quando o OCR local indicar explicitamente DOUBLE KILL, TRIPLE KILL, SQUAD WIPE, 2ND/3RD/4TH KILL ou ELIMINATION, inspecciona primeiro a célula com o mesmo ID. Se a imagem mostrar a notificação/medalha HUD correspondente no ecrã de jogo, considera-a evidência visual válida e devolve esse fotograma, mesmo que aconteça antes do início oficial da partida. Não rejeites uma medalha apenas por aparecer durante a contagem decrescente ou preparação. Usa a categoria exacta correspondente (double_kill, triple_kill, squad_wipe ou elimination) e score 4 para DOUBLE KILL/ELIMINATION, 5 para TRIPLE KILL/SQUAD WIPE.
O texto OCR é uma pista para localizar a evidência, não uma prova isolada: não aceites uma palavra encontrada apenas em scoreboard, menu, legenda, feed persistente ou texto sem uma notificação HUD correspondente visível na célula.
Texto de SCOREBOARD, MATCH STATUS, GULAG TIMER, CIRCLE TIMER, LEGEND, SQUAD PING, mapa, placar ou menu não é evidência de kill, mesmo que contenha ELIMINATED.
MOST WANTED COMPLETE, BOUNTY COMPLETE, CONTRACT COMPLETE, DAILY CHALLENGE e qualquer missão/desafio concluído nunca significam vitória da partida. VICTORY só é válido quando a imagem mostra claramente vitória da partida Warzone.
ENEMY DOWN/DOWNED significa apenas derrube, nunca eliminação confirmada; não selecciones derrubes isolados como highlight.
Não escolhas corrida, mira, loot, explosões genéricas ou tiros sem evidência de resultado. Não inventes kills, nomes, contadores, texto HUD ou resultados.
Devolve o ID exacto da melhor célula como âncora. Score 5 = evento extraordinário e claro; 4 = eliminação clara ou momento muito bom; 3 = interessante; 1-2 = não incluir. Se não houver evidência clara, devolve lista vazia.
Não repitas o mesmo momento. Escreve reason e visible_evidence em português de Portugal. Responde apenas com o JSON exigido."""

@dataclass
class Frame:
    id: str
    seconds: float
    path: Path
    ocr_text: str = ""

@dataclass
class Pick:
    source: Path
    frame_id: str
    seconds: float
    category: str
    score: int
    reason: str
    evidence: str
    start: float
    end: float
    audio: bool

class WindowsOCR:
    """Persistent local Windows OCR worker; images stay on this PC."""

    def __init__(self, timeout: float = 20.0) -> None:
        if not OCR_WORKER.is_file():
            raise FileNotFoundError(f"Worker Windows OCR não encontrado: {OCR_WORKER}")
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._process = subprocess.Popen(
            [
                "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(OCR_WORKER), "-LanguageTag", "en-US",
            ],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", bufsize=1, shell=False,
        )
        self._reader = threading.Thread(target=self._read_output, daemon=True)
        self._reader.start()
        try:
            probe = self._request({"probe": True}, timeout)
            if not probe.get("available"):
                raise RuntimeError("Windows OCR não está disponível neste computador.")
            languages = [str(x).lower() for x in probe.get("available_languages", [])]
            if "en-us" not in languages and not any(x.startswith("en-") for x in languages):
                raise RuntimeError(
                    "Não foi encontrado um motor OCR inglês. Instala English (United States) "
                    "nas funcionalidades de idioma do Windows."
                )
            self.language = str(probe.get("language") or "en-US")
        except Exception:
            self.close()
            raise

    def _read_output(self) -> None:
        assert self._process.stdout is not None
        try:
            for line in iter(self._process.stdout.readline, ""):
                self._queue.put(line)
        finally:
            self._queue.put(None)

    def _request(self, payload: dict[str, Any], timeout: float = 20.0) -> dict[str, Any]:
        if self._process.poll() is not None:
            raise RuntimeError(f"Windows OCR terminou: {self._process.returncode}")
        assert self._process.stdin is not None
        self._process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._process.stdin.flush()
        try:
            line = self._queue.get(timeout=timeout)
        except queue.Empty as exc:
            raise TimeoutError("Windows OCR excedeu o tempo limite.") from exc
        if line is None:
            raise RuntimeError("Windows OCR fechou a saída.")
        result = json.loads(line)
        if "error" in result:
            raise RuntimeError("Windows OCR: " + str(result["error"]))
        return result

    def recognize(self, image_path: Path) -> str:
        # Keep the complete gameplay frame, but also enlarge the usual Warzone
        # medal/kill-notification area. This helps OCR read small HUD lettering.
        from io import BytesIO

        with Image.open(image_path) as source:
            full = source.convert("RGB")
            width, height = full.size
            # Warzone kill medals appear in the upper-right; the ordinal
            # kill counter ("2ND/3RD/4TH KILL") is lower and near the centre.
            # Enlarge a broad ROI containing both rather than cropping the
            # lower kill counter out of the OCR pass.
            x0, y0, x1, y1 = hud_focus_box(width, height)
            focus = full.crop((x0, y0, x1, y1))
            focus = ImageOps.autocontrast(focus, cutoff=1)
            focus = ImageEnhance.Contrast(focus).enhance(1.4)
            focus = ImageEnhance.Sharpness(focus).enhance(1.8)
            focus = focus.resize(
                (focus.width * 2, focus.height * 2),
                Image.Resampling.LANCZOS,
            )
            canvas = Image.new(
                "RGB", (max(width, focus.width), height + focus.height), "black"
            )
            canvas.paste(full, (0, 0))
            canvas.paste(focus, (0, height))
            buffer = BytesIO()
            canvas.save(buffer, format="JPEG", quality=94, optimize=True)
            image_bytes = buffer.getvalue()

        payload = {
            "image_base64": base64.b64encode(image_bytes).decode("ascii"),
            "regions": [{"name": "full_and_enlarged_hud", "x": 0, "y": 0, "w": 1, "h": 1}],
            "details": False,
        }
        result = self._request(payload)
        return "\n".join(
            str(region.get("text", "")).strip()
            for region in result.get("regions", [])
            if isinstance(region, dict) and str(region.get("text", "")).strip()
        )

    def close(self) -> None:
        if getattr(self, "_process", None) is None:
            return
        if self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=4)
            except Exception:
                self._process.kill()
        for stream in (self._process.stdin, self._process.stdout):
            if stream:
                try:
                    stream.close()
                except OSError:
                    pass
        reader = getattr(self, "_reader", None)
        if reader:
            reader.join(timeout=1)


def hud_focus_box(width: int, height: int) -> tuple[int, int, int, int]:
    """Crop both the top-right kill medal and the lower-centre ordinal kill counter."""
    return (
        int(width * 0.35), int(height * 0.12),
        int(width * 0.99), int(height * 0.96),
    )


MENU_MAP_PATTERNS = {
    "match_status": re.compile(r"\bMATCH\s*STATUS\b", re.IGNORECASE),
    "scoreboard": re.compile(r"\bSCOREBOARD\b", re.IGNORECASE),
    "gulag_timer": re.compile(r"\bGULAG\s+TIMER\b", re.IGNORECASE),
    "circle_timer": re.compile(r"\bCIRCLE\s+TIMER\b", re.IGNORECASE),
    "legend": re.compile(r"\bLEGEND\b", re.IGNORECASE),
    "squad_ping": re.compile(r"\bSQUAD\s+PING\b", re.IGNORECASE),
}
MISSION_COMPLETE = re.compile(
    r"\b(?:MOST\s+WANTED|BOUNTY|CONTRACT|DAILY\s+CHALLENGE|CHALLENGE)\b",
    re.IGNORECASE,
)


def is_menu_or_map_screen(text: str) -> bool:
    """Detect the combined map/scoreboard OCR signature found in live session logs."""
    if not isinstance(text, str) or not text.strip():
        return False
    matches = {name for name, pattern in MENU_MAP_PATTERNS.items() if pattern.search(text)}
    if "scoreboard" in matches and matches.intersection({
        "match_status", "gulag_timer", "circle_timer", "legend", "squad_ping"
    }):
        return True
    if "match_status" in matches and matches.intersection({
        "gulag_timer", "circle_timer", "legend", "squad_ping"
    }):
        return True
    return len(matches) >= 3


def detect_hud_signals(text: str) -> list[str]:
    """Recognise HUD labels only when OCR does not identify a map/scoreboard state."""
    if not isinstance(text, str) or not text.strip() or is_menu_or_map_screen(text):
        return []
    return [name for name, pattern in HUD_PATTERNS.items() if pattern.search(text)]


def detected_kill_count(text: str) -> int | None:
    """Return the largest ordinal kill count explicitly visible in the HUD."""
    matches = [
        int(match.group(1))
        for match in re.finditer(r"\b(\d{1,3})\s*(?:ST|ND|RD|TH)\s*[:.,;|]?\s*KILL\b", text or "", re.IGNORECASE)
    ]
    return max(matches) if matches else None


def frame_dimensions(gameplay_region: str) -> tuple[int, int]:
    if gameplay_region == "bottom-half":
        return TW_GAME, TH_GAME
    if gameplay_region == "dmg-vertical-overlay":
        return TW_OVERLAY, TH_OVERLAY
    if gameplay_region == "landscape":
        return 768,432
    if gameplay_region == "full":
        return TW_FULL, TH_FULL
    raise ValueError(f"Região de jogo inválida: {gameplay_region}")


def ocr_frame_dimensions(gameplay_region: str) -> tuple[int, int]:
    if gameplay_region == "bottom-half":
        return OCR_GAME_W, OCR_GAME_H
    if gameplay_region == "dmg-vertical-overlay":
        return OCR_OVERLAY_W, OCR_OVERLAY_H
    if gameplay_region == "landscape":
        return 1280,720
    if gameplay_region == "full":
        return OCR_FULL_W, OCR_FULL_H
    raise ValueError(f"Região de jogo inválida: {gameplay_region}")


def build_video_filter(interval: float, gameplay_region: str) -> str:
    width, height = ocr_frame_dimensions(gameplay_region)
    filters = [f"fps={1 / interval:.8f}"]
    if gameplay_region == "bottom-half":
        filters.append("crop=iw:ih/2:0:ih/2")
    elif gameplay_region == "dmg-vertical-overlay":
        # DMGhostPT 9:16 Aitum composition: isolate the framed gameplay
        # viewport and exclude the upper webcam/logo panel and outer artwork.
        filters.append("crop=trunc(iw*0.91/2)*2:trunc(ih*0.495/2)*2:trunc(iw*0.045/2)*2:trunc(ih*0.398/2)*2")
    filters.extend([
        f"scale={width}:{height}:force_original_aspect_ratio=decrease",
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black",
        "setsar=1",
    ])
    return ",".join(filters)


def select_qwen_frames(frames: list[Frame], interval: float, qwen_every: float) -> list[Frame]:
    step = round(qwen_every / interval)
    if step < 1 or not math.isclose(step * interval, qwen_every, rel_tol=0, abs_tol=1e-6):
        raise ValueError("--qwen-every-seconds tem de ser múltiplo de --interval.")
    return frames[::step]


def select_ocr_anchor_frames(
    frames: list[Frame], detections: list[dict[str, Any]], count: int = 4,
) -> list[Frame]:
    """Prioritise visual samples around accepted HUD events detected by local OCR."""
    by_id = {frame.id: frame for frame in frames}
    selected: dict[str, Frame] = {}
    for detection in detections:
        if detection.get("accepted") is not True:
            continue
        anchor = by_id.get(str(detection.get("frame_id", "")))
        if anchor is None:
            continue
        for frame in select_anchor_frames(frames, anchor.seconds, count=count):
            selected[frame.id] = frame
    return sorted(selected.values(), key=lambda frame: frame.seconds)


def build_hud_picks(
    frames: list[Frame], source: Path, duration: float, before: float, after: float,
    audio: bool, minimum: int = 3,
) -> tuple[list[Pick], list[dict[str, Any]]]:
    picks: list[Pick] = []
    detections: list[dict[str, Any]] = []
    for frame in frames:
        signals = detect_hud_signals(frame.ocr_text)
        if not signals:
            continue
        best_signal = max(
            signals,
            key=lambda signal: (CATEGORIES[HUD_CATEGORY[signal]], HUD_SCORE[signal]),
        )
        category = HUD_CATEGORY[best_signal]
        start = max(0.0, frame.seconds - before)
        end = min(duration, frame.seconds + after)
        if end - start < 2:
            continue
        visible_text = " ".join(frame.ocr_text.split())[:240]
        kill_count = detected_kill_count(frame.ocr_text)
        score = HUD_SCORE[best_signal]
        if best_signal == "ordinal_kill" and kill_count is not None and kill_count >= 3:
            score = 5
        # A down alone is not a highlight and must not enter the final montage.
        accepted = score >= minimum and category != "enemy_downed"
        detections.append({
            "frame_id": frame.id, "time_seconds": frame.seconds,
            "signals": signals, "text": visible_text, "score": score,
            "category": category, "kill_count": kill_count,
            "accepted": accepted,
            "suppression_reason": "downed_without_kill_confirmation" if category == "enemy_downed" else None,
        })
        if not accepted:
            continue
        picks.append(Pick(
            source, frame.id, frame.seconds, category, score,
            "Sinal de evento reconhecido no HUD pelo Windows OCR local.",
            visible_text, round(start, 3), round(end, 3), audio,
        ))
    return picks, detections


def run(command: list[str], timeout: int = 600, log: Path | None = None) -> str:
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=timeout,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    output = (result.stdout or "") + (result.stderr or "")
    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(output, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"Falhou ({result.returncode}): {command[0]}\n{output[-4000:]}")
    return result.stdout or ""

def tools() -> tuple[str, str]:
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise FileNotFoundError("FFmpeg e FFprobe têm de estar no PATH.")
    return ffmpeg, ffprobe

def probe(ffprobe: str, path: Path) -> dict[str, Any]:
    raw = run([ffprobe, "-v", "error", "-show_entries",
               "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate",
               "-of", "json", str(path)], 60)
    data = json.loads(raw)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(data.get("format", {}).get("duration", 0))
    if not video or not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"Vídeo ou duração inválida: {path.name}")
    return {"duration": duration, "size_bytes": int(data.get("format", {}).get("size", path.stat().st_size)),
            "video": video, "audio": audio}

def check_model(model: str, timeout: int) -> str:
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=5), trust_env=False) as client:
        response = client.get(OLLAMA + "/api/tags")
        response.raise_for_status()
        installed = [x.get("name") for x in response.json().get("models", [])]
        exact = next((x for x in installed if x == model), None)
        if exact is None:
            exact = next((x for x in installed if str(x).startswith(model + ":")), None)
        if not exact:
            raise RuntimeError(f"Modelo local {model} não encontrado. Não serão descarregados modelos.")
        details = client.post(OLLAMA + "/api/show", json={"model": exact})
        details.raise_for_status()
        if "vision" not in details.json().get("capabilities", []):
            raise RuntimeError(f"O modelo {exact} não declara capacidade de visão.")
    return str(exact)

def extract(
    ffmpeg: str, source: Path, duration: float, interval: float, folder: Path,
    gameplay_region: str,
) -> list[Frame]:
    folder.mkdir(parents=True, exist_ok=False)
    vf = build_video_filter(interval, gameplay_region)
    pattern = folder / "frame_%05d.jpg"
    run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(source),
         "-vf", vf, "-q:v", "3", "-frames:v", str(max(1, math.ceil(duration / interval))),
         str(pattern)], 600, folder.parent / "extract.log")
    frames = []
    for i, path in enumerate(sorted(folder.glob("frame_*.jpg"))):
        frames.append(Frame(f"F{i + 1:04d}", round(min(i * interval, duration - 0.05), 3), path))
    if not frames:
        raise RuntimeError(f"Não foram extraídos fotogramas de {source.name}")
    return frames


def make_sheets(
    frames: list[Frame], folder: Path, gameplay_region: str,
) -> list[tuple[Path, list[Frame]]]:
    folder.mkdir(parents=True, exist_ok=False)
    width, height = frame_dimensions(gameplay_region)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 18)
    except OSError:
        font = ImageFont.load_default()
    output = []
    for n, offset in enumerate(range(0, len(frames), PER_SHEET), 1):
        group = frames[offset:offset + PER_SHEET]
        sheet = Image.new("RGB", (COLS * width, ROWS * (height + LABEL)), "#101722")
        draw = ImageDraw.Draw(sheet)
        for i, frame in enumerate(group):
            x, y = (i % COLS) * width, (i // COLS) * (height + LABEL)
            with Image.open(frame.path) as image:
                thumb = image.convert("RGB").resize(
                    (width, height), Image.Resampling.LANCZOS
                )
                sheet.paste(thumb, (x, y + LABEL))
            draw.rectangle((x, y, x + width - 1, y + LABEL - 1), fill="#26364B")
            draw.text((x + 8, y + 7), f"{frame.id}   {frame.seconds:05.1f}s", font=font, fill="white")
        path = folder / f"contact_{n:03d}.jpg"
        sheet.save(path, "JPEG", quality=90, optimize=True)
        output.append((path, group))
    return output

def compact_retry_schema() -> dict[str, Any]:
    """A smaller output contract used only when Qwen truncates its first reply."""
    schema = json.loads(json.dumps(SCHEMA))
    highlights = schema["properties"]["highlights"]
    highlights["maxItems"] = 2
    properties = highlights["items"]["properties"]
    properties["reason"]["maxLength"] = 100
    properties["visible_evidence"]["maxLength"] = 100
    return schema


def ask_qwen(
    model: str, sheet: Path, frames: list[Frame], timeout: int,
    single_frame: bool = False,
) -> dict[str, Any]:
    mapping = "\n".join(
        f"{f.id} = {f.seconds:.3f}s | OCR local: {' '.join(f.ocr_text.split())[:180] or '(sem texto)'}"
        for f in frames
    )
    if single_frame:
        prompt = (
            "És um analista de HUD de Call of Duty Warzone. A imagem contém um único "
            "fotograma de gameplay, sem montagem. Inspecciona a imagem inteira e verifica "
            "se existe uma medalha/notificação HUD explícita de ELIMINATION, DOUBLE KILL, "
            "TRIPLE KILL ou SQUAD WIPE. O texto OCR é uma pista para localizar a notificação, "
            "mas confirma visualmente que o texto está numa medalha/notificação do jogo e "
            "não num menu, scoreboard ou legenda. Uma medalha HUD real é válida mesmo durante "
            "a contagem decrescente ou preparação, antes do início oficial da partida. "
            "Se a notificação estiver visível, devolve este frame_id exacto, a categoria "
            "correspondente e score 4 (5 para TRIPLE KILL ou SQUAD WIPE), descrevendo "
            "brevemente a evidência. Se não estiver visível, devolve lista vazia. "
            "Responde apenas com o JSON exigido."
        )
    else:
        prompt = PROMPT
    prompt += "\n\nMAPA E OCR LOCAL:\n" + mapping
    image_b64 = base64.b64encode(sheet.read_bytes()).decode("ascii")
    attempts = [
        (SCHEMA, prompt, 600),
        (
            compact_retry_schema(),
            prompt + "\n\nREPETIÇÃO: devolve no máximo 2 momentos. Usa frases muito curtas, "
                    "até 12 palavras em reason e visible_evidence. Não acrescentes explicações.",
            900,
        ),
    ]
    last_error = "Resposta Qwen inválida."
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=5), trust_env=False) as client:
        for index, (schema, attempt_prompt, max_tokens) in enumerate(attempts):
            payload = {
                "model": model, "stream": False, "format": schema, "keep_alive": "5m",
                "options": {"temperature": 0, "num_ctx": 4096, "num_predict": max_tokens},
                "messages": [{
                    "role": "user", "content": attempt_prompt, "images": [image_b64],
                }],
            }
            response = client.post(OLLAMA + "/api/chat", json=payload)
            if not response.is_success:
                try:
                    detail = response.json().get("error", response.text)
                except ValueError:
                    detail = response.text
                raise RuntimeError(
                    f"Ollama HTTP {response.status_code}: {str(detail)[:2000]}"
                )
            raw = response.json()
            content = raw.get("message", {}).get("content")
            try:
                if raw.get("done_reason") == "length":
                    raise ValueError("Resposta Qwen truncada por limite de tokens.")
                data = json.loads(content) if isinstance(content, str) else None
                if (
                    not isinstance(data, dict) or set(data) != {"highlights"}
                    or not isinstance(data["highlights"], list)
                ):
                    raise ValueError("JSON Qwen inválido.")
                return data
            except (ValueError, json.JSONDecodeError) as exc:
                last_error = str(exc)
                if index + 1 < len(attempts):
                    print(
                        "[QWEN] Resposta incompleta; a repetir com saída compacta "
                        "e limite de 900 tokens.",
                        flush=True,
                    )
    raise RuntimeError(f"Qwen falhou após 2 tentativas: {last_error}")

CONFIRMED_KILL_EVIDENCE = re.compile(
    r"\b(?:ELIMINATION|ELIMINATED|ENEMY\s+KILLED|DOUBLE\s+KILL|TRIPLE\s+KILL|"
    r"\d{1,3}\s*(?:ST|ND|RD|TH)\s*[:.,;|]?\s*KILL|SQUAD\s+WIPE)\b",
    re.IGNORECASE,
)
DOWNED_EVIDENCE = re.compile(r"\bENEMY\s+DOWN(?:ED)?\b", re.IGNORECASE)


def validate(data: dict[str, Any], frames: list[Frame], source: Path, duration: float,
             before: float, after: float, minimum: int, audio: bool) -> list[Pick]:
    lookup = {f.id: f for f in frames}
    result, seen = [], set()
    for item in data["highlights"]:
        if not isinstance(item, dict):
            continue
        fid, category, score = item.get("frame_id"), item.get("category"), item.get("score")
        reason, evidence = item.get("reason"), item.get("visible_evidence")
        if not isinstance(fid, str) or fid not in lookup or fid in seen:
            continue
        if not isinstance(category, str) or category not in CATEGORIES or category == "unknown":
            continue
        if type(score) is not int or score < minimum or score > 5:
            continue
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 240:
            continue
        if not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 240:
            continue
        # Derrubes isolados são registados no OCR, mas não entram na montagem.
        if category == "enemy_downed":
            continue
        frame_text = lookup[fid].ocr_text or ""
        combined_evidence = " ".join((frame_text, reason, evidence))
        if (
            category == "victory"
            and MISSION_COMPLETE.search(combined_evidence)
            and not re.search(r"\bVICTORY\b|\bWARZONE\s+WIN\b", frame_text, re.IGNORECASE)
        ):
            continue
        seen.add(fid)
        f = lookup[fid]
        start, end = max(0.0, f.seconds - before), min(duration, f.seconds + after)
        if end - start >= 2:
            result.append(Pick(source, fid, f.seconds, category, score, reason.strip(),
                               evidence.strip(), round(start, 3), round(end, 3), audio))
    return result

def parse_event_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone().replace(tzinfo=None)
        return parsed
    except ValueError:
        return None


def parse_backtrack_time(path: Path) -> datetime | None:
    match = re.search(
        r"Backtrack\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}-\d{2}-\d{2})",
        path.name, re.IGNORECASE,
    )
    if not match:
        return None
    try:
        return datetime.strptime(
            f"{match.group(1)} {match.group(2)}", "%Y-%m-%d %H-%M-%S"
        )
    except ValueError:
        return None


def load_event_groups(events_jsonl: Path) -> list[dict[str, Any]]:
    """Read only Aitum save-request records and use each batch's latest event time."""
    groups: list[dict[str, Any]] = []
    seen: set[tuple[tuple[str, ...], str]] = set()
    with events_jsonl.expanduser().open("r", encoding="utf-8-sig") as stream:
        for line in stream:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict) or record.get("clip_save_requested") is not True:
                continue
            details = record.get("event_details")
            details = details if isinstance(details, list) else []
            event_times = [
                parsed for detail in details if isinstance(detail, dict)
                if (parsed := parse_event_time(detail.get("observed_at"))) is not None
            ]
            if not event_times:
                observed = parse_event_time(record.get("observed_at"))
                if observed is not None:
                    event_times = [observed]
            if not event_times:
                continue
            ids = record.get("event_ids")
            if not isinstance(ids, list):
                ids = [record.get("event_id")] if record.get("event_id") else []
            event_ids = tuple(sorted(str(item) for item in ids if item))
            observed_at = max(event_times)
            key = (event_ids, observed_at.isoformat())
            if key in seen:
                continue
            seen.add(key)
            category = str(record.get("category") or "")
            is_kill_clip = category in {
                "elimination", "double_kill", "triple_kill",
                "quad_kill", "multi_kill",
            }
            groups.append({
                "event_ids": list(event_ids),
                "observed_at": observed_at.isoformat(),
                "event_time": observed_at,
                "category": category,
                # V6 kill sequences close after >5s of quiet; older generic
                # batches still use the previously measured ~14s file offset.
                "expected_delay_seconds": 8.0 if is_kill_clip else 14.0,
            })
    return groups


def match_backtracks_to_events(
    files: list[Path], events_jsonl: Path | None,
    minimum_delay: float = 5.0, maximum_delay: float = 25.0,
    expected_delay: float = 14.0,
) -> dict[str, dict[str, Any]]:
    """One-to-one timestamp association; refuses outliers instead of guessing."""
    if events_jsonl is None or not events_jsonl.is_file():
        return {}
    groups = load_event_groups(events_jsonl)
    candidates: list[tuple[float, float, str, int, float]] = []
    for path in files:
        file_time = parse_backtrack_time(path)
        if file_time is None:
            continue
        for index, group in enumerate(groups):
            delay = (file_time - group["event_time"]).total_seconds()
            target_delay = float(group.get("expected_delay_seconds", expected_delay))
            if minimum_delay <= delay <= maximum_delay:
                candidates.append((
                    abs(delay - target_delay), delay, path.name, index, target_delay
                ))
    candidates.sort()
    matched_files: set[str] = set()
    matched_groups: set[int] = set()
    result: dict[str, dict[str, Any]] = {}
    for deviation, delay, filename, index, target_delay in candidates:
        if filename in matched_files or index in matched_groups:
            continue
        group = groups[index]
        confidence = max(0.0, min(1.0, 1.0 - deviation / max(target_delay, 1.0)))
        if confidence < 0.55:
            continue
        result[filename] = {
            "event_ids": group["event_ids"],
            "observed_at": group["observed_at"],
            "delay_seconds": round(delay, 3),
            "expected_delay_seconds": round(target_delay, 3),
            "category": group.get("category", ""),
            "confidence": round(confidence, 3),
        }
        matched_files.add(filename)
        matched_groups.add(index)
    return result


def select_anchor_frames(
    frames: list[Frame], anchor_seconds: float, count: int = 4,
) -> list[Frame]:
    """Select four distinct samples spanning the event instead of scanning the full MP4."""
    if not frames:
        return []
    count = max(1, min(int(count), len(frames), 4))
    # Always include the frame nearest the event itself, then sample around it.
    offsets = [0.0, -1.0, 1.0, -2.0]
    targets = [anchor_seconds + offsets[i] for i in range(count)]
    chosen: list[Frame] = []
    used: set[str] = set()
    for target in targets:
        frame = min(
            (item for item in frames if item.id not in used),
            key=lambda item: abs(item.seconds - target),
        )
        chosen.append(frame)
        used.add(frame.id)
    return sorted(chosen, key=lambda item: item.seconds)


def merge_overlaps(items: list[Pick]) -> list[Pick]:
    grouped: dict[Path, list[Pick]] = {}
    for item in items:
        grouped.setdefault(item.source, []).append(item)
    merged = []
    for source, picks in grouped.items():
        picks.sort(key=lambda x: x.start)
        current = None
        for item in picks:
            if current is None:
                current = item
            elif item.start <= current.end + 1:
                current.end = max(current.end, item.end)
                if (CATEGORIES[item.category], item.score) > (CATEGORIES[current.category], current.score):
                    current.category, current.score = item.category, item.score
                if item.reason not in current.reason:
                    current.reason += " / " + item.reason
                if item.evidence not in current.evidence:
                    current.evidence += " / " + item.evidence
            else:
                merged.append(current)
                current = item
        if current is not None:
            merged.append(current)
    return merged

def make_montage(ffmpeg: str, picks: list[Pick], output: Path, log: Path) -> None:
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    for pick in picks:
        command += ["-i", str(pick.source)]
    filters, streams = [], []
    for i, pick in enumerate(picks):
        start, end = pick.start, pick.end
        filters.append(f"[{i}:v:0]trim=start={start}:end={end},setpts=PTS-STARTPTS,"
                       f"scale=1080:1920:force_original_aspect_ratio=decrease,"
                       f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=60[v{i}]")
        if pick.audio:
            filters.append(f"[{i}:a:0]atrim=start={start}:end={end},asetpts=PTS-STARTPTS,"
                           f"aresample=48000[a{i}]")
        else:
            filters.append(f"anullsrc=channel_layout=stereo:sample_rate=48000,"
                           f"atrim=duration={end-start},asetpts=PTS-STARTPTS[a{i}]")
        streams += [f"[v{i}]", f"[a{i}]"]
    filters.append("".join(streams) + f"concat=n={len(picks)}:v=1:a=1[outv][outa]")
    command += ["-filter_complex", ";".join(filters), "-map", "[outv]", "-map", "[outa]",
                "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                "-pix_fmt", "yuv420p", "-r", "60", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", str(output)]
    run(command, 3600, log)

def clip_output_name(index: int, pick: Pick) -> str:
    category = re.sub(r"[^A-Za-z0-9_-]+", "_", pick.category).strip("_") or "highlight"
    seconds = max(0, int(round(pick.seconds)))
    return f"{index:02d}_{category}_{seconds:06d}s.mp4"


def make_individual_clips(
    ffmpeg: str, picks: list[Pick], output_dir: Path, log_dir: Path,
) -> list[str]:
    """Render one self-contained vertical MP4 per approved highlight."""
    output_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[str] = []
    for index, pick in enumerate(picks, 1):
        output = output_dir / clip_output_name(index, pick)
        duration = max(2.0, pick.end - pick.start)
        command = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-ss", f"{pick.start:.3f}", "-i", str(pick.source),
            "-t", f"{duration:.3f}", "-map", "0:v:0", "-map", "0:a:0?",
            "-vf",
            "scale=1080:1920:force_original_aspect_ratio=decrease,"
            "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1",
            "-r", "60", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(output),
        ]
        run(command, 1800, log_dir / f"clip-{index:03d}.log")
        outputs.append(str(output))
        print(f"[CLIP CRIADO] {output}", flush=True)
    return outputs


def allocate_recording_folder(source: Path, output_root: Path) -> tuple[Path, bool]:
    """Return the persistent destination for one source recording.

    Aitum Backtracks are grouped by their recording date. Full recordings get
    a unique sequential Jogo folder and an untouched Original copy.
    """
    if source.name.casefold().startswith("backtrack"):
        recorded_at = parse_backtrack_time(source)
        if recorded_at is None:
            recorded_at = datetime.fromtimestamp(source.stat().st_mtime)
        destination = output_root / "Backtrack" / recorded_at.strftime("%Y-%m-%d")
        destination.mkdir(parents=True, exist_ok=True)
        return destination, True

    games_root = output_root / "Jogos"
    games_root.mkdir(parents=True, exist_ok=True)
    numbers = []
    for child in games_root.iterdir():
        if child.is_dir() and child.name.startswith("Jogo "):
            suffix = child.name[5:]
            if suffix.isdigit():
                numbers.append(int(suffix))
    number = max(numbers, default=0) + 1
    while True:
        game_dir = games_root / f"Jogo {number}"
        try:
            game_dir.mkdir()
            break
        except FileExistsError:
            number += 1
    original = game_dir / f"Original{source.suffix.lower()}"
    shutil.copy2(source, original)
    (game_dir / "Clips").mkdir()
    return game_dir / "Clips", False


def serialize(p: Pick) -> dict[str, Any]:
    return {"source": str(p.source), "frame_id": p.frame_id, "time_seconds": p.seconds,
            "category": p.category, "score": p.score, "reason": p.reason,
            "visible_evidence": p.evidence, "start_seconds": p.start,
            "end_seconds": p.end, "has_audio": p.audio}

def analyze(
    input_dir: Path, output_dir: Path, model: str, interval: float, before: float,
    after: float, minimum: int, maximum: int, timeout: int,
    names: list[str] | None = None, qwen_every: float = 2.0,
    gameplay_region: str = "bottom-half", events_jsonl: Path | None = None,
    input_videos: list[Path] | None = None, individual_clips: bool = False,
    create_montage: bool = True,
) -> dict[str, Any]:
    ffmpeg, ffprobe = tools()
    model = check_model(model, timeout)
    input_dir = input_dir.expanduser().resolve(strict=True)
    output_dir = output_dir.expanduser().resolve()
    if not input_dir.is_dir():
        raise NotADirectoryError(input_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    if events_jsonl is not None:
        events_jsonl = events_jsonl.expanduser().resolve(strict=True)
        if not events_jsonl.is_file():
            raise FileNotFoundError(f"events.jsonl não é um ficheiro: {events_jsonl}")
    if input_videos:
        files = []
        allowed_extensions = {".mp4", ".mkv", ".mov", ".m4v", ".ts", ".avi"}
        for item in input_videos:
            source = item.expanduser().resolve(strict=True)
            if not source.is_file() or source.suffix.lower() not in allowed_extensions:
                raise ValueError(f"Vídeo de entrada não suportado: {source}")
            files.append(source)
        files = sorted(files, key=lambda p: (p.stat().st_mtime_ns, p.name.lower()))
    else:
        files = sorted(
            input_dir.glob("Backtrack*.mp4"),
            key=lambda p: (p.stat().st_mtime_ns, p.name.lower()),
        )
    if names:
        wanted = {x.casefold() for x in names}
        files = [p for p in files if p.name.casefold() in wanted]
    if not files:
        expected = "os vídeos indicados" if input_videos else "Backtrack*.mp4"
        raise FileNotFoundError(f"Não encontrei {expected} em {input_dir}")
    select_qwen_frames([Frame("F0001", 0.0, Path("sample.jpg"))], interval, qwen_every)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = output_dir / f"analysis-{stamp}"
    run_dir.mkdir()
    event_matches = match_backtracks_to_events(files, events_jsonl) if events_jsonl else {}
    all_picks: list[Pick] = []
    video_reports: list[dict[str, Any]] = []
    ocr = WindowsOCR(timeout=min(timeout, 60))
    try:
        for number, source in enumerate(files, 1):
            stat = source.stat()
            signature = (stat.st_size, stat.st_mtime_ns)
            metadata = probe(ffprobe, source)
            video_dir = run_dir / f"video-{number:03d}"
            video_dir.mkdir()
            frames = extract(
                ffmpeg, source, metadata["duration"], interval,
                video_dir / "frames", gameplay_region,
            )
            anchor = event_matches.get(source.name)
            anchor_report: dict[str, Any] = {"matched": False}
            if anchor:
                anchor_seconds = max(0.0, min(metadata["duration"] - 0.05,
                                              metadata["duration"] - anchor["delay_seconds"]))
                frames = select_anchor_frames(frames, anchor_seconds, count=4)
                anchor_report = {
                    "matched": True, **anchor,
                    "anchor_seconds": round(anchor_seconds, 3),
                    "frames_sent_to_qwen": [frame.id for frame in frames],
                }
            print(
                f"[{number}/{len(files)}] {source.name}: {metadata['duration']:.1f}s, "
                f"{len(frames)} amostras OCR",
                flush=True,
            )
            for frame in frames:
                frame.ocr_text = ocr.recognize(frame.path)
            hud_picks, detections = build_hud_picks(
                frames, source, metadata["duration"], before, after,
                bool(metadata["audio"]), minimum,
            )
            gameplay_frames = [
                frame for frame in frames
                if not is_menu_or_map_screen(frame.ocr_text)
            ]
            ocr_anchor_frames = []
            if anchor:
                # Preserve timestamp-aligned Backtrack sampling.
                qwen_frames = frames
            else:
                periodic_frames = select_qwen_frames(
                    gameplay_frames, interval, qwen_every
                )
                # OCR-confirmed HUD events are short-lived. Add frames around
                # each accepted event so fixed-interval sampling cannot skip it.
                ocr_anchor_frames = select_ocr_anchor_frames(
                    gameplay_frames, detections, count=4
                )
                combined = {frame.id: frame for frame in periodic_frames}
                combined.update({frame.id: frame for frame in ocr_anchor_frames})
                qwen_frames = sorted(
                    combined.values(), key=lambda frame: frame.seconds
                )
            sheets = make_sheets(qwen_frames, video_dir / "sheets", gameplay_region)
            picks = list(hud_picks)
            sheet_reports = []
            print(
                f"  Windows OCR: {len(detections)} fotograma(s) com sinais HUD; "
                f"Qwen: {len(qwen_frames)} amostras em {len(sheets)} folhas",
                flush=True,
            )
            for n, (sheet, group) in enumerate(sheets, 1):
                sheet_error = None
                try:
                    data = ask_qwen(model, sheet, group, timeout)
                    found = validate(
                        data, group, source, metadata["duration"], before, after,
                        minimum, bool(metadata["audio"]),
                    )
                except Exception as exc:
                    # One malformed/truncated response must not abort the
                    # remaining sheets or any of the other Backtrack files.
                    data = {"highlights": []}
                    found = []
                    sheet_error = f"{type(exc).__name__}: {str(exc)[:500]}"
                picks.extend(found)
                sheet_report = {
                    "sheet": sheet.name,
                    "frame_ids": [f.id for f in group],
                    "ocr_text": {
                        f.id: " ".join(f.ocr_text.split())[:240]
                        for f in group if f.ocr_text.strip()
                    },
                    "response": data,
                    "accepted": [p.frame_id for p in found],
                }
                if sheet_error:
                    sheet_report["error"] = sheet_error
                    print(
                        f"  Qwen {n}/{len(sheets)}: FALHOU nesta folha; "
                        f"vou continuar. {sheet_error}",
                        flush=True,
                    )
                else:
                    print(f"  Qwen {n}/{len(sheets)}: {len(found)} candidato(s)", flush=True)
                sheet_reports.append(sheet_report)
            # Re-check OCR-confirmed HUD moments using the original gameplay
            # frame at full crop resolution, not a 2x2 contact-sheet thumbnail.
            anchor_reports = []
            for frame in ocr_anchor_frames:
                try:
                    data = ask_qwen(model, frame.path, [frame], timeout, single_frame=True)
                    found = validate(
                        data, [frame], source, metadata["duration"], before, after,
                        minimum, bool(metadata["audio"]),
                    )
                    picks.extend(found)
                    anchor_reports.append({
                        "frame_id": frame.id, "time_seconds": frame.seconds,
                        "response": data, "accepted": [p.frame_id for p in found],
                    })
                    print(
                        f"  Qwen HUD {frame.id} ({frame.seconds:.1f}s): "
                        f"{len(found)} candidato(s)", flush=True,
                    )
                except Exception as exc:
                    anchor_reports.append({
                        "frame_id": frame.id, "time_seconds": frame.seconds,
                        "error": f"{type(exc).__name__}: {str(exc)[:500]}",
                    })
            final_stat = source.stat()
            if (final_stat.st_size, final_stat.st_mtime_ns) != signature:
                raise RuntimeError(f"O ficheiro mudou durante a análise; ignorado: {source.name}")
            picks = merge_overlaps(picks)
            all_picks.extend(picks)
            ocr_samples = [
                {
                    "frame_id": frame.id,
                    "time_seconds": frame.seconds,
                    "text": " ".join(frame.ocr_text.split())[:400],
                    "signals": detect_hud_signals(frame.ocr_text),
                }
                for frame in frames
            ]
            video_reports.append({
                "file": str(source), "metadata": metadata,
                "samples": len(frames), "qwen_samples": len(qwen_frames),
                "ocr_engine": ocr.language,
                "event_anchor": anchor_report,
                "ocr_samples": ocr_samples,
                "ocr_detections": detections,
                "sheets": sheet_reports,
                "ocr_anchor_checks": anchor_reports,
                "merged_candidates": [serialize(p) for p in picks],
            })
    finally:
        ocr.close()
    ranked = sorted(all_picks, key=lambda p: (CATEGORIES[p.category], p.score), reverse=True)
    chosen = sorted(ranked[:maximum], key=lambda p: (p.source.name.lower(), p.start))
    montage = None
    if chosen and create_montage:
        montage_path = output_dir / f"DMGhostPT_Highlights_{stamp}.mp4"
        make_montage(ffmpeg, chosen, montage_path, run_dir / "montage.log")
        montage = str(montage_path)
    individual_output: list[str] = []
    recording_destinations: dict[str, str] = {}
    if individual_clips:
        destinations: dict[Path, Path] = {}
        for source in files:
            destination, is_backtrack = allocate_recording_folder(source, output_dir)
            destinations[source] = destination
            recording_destinations[str(source)] = str(destination.parent if not is_backtrack else destination)
        for source in files:
            source_picks = [pick for pick in chosen if pick.source == source]
            if source_picks:
                destination = destinations[source]
                log_dir = run_dir / "clip-logs" / source.stem
                individual_output.extend(
                    make_individual_clips(ffmpeg, source_picks, destination, log_dir)
                )
    report_path = run_dir / "report.json"
    qwen_failed_sheets = sum(
        1 for video in video_reports
        for sheet in video["sheets"] if "error" in sheet
    )
    report = {
        "schema_version": 2,
        "created_at": datetime.now().astimezone().isoformat(),
        "model": model, "ollama": OLLAMA,
        "ocr_engine": "Windows OCR (local)",
        "policy": "Windows OCR e Ollama locais; sem cloud/fallback/downloads; originais só de leitura.",
        "input_dir": str(input_dir), "output_dir": str(output_dir),
        "events_jsonl": str(events_jsonl.expanduser().resolve()) if events_jsonl else None,
        "settings": {
            "interval_seconds": interval, "qwen_interval_seconds": qwen_every,
            "gameplay_region": gameplay_region,
            "before_seconds": before, "after_seconds": after,
            "minimum_score": minimum, "maximum_highlights": maximum,
        },
        "videos": video_reports,
        "qwen_failed_sheets": qwen_failed_sheets,
        "selected_highlights": [serialize(p) for p in chosen],
        "individual_clips": individual_output,
        "recording_destinations": recording_destinations,
        "montage": montage, "report": str(report_path),
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analisa Backtracks ou gravações completas do Aitum com Windows OCR e Qwen local."
    )
    parser.add_argument("--input-dir", type=Path, default=Path(r"D:\OBS"))
    parser.add_argument("--output-dir", type=Path, default=Path(r"D:\OBS\DMGhostHighlights"))
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--interval", type=float, default=1.0,
                        help="Intervalo de análise Windows OCR (segundos).")
    parser.add_argument("--qwen-every-seconds", type=float, default=2.0,
                        help="Envia ao Qwen uma amostra a cada N segundos.")
    parser.add_argument("--gameplay-region", choices=("bottom-half", "dmg-vertical-overlay", "full"), default="bottom-half",
                        help="Região a analisar: metade inferior, viewport do overlay DMGhostPT 9:16 ou fotograma completo.")
    parser.add_argument("--before", type=float, default=DEFAULT_BEFORE_SECONDS)
    parser.add_argument("--after", type=float, default=DEFAULT_AFTER_SECONDS,
                        help="Segundos adicionais depois do último evento (predefinição: 4).")
    parser.add_argument("--minimum-score", type=int, default=3, choices=(3, 4, 5))
    parser.add_argument("--maximum-highlights", type=int, default=10)
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument("--file", action="append")
    parser.add_argument(
        "--input-video", type=Path, action="append",
        help="Vídeo(s) exacto(s) a analisar; aceita MKV/MP4/MOV/AVI/TS.",
    )
    parser.add_argument(
        "--individual-clips", action="store_true",
        help="Cria um ficheiro MP4 vertical separado para cada highlight aprovado.",
    )
    parser.add_argument(
        "--no-montage", action="store_true",
        help="Não cria a montagem compilada; útil para processar partidas completas.",
    )
    parser.add_argument(
        "--events-jsonl", type=Path,
        help="events.jsonl da sessão Observer correspondente; centra cada Backtrack no evento que o originou."
    )
    args = parser.parse_args()
    if not 0.5 <= args.interval <= 5 or args.before < 0 or args.after < 0 or args.before + args.after < 2:
        parser.error("Intervalo OCR 0.5–5s; before/after não negativos e total >=2s.")
    if not 1 <= args.qwen_every_seconds <= 120:
        parser.error("--qwen-every-seconds tem de estar entre 1 e 120.")
    try:
        select_qwen_frames([Frame("F0001", 0.0, Path("sample.jpg"))],
                           args.interval, args.qwen_every_seconds)
    except ValueError as exc:
        parser.error(str(exc))
    if not 1 <= args.maximum_highlights <= 100:
        parser.error("--maximum-highlights tem de estar entre 1 e 100.")
    try:
        report = analyze(
            args.input_dir, args.output_dir, args.model, args.interval,
            args.before, args.after, args.minimum_score, args.maximum_highlights,
            args.timeout, args.file, args.qwen_every_seconds, args.gameplay_region,
            args.events_jsonl, args.input_video,
            args.individual_clips, not args.no_montage,
        )
        print(json.dumps({
            "model": report["model"], "ocr_engine": report["ocr_engine"],
            "videos": len(report["videos"]),
            "highlights": len(report["selected_highlights"]),
            "qwen_failed_sheets": report["qwen_failed_sheets"],
            "individual_clips": len(report.get("individual_clips", [])),
            "montage": report["montage"], "report": report["report"],
        }, ensure_ascii=False, indent=2))
        if report.get("individual_clips"):
            print(f"Clips individuais criados: {len(report['individual_clips'])}")
        if report["montage"]:
            print(f"Montagem criada: {report['montage']}")
        if not report["selected_highlights"]:
            print("Análise concluída: não foram encontrados momentos aprovados; não foi criado MP4.")
        elif not report.get("individual_clips") and not report["montage"]:
            print("Análise concluída; não foi pedida a renderização de clips ou montagem.")
        return 0
    except Exception as exc:
        print(f"ERRO: {exc}", file=sys.stderr, flush=True)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())

