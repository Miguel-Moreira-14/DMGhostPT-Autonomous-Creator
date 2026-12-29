from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from obs_ws import ObsWebSocket, ObsWebSocketError
from match_lifecycle import MatchLifecycleDetector
from kill_sequences import (
    KillSequenceTracker,
    has_individual_kill_signal,
    is_individual_elimination,
    is_sequence_modifier,
)
from match_recording import (
    build_match_analyzer_command,
    discover_aitum_recording_directory,
    read_aitum_backtrack_auto_start,
    run_match_analyzer,
    snapshot_video_files,
    wait_for_new_recordings,
)


HERE = Path(__file__).resolve().parent
OCR_WORKER = HERE.parent / "windows_ocr_worker.ps1"
DEFAULT_CONFIG_PATH = (
    Path(os.environ.get("APPDATA", str(Path.home())))
    / "DMGhostClipperObserver"
    / "config.json"
)
OLLAMA_URL = "http://127.0.0.1:11434"
KILL_SEQUENCE_GAP_SECONDS = 10.0
ORDINAL_KILL_PATTERN = re.compile(
    r"\b(\d{1,3})\s*(?:ST|ND|RD|TH)\s*[:.,;|]?\s*KILL\b",
    re.IGNORECASE,
)

EVENT_PATTERNS = {
    "enemy_killed": re.compile(r"\bENEMY\s+KILLED\b", re.IGNORECASE),
    # "ELIMINATED" also appears in scoreboard/legend UI; only the event noun is a HUD trigger.
    "elimination": re.compile(r"\bELIMINATION\b", re.IGNORECASE),
    "double_kill": re.compile(r"\bDOUBLE\s+KILL\b", re.IGNORECASE),
    "triple_kill": re.compile(r"\bTRIPLE\s+KILL\b", re.IGNORECASE),
    "quad_kill": re.compile(r"\bQUAD\s+KILL\b", re.IGNORECASE),
    "multi_kill": re.compile(r"\b(?:PENTA|MULTI)\s+KILL\b", re.IGNORECASE),
    "fury_kill": re.compile(r"\bFURY\s+KILL\b", re.IGNORECASE),
    "squad_wipe": re.compile(r"\b(?:SQUAD|TEAM)\s+WIPE(?:D)?\b", re.IGNORECASE),
    "enemy_downed": re.compile(r"\bENEMY\s+DOWN(?:ED)?\b", re.IGNORECASE),
    "ordinal_kill": re.compile(r"\b\d{1,3}\s*(?:ST|ND|RD|TH)\s*[:.,;|]?\s*KILL\b", re.IGNORECASE),
    "one_shot_one_kill": re.compile(r"\bONE\s+SHOT\s*[,;:]?\s*ONE\s+KILL\b", re.IGNORECASE),
    "headshot": re.compile(r"\bHEADSHOT\b", re.IGNORECASE),
    "victory": re.compile(r"\bVICTORY\b|\bWARZONE\s+WIN\b", re.IGNORECASE),
}

QWEN_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["save_clip", "ignore", "uncertain"]},
        "category": {
            "type": "string",
            "enum": [
                "enemy_downed", "elimination", "double_kill", "triple_kill",
        "quad_kill", "multi_kill",
                "quad_kill", "multi_kill",
                "squad_wipe", "headshot_elimination", "victory",
                "combat_highlight", "other_highlight", "unknown",
            ],
        },
        "event_summary": {"type": "string", "maxLength": 240},
        "visible_evidence": {
            "type": "array", "items": {"type": "string", "maxLength": 160},
            "maxItems": 6,
        },
        "uncertainty": {"type": "string", "maxLength": 300},
    },
    "required": [
        "decision", "category", "event_summary", "visible_evidence", "uncertainty"
    ],
    "additionalProperties": False,
}

QWEN_PROMPT = """És um revisor conservador de imagens de Call of Duty Warzone.
Recebes 1 a 3 imagens consecutivas e o texto que o OCR local conseguiu ler.
Decide apenas se este momento merece ser guardado como clip.
Regras obrigatórias:
- Inspeciona as imagens; o texto OCR é uma pista e pode estar errado.
- Não inventes texto, mortes, vítimas, nomes, contadores ou acontecimentos.
- ENEMY DOWN / ENEMY DOWNED significa apenas derrube, nunca eliminação confirmada; não aproves um clip apenas por um derrube.
- A única confirmação de eliminação individual é uma notificação ordinal do HUD: 1ST KILL, 2ND KILL, 3RD KILL, etc.
- Texto genérico como ELIMINATED, ENEMY KILLED, HEADSHOT ou ENEMY DOWNED nunca confirma uma kill.
- DOUBLE KILL, TRIPLE KILL, QUAD KILL, FURY KILL e MULTI/PENTA KILL são apenas modificadores/medalhas; nunca contam como eliminações individuais.
- Texto de SCOREBOARD, MATCH STATUS, GULAG TIMER, CIRCLE TIMER, LEGEND, SQUAD PING, mapa, placar ou menu não é uma notificação de kill, mesmo que contenha ELIMINATED ou nomes de jogadores.
- MOST WANTED COMPLETE, BOUNTY COMPLETE, CONTRACT COMPLETE, DAILY CHALLENGE e qualquer missão/desafio concluído nunca significam vitória da partida.
- VICTORY só é válido quando a imagem mostra claramente o ecrã/indicação de vitória da partida Warzone.
- XP, dano, Armor Break, loot ou tiros isolados não são, por si só, uma kill nem motivo suficiente para guardar um clip.
- Usa save_clip apenas quando existe evidência visual clara de um acontecimento interessante.
- Usa ignore quando as imagens contradizem o OCR ou mostram apenas menus, placares, mapas ou missões.
- Usa uncertain quando a imagem não permite decidir. Não transformes incerteza em confirmação.
- A categoria enemy_downed não pode ser apresentada como eliminação.
Responde exclusivamente no JSON exigido, em português de Portugal."""


def ollama_timeout_seconds(config: dict[str, Any]) -> float:
    """Bound a local vision request so shutdown cannot wait indefinitely."""
    try:
        requested = float(config.get("ollama", {}).get("timeout_seconds", 35))
    except (TypeError, ValueError):
        requested = 35.0
    if requested <= 0:
        requested = 35.0
    return min(max(requested, 5.0), 120.0)


def version_at_least(version: str, minimum: tuple[int, int, int]) -> bool:
    numbers = [int(item) for item in re.findall(r"\d+", version or "")]
    padded = (numbers + [0, 0, 0])[:3]
    return tuple(padded) >= minimum


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def emit_dashboard(event: str, payload: dict[str, Any]) -> None:
    """Emit one machine-readable line for the optional Tkinter dashboard."""
    print(
        f"[{event}] {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}",
        flush=True,
    )


def default_config() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "obs": {"url": "ws://127.0.0.1:4455", "source_name": ""},
        "aitum": {"canvas_width": 1080, "canvas_height": 1920},
        "ollama": {"url": OLLAMA_URL, "model": "qwen3-vl:4b-instruct", "timeout_seconds": 35},
        "capture": {
            "interval_seconds": 0.5,
            "image_width": 1600,
            "image_height": 900,
            "image_quality": 90,
        },
        "analysis": {
            "candidate_group_gap_seconds": 2.5,
            "clip_quiet_seconds": 10.0,
            "max_pending_qwen": 1,
            "num_ctx": 4096,
            "num_predict": 128,
            "qwen_max_images": 1,
            "qwen_image_max_width": 1280,
            "qwen_image_max_height": 720,
            "qwen_image_quality": 78,
        },
        "storage": {
            "directory": str(Path.home() / "Videos" / "DMGhostClipperObserver"),
        },
        "recording": {
            "directory": "",
            "analysis_interval_seconds": 1.0,
            "qwen_interval_seconds": 30.0,
            "before_seconds": 8.0,
            "after_seconds": 6.0,
            "maximum_highlights": 30,
            "file_wait_seconds": 30,
        },
    }


def load_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(
            f"Configuração não encontrada: {path}. Executa primeiro install.ps1 e configure.ps1."
        )
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or config.get("schema_version") != 1:
        raise ValueError("A configuração não tem schema_version 1.")
    for section in ("obs", "ollama", "capture", "analysis", "storage"):
        if not isinstance(config.get(section), dict):
            raise ValueError(f"Secção de configuração inválida: {section}.")
    config["analysis"].setdefault("clip_quiet_seconds", 10.0)
    quiet_seconds = float(config["analysis"]["clip_quiet_seconds"])
    if not (1.0 <= quiet_seconds <= 60.0):
        raise ValueError("analysis.clip_quiet_seconds tem de estar entre 1 e 60 segundos.")
    config["analysis"]["clip_quiet_seconds"] = quiet_seconds
    if "recording" not in config:
        config["recording"] = {}
    if not isinstance(config.get("recording"), dict):
        raise ValueError("Secção de configuração inválida: recording.")
    recording = config["recording"]
    recording.setdefault("directory", "")
    if not isinstance(recording["directory"], str):
        raise ValueError("recording.directory tem de ser texto.")
    recording.setdefault("analysis_interval_seconds", 1.0)
    recording.setdefault("qwen_interval_seconds", 30.0)
    recording.setdefault("before_seconds", 8.0)
    recording.setdefault("after_seconds", 6.0)
    recording.setdefault("maximum_highlights", 30)
    recording.setdefault("file_wait_seconds", 30)
    recording["analysis_interval_seconds"] = float(recording["analysis_interval_seconds"])
    recording["qwen_interval_seconds"] = float(recording["qwen_interval_seconds"])
    recording["before_seconds"] = float(recording["before_seconds"])
    recording["after_seconds"] = float(recording["after_seconds"])
    recording["maximum_highlights"] = int(recording["maximum_highlights"])
    recording["file_wait_seconds"] = int(recording["file_wait_seconds"])
    if not (0.5 <= recording["analysis_interval_seconds"] <= 5.0):
        raise ValueError("recording.analysis_interval_seconds tem de estar entre 0,5 e 5.")
    if not (1.0 <= recording["qwen_interval_seconds"] <= 120.0):
        raise ValueError("recording.qwen_interval_seconds tem de estar entre 1 e 120.")
    if recording["qwen_interval_seconds"] % recording["analysis_interval_seconds"] != 0:
        raise ValueError("recording.qwen_interval_seconds tem de ser múltiplo do intervalo OCR.")
    if recording["before_seconds"] < 0 or recording["after_seconds"] < 0:
        raise ValueError("recording.before_seconds/after_seconds não podem ser negativos.")
    if recording["before_seconds"] + recording["after_seconds"] < 2:
        raise ValueError("A janela do clip tem de ter pelo menos 2 segundos.")
    if not (1 <= recording["maximum_highlights"] <= 100):
        raise ValueError("recording.maximum_highlights tem de estar entre 1 e 100.")
    if not (5 <= recording["file_wait_seconds"] <= 180):
        raise ValueError("recording.file_wait_seconds tem de estar entre 5 e 180.")
    if "aitum" not in config:
        config["aitum"] = {"canvas_width": 1080, "canvas_height": 1920}
    if not isinstance(config.get("aitum"), dict):
        raise ValueError("Secção de configuração inválida: aitum.")
    config["aitum"].setdefault("canvas_width", 1080)
    config["aitum"].setdefault("canvas_height", 1920)
    aitum_width = int(config["aitum"]["canvas_width"])
    aitum_height = int(config["aitum"]["canvas_height"])
    if not (320 <= aitum_width <= 4096 and 240 <= aitum_height <= 4096):
        raise ValueError("Resolução da canvas Aitum fora dos limites permitidos.")
    config["aitum"]["canvas_width"] = aitum_width
    config["aitum"]["canvas_height"] = aitum_height
    if not config["obs"].get("source_name"):
        raise ValueError("Não foi escolhida uma fonte OBS. Executa configure.ps1.")
    if config["ollama"].get("url") != OLLAMA_URL:
        raise ValueError("Por segurança, o Ollama tem de estar em 127.0.0.1:11434.")
    interval = float(config["capture"].get("interval_seconds", 0.5))
    if interval < 0.25 or interval > 5.0:
        raise ValueError("capture.interval_seconds tem de estar entre 0,25 e 5 segundos.")
    width = int(config["capture"].get("image_width", 1600))
    height = int(config["capture"].get("image_height", 900))
    quality = int(config["capture"].get("image_quality", 82))
    if not (320 <= width <= 4096 and 240 <= height <= 4096):
        raise ValueError("Dimensões de captura fora dos limites permitidos.")
    if not (40 <= quality <= 100):
        raise ValueError("Qualidade JPEG tem de estar entre 40 e 100.")
    return config


MENU_MAP_PATTERNS = {
    "match_status": re.compile(r"\bMATCH\s*STATUS\b", re.IGNORECASE),
    "scoreboard": re.compile(r"\bSCOREBOARD\b", re.IGNORECASE),
    "gulag_timer": re.compile(r"\bGULAG\s+TIMER\b", re.IGNORECASE),
    "circle_timer": re.compile(r"\bCIRCLE\s+TIMER\b", re.IGNORECASE),
    "legend": re.compile(r"\bLEGEND\b", re.IGNORECASE),
    "squad_ping": re.compile(r"\bSQUAD\s+PING\b", re.IGNORECASE),
}


def is_menu_or_map_screen(text: str) -> bool:
    """Identify the combined map/scoreboard signature seen in false-positive logs."""
    if not isinstance(text, str) or not text.strip():
        return False
    matches = {name for name, pattern in MENU_MAP_PATTERNS.items() if pattern.search(text)}
    if "scoreboard" in matches and len(matches.intersection({
        "match_status", "gulag_timer", "circle_timer", "legend", "squad_ping"
    })) >= 1:
        return True
    if "match_status" in matches and len(matches.intersection({
        "gulag_timer", "circle_timer", "legend", "squad_ping"
    })) >= 1:
        return True
    return len(matches) >= 3


def has_lower_centre_eliminated_box(ocr_word_boxes: list[dict[str, Any]] | None) -> bool:
    """Find an ELIMINATED toast in its lower-centre HUD position."""
    if not isinstance(ocr_word_boxes, list):
        return False
    for word in ocr_word_boxes:
        if not isinstance(word, dict) or not re.search(
            r"\bELIMINATED\b", str(word.get("text", "")), re.IGNORECASE
        ):
            continue
        try:
            x = float(word.get("x_norm"))
            y = float(word.get("y_norm"))
        except (TypeError, ValueError):
            continue
        if 0.25 <= x <= 0.75 and y >= 0.68:
            return True
    return False


def ambiguous_win(text: str) -> bool:
    """Reject opponent wins and isolated win text on a statistics panel."""
    summary = re.search(
        r"\b(?:E\s*/\s*D\s+RATIO|K\s*/\s*D\s+RATIO|WIN\s*STREAKS?|CONTRACTS)\b",
        text, re.I,
    ) and re.search(r"\b(?:KILLS|DAMAGE)\b", text, re.I)
    opponent = re.search(
        r"\b(?:ENEMY|OPPONENT|DEFEAT|DERROTA|INIMIG[AO]S?|ADVERS[ÁA]RI[AO]S?)\b",
        text, re.I,
    )
    return bool(opponent or (summary and not re.search(
        r"\b(?:WARZONE\s+WIN|YOU\s+WON|YOUR\s+SQUAD\s+WON)\b", text, re.I
    )))


def detect_hud_signals(
    text: str,
    ocr_word_boxes: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Detect HUD evidence; only ordinal kill notices can start a kill candidate."""
    if not isinstance(text, str) or not text.strip() or is_menu_or_map_screen(text):
        return []
    signals = [
        name for name, pattern in EVENT_PATTERNS.items() if pattern.search(text)
    ]
    if "victory" in signals and ambiguous_win(text):
        signals.remove("victory")
    if has_lower_centre_eliminated_box(ocr_word_boxes):
        signals.append("elimination_card")
    return signals


def should_collect_hud_candidate(
    signals: list[str],
    active_candidate: dict[str, Any] | None,
) -> bool:
    """Start an event only on an ordinal kill; collect metadata while it is active."""
    return bool(signals) and (
        active_candidate is not None or "ordinal_kill" in set(signals)
    )


def normalize_hud_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().upper()


def ordinal_kill_number(text: str) -> int | None:
    """Return the highest explicit ordinal kill counter found in one OCR sample."""
    matches = list(ORDINAL_KILL_PATTERN.finditer(str(text or "")))
    if not matches:
        return None
    return max(int(match.group(1)) for match in matches)


def individual_kill_signature(text: str) -> str:
    """Build event identity only from the ordinal kill counter."""
    matches = list(ORDINAL_KILL_PATTERN.finditer(str(text or "")))
    if not matches:
        return ""
    match = max(matches, key=lambda item: int(item.group(1)))
    token = re.sub(r"\s+", "", match.group(0)).upper()
    return "ORDINAL:" + token


def kill_signature_identity(signature: str) -> tuple[str | None, set[str]]:
    """Return the numeric ordinal identity; no victim or generic text is trusted."""
    match = re.search(
        r"(?:^|\|)ORDINAL:(\d{1,3})(?:ST|ND|RD|TH)KILL(?=$|\|)",
        str(signature or ""),
        re.IGNORECASE,
    )
    return (match.group(1) if match else None, set())


INDIVIDUAL_KILL_SIGNALS = {"ordinal_kill"}


def set_candidate_kill_timestamp(
    candidate: dict[str, Any],
    current_text: str,
    current_signals: list[str],
    now: float,
    run_started: float,
    observed_at: str,
    benchmark_mode: bool = False,
    media_position_seconds: float | None = None,
) -> bool:
    """Anchor a candidate to its first confirmed kill signal, not an earlier down."""
    if not set(current_signals).intersection(INDIVIDUAL_KILL_SIGNALS):
        return False
    if candidate.get("individual_kill_signature"):
        return False
    signature = individual_kill_signature(current_text)
    if not signature:
        return False

    candidate["individual_kill_signature"] = signature
    candidate["kill_ordinal"] = ordinal_kill_number(current_text)
    candidate["first_seen_monotonic"] = float(now)
    candidate["last_seen_monotonic"] = max(
        float(candidate.get("last_seen_monotonic", now)), float(now)
    )
    candidate["observed_at"] = observed_at
    candidate["elapsed_seconds"] = (
        float(media_position_seconds)
        if benchmark_mode and media_position_seconds is not None
        else float(now) - float(run_started)
    )
    candidate["video_time_seconds"] = media_position_seconds
    candidate["timing_source"] = (
        "obs_media_cursor"
        if benchmark_mode and media_position_seconds is not None
        else "observer_monotonic"
    )
    return True

def should_split_active_kill_candidate(
    active_candidate: dict[str, Any],
    current_text: str,
    current_signals: list[str],
) -> bool:
    """Split only when OCR gives two conflicting ordinal or victim identities."""
    previous_signals = set(active_candidate.get("signals", []))
    if not previous_signals.intersection(INDIVIDUAL_KILL_SIGNALS):
        return False
    if not set(current_signals).intersection(INDIVIDUAL_KILL_SIGNALS):
        return False
    previous_signature = str(active_candidate.get("individual_kill_signature") or "")
    current_signature = individual_kill_signature(current_text)
    if not previous_signature or not current_signature:
        return False

    previous_ordinal, previous_victims = kill_signature_identity(previous_signature)
    current_ordinal, current_victims = kill_signature_identity(current_signature)
    if previous_ordinal and current_ordinal and previous_ordinal != current_ordinal:
        return True
    if previous_victims and current_victims and previous_victims.isdisjoint(current_victims):
        return True
    return False

def should_retry_with_more_output_tokens(
    raw: dict[str, Any],
    current_num_predict: int,
    retry_num_predict: int = 256,
) -> bool:
    """Retry one valid-but-truncated Ollama response with a larger output budget."""
    return (
        isinstance(raw, dict)
        and raw.get("done_reason") == "length"
        and int(current_num_predict) < int(retry_num_predict)
    )


def parse_qwen_response(raw: dict[str, Any]) -> dict[str, Any]:
    message = raw.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        raise ValueError("Ollama não devolveu texto do modelo.")
    if raw.get("done_reason") == "length":
        raise ValueError("A resposta Qwen ficou truncada.")
    try:
        result = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ValueError("O Qwen não devolveu JSON válido.") from exc
    if not isinstance(result, dict):
        raise ValueError("A resposta Qwen não é um objeto JSON.")
    required = {
        "decision", "category", "event_summary", "visible_evidence", "uncertainty"
    }
    if set(result) != required:
        raise ValueError("A resposta Qwen não respeita o schema esperado.")
    if result["decision"] not in {"save_clip", "ignore", "uncertain"}:
        raise ValueError("Decisão Qwen inválida.")
    allowed_categories = {
        "enemy_downed", "elimination", "double_kill", "triple_kill",
        "squad_wipe", "headshot_elimination", "victory",
        "combat_highlight", "other_highlight", "unknown",
    }
    if result["category"] not in allowed_categories:
        raise ValueError("Categoria Qwen inválida.")
    if not isinstance(result["event_summary"], str) or len(result["event_summary"]) > 240:
        raise ValueError("Resumo Qwen inválido.")
    if not isinstance(result["uncertainty"], str) or len(result["uncertainty"]) > 300:
        raise ValueError("Campo uncertainty Qwen inválido.")
    evidence = result["visible_evidence"]
    if (
        not isinstance(evidence, list) or len(evidence) > 6
        or any(not isinstance(item, str) or len(item) > 160 for item in evidence)
    ):
        raise ValueError("Lista visible_evidence inválida.")
    if result["category"] == "enemy_downed" and result["decision"] == "save_clip":
        # A down is an interesting moment, but it must never be reported as a kill.
        result["event_summary"] = "Derrube observado; eliminação não confirmada. " + result["event_summary"]
    return result


def prepare_qwen_images(
    images: list[bytes],
    max_images: int = 1,
    max_width: int = 1280,
    max_height: int = 720,
    quality: int = 78,
) -> tuple[list[bytes], list[str]]:
    """Select and resize a small copy of evidence frames for Qwen only."""
    from io import BytesIO

    if not images:
        raise ValueError("Não há imagens para enviar ao Qwen.")
    if max_images < 1 or max_width < 1 or max_height < 1:
        raise ValueError("Os limites de imagem Qwen têm de ser positivos.")

    selected = images[-max_images:]
    prepared: list[bytes] = []
    encoded: list[str] = []
    for original in selected:
        with Image.open(BytesIO(original)) as source:
            image = source.convert("RGB")
            image.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
            buffer = BytesIO()
            image.save(buffer, format="JPEG", quality=quality, optimize=True)
            data = buffer.getvalue()
        prepared.append(data)
        encoded.append(base64.b64encode(data).decode("ascii"))
    return prepared, encoded


def should_retry_with_larger_context(
    status_code: int,
    error_detail: str,
    current_num_ctx: int,
    retry_num_ctx: int = 8192,
) -> bool:
    """Retry only explicit Ollama context-size rejections, and only once."""
    return (
        status_code == 400
        and "exceeds the available context size" in (error_detail or "").lower()
        and current_num_ctx < retry_num_ctx
    )


def ollama_error_detail(response: httpx.Response) -> str:
    """Return the actionable error text from an Ollama HTTP response."""
    detail = response.text.strip()
    try:
        payload = response.json()
        if isinstance(payload, dict) and isinstance(payload.get("error"), str):
            detail = payload["error"]
    except ValueError:
        pass
    return detail or "(Ollama não devolveu detalhes do erro.)"


def qwen_review(
    config: dict[str, Any],
    images: list[bytes],
    ocr_text: str,
) -> dict[str, Any]:
    analysis = config["analysis"]
    max_images = min(int(analysis.get("qwen_max_images", 1)), 1)
    max_width = min(int(analysis.get("qwen_image_max_width", 1280)), 1280)
    max_height = min(int(analysis.get("qwen_image_max_height", 720)), 720)
    quality = min(int(analysis.get("qwen_image_quality", 78)), 78)
    selected_images, encoded = prepare_qwen_images(
        images, max_images=max_images, max_width=max_width,
        max_height=max_height, quality=quality,
    )
    prompt = (
        QWEN_PROMPT
        + "\n\nTEXTO OCR LOCAL (pode conter erros):\n"
        + (ocr_text[:1800] if ocr_text else "(sem texto reconhecido)")
    )
    body = {
        "model": config["ollama"]["model"],
        "stream": False,
        "format": QWEN_SCHEMA,
        "keep_alive": "5m",
        "options": {
            "temperature": 0,
            "num_ctx": min(int(config["analysis"].get("num_ctx", 4096)), 4096),
            "num_predict": min(max(int(config["analysis"].get("num_predict", 128)), 1), 256),
        },
        "messages": [{"role": "user", "content": prompt, "images": encoded}],
    }
    timeout = ollama_timeout_seconds(config)
    with httpx.Client(
        timeout=httpx.Timeout(timeout),
        trust_env=False,
        follow_redirects=False,
    ) as client:
        response = client.post(OLLAMA_URL + "/api/chat", json=body)
        current_num_ctx = int(body["options"]["num_ctx"])
        if not response.is_success:
            detail = ollama_error_detail(response)
            retry_num_ctx = 8192
            if should_retry_with_larger_context(
                response.status_code, detail, current_num_ctx, retry_num_ctx
            ):
                print(
                    f"[OLLAMA] Contexto insuficiente ({current_num_ctx}); "
                    f"a repetir automaticamente com {retry_num_ctx} tokens.",
                    flush=True,
                )
                body["options"]["num_ctx"] = retry_num_ctx
                # Retain this setting for all later candidates in this session,
                # including when the existing local config still has the old 4096 default.
                config["analysis"]["num_ctx"] = retry_num_ctx
                response = client.post(OLLAMA_URL + "/api/chat", json=body)
                current_num_ctx = retry_num_ctx
                if not response.is_success:
                    detail = ollama_error_detail(response)

            if not response.is_success:
                if len(detail) > 1600:
                    detail = detail[:1600] + "... [truncado]"
                total_image_bytes = sum(len(item) for item in selected_images)
                raise RuntimeError(
                    f"Ollama HTTP {response.status_code} | modelo={config['ollama']['model']} "
                    f"| imagens={len(encoded)} | tamanho_total={total_image_bytes} bytes "
                    f"| num_ctx={current_num_ctx}: {detail}"
                )
        raw = response.json()
        current_num_predict = int(body["options"]["num_predict"])
        retry_num_predict = 256
        if should_retry_with_more_output_tokens(raw, current_num_predict, retry_num_predict):
            print(
                f"[OLLAMA] Resposta truncada em {current_num_predict} tokens; "
                f"a repetir uma vez com {retry_num_predict} tokens.",
                flush=True,
            )
            body["options"]["num_predict"] = retry_num_predict
            config["analysis"]["num_predict"] = retry_num_predict
            response = client.post(OLLAMA_URL + "/api/chat", json=body)
            if not response.is_success:
                detail = ollama_error_detail(response)
                if len(detail) > 1600:
                    detail = detail[:1600] + "... [truncado]"
                raise RuntimeError(
                    f"Ollama HTTP {response.status_code} ao repetir resposta truncada: {detail}"
                )
            raw = response.json()
    result = parse_qwen_response(raw)
    if result.get("category") == "victory" and ambiguous_win(ocr_text+" "+str(result.get("event_summary",""))):
        result.update(decision="ignore", category="none", event_summary="Vitória adversária ou ambígua")
    return result


class WindowsOCR:
    """Persistent Windows OCR process using the existing local WinRT worker."""

    def __init__(self, language: str = "en-US") -> None:
        import queue
        import subprocess

        if not OCR_WORKER.is_file():
            raise FileNotFoundError(f"Worker Windows OCR não encontrado: {OCR_WORKER}")
        self._queue = queue.Queue()
        self._process = subprocess.Popen(
            [
                "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(OCR_WORKER), "-LanguageTag", language,
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
            bufsize=1,
            shell=False,
        )
        self._reader = threading.Thread(target=self._read_output, daemon=True)
        self._reader.start()

    def _read_output(self) -> None:
        assert self._process.stdout is not None
        try:
            for line in iter(self._process.stdout.readline, ""):
                self._queue.put(line)
        finally:
            self._queue.put(None)

    def request(self, payload: dict[str, Any], timeout: float = 20.0) -> dict[str, Any]:
        import queue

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

    def close(self) -> None:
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
        self._reader.join(timeout=1)


def probe_ocr() -> dict[str, Any]:
    worker = WindowsOCR("en-US")
    try:
        result = worker.request({"probe": True}, timeout=15)
        test_ocr_image_processing(worker)
        result["image_processing_test"] = "passed"
    finally:
        worker.close()
    if not result.get("available"):
        raise RuntimeError("O Windows OCR não está disponível.")
    languages = [str(x).lower() for x in result.get("available_languages", [])]
    if "en-us" not in languages and not any(x.startswith("en-") for x in languages):
        raise RuntimeError(
            "Não foi encontrado um motor OCR inglês. Instala o idioma inglês "
            "nas funcionalidades de idioma do Windows."
        )
    return result


def probe_ollama(model: str) -> dict[str, Any]:
    with httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as client:
        version = client.get(OLLAMA_URL + "/api/version")
        version.raise_for_status()
        tags_response = client.get(OLLAMA_URL + "/api/tags")
        tags_response.raise_for_status()
        tags = tags_response.json()
        match = next(
            (
                item for item in tags.get("models", [])
                if item.get("name") == model
                or str(item.get("name", "")).startswith(model + ":")
            ),
            None,
        )
        if match is None:
            raise RuntimeError(
                f"Modelo local {model} não instalado. O instalador não descarrega modelos."
            )
        show_response = client.post(OLLAMA_URL + "/api/show", json={"model": match["name"]})
        show_response.raise_for_status()
        details = show_response.json()
    if "vision" not in details.get("capabilities", []):
        raise RuntimeError(f"O modelo {model} não declara capacidade vision.")
    return {
        "version": version.json().get("version"),
        "model": match.get("name"),
        "digest": match.get("digest"),
        "capabilities": details.get("capabilities", []),
    }


def extract_ocr_text(result: dict[str, Any]) -> str:
    regions = result.get("regions")
    if not isinstance(regions, list):
        return ""
    return "\n".join(
        str(item.get("text", "")).strip()
        for item in regions
        if isinstance(item, dict) and str(item.get("text", "")).strip()
    ).strip()


def extract_ocr_words(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Retain local OCR word rectangles for auditing HUD location and false positives."""
    regions = result.get("regions")
    if not isinstance(regions, list):
        return []
    width = max(1, int(result.get("width") or 1))
    height = max(1, int(result.get("height") or 1))
    output: list[dict[str, Any]] = []
    for region in regions:
        if not isinstance(region, dict):
            continue
        for word in region.get("words", []):
            if not isinstance(word, dict) or not str(word.get("text") or "").strip():
                continue
            try:
                x, y = float(word.get("x", 0)), float(word.get("y", 0))
                w, h = float(word.get("w", 0)), float(word.get("h", 0))
            except (TypeError, ValueError):
                continue
            output.append({
                "region": str(region.get("name") or "unknown"),
                "text": str(word["text"]),
                "x": round(x, 1), "y": round(y, 1),
                "w": round(w, 1), "h": round(h, 1),
                "x_norm": round(x / width, 4), "y_norm": round(y / height, 4),
                "w_norm": round(w / width, 4), "h_norm": round(h / height, 4),
            })
    return output[:160]


def write_jsonl(path: Path, item: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(item, ensure_ascii=False) + "\n")
        stream.flush()


def media_input_position_seconds(status: dict[str, Any] | None, key: str = "mediaCursor") -> float | None:
    """Convert OBS Media Source millisecond positions to seconds."""
    if not isinstance(status, dict):
        return None
    value = status.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if number < 0 or not math.isfinite(number):
        return None
    return round(number / 1000.0, 3)



def log_ocr_debug_sample(
    run_dir: Path,
    previous_text: str,
    observed_at: str,
    ocr_text: str,
    signals: list[str],
    image_size: tuple[int, int],
    word_boxes: list[dict[str, Any]],
    media_position_seconds: float | None = None,
    media_state: str | None = None,
    media_duration_seconds: float | None = None,
) -> str:
    """Log changed OCR output together with the actual Media Source timestamp when available."""
    normalized = normalize_hud_text(ocr_text)
    if normalized and normalized != previous_text:
        record = {
            "observed_at": observed_at,
            "image_width": int(image_size[0]),
            "image_height": int(image_size[1]),
            "ocr_text": ocr_text[:1600],
            "signals": list(signals),
            "ocr_word_boxes": word_boxes[:100],
        }
        if media_position_seconds is not None:
            record["video_time_seconds"] = media_position_seconds
        if media_state:
            record["media_state"] = media_state
        if media_duration_seconds is not None:
            record["media_duration_seconds"] = media_duration_seconds
        write_jsonl(run_dir / "ocr-debug.jsonl", record)
    return normalized


def image_dimensions(data: bytes) -> tuple[int, int]:
    from io import BytesIO
    with Image.open(BytesIO(data)) as image:
        image.verify()
    with Image.open(BytesIO(data)) as image:
        return image.size


def build_ocr_request(image_data: bytes) -> dict[str, Any]:
    """Build a Windows OCR request without creating a temporary image file."""
    if not isinstance(image_data, bytes) or not image_data:
        raise ValueError("A imagem para OCR está vazia ou não é bytes.")
    return {
        "image_base64": base64.b64encode(image_data).decode("ascii"),
        "regions": [{"name": "full_frame", "x": 0, "y": 0, "w": 1, "h": 1}],
        "details": True,
    }


def test_ocr_image_processing(worker: WindowsOCR) -> dict[str, Any]:
    """Exercise the complete in-memory image path before a live session starts."""
    from io import BytesIO

    buffer = BytesIO()
    with Image.new("RGB", (320, 180), color="white") as sample:
        sample.save(buffer, format="JPEG")
    result = worker.request(build_ocr_request(buffer.getvalue()), timeout=20)
    if not isinstance(result.get("regions"), list):
        raise RuntimeError("Windows OCR não devolveu a lista de regiões esperada.")
    return result


def validate_obs_source(
    obs: ObsWebSocket,
    source_name: str,
    capture_config: dict[str, Any],
    inputs: list[dict[str, Any]] | None = None,
) -> tuple[int, int]:
    """Ensure the OBS input exists and currently returns a decodable image."""
    source_name = str(source_name or "").strip()
    if not source_name:
        raise ValueError("O nome da fonte OBS não pode ficar vazio.")
    if inputs is None:
        inputs = obs.get_inputs()
    available_names = {
        str(item.get("inputName") or "")
        for item in inputs
        if isinstance(item, dict)
    }
    if source_name not in available_names:
        raise RuntimeError(f"A fonte '{source_name}' já não existe no OBS.")
    image_data = obs.get_source_screenshot(
        source_name,
        int(capture_config.get("image_width", 1600)),
        int(capture_config.get("image_height", 900)),
        int(capture_config.get("image_quality", 90)),
    )
    dimensions = image_dimensions(image_data)
    if dimensions[0] < 2 or dimensions[1] < 2:
        raise RuntimeError("O OBS devolveu uma imagem sem dimensões válidas.")
    return dimensions


def capture_ocr(
    obs: ObsWebSocket,
    worker: WindowsOCR,
    source_name: str,
    capture_config: dict[str, Any],
) -> tuple[bytes, str, tuple[int, int], dict[str, Any]]:
    image_data = obs.get_source_screenshot(
        source_name,
        int(capture_config.get("image_width", 1600)),
        int(capture_config.get("image_height", 900)),
        int(capture_config.get("image_quality", 90)),
    )
    try:
        dimensions = image_dimensions(image_data)
    except Exception as exc:
        raise RuntimeError(f"A imagem recebida do OBS não é válida: {exc}") from exc

    try:
        ocr_result = worker.request(build_ocr_request(image_data))
    except Exception as exc:
        raise RuntimeError(
            f"O Windows OCR não conseguiu processar a imagem recebida do OBS: {exc}"
        ) from exc

    return image_data, extract_ocr_text(ocr_result), dimensions, ocr_result

def create_event_directory(base: Path) -> Path:
    base.mkdir(parents=True, exist_ok=True)
    run_dir = base / datetime.now().strftime("session-%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=False, exist_ok=False)
    (run_dir / "candidate-frames").mkdir()
    return run_dir


def log_candidate_result(
    run_dir: Path,
    candidate: dict[str, Any],
    qwen_result: dict[str, Any] | None,
    error: str | None,
    auto_save: bool,
    saved_path: str | None = None,
) -> None:
    image_path = candidate.get("image_path")
    record = {
        "record_type": (
            "elimination" if (
                is_individual_elimination(qwen_result)
                or has_individual_kill_signal(candidate)
            )
            else "kill_modifier" if is_sequence_modifier(qwen_result)
            else "event"
        ),
        "event_id": candidate["event_id"],
        "category": (
            "elimination" if has_individual_kill_signal(candidate)
            else qwen_result.get("category") if isinstance(qwen_result, dict)
            else "unknown"
        ),
        "observed_at": candidate["observed_at"],
        "elapsed_seconds": round(candidate["elapsed_seconds"], 3),
        "video_time_seconds": candidate.get("video_time_seconds"),
        "timing_source": candidate.get("timing_source", "observer_monotonic"),
        "ocr_text": candidate["ocr_text"],
        "ocr_signals": candidate["signals"],
        "ocr_word_boxes": candidate.get("ocr_word_boxes", []),
        "screen_state": "menu_map" if is_menu_or_map_screen(candidate.get("ocr_text", "")) else "not_flagged",
        "qwen": qwen_result,
        "qwen_error": error,
        "decision": (
            qwen_result.get("decision") if isinstance(qwen_result, dict) else "uncertain"
        ),
        "clip_saved": bool(saved_path),
        "saved_replay_path": saved_path,
        "visual_confirmation": False,
        "kill_confirmed": False,
        "candidate_image": str(image_path) if image_path else None,
        "candidate_images": candidate.get("image_paths", []),
        "auto_save_enabled": auto_save,
        "decision_source": candidate.get("decision_source", "qwen"),
    }
    write_jsonl(run_dir / "events.jsonl", record)
    if isinstance(qwen_result, dict):
        source_label = "HUD" if candidate.get("decision_source") == "hud_ocr" else "QWEN"
        print(
            f"[{source_label}] {candidate['event_id']} | {qwen_result['decision']} | "
            f"{qwen_result['category']} | {qwen_result['event_summary']}",
            flush=True,
        )
    elif error:
        print(f"[QWEN] {candidate['event_id']} | incerto | {error}", flush=True)
    if saved_path:
        print(f"[CLIP GUARDADO] {saved_path}", flush=True)
    elif auto_save and isinstance(qwen_result, dict) and qwen_result.get("decision") == "save_clip":
        print("[AVISO] O Qwen aprovou, mas o OBS não devolveu o caminho do replay.", flush=True)


def queue_clip_batch(
    batch: dict[str, Any] | None,
    candidate: dict[str, Any],
    qwen_result: dict[str, Any],
    quiet_seconds: float,
    now: float | None = None,
) -> tuple[dict[str, Any], bool]:
    """Collect approved events into one clip request; each new event resets the quiet timer."""
    quiet_seconds = float(quiet_seconds)
    if not (1.0 <= quiet_seconds <= 60.0):
        raise ValueError("A janela de agrupamento tem de estar entre 1 e 60 segundos.")
    current_time = time.monotonic() if now is None else float(now)
    event_id = str(candidate["event_id"])
    detail = {
        "event_id": event_id,
        "observed_at": candidate.get("observed_at"),
        "signals": list(candidate.get("signals", [])),
        "decision_source": candidate.get("decision_source", "qwen"),
        "category": qwen_result.get("category"),
        "event_summary": qwen_result.get("event_summary", ""),
    }

    if batch is None:
        batched_candidate = dict(candidate)
        batched_candidate["event_ids"] = [event_id]
        batched_candidate["event_count"] = 1
        batched_candidate["event_details"] = [detail]
        event_seen_at = float(candidate.get("last_seen_monotonic", current_time))
        return {
            "due_at": max(current_time, event_seen_at + quiet_seconds),
            "candidate": batched_candidate,
        }, False

    batched_candidate = batch["candidate"]
    event_ids = list(batched_candidate.get("event_ids", []))
    if event_id in event_ids:
        return batch, False

    event_ids.append(event_id)
    details = list(batched_candidate.get("event_details", []))
    details.append(detail)
    batched_candidate["event_ids"] = event_ids
    batched_candidate["event_count"] = len(event_ids)
    batched_candidate["event_details"] = details
    batched_candidate["signals"] = sorted(
        set(batched_candidate.get("signals", [])).union(candidate.get("signals", []))
    )
    additional_text = str(candidate.get("ocr_text", "")).strip()
    existing_text = str(batched_candidate.get("ocr_text", ""))
    if additional_text and additional_text not in existing_text:
        batched_candidate["ocr_text"] = (existing_text + "\n---\n" + additional_text)[-6000:]

    event_seen_at = float(candidate.get("last_seen_monotonic", current_time))
    batch["due_at"] = max(current_time, event_seen_at + quiet_seconds)
    return batch, True


def clip_batch_is_ready(
    batch: dict[str, Any] | None,
    now: float,
    has_active_candidate: bool,
    pending_analysis_count: int,
) -> bool:
    """Do not flush while another visible or unreviewed candidate could join the batch."""
    return (
        batch is not None
        and float(now) >= float(batch["due_at"])
        and not has_active_candidate
        and pending_analysis_count == 0
    )



def request_aitum_clip(
    obs: ObsWebSocket,
    candidate: dict[str, Any],
    run_dir: Path,
    aitum_config: dict[str, Any],
    saved_during_shutdown: bool = False,
    benchmark_mode: bool = False,
) -> bool:
    """Request an Aitum Backtrack clip, or log the suppressed request in benchmark mode."""
    event_ids = list(candidate.get("event_ids") or [candidate["event_id"]])
    event_details = list(candidate.get("event_details") or [])
    width = int(aitum_config["canvas_width"])
    height = int(aitum_config["canvas_height"])

    if benchmark_mode:
        record = {
            "record_type": "clip",
            "clip_id": candidate.get("clip_id"),
            "sequence_id": candidate.get("sequence_id"),
            "category": candidate.get("clip_category", candidate.get("category")),
            "event_id": candidate["event_id"],
            "event_ids": event_ids,
            "event_count": len(event_ids),
            "event_details": event_details,
            "modifiers": candidate.get("modifiers", []),
            "sequence_start_seconds": candidate.get("start_seconds"),
            "sequence_end_seconds": candidate.get("end_seconds"),
            "decision": "save_clip",
            "clip_saved": None,
            "clip_save_requested": False,
            "clip_request_suppressed": True,
            "clip_save_backend": "benchmark_dry_run",
            "aitum_canvas_width": width,
            "aitum_canvas_height": height,
            "saved_replay_path": None,
            "visual_confirmation": False,
            "kill_confirmed": False,
            "saved_during_shutdown": saved_during_shutdown,
            "suppressed_at": utc_now(),
        }
        write_jsonl(run_dir / "events.jsonl", record)
        print(
            f"[BENCHMARK] Pedido de clip suprimido para {len(event_ids)} evento(s); "
            "nenhum comando foi enviado ao Aitum.",
            flush=True,
        )
        return False

    status = obs.get_aitum_status(width, height)
    if status.get("success") is not True:
        raise RuntimeError(
            f"O Aitum não encontrou a canvas {width}x{height}. "
            "Confirma a resolução Aitum em config.json."
        )
    if status.get("backtrack") is not True:
        raise RuntimeError(
            f"O Backtrack Aitum da canvas {width}x{height} não está ativo. "
            "Ativa o Backtrack no painel Aitum Vertical e confirma que está a correr."
        )

    response = obs.save_aitum_backtrack(width, height)
    if response.get("success") is not True:
        raise RuntimeError("O Aitum não aceitou o pedido para guardar Backtrack.")

    record = {
        "record_type": "clip",
        "clip_id": candidate.get("clip_id"),
        "sequence_id": candidate.get("sequence_id"),
        "category": candidate.get("clip_category", candidate.get("category")),
        "event_id": candidate["event_id"],
        "event_ids": event_ids,
        "event_count": len(event_ids),
        "event_details": event_details,
        "modifiers": candidate.get("modifiers", []),
        "sequence_start_seconds": candidate.get("start_seconds"),
        "sequence_end_seconds": candidate.get("end_seconds"),
        "decision": "save_clip",
        # Aitum's vendor API acknowledges the canvas invocation, not the
        # completion/path of the resulting media file.
        "clip_saved": None,
        "clip_save_requested": True,
        "clip_save_backend": "aitum_vertical_backtrack",
        "aitum_canvas_width": width,
        "aitum_canvas_height": height,
        "saved_replay_path": None,
        "visual_confirmation": False,
        "kill_confirmed": False,
        "saved_during_shutdown": saved_during_shutdown,
        "requested_at": utc_now(),
    }
    write_jsonl(run_dir / "events.jsonl", record)
    print(
        f"[CLIP AITUM] Pedido único para {len(event_ids)} evento(s) "
        f"na canvas {width}x{height}. Confirma o MP4 na pasta Backtrack Recording Path.",
        flush=True,
    )
    return True



def save_kill_sequence(
    obs: ObsWebSocket,
    sequence: dict[str, Any] | None,
    run_dir: Path,
    aitum_config: dict[str, Any],
    saved_during_shutdown: bool = False,
    benchmark_mode: bool = False,
) -> None:
    """Persist a kill sequence and either request one clip or suppress it in benchmark mode."""
    if not sequence:
        return

    is_sequence = sequence.get("record_type") == "sequence" and bool(sequence.get("sequence_id"))
    status_path = run_dir / ("sequences.jsonl" if is_sequence else "clips.jsonl")
    if is_sequence:
        sequence_record = {
            "record_type": "sequence",
            "sequence_id": sequence.get("sequence_id"),
            "category": sequence.get("category"),
            "event_count": sequence.get("event_count", 1),
            "event_ids": sequence.get("event_ids", []),
            "event_details": sequence.get("event_details", []),
            "modifiers": sequence.get("modifiers", []),
            "start_observed_at": sequence.get("start_observed_at"),
            "end_observed_at": sequence.get("end_observed_at"),
            "start_seconds": sequence.get("start_seconds"),
            "end_seconds": sequence.get("end_seconds"),
            "gap_seconds": sequence.get("gap_seconds", 5.0),
            "clip_id": sequence.get("clip_id"),
            "status": "clip_request_pending",
        }
        write_jsonl(status_path, sequence_record)
    try:
        clip_requested = request_aitum_clip(
            obs, sequence, run_dir, aitum_config,
            saved_during_shutdown=saved_during_shutdown,
            benchmark_mode=benchmark_mode,
        )
        write_jsonl(status_path, {
            "record_type": "sequence_status" if is_sequence else "clip_status",
            "sequence_id": sequence.get("sequence_id"),
            "clip_id": sequence.get("clip_id"),
            "status": "clip_requested" if clip_requested else "benchmark_request_suppressed",
            "requested_at": utc_now() if clip_requested else None,
            "suppressed_at": utc_now() if not clip_requested else None,
        })
        emit_dashboard("DASHBOARD_CLIP", {
            "accepted": clip_requested,
            "suppressed": not clip_requested,
            "record_type": "clip",
            "sequence_id": sequence.get("sequence_id"),
            "clip_id": sequence.get("clip_id"),
            "category": sequence.get("clip_category"),
            "event_count": sequence.get("event_count", 1),
            "event_ids": sequence.get("event_ids", []),
            "saved_during_shutdown": saved_during_shutdown,
        })
    except Exception as exc:
        write_jsonl(status_path, {
            "record_type": "sequence_status" if is_sequence else "clip_status",
            "sequence_id": sequence.get("sequence_id"),
            "clip_id": sequence.get("clip_id"),
            "status": "clip_request_failed",
            "error": str(exc),
            "failed_at": utc_now(),
        })
        emit_dashboard("DASHBOARD_CLIP", {
            "accepted": False,
            "record_type": "clip",
            "sequence_id": sequence.get("sequence_id"),
            "clip_id": sequence.get("clip_id"),
            "category": sequence.get("clip_category"),
            "event_count": sequence.get("event_count", 1),
            "error": str(exc),
            "saved_during_shutdown": saved_during_shutdown,
        })
        print(f"[ERRO AITUM] Falhou o clip {sequence.get('clip_id')}: {exc}", flush=True)


def persist_candidate_images(candidate: dict[str, Any], run_dir: Path) -> None:
    """Persist every screenshot passed to Qwen so decisions remain auditable."""
    event_id = str(candidate["event_id"])
    paths: list[str] = []
    images = candidate.get("images")
    if not isinstance(images, list) or not images:
        raise ValueError(f"O candidato {event_id} não contém imagens.")
    for index, image_data in enumerate(images[-3:], start=1):
        if not isinstance(image_data, bytes) or not image_data:
            continue
        path = run_dir / "candidate-frames" / f"{event_id}-{index}.jpg"
        path.write_bytes(image_data)
        paths.append(str(path))
    if not paths:
        raise ValueError(f"Não foi possível guardar imagens do candidato {event_id}.")
    candidate["image_paths"] = paths
    candidate["image_path"] = paths[-1]


def has_confirmed_elimination_card(candidate: dict[str, Any]) -> bool:
    """ELIMINATED cards are not kill confirmation under ordinal-only V6."""
    return False


def hud_trigger_result(candidate: dict[str, Any]) -> dict[str, Any] | None:
    """Confirm an individual elimination only from an explicit ordinal HUD counter."""
    if not isinstance(candidate, dict):
        return None
    text = str(candidate.get("ocr_text", ""))
    if is_menu_or_map_screen(text):
        return None
    if "ordinal_kill" not in set(candidate.get("signals", [])):
        return None
    ordinal = ordinal_kill_number(text)
    if ordinal is None:
        return None
    evidence = [
        line.strip() for line in text.splitlines()
        if ORDINAL_KILL_PATTERN.search(line)
    ]
    return {
        "decision": "save_clip",
        "category": "elimination",
        "event_summary": f"Contador ordinal do HUD confirmou a eliminação número {ordinal}.",
        "visible_evidence": evidence[:6] or [f"{ordinal}TH KILL"],
        "uncertainty": (
            "Kill confirmada exclusivamente pelo contador ordinal do HUD; "
            "down, headshot, eliminated e banners multi-kill não contam como eliminações."
        ),
    }


def finalize_candidate(
    candidate: dict[str, Any],
    executor: ThreadPoolExecutor,
    config: dict[str, Any],
    pending: list[tuple[Future[dict[str, Any]], dict[str, Any]]],
    max_pending: int,
    run_dir: Path,
    auto_save: bool,
) -> None:
    signals = set(candidate.get("signals", []))
    if (
        "ordinal_kill" not in signals
        or ordinal_kill_number(candidate.get("ocr_text", "")) is None
    ):
        candidate["decision_source"] = "rule_unconfirmed"
        category = "enemy_downed" if "enemy_downed" in signals else "unknown"
        ignored_result = {
            "decision": "ignore",
            "category": category,
            "event_summary": "Sinal sem contador ordinal de kill; não foi criada eliminação nem clip.",
            "visible_evidence": sorted(signals)[:6],
            "uncertainty": "Só 1ST KILL, 2ND KILL, 3RD KILL, etc. confirmam eliminações.",
        }
        emit_dashboard("DASHBOARD_EVENT", {
            "event_id": candidate["event_id"],
            "category": category,
            "decision": "ignore",
            "summary": ignored_result["event_summary"],
            "signals": candidate.get("signals", []),
            "source": "REGRA",
            "observed_at": candidate.get("observed_at"),
        })
        log_candidate_result(run_dir, candidate, ignored_result, None, auto_save)
        return

    hud_result = hud_trigger_result(candidate)
    if hud_result is None:
        candidate["decision_source"] = "rule_unconfirmed"
        ignored_result = {
            "decision": "ignore",
            "category": "unknown",
            "event_summary": "O contador ordinal não passou a validação; nenhum clip foi criado.",
            "visible_evidence": list(candidate.get("signals", []))[:6],
            "uncertainty": "A validação ordinal é obrigatória e não tem fallback para Qwen.",
        }
        log_candidate_result(run_dir, candidate, ignored_result, None, auto_save)
        return

    candidate["decision_source"] = "hud_ocr"
    completed: Future[dict[str, Any]] = Future()
    completed.set_result(hud_result)
    pending.append((completed, candidate))
    print(
        f"[HUD] {candidate['event_id']} | {hud_result['category']} | "
        "contador ordinal reconhecido; Qwen não é usado para confirmar kills",
        flush=True,
    )


def log_full_mode_live_event(candidate: dict[str, Any], run_dir: Path) -> None:
    """Log light OCR signals live; defer vision review until the full match has ended."""
    signals = set(candidate.get("signals", []))
    result = hud_trigger_result(candidate)
    if "enemy_downed" in signals and not signals.intersection({
        "enemy_killed", "elimination", "elimination_card", "ordinal_kill",
        "one_shot_one_kill", "double_kill", "triple_kill", "quad_kill", "multi_kill",
        "squad_wipe", "victory",
    }):
        category = "enemy_downed"
        decision = "ignore"
        summary = "Derrube detetado. A eliminação será verificada na análise da gravação completa."
    elif result is not None:
        category = str(result.get("category") or "unknown")
        decision = "deferred"
        summary = str(result.get("event_summary") or "Sinal HUD guardado para análise pós-partida.")
    else:
        category = "unknown"
        decision = "deferred"
        summary = "Atividade HUD detetada; será analisada na gravação completa após a partida."

    emit_dashboard("DASHBOARD_EVENT", {
        "event_id": candidate["event_id"],
        "category": category,
        "decision": decision,
        "summary": summary,
        "signals": candidate.get("signals", []),
        "source": "OCR LIVE / ANÁLISE PÓS-PARTIDA",
        "observed_at": candidate.get("observed_at"),
    })
    write_jsonl(run_dir / "events.jsonl", {
        "event_id": candidate["event_id"],
        "observed_at": candidate.get("observed_at"),
        "elapsed_seconds": candidate.get("elapsed_seconds"),
        "ocr_text": candidate.get("ocr_text", ""),
        "ocr_signals": candidate.get("signals", []),
        "decision": "deferred_to_match_analysis" if decision == "deferred" else "ignore",
        "category": category,
        "summary": summary,
        "clip_saved": False,
        "visual_confirmation": False,
        "kill_confirmed": False,
        "auto_save_enabled": False,
        "recording_mode": "full",
    })


def read_recording_control(path: Path) -> dict[str, Any]:
    """Read the dashboard's atomic mode/control file; invalid writes are ignored."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    mode = payload.get("mode")
    if mode not in {"off", "backtrack", "full"}:
        payload["mode"] = "backtrack"
    return payload


def save_match_record(run_dir: Path, payload: dict[str, Any]) -> None:
    write_jsonl(run_dir / "matches.jsonl", {
        "observed_at": utc_now(),
        **payload,
    })


def start_owned_match_recording(
    obs: ObsWebSocket,
    config: dict[str, Any],
    recording_directory: Path | None,
) -> dict[str, Any] | None:
    """Start Aitum recording only when it was idle; never adopt manual recordings."""
    width = int(config["aitum"]["canvas_width"])
    height = int(config["aitum"]["canvas_height"])
    status = obs.get_aitum_status(width, height)
    if status.get("success") is not True:
        raise RuntimeError("Aitum não encontrou a canvas vertical configurada.")
    if status.get("recording") is True:
        print(
            "[JOGO COMPLETO] O Aitum já estava a gravar. "
            "Não vou assumir controlo nem parar essa gravação.",
            flush=True,
        )
        return None
    if recording_directory is None or not recording_directory.is_dir():
        raise RuntimeError(
            "A pasta de gravação do Aitum não foi identificada. "
            "Define a pasta nas opções de gravação do dashboard."
        )

    baseline = snapshot_video_files(recording_directory)
    started_at = time.time()
    response = obs.start_aitum_recording(width, height)
    if response.get("success") is not True:
        raise RuntimeError("O Aitum não aceitou iniciar a gravação vertical.")

    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        live = obs.get_aitum_status(width, height)
        if live.get("success") is True and live.get("recording") is True:
            match_id = "MATCH-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6].upper()
            print(
                f"[JOGO COMPLETO] Aitum começou a gravar a partida ({width}x{height}).",
                flush=True,
            )
            return {
                "match_id": match_id,
                "started_at": started_at,
                "baseline": baseline,
                "directory": recording_directory,
                "owned": True,
            }
        time.sleep(0.4)
    raise RuntimeError("O Aitum aceitou o comando, mas não confirmou GRAVAÇÃO ATIVA.")


def stop_owned_match_recording(
    obs: ObsWebSocket,
    config: dict[str, Any],
    recording: dict[str, Any],
) -> tuple[list[Path], float]:
    """Stop only a recording started by this Observer and wait for its files to settle."""
    if not recording or recording.get("owned") is not True:
        return [], time.time()
    width = int(config["aitum"]["canvas_width"])
    height = int(config["aitum"]["canvas_height"])
    obs.stop_aitum_recording(width, height)
    deadline = time.monotonic() + 12.0
    while time.monotonic() < deadline:
        status = obs.get_aitum_status(width, height)
        if status.get("success") is True and status.get("recording") is not True:
            stopped_at = time.time()
            directory = Path(recording["directory"])
            files = wait_for_new_recordings(
                directory,
                set(recording.get("baseline") or set()),
                float(recording["started_at"]),
                stopped_at,
                timeout_seconds=float(config["recording"]["file_wait_seconds"]),
                stable_polls=2,
                poll_interval=1.0,
            )
            return files, stopped_at
        time.sleep(0.4)
    raise RuntimeError("O Aitum não confirmou o fim da gravação vertical.")


def set_aitum_backtrack_state(
    obs: ObsWebSocket,
    config: dict[str, Any],
    enabled: bool,
    timeout_seconds: float = 5.0,
    poll_interval: float = 0.2,
) -> bool:
    """Start/stop Aitum Backtrack and verify the resulting canvas state."""
    width = int(config["aitum"]["canvas_width"])
    height = int(config["aitum"]["canvas_height"])
    status = obs.get_aitum_status(width, height)
    if status.get("success") is not True:
        raise RuntimeError("Aitum não encontrou a canvas vertical configurada.")
    current = status.get("backtrack") is True
    if current == bool(enabled):
        return current

    response = (
        obs.start_aitum_backtrack(width, height)
        if enabled else obs.stop_aitum_backtrack(width, height)
    )
    if response.get("success") is not True:
        operation = "iniciar" if enabled else "parar"
        raise RuntimeError(f"O Aitum não aceitou {operation} o Backtrack.")

    deadline = time.monotonic() + max(0.1, float(timeout_seconds))
    while time.monotonic() < deadline:
        live = obs.get_aitum_status(width, height)
        if live.get("success") is True and (live.get("backtrack") is True) == bool(enabled):
            return bool(enabled)
        time.sleep(max(0.01, float(poll_interval)))

    state = "ativo" if enabled else "parado"
    raise RuntimeError(f"O Aitum não confirmou o Backtrack {state}.")


def launch_match_analysis(
    videos: list[Path],
    run_dir: Path,
    config: dict[str, Any],
    match_id: str,
) -> None:
    """Analyse exact Aitum recordings and persist every stage for recovery."""
    output_dir = run_dir / "matches" / match_id
    log_path = output_dir / "analysis-process.log"
    manifest_path = output_dir / "analysis-job.json"
    video_values = [str(path) for path in videos]
    resolved_videos: list[Path] = []

    def publish(status: str, **details: Any) -> None:
        payload = {
            "status": status,
            "match_id": match_id,
            "videos": [str(path) for path in resolved_videos] or video_values,
            "output_dir": str(output_dir),
            "log": str(log_path),
            **details,
        }
        try:
            save_match_record(run_dir, {
                "match_id": match_id,
                "event": f"analysis_{status}",
                "videos": [str(path) for path in resolved_videos] or video_values,
                "output_dir": str(output_dir),
                "log": str(log_path),
                **details,
            })
        except Exception as audit_error:
            print(
                f"[ANÁLISE PARTIDA] Não foi possível guardar o registo {status}: {audit_error}",
                flush=True,
            )
        emit_dashboard("DASHBOARD_MATCH_ANALYSIS", payload)

    def log_tail() -> str:
        try:
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            return "\n".join(lines[-35:])[-5000:]
        except OSError:
            return ""

    def run() -> None:
        try:
            resolved_videos.extend(
                Path(value).expanduser().resolve(strict=True)
                for value in video_values
            )
            if not resolved_videos:
                raise ValueError("Não foram recebidas gravações completas para analisar.")
            output_dir.mkdir(parents=True, exist_ok=True)
            publish("started")
            command = build_match_analyzer_command(
                sys.executable,
                HERE / "auto_highlights.py",
                resolved_videos,
                output_dir,
                config["ollama"]["model"],
                interval=float(config["recording"]["analysis_interval_seconds"]),
                qwen_interval=float(config["recording"]["qwen_interval_seconds"]),
                before=float(config["recording"]["before_seconds"]),
                after=float(config["recording"]["after_seconds"]),
                maximum_highlights=int(config["recording"]["maximum_highlights"]),
            )
            manifest_path.write_text(
                json.dumps({
                    "match_id": match_id,
                    "created_at": utc_now(),
                    "input_videos": [str(path) for path in resolved_videos],
                    "command": command,
                    "model": config["ollama"]["model"],
                    "recording_settings": config["recording"],
                    "output_directory": str(output_dir),
                    "log": str(log_path),
                }, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            code = run_match_analyzer(command, log_path)
            report_files = sorted(
                output_dir.glob("analysis-*/report.json"),
                key=lambda path: path.stat().st_mtime_ns,
            )
            report_path = report_files[-1] if report_files else None
            if code != 0:
                raise RuntimeError(
                    f"Analisador terminou com código {code}. "
                    f"Consulta o log: {log_path}"
                )
            if report_path is None or not report_path.is_file():
                raise RuntimeError(
                    "O analisador terminou sem criar report.json. "
                    f"Consulta o log: {log_path}"
                )

            report_data = json.loads(report_path.read_text(encoding="utf-8"))
            individual = report_data.get("individual_clips", [])
            clips = [
                str(path) for path in individual
                if isinstance(path, str) and Path(path).is_file()
            ]
            missing_clips = [
                str(path) for path in individual
                if isinstance(path, str) and not Path(path).is_file()
            ]
            publish(
                "completed",
                return_code=code,
                clips=len(clips),
                clip_files=clips,
                missing_clip_files=missing_clips,
                highlights=len(report_data.get("selected_highlights", [])),
                videos_analysed=len(report_data.get("videos", [])),
                qwen_failed_sheets=int(report_data.get("qwen_failed_sheets", 0)),
                report=str(report_path),
                report_data={
                    "model": report_data.get("model"),
                    "settings": report_data.get("settings", {}),
                    "video_reports": [
                        {
                            "file": item.get("file"),
                            "duration": (item.get("metadata") or {}).get("duration"),
                            "samples": item.get("samples"),
                            "qwen_samples": item.get("qwen_samples"),
                            "ocr_detections": len(item.get("ocr_detections") or []),
                            "qwen_failed_sheets": sum(
                                1 for sheet in item.get("sheets", [])
                                if isinstance(sheet, dict) and "error" in sheet
                            ),
                        }
                        for item in report_data.get("videos", [])
                        if isinstance(item, dict)
                    ],
                },
                log_tail=log_tail(),
            )
            print(
                f"[ANÁLISE PARTIDA] {match_id} | código={code} | "
                f"vídeos={len(report_data.get('videos', []))} | "
                f"momentos={len(report_data.get('selected_highlights', []))} | "
                f"clips={len(clips)} | saída={output_dir}",
                flush=True,
            )
        except subprocess.TimeoutExpired as exc:
            publish(
                "failed",
                error=f"Tempo limite excedido ao analisar a partida: {exc}",
                log_tail=log_tail(),
            )
            print(f"[ANÁLISE PARTIDA] Timeout {match_id}: {exc}", flush=True)
        except Exception as exc:
            publish(
                "failed",
                error=f"{type(exc).__name__}: {exc}",
                log_tail=log_tail(),
            )
            print(f"[ANÁLISE PARTIDA] Falhou {match_id}: {exc}", flush=True)

    threading.Thread(
        target=run,
        daemon=False,
        name=f"match-analysis-{match_id}",
    ).start()


def configure(config_path: Path) -> None:
    print("===== CONFIGURAÇÃO DO OBSERVADOR DMGHOSTCLIPPER =====")
    url = input("OBS WebSocket [ws://127.0.0.1:4455]: ").strip() or "ws://127.0.0.1:4455"
    password = getpass.getpass("Palavra-passe OBS WebSocket (não será guardada): ")
    client = ObsWebSocket(url, password)
    try:
        client.connect()
        print(f"OBS ligado: {client.obs_version}; WebSocket {client.websocket_version}")
        inputs = client.get_inputs()
        if not inputs:
            raise RuntimeError("O OBS não devolveu fontes de entrada.")
        print("\nFontes disponíveis:")
        for index, item in enumerate(inputs, start=1):
            print(f"  {index:2d}. {item.get('inputName')} [{item.get('inputKind')}]")
        print(
            "\nEscolhe a fonte de captura do jogo (normalmente Game Capture), "
            "não a cena inteira com webcam/overlays."
        )
        selected = int(input("Número da fonte: ").strip())
        if selected < 1 or selected > len(inputs):
            raise ValueError("Número de fonte fora da lista.")
        source_name = str(inputs[selected - 1].get("inputName", ""))
        if not source_name:
            raise ValueError("A fonte escolhida não tem nome.")
        config = default_config()
        config["obs"]["url"] = url
        config["obs"]["source_name"] = source_name
        screenshot = client.get_source_screenshot(source_name)
        width, height = image_dimensions(screenshot)
        print(f"\nImagem de teste recebida: {width}x{height}")
    finally:
        client.close()

    config_path.parent.mkdir(parents=True, exist_ok=True)
    if config_path.exists():
        raise FileExistsError(
            f"A configuração já existe e não será substituída: {config_path}"
        )
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nConfiguração guardada: {config_path}")
    print("A palavra-passe OBS não foi guardada. Será pedida ao iniciar o observador.")


def list_sources(config_path: Path, password: str) -> None:
    config = load_config(config_path)
    with ObsWebSocket(config["obs"]["url"], password) as obs:
        print(f"OBS {obs.obs_version} / WebSocket {obs.websocket_version}")
        for item in obs.get_inputs():
            print(f"{item.get('inputName')} [{item.get('inputKind')}]")


def doctor(config_path: Path, password: str) -> int:
    config = load_config(config_path)
    print("===== DIAGNÓSTICO DMGHOSTCLIPPER REALTIME =====")
    print("\n[1/4] OBS WebSocket")
    with ObsWebSocket(config["obs"]["url"], password) as obs:
        version = obs.get_version()
        print(
            f"OK: OBS {version.get('obsVersion')} / WebSocket "
            f"{version.get('obsWebSocketVersion')}"
        )
        inputs = obs.get_inputs()
        names = {str(item.get("inputName")) for item in inputs}
        source = config["obs"]["source_name"]
        if source not in names:
            raise RuntimeError(
                f"A fonte configurada '{source}' já não existe. Executa configure.ps1."
            )
        image = obs.get_source_screenshot(source)
        width, height = image_dimensions(image)
        print(f"OK: fonte '{source}', imagem {width}x{height}")
        try:
            replay_active = obs.get_replay_buffer_status()
            print("[OBS NORMAL] Replay Buffer: ativo" if replay_active else "[OBS NORMAL] Replay Buffer: inativo (não usado para os clips Aitum)")
        except Exception:
            replay_active = False
            print("[OBS NORMAL] Replay Buffer indisponível (não é usado para os clips Aitum).")
        aitum_status_data: dict[str, Any] = {}
        aitum_connected = False
        try:
            aitum_version = obs.get_aitum_version()
            aitum_width = int(config["aitum"]["canvas_width"])
            aitum_height = int(config["aitum"]["canvas_height"])
            aitum_status = obs.get_aitum_status(aitum_width, aitum_height)
            backtrack_state = "ativo" if aitum_status.get("backtrack") is True else "inativo"
            print(
                f"Aitum Vertical {aitum_version} | Canvas {aitum_width}x{aitum_height} "
                f"| Backtrack {backtrack_state}"
            )
            if not version_at_least(aitum_version, (1, 6, 7)):
                print("AVISO: para OBS 33, atualiza o Aitum Vertical para 1.6.7 ou superior (correção de Backtrack).")
        except Exception as exc:
            print(f"AVISO: Aitum Vertical não disponível via WebSocket: {exc}")
    print("\n[2/4] Windows OCR")
    ocr = probe_ocr()
    print(f"OK: {ocr.get('language')} disponível | processamento de imagem em memória OK")
    print("\n[3/4] Ollama e modelo de visão")
    model = probe_ollama(config["ollama"]["model"])
    print(f"OK: Ollama {model['version']} | {model['model']} | visão")
    print("\n[4/4] Armazenamento")
    output = Path(config["storage"]["directory"]).expanduser()
    output.mkdir(parents=True, exist_ok=True)
    print(f"OK: {output}")
    print("\nDiagnóstico concluído. Não foram guardados clips nem alteradas definições OBS.")
    return 0


def run_observer(
    config_path: Path,
    password: str,
    auto_save: bool,
    benchmark_mode: bool = False,
) -> int:
    config = load_config(config_path)
    source_name = str(config["obs"]["source_name"])
    run_dir = create_event_directory(Path(config["storage"]["directory"]).expanduser())
    print(f"Resultados locais desta sessão: {run_dir}")
    print(f"Fonte OBS: {source_name}")
    if benchmark_mode:
        print("Modo: BENCHMARK (OCR + Qwen + sequências V6; ações Aitum desativadas).")
    elif auto_save:
        print("Modo: GUARDA AUTOMÁTICA")
    else:
        print("Modo: OBSERVAÇÃO (OCR sem análise Qwen nem clips).")
    print("O jogo e a imagem apresentada no ecrã não são alterados.")
    print("Ollama só é contactado em 127.0.0.1:11434. Ctrl+C para terminar.")

    obs = ObsWebSocket(config["obs"]["url"], password, timeout=10)
    worker: WindowsOCR | None = None
    active_candidate: dict[str, Any] | None = None
    run_started = time.monotonic()
    stop_file = run_dir / ".dashboard-stop"
    mode_control_file = run_dir / ".recording-mode.json"
    recording_mode = "backtrack" if auto_save else "off"
    mode_control_file.write_text(json.dumps({
        "mode": recording_mode, "action": "none", "command_id": "initial",
        "recording_directory": "",
    }, ensure_ascii=False), encoding="utf-8")
    pending_recording_mode: str | None = None
    last_mode_command_id = "initial"
    recording_directory: Path | None = None
    recording_directory_source = "não identificada"
    aitum_backtrack_auto_start: bool | None = None
    aitum_backtrack_config_source = "não identificada"
    match_detector = MatchLifecycleDetector(window_size=5, start_confirmations=3, end_confirmations=3)
    active_match_recording: dict[str, Any] | None = None
    pending: list[tuple[Future[dict[str, Any]], dict[str, Any]]] = []
    scheduled_save: dict[str, Any] | None = None
    kill_sequence_tracker = KillSequenceTracker(gap_seconds=KILL_SEQUENCE_GAP_SECONDS)
    mode_generation = 0
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="qwen-review")
    frame_history: deque[bytes] = deque(maxlen=3)
    interval = max(float(config["capture"]["interval_seconds"]), 0.25)
    last_debug_ocr_text = ""
    next_tick = time.monotonic()
    stop_reason = "normal"
    benchmark_media_clock = False
    benchmark_media_duration_seconds: float | None = None
    last_media_log_seconds: float | None = None

    def close_active_kill_sequence(saved_during_shutdown: bool = False) -> None:
        sequence = kill_sequence_tracker.close_now()
        if sequence is not None:
            save_kill_sequence(
                obs, sequence, run_dir, config["aitum"],
                saved_during_shutdown=saved_during_shutdown,
                benchmark_mode=benchmark_mode,
            )
        kill_sequence_tracker.reset()

    def route_approved_backtrack_result(
        candidate: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        """Route confirmed individual kills into sequences; other highlights stay separate."""
        nonlocal scheduled_save
        individual_kill = has_individual_kill_signal(candidate)
        if individual_kill:
            kill_result = result if is_individual_elimination(result) else {
                **result, "category": "elimination"
            }
            completed_sequence = kill_sequence_tracker.add_kill(candidate, kill_result)
            if completed_sequence is not None:
                save_kill_sequence(
                    obs, completed_sequence, run_dir, config["aitum"],
                    benchmark_mode=benchmark_mode,
                )

            # A Double/Triple Kill banner may coexist with an individual kill toast
            # in the same OCR sample. Keep it as a modifier, never as another kill.
            for modifier_category in (
                "double_kill", "triple_kill", "quad_kill", "fury_kill", "multi_kill"
            ):
                if modifier_category in set(candidate.get("signals", [])):
                    kill_sequence_tracker.add_modifier(
                        candidate, {"category": modifier_category,
                                    "event_summary": "Banner HUD associado como modificador."}
                    )

            emit_dashboard("DASHBOARD_BATCH", {
                "event_count": kill_sequence_tracker.active_event_count,
                "event_ids": kill_sequence_tracker.active_event_ids,
                "sequence_pending": kill_sequence_tracker.active_event_count >= 2,
                "remaining_seconds": max(
                    0.0,
                    (kill_sequence_tracker.due_at or time.monotonic()) - time.monotonic(),
                ),
                "quiet_seconds": KILL_SEQUENCE_GAP_SECONDS,
            })
            print(
                f"[ELIMINAÇÃO] {candidate['event_id']} | "
                f"{kill_sequence_tracker.active_event_count} no grupo ativo.",
                flush=True,
            )
            return

        if is_sequence_modifier(result):
            attached = kill_sequence_tracker.add_modifier(candidate, result)
            print(
                f"[MODIFICADOR] {result.get('category')} | "
                f"{'associado à sequência' if attached else 'guardado como evidência'}; "
                "não conta como eliminação.",
                flush=True,
            )
            return

        quiet_seconds = float(config["analysis"]["clip_quiet_seconds"])
        scheduled_save, merged = queue_clip_batch(
            scheduled_save, candidate, result, quiet_seconds
        )
        event_count = scheduled_save["candidate"]["event_count"]
        emit_dashboard("DASHBOARD_BATCH", {
            "event_count": event_count,
            "event_ids": scheduled_save["candidate"].get("event_ids", []),
            "remaining_seconds": max(
                0.0, scheduled_save["due_at"] - time.monotonic()
            ),
            "quiet_seconds": quiet_seconds,
        })
        if merged:
            print(
                f"[CLIP AGRUPADO] {event_count} eventos não-kill; "
                f"janela reiniciada para {quiet_seconds:.0f}s sem novos eventos.",
                flush=True,
            )
        else:
            print(
                f"[CLIP PENDENTE] Evento não-kill; "
                f"a aguardar {quiet_seconds:.0f}s sem novos eventos.",
                flush=True,
            )

    def begin_detected_match(signal: str, origin: str = "ocr") -> None:
        nonlocal active_match_recording
        if recording_mode != "full":
            return
        if not auto_save:
            emit_dashboard("DASHBOARD_MATCH", {
                "status": "error",
                "event": "mode_disabled",
                "error": "Jogo completo está desativado em modo de observação sem gravação (-ObserveOnly).",
            })
            return
        if active_match_recording and active_match_recording.get("owned") is True:
            print("[JOGO COMPLETO] Já existe uma gravação desta sessão em curso.", flush=True)
            return
        try:
            active_match_recording = start_owned_match_recording(
                obs, config, recording_directory
            )
            if active_match_recording is None:
                emit_dashboard("DASHBOARD_MATCH", {
                    "status": "external_recording",
                    "signal": signal,
                    "message": "O Aitum já estava a gravar; o Observer não assumiu controlo.",
                })
                return
            record = {
                "match_id": active_match_recording["match_id"],
                "event": "recording_started",
                "signal": signal,
                "origin": origin,
                "recording_directory": str(recording_directory),
                "canvas_width": int(config["aitum"]["canvas_width"]),
                "canvas_height": int(config["aitum"]["canvas_height"]),
            }
            save_match_record(run_dir, record)
            emit_dashboard("DASHBOARD_MATCH", {
                "status": "recording",
                "event": "started",
                "match_id": active_match_recording["match_id"],
                "signal": signal,
                "recording_directory": str(recording_directory),
            })
        except Exception as exc:
            active_match_recording = None
            emit_dashboard("DASHBOARD_MATCH", {
                "status": "error",
                "event": "start_failed",
                "signal": signal,
                "error": str(exc),
            })
            print(f"[JOGO COMPLETO] Não foi possível iniciar: {exc}", flush=True)

    def finish_detected_match(signal: str, origin: str = "ocr") -> bool:
        nonlocal active_match_recording
        recording = active_match_recording
        stop_completed = not (recording and recording.get("owned") is True)
        if recording and recording.get("owned") is True:
            match_id = str(recording["match_id"])
            emit_dashboard("DASHBOARD_MATCH", {
                "status": "closing",
                "event": "stopping",
                "match_id": match_id,
                "signal": signal,
            })
            try:
                videos, stopped_at = stop_owned_match_recording(obs, config, recording)
                save_match_record(run_dir, {
                    "match_id": match_id,
                    "event": "recording_stopped",
                    "signal": signal,
                    "origin": origin,
                    "stopped_at": datetime.fromtimestamp(stopped_at).astimezone().isoformat(),
                    "videos": [str(path) for path in videos],
                })
                active_match_recording = None
                stop_completed = True
                if videos:
                    emit_dashboard("DASHBOARD_MATCH", {
                        "status": "analysing",
                        "event": "stopped",
                        "match_id": match_id,
                        "videos": [str(path) for path in videos],
                    })
                    launch_match_analysis(videos, run_dir, config, match_id)
                else:
                    message = (
                        "A gravação terminou, mas não foi encontrado um ficheiro novo "
                        "na pasta do Aitum. Confirma o Recording Path e as subpastas."
                    )
                    save_match_record(run_dir, {
                        "match_id": match_id,
                        "event": "recording_file_not_found",
                        "signal": signal,
                        "origin": origin,
                        "stopped_at": datetime.fromtimestamp(stopped_at).astimezone().isoformat(),
                        "recording_directory": str(recording["directory"]),
                        "error": message,
                    })
                    emit_dashboard("DASHBOARD_MATCH", {
                        "status": "error",
                        "event": "file_not_found",
                        "match_id": match_id,
                        "message": message,
                        "recording_directory": str(recording["directory"]),
                    })
                    print(
                        f"[JOGO COMPLETO] Não encontrei o ficheiro final em {recording['directory']}.",
                        flush=True,
                    )
            except Exception as exc:
                # Keep ownership so a retry (or shutdown) can stop only our output.
                stop_completed = False
                emit_dashboard("DASHBOARD_MATCH", {
                    "status": "error",
                    "event": "stop_failed",
                    "match_id": match_id,
                    "error": str(exc),
                })
                print(f"[JOGO COMPLETO] Falha ao fechar gravação {match_id}: {exc}", flush=True)
        return stop_completed

    def emit_mode_status(error: str | None = None) -> None:
        payload = {
            "observer": True,
            "recording_mode": recording_mode,
            "pending_recording_mode": None,
            "aitum_connected": aitum_connected,
            "backtrack": backtrack_active,
            "recording": bool(active_match_recording and active_match_recording.get("owned")),
            "recording_directory": str(recording_directory) if recording_directory else "",
            "backtrack_auto_start": aitum_backtrack_auto_start,
            "backtrack_auto_start_source": aitum_backtrack_config_source,
            "match_state": "recording" if match_detector.in_match else "idle",
        }
        if error:
            payload["error"] = error
        emit_dashboard("DASHBOARD_STATUS", payload)

    def apply_recording_control(control: dict[str, Any]) -> None:
        nonlocal source_name, recording_mode, pending_recording_mode, recording_directory, recording_directory_source
        nonlocal last_mode_command_id, scheduled_save, active_candidate, mode_generation, backtrack_active
        nonlocal last_debug_ocr_text
        command_id = str(control.get("command_id") or "")
        if not command_id or command_id == last_mode_command_id:
            return
        last_mode_command_id = command_id

        requested_source = str(control.get("source_name") or "").strip()
        if requested_source and requested_source != source_name:
            try:
                source_width, source_height = validate_obs_source(
                    obs,
                    requested_source,
                    config["capture"],
                )
                previous_source = source_name
                close_active_kill_sequence()
                source_name = requested_source
                frame_history.clear()
                active_candidate = None
                scheduled_save = None
                last_debug_ocr_text = ""
                mode_generation += 1
                emit_dashboard("DASHBOARD_BATCH", {"clear": True})
                emit_dashboard("DASHBOARD_SOURCE", {
                    "status": "changed",
                    "source_name": source_name,
                    "previous_source": previous_source,
                    "width": source_width,
                    "height": source_height,
                })
                print(
                    f"[FONTE] Análise alterada de '{previous_source}' para '{source_name}' "
                    f"({source_width}x{source_height}).",
                    flush=True,
                )
            except Exception as exc:
                emit_dashboard("DASHBOARD_SOURCE", {
                    "status": "error",
                    "source_name": source_name,
                    "error": f"Não foi possível mudar para '{requested_source}': {exc}",
                })
                print(f"[FONTE] Falha ao mudar para '{requested_source}': {exc}", flush=True)

        requested_directory = str(control.get("recording_directory") or "").strip()
        if requested_directory:
            candidate = Path(os.path.expandvars(requested_directory)).expanduser()
            if not candidate.is_dir():
                emit_dashboard("DASHBOARD_MATCH", {
                    "status": "error",
                    "event": "invalid_recording_directory",
                    "error": f"A pasta não existe: {candidate}",
                })
            elif (
                recording_directory is not None
                and candidate.resolve() != recording_directory.resolve()
            ):
                emit_dashboard("DASHBOARD_MATCH", {
                    "status": "error",
                    "event": "recording_directory_mismatch",
                    "error": (
                        f"A pasta escolhida ({candidate}) difere da pasta real do Aitum "
                        f"({recording_directory}). Altera o Recording Path no Aitum ou mantém a pasta detetada."
                    ),
                    "recording_directory": str(recording_directory),
                })
            elif (
                recording_directory is None
                and "definições avançadas" in recording_directory_source.lower()
            ):
                emit_dashboard("DASHBOARD_MATCH", {
                    "status": "error",
                    "event": "aitum_path_not_configured",
                    "error": (
                        "O Aitum está em definições avançadas com Recording Path vazio. "
                        "Selecionar uma pasta no Observer não altera essa definição; configura-a no Aitum Vertical."
                    ),
                })
            else:
                recording_directory = candidate.resolve()
                recording_directory_source = "selecionada no dashboard"
                emit_dashboard("DASHBOARD_MATCH", {
                    "status": "folder_ready",
                    "recording_directory": str(recording_directory),
                })
                if (
                    recording_mode == "full"
                    and control.get("mode") == recording_mode
                    and match_detector.in_match
                    and not active_match_recording
                ):
                    begin_detected_match(match_detector.last_signal or "JOGO JÁ EM CURSO", "folder_selected")

        requested_mode = control.get("mode")
        if benchmark_mode and requested_mode == "full":
            error = "O modo Jogo Completo está bloqueado durante o benchmark; usa apenas Backtrack lógico."
            emit_mode_status(error)
            requested_mode = recording_mode

        if requested_mode in {"backtrack", "full"} and not auto_save:
            error = "A gravação automática está desativada neste arranque do Observer."
            emit_mode_status(error)
            requested_mode = recording_mode

        if requested_mode in {"off", "backtrack", "full"} and requested_mode != recording_mode:
            previous_mode = recording_mode
            may_switch = True
            switch_error: str | None = None

            # Leaving Full Match must close only a recording owned by this Observer.
            if previous_mode == "full" and requested_mode != "full":
                if active_match_recording and active_match_recording.get("owned") is True:
                    may_switch = finish_detected_match(
                        "MODO JOGO COMPLETO DESATIVADO", "dashboard_toggle"
                    )

            if may_switch:
                try:
                    # Benchmark mode changes only the Observer's logical mode;
                    # it never starts or stops the real Aitum Backtrack buffer.
                    if not benchmark_mode:
                        backtrack_active = set_aitum_backtrack_state(
                            obs, config, requested_mode == "backtrack"
                        )
                except Exception as exc:
                    error = f"Não foi possível alterar o Backtrack do Aitum: {exc}"
                    if previous_mode == "backtrack" and requested_mode == "off":
                        error += (
                            " Se o Backtrack voltou a ficar ativo, verifica o arranque automático do Aitum: "
                            "desativa 'Backtrack runs while streaming/recording' em Aitum Vertical → "
                            "Settings → General → Backtrack e confirma que o botão Always On do dock "
                            "Aitum está desligado."
                        )
                        if aitum_backtrack_auto_start is True:
                            error += (
                                " A configuração guardada da canvas confirma que o arranque automático está ativo."
                            )
                        elif aitum_backtrack_auto_start is None:
                            error += (
                                " O Observer não conseguiu ler essa definição; confirma-a manualmente no Aitum."
                            )
                    # If Full Match was already stopped, remain safely OFF.
                    recording_mode = "off" if previous_mode == "full" else previous_mode
                    switch_error = error
                    may_switch = False

            if not may_switch:
                emit_mode_status(
                    switch_error
                    or "A alteração de modo foi cancelada; a captura anterior continua selecionada."
                )
            else:
                if recording_mode == "backtrack":
                    close_active_kill_sequence()
                recording_mode = requested_mode
                pending_recording_mode = None
                mode_generation += 1
                active_candidate = None
                scheduled_save = None
                emit_dashboard("DASHBOARD_BATCH", {"clear": True})
                print(
                    f"[MODO] {recording_mode.upper()} "
                    f"{'desligado' if recording_mode == 'off' else 'ativado'}.",
                    flush=True,
                )
                emit_mode_status()
                if recording_mode == "full" and match_detector.in_match and not active_match_recording:
                    begin_detected_match(match_detector.last_signal or "JOGO JÁ EM CURSO", "mode_switch")

        action = str(control.get("action") or "none")
        if action == "force_start":
            if recording_mode == "full":
                if not match_detector.in_match:
                    transition = match_detector.force_start("INÍCIO MANUAL")
                    signal = transition.signal
                else:
                    signal = "REINÍCIO MANUAL / RETENTATIVA"
                if not active_match_recording:
                    begin_detected_match(signal, "manual")
        elif action == "force_end":
            if match_detector.in_match or (
                active_match_recording and active_match_recording.get("owned") is True
            ):
                transition = match_detector.force_end("FIM MANUAL")
                finish_detected_match(transition.signal, "manual")

    try:
        obs.connect()
        version = obs.get_version()
        inputs = obs.get_inputs()
        dims = validate_obs_source(obs, source_name, config["capture"], inputs=inputs)
        print(
            f"Ligado ao OBS {version.get('obsVersion')}; captura {dims[0]}x{dims[1]}."
        )
        print("[OCR] A iniciar Windows OCR en-US...")
        worker = WindowsOCR("en-US")
        probe = worker.request({"probe": True}, timeout=15)
        available_languages = [str(x).lower() for x in probe.get("available_languages", [])]
        if not probe.get("available") or (
            "en-us" not in available_languages
            and not any(x.startswith("en-") for x in available_languages)
        ):
            raise RuntimeError("O Windows OCR inglês não está disponível.")
        test_ocr_image_processing(worker)
        print("[OCR] Teste de imagem em memória concluído.")

        if benchmark_mode:
            model = {
                "model": config["ollama"]["model"],
                "version": None,
                "capabilities": [],
            }
            print(
                "[OLLAMA] Não é necessário no benchmark ordinal; as kills são "
                "confirmadas pelo OCR, sem chamadas Qwen.",
                flush=True,
            )
        else:
            print("[OLLAMA] A verificar modelo local...")
            model = probe_ollama(config["ollama"]["model"])
            print(f"[OLLAMA] {model['model']} disponível com visão.")

        if benchmark_mode:
            try:
                initial_media_status = obs.get_media_input_status(source_name)
                benchmark_media_clock = True
                benchmark_media_duration_seconds = media_input_position_seconds(
                    initial_media_status, "mediaDuration"
                )
                initial_position = media_input_position_seconds(initial_media_status)
                initial_state = str(initial_media_status.get("mediaState") or "desconhecido")
                print(
                    f"[BENCHMARK] Relógio OBS Media Source disponível | estado={initial_state} | "
                    f"posição={initial_position if initial_position is not None else 'n/d'}s | "
                    f"duração={benchmark_media_duration_seconds if benchmark_media_duration_seconds is not None else 'n/d'}s.",
                    flush=True,
                )
            except Exception as exc:
                benchmark_media_clock = False
                print(
                    f"[BENCHMARK] Não foi possível obter a posição da Media Source; "
                    f"vou usar o relógio interno do Observer. Detalhe: {exc}",
                    flush=True,
                )

        try:
            aitum_version = obs.get_aitum_version()
            aitum_width = int(config["aitum"]["canvas_width"])
            aitum_height = int(config["aitum"]["canvas_height"])
            aitum_status = obs.get_aitum_status(aitum_width, aitum_height)
            aitum_status_data = dict(aitum_status)
            aitum_connected = aitum_status.get("success") is True
            backtrack_active = (
                aitum_status.get("success") is True
                and aitum_status.get("backtrack") is True
            )
            print(
                f"[AITUM] Vertical {aitum_version} | Canvas {aitum_width}x{aitum_height} | "
                f"Backtrack {'ativo' if backtrack_active else 'inativo'}."
            )
            if not version_at_least(aitum_version, (1, 6, 7)):
                print("[AVISO AITUM] Aitum < 1.6.7: atualiza o plugin para OBS 33 antes de testar guardados.")
        except Exception as exc:
            if auto_save and not benchmark_mode:
                raise RuntimeError(
                    "Não foi possível comunicar com o Aitum Vertical pelo OBS WebSocket. "
                    "Confirma que o plugin está instalado/ativo e que o OBS WebSocket está ligado. "
                    f"Detalhe: {exc}"
                ) from exc
            backtrack_active = False
            aitum_status_data = {}
            aitum_connected = False
            print(f"[AITUM] Não detetado nesta sessão: {exc}")

        try:
            aitum_backtrack_auto_start, aitum_backtrack_config_source = read_aitum_backtrack_auto_start(
                os.environ.get("APPDATA", str(Path.home())),
                int(config["aitum"]["canvas_width"]),
                int(config["aitum"]["canvas_height"]),
            )
            if aitum_backtrack_auto_start is True:
                print(
                    "[AVISO AITUM] O arranque automático de Backtrack durante transmissão/gravação está ativo. "
                    "O Aitum pode reativar o buffer depois de um comando STOP; desativa essa opção "
                    "em Settings → General → Backtrack para o Observer controlar o ligar/desligar.",
                    flush=True,
                )
        except Exception as exc:
            aitum_backtrack_auto_start = None
            aitum_backtrack_config_source = str(exc)
            print(f"[AVISO AITUM] Não foi possível verificar o arranque automático de Backtrack: {exc}", flush=True)

        if auto_save and not benchmark_mode:
            try:
                backtrack_active = set_aitum_backtrack_state(obs, config, True)
                aitum_status_data["backtrack"] = backtrack_active
                if backtrack_active:
                    print("[AITUM] Backtrack iniciado/confirmado para o modo predefinido.", flush=True)
            except Exception as exc:
                recording_mode = "off"
                aitum_status_data["backtrack"] = False
                print(f"[AVISO AITUM] Não foi possível iniciar Backtrack; modos desligados: {exc}", flush=True)
        elif benchmark_mode:
            print(
                "[BENCHMARK] Backtrack real não será iniciado, parado nem utilizado; "
                "os pedidos de clips serão apenas registados.",
                flush=True,
            )
        else:
            recording_mode = "off"
            print("[AITUM] Modo de observação: nenhum modo de captura será iniciado.", flush=True)

        try:
            recording_directory, recording_directory_source = discover_aitum_recording_directory(
                os.environ.get("APPDATA", str(Path.home())),
                int(config["aitum"]["canvas_width"]),
                int(config["aitum"]["canvas_height"]),
                fallback=obs.get_record_directory,
                override=config["recording"]["directory"] or None,
            )
            if recording_directory:
                print(
                    f"[AITUM] Pasta de gravação vertical: {recording_directory} "
                    f"({recording_directory_source})",
                    flush=True,
                )
            else:
                print(f"[AITUM] Pasta de gravação vertical não identificada: {recording_directory_source}", flush=True)
        except Exception as exc:
            recording_directory = None
            recording_directory_source = str(exc)
            print(f"[AITUM] Não foi possível descobrir a pasta de gravação: {exc}", flush=True)
        if benchmark_mode:
            print("[BENCHMARK] Análise V6 ativa; nenhuma gravação ou alteração do Aitum será executada.")
        elif not auto_save:
            print("[AITUM] Modo de observação: não há análise Qwen nem pedidos Backtrack.")

        emit_dashboard("DASHBOARD_READY", {
            "observer": True,
            "source_name": source_name,
            "source_inputs": inputs,
            "aitum_connected": aitum_connected,
            "backtrack": aitum_status_data.get("backtrack") is True,
            "recording": aitum_status_data.get("recording") is True,
            "streaming": aitum_status_data.get("streaming") is True,
            "canvas_width": int(config["aitum"]["canvas_width"]),
            "canvas_height": int(config["aitum"]["canvas_height"]),
            "stop_file": str(stop_file),
            "mode_file": str(mode_control_file),
            "run_directory": str(run_dir),
            "capture_width": dims[0],
            "capture_height": dims[1],
            "ocr_language": str(probe.get("language") or "en-US"),
            "ollama_model": str(model.get("model") or config["ollama"]["model"]),
            "ollama_version": model.get("version"),
            "ollama_url": config["ollama"]["url"],
            "benchmark_mode": benchmark_mode,
            "media_clock_enabled": benchmark_media_clock,
            "media_duration_seconds": benchmark_media_duration_seconds,
            "capture_interval_seconds": interval,
            "analysis_interval_seconds": config["recording"]["analysis_interval_seconds"],
            "qwen_interval_seconds": config["recording"]["qwen_interval_seconds"],
            "recording_settings": config["recording"],
            "recording_mode": recording_mode,
            "pending_recording_mode": None,
            "recording_directory": str(recording_directory) if recording_directory else "",
            "recording_directory_source": recording_directory_source,
            "backtrack_auto_start": aitum_backtrack_auto_start,
            "backtrack_auto_start_source": aitum_backtrack_config_source,
            "match_state": "idle",
        })
        last_status_poll = time.monotonic()

        print(
            f"\nA observar a cada {interval:.2f}s. "
            "Só contadores ordinais de KILL iniciam eventos; banners são metadados.\n",
            flush=True,
        )

        while True:
            if stop_file.exists():
                try:
                    stop_file.unlink()
                except OSError:
                    pass
                stop_reason = "stopped_from_dashboard"
                print("[DASHBOARD] Pedido de paragem recebido.", flush=True)
                break

            loop_started = time.monotonic()
            now_utc = utc_now()
            control = read_recording_control(mode_control_file)
            apply_recording_control(control)

            media_status: dict[str, Any] | None = None
            media_position_seconds: float | None = None
            media_state: str | None = None
            media_ended = False
            if benchmark_mode and benchmark_media_clock:
                try:
                    media_status = obs.get_media_input_status(source_name)
                    media_position_seconds = media_input_position_seconds(media_status)
                    media_state_value = media_status.get("mediaState")
                    media_state = str(media_state_value) if media_state_value else None
                    live_duration = media_input_position_seconds(media_status, "mediaDuration")
                    if live_duration is not None:
                        benchmark_media_duration_seconds = live_duration
                    media_ended = media_state == "OBS_MEDIA_STATE_ENDED"
                    if media_position_seconds is not None and (
                        last_media_log_seconds is None
                        or abs(media_position_seconds - last_media_log_seconds) >= 5.0
                        or media_ended
                    ):
                        write_jsonl(run_dir / "media-clock.jsonl", {
                            "observed_at": now_utc,
                            "video_time_seconds": media_position_seconds,
                            "media_duration_seconds": benchmark_media_duration_seconds,
                            "media_state": media_state,
                        })
                        last_media_log_seconds = media_position_seconds
                except Exception as exc:
                    benchmark_media_clock = False
                    print(
                        f"[BENCHMARK] Relógio Media Source deixou de estar disponível; "
                        f"os próximos tempos usam o relógio interno. Detalhe: {exc}",
                        flush=True,
                    )

            image_data, ocr_text, image_size, ocr_result = capture_ocr(
                obs, worker, source_name, config["capture"]
            )
            frame_history.append(image_data)
            ocr_word_boxes = extract_ocr_words(ocr_result)
            signals = detect_hud_signals(ocr_text, ocr_word_boxes)
            last_debug_ocr_text = log_ocr_debug_sample(
                run_dir,
                last_debug_ocr_text,
                now_utc,
                ocr_text,
                signals,
                image_size,
                ocr_word_boxes,
                media_position_seconds=media_position_seconds,
                media_state=media_state,
                media_duration_seconds=benchmark_media_duration_seconds,
            )
            now = time.monotonic()
            transition = match_detector.observe(ocr_text)
            if transition is not None:
                if transition.event == "started":
                    close_active_kill_sequence()
                    save_match_record(run_dir, {
                        "event": "match_detected",
                        "signal": transition.signal,
                        "confirmations": transition.confirmations,
                        "recording_mode": recording_mode,
                    })
                    emit_dashboard("DASHBOARD_MATCH", {
                        "status": "match_started",
                        "event": "detected_start",
                        "signal": transition.signal,
                        "recording_mode": recording_mode,
                    })
                    print(
                        f"[PARTIDA] Início confirmado por OCR: {transition.signal}.",
                        flush=True,
                    )
                    begin_detected_match(transition.signal)
                elif transition.event == "ended":
                    close_active_kill_sequence()
                    save_match_record(run_dir, {
                        "event": "match_detected_end",
                        "signal": transition.signal,
                        "confirmations": transition.confirmations,
                        "recording_mode": recording_mode,
                    })
                    emit_dashboard("DASHBOARD_MATCH", {
                        "status": "match_ended",
                        "event": "detected_end",
                        "signal": transition.signal,
                        "recording_mode": recording_mode,
                    })
                    print(
                        f"[PARTIDA] Fim confirmado por OCR: {transition.signal}.",
                        flush=True,
                    )
                    finish_detected_match(transition.signal)

            group_gap = float(config["analysis"]["candidate_group_gap_seconds"])
            if should_collect_hud_candidate(signals, active_candidate):
                # A changed ordinal is a new kill event even when the
                # previous toast has not yet reached the generic 2.5s quiet gap.
                if (
                    active_candidate is not None
                    and should_split_active_kill_candidate(
                        active_candidate, ocr_text, signals
                    )
                ):
                    candidate = active_candidate
                    active_candidate = None
                    candidate["notification_duration_seconds"] = max(
                        0.0, candidate["last_seen_monotonic"] - candidate["first_seen_monotonic"]
                    )
                    if recording_mode == "full":
                        log_full_mode_live_event(candidate, run_dir)
                    elif recording_mode == "backtrack":
                        persist_candidate_images(candidate, run_dir)
                        finalize_candidate(
                            candidate, executor, config, pending,
                            int(config["analysis"]["max_pending_qwen"]), run_dir,
                            (auto_save and not benchmark_mode),
                        )

                # A continuous HUD toast remains one candidate when its kill
                # identity remains stable across consecutive screenshots.
                if (
                    active_candidate is not None
                    and now - active_candidate["last_seen_monotonic"] > group_gap
                ):
                    candidate = active_candidate
                    active_candidate = None
                    candidate["notification_duration_seconds"] = max(
                        0.0, candidate["last_seen_monotonic"] - candidate["first_seen_monotonic"]
                    )
                    if recording_mode == "full":
                        log_full_mode_live_event(candidate, run_dir)
                    elif recording_mode == "backtrack":
                        persist_candidate_images(candidate, run_dir)
                        finalize_candidate(
                            candidate, executor, config, pending,
                            int(config["analysis"]["max_pending_qwen"]), run_dir,
                            (auto_save and not benchmark_mode),
                        )

                if active_candidate is None:
                    active_candidate = {
                        "event_id": "EVT-" + uuid.uuid4().hex[:10].upper(),
                        "observed_at": now_utc,
                        "elapsed_seconds": (
                            media_position_seconds
                            if benchmark_mode and media_position_seconds is not None
                            else now - run_started
                        ),
                        "video_time_seconds": media_position_seconds,
                        "timing_source": (
                            "obs_media_cursor"
                            if benchmark_mode and media_position_seconds is not None
                            else "observer_monotonic"
                        ),
                        "first_seen_monotonic": now,
                        "last_seen_monotonic": now,
                        "signals": list(signals),
                        "individual_kill_signature": individual_kill_signature(ocr_text),
                        "kill_ordinal": ordinal_kill_number(ocr_text),
                        "ocr_text": ocr_text,
                        "ocr_word_boxes": ocr_word_boxes,
                        "images": list(frame_history),
                        "recording_mode": recording_mode,
                        "mode_generation": mode_generation,
                    }
                else:
                    active_candidate["last_seen_monotonic"] = now
                    active_candidate["signals"] = sorted(
                        set(active_candidate["signals"]).union(signals)
                    )
                    set_candidate_kill_timestamp(
                        active_candidate,
                        ocr_text,
                        signals,
                        now,
                        run_started,
                        now_utc,
                        benchmark_mode=benchmark_mode,
                        media_position_seconds=media_position_seconds,
                    )
                    normalized = normalize_hud_text(ocr_text)
                    previous = normalize_hud_text(active_candidate["ocr_text"])
                    if normalized and normalized not in previous:
                        active_candidate["ocr_text"] = (
                            active_candidate["ocr_text"] + "\n" + ocr_text
                        )[-3000:]
                    active_candidate["images"] = list(frame_history)
                    active_candidate["ocr_word_boxes"] = ocr_word_boxes
            elif (
                active_candidate is not None
                and now - active_candidate["last_seen_monotonic"] >= group_gap
            ):
                candidate = active_candidate
                active_candidate = None
                candidate["notification_duration_seconds"] = max(
                    0.0, candidate["last_seen_monotonic"] - candidate["first_seen_monotonic"]
                )
                if recording_mode == "full":
                    log_full_mode_live_event(candidate, run_dir)
                elif recording_mode == "backtrack":
                    persist_candidate_images(candidate, run_dir)
                    finalize_candidate(
                        candidate,
                        executor,
                        config,
                        pending,
                        int(config["analysis"]["max_pending_qwen"]),
                        run_dir,
                        (auto_save and not benchmark_mode),
                    )

            finished: list[tuple[Future[dict[str, Any]], dict[str, Any]]] = [
                pair for pair in pending if pair[0].done()
            ]
            for future, candidate in finished:
                pending.remove((future, candidate))
                qwen_result: dict[str, Any] | None = None
                error: str | None = None
                saved_path: str | None = None
                try:
                    qwen_result = future.result()
                    if isinstance(qwen_result, dict):
                        emit_dashboard("DASHBOARD_EVENT", {
                            "event_id": candidate["event_id"],
                            "category": qwen_result.get("category", "unknown"),
                            "decision": qwen_result.get("decision", "uncertain"),
                            "summary": qwen_result.get("event_summary", ""),
                            "signals": candidate.get("signals", []),
                            "source": (
                                "HUD OCR" if candidate.get("decision_source") == "hud_ocr" else "QWEN"
                            ),
                            "observed_at": candidate.get("observed_at"),
                        })
                    if (
                        auto_save
                        and recording_mode == "backtrack"
                        and candidate.get("recording_mode") == "backtrack"
                        and candidate.get("mode_generation") == mode_generation
                        and qwen_result.get("decision") == "save_clip"
                    ):
                        route_approved_backtrack_result(candidate, qwen_result)
                except Exception as exc:
                    error = str(exc)
                    emit_dashboard("DASHBOARD_EVENT", {
                        "event_id": candidate["event_id"],
                        "category": "unknown",
                        "decision": "uncertain",
                        "summary": f"Candidato detetado, mas não classificado pelo Qwen: {error[:180]}",
                        "signals": candidate.get("signals", []),
                        "source": "QWEN/ERRO",
                        "observed_at": candidate.get("observed_at"),
                    })
                log_candidate_result(
                    run_dir, candidate, qwen_result, error,
                    (
                        auto_save and not benchmark_mode and recording_mode == "backtrack"
                        and candidate.get("recording_mode") == "backtrack"
                        and candidate.get("mode_generation") == mode_generation
                    ), saved_path
                )

            current_now = time.monotonic()
            if auto_save and recording_mode == "backtrack":
                completed_sequence = kill_sequence_tracker.flush(
                    current_now,
                    blocked=active_candidate is not None or len(pending) > 0,
                )
                if completed_sequence is not None:
                    save_kill_sequence(
                        obs, completed_sequence, run_dir, config["aitum"],
                        benchmark_mode=benchmark_mode,
                    )

            if recording_mode == "backtrack" and clip_batch_is_ready(
                scheduled_save,
                current_now,
                active_candidate is not None,
                len(pending),
            ):
                batch = scheduled_save
                scheduled_save = None
                batch_candidate = batch["candidate"]
                try:
                    clip_requested = request_aitum_clip(
                        obs, batch_candidate, run_dir, config["aitum"],
                        benchmark_mode=benchmark_mode,
                    )
                    emit_dashboard("DASHBOARD_CLIP", {
                        "accepted": clip_requested,
                        "suppressed": not clip_requested,
                        "event_count": batch_candidate.get("event_count", 1),
                        "event_ids": batch_candidate.get("event_ids", []),
                    })
                except Exception as exc:
                    emit_dashboard("DASHBOARD_CLIP", {
                        "accepted": False,
                        "event_count": batch_candidate.get("event_count", 1),
                        "error": str(exc),
                    })
                    print(f"[ERRO AITUM] Não foi possível guardar Backtrack: {exc}", flush=True)
                    write_jsonl(run_dir / "events.jsonl", {
                        "event_id": batch_candidate["event_id"],
                        "event_ids": batch_candidate.get("event_ids", []),
                        "event_count": batch_candidate.get("event_count", 1),
                        "decision": "save_clip",
                        "clip_saved": False,
                        "clip_save_requested": False,
                        "clip_save_backend": "aitum_vertical_backtrack",
                        "qwen_error": str(exc),
                        "visual_confirmation": False,
                        "kill_confirmed": False,
                    })

            status_now = time.monotonic()
            if status_now - last_status_poll >= 2.0:
                try:
                    live_status = obs.get_aitum_status(
                        int(config["aitum"]["canvas_width"]),
                        int(config["aitum"]["canvas_height"]),
                    )
                    emit_dashboard("DASHBOARD_STATUS", {
                        "observer": True,
                        "aitum_connected": live_status.get("success") is True,
                        "backtrack": live_status.get("backtrack") is True,
                        "recording": live_status.get("recording") is True,
                        "streaming": live_status.get("streaming") is True,
                        "canvas_width": int(config["aitum"]["canvas_width"]),
                        "canvas_height": int(config["aitum"]["canvas_height"]),
                        "recording_mode": recording_mode,
                        "pending_recording_mode": pending_recording_mode,
                        "source_name": source_name,
                        "backtrack_auto_start": aitum_backtrack_auto_start,
                        "backtrack_auto_start_source": aitum_backtrack_config_source,
                        "recording_directory": str(recording_directory) if recording_directory else "",
                        "match_state": "recording" if match_detector.in_match else "idle",
                        "match_recording_owned": bool(active_match_recording and active_match_recording.get("owned")),
                    })
                except Exception as status_exc:
                    emit_dashboard("DASHBOARD_STATUS", {
                        "observer": True,
                        "aitum_connected": False,
                        "backtrack": False,
                        "recording": False,
                        "streaming": False,
                        "error": str(status_exc),
                    })
                last_status_poll = time.monotonic()

            if benchmark_mode and media_ended:
                stop_reason = "benchmark_media_ended"
                print(
                    f"[BENCHMARK] Media Source terminou em "
                    f"{media_position_seconds if media_position_seconds is not None else 'tempo desconhecido'}s "
                    f"(duração {benchmark_media_duration_seconds if benchmark_media_duration_seconds is not None else 'desconhecida'}s).",
                    flush=True,
                )
                break

            elapsed = time.monotonic() - loop_started
            sleep_for = max(0.0, interval - elapsed)
            if sleep_for:
                time.sleep(sleep_for)
            next_tick = time.monotonic()

    except KeyboardInterrupt:
        stop_reason = "interrupted_by_user"
        print("\nA terminar observador...")
    except Exception:
        stop_reason = "error"
        raise
    finally:
        if active_match_recording and active_match_recording.get("owned") is True:
            try:
                match_id = str(active_match_recording["match_id"])
                videos, stopped_at = stop_owned_match_recording(obs, config, active_match_recording)
                save_match_record(run_dir, {
                    "match_id": match_id,
                    "event": "recording_stopped_on_observer_shutdown",
                    "stopped_at": datetime.fromtimestamp(stopped_at).astimezone().isoformat(),
                    "videos": [str(path) for path in videos],
                })
                if videos:
                    launch_match_analysis(videos, run_dir, config, match_id)
                emit_dashboard("DASHBOARD_MATCH", {
                    "status": "stopped_on_shutdown",
                    "match_id": match_id,
                    "videos": [str(path) for path in videos],
                })
            except Exception as exc:
                print(f"[JOGO COMPLETO] Falha ao fechar gravação no encerramento: {exc}", flush=True)
        if active_candidate is not None:
            try:
                if recording_mode == "full":
                    log_full_mode_live_event(active_candidate, run_dir)
                elif recording_mode == "backtrack":
                    persist_candidate_images(active_candidate, run_dir)
                    finalize_candidate(
                        active_candidate,
                        executor,
                        config,
                        pending,
                        int(config["analysis"]["max_pending_qwen"]),
                        run_dir,
                        (auto_save and not benchmark_mode),
                    )
            except Exception as exc:
                print(f"[AVISO] Último candidato não foi registado: {exc}")
        # Allow already submitted local Qwen analyses to finish and log their decisions.
        for future, candidate in pending:
            try:
                result = future.result(timeout=ollama_timeout_seconds(config) + 5)
                backtrack_save_enabled = (
                    auto_save and recording_mode == "backtrack"
                    and candidate.get("recording_mode") == "backtrack"
                    and candidate.get("mode_generation") == mode_generation
                )
                log_candidate_result(
                    run_dir, candidate, result, None,
                    backtrack_save_enabled and not benchmark_mode,
                )
                if backtrack_save_enabled and result.get("decision") == "save_clip":
                    route_approved_backtrack_result(candidate, result)
            except Exception as exc:
                log_candidate_result(
                    run_dir, candidate, None, str(exc),
                    (
                        auto_save and not benchmark_mode and recording_mode == "backtrack"
                        and candidate.get("recording_mode") == "backtrack"
                        and candidate.get("mode_generation") == mode_generation
                    ),
                )

        if auto_save and recording_mode == "backtrack":
            pending_sequence = kill_sequence_tracker.close_now()
            if pending_sequence is not None:
                save_kill_sequence(
                    obs, pending_sequence, run_dir, config["aitum"],
                    saved_during_shutdown=True,
                    benchmark_mode=benchmark_mode,
                )

        # On Ctrl+C, flush the single accumulated batch once instead of
        # waiting for the quiet period or creating one file per event.
        if auto_save and recording_mode == "backtrack" and scheduled_save is not None:
            batch_candidate = scheduled_save["candidate"]
            try:
                print(
                    f"[CLIP] Encerramento: a enviar um único Backtrack para "
                    f"{batch_candidate.get('event_count', 1)} evento(s).",
                    flush=True,
                )
                clip_requested = request_aitum_clip(
                    obs, batch_candidate, run_dir, config["aitum"],
                    saved_during_shutdown=True,
                    benchmark_mode=benchmark_mode,
                )
                emit_dashboard("DASHBOARD_CLIP", {
                    "accepted": clip_requested,
                    "suppressed": not clip_requested,
                    "event_count": batch_candidate.get("event_count", 1),
                    "event_ids": batch_candidate.get("event_ids", []),
                    "saved_during_shutdown": True,
                })
            except Exception as exc:
                emit_dashboard("DASHBOARD_CLIP", {
                    "accepted": False,
                    "event_count": batch_candidate.get("event_count", 1),
                    "error": str(exc),
                    "saved_during_shutdown": True,
                })
                write_jsonl(run_dir / "events.jsonl", {
                    "event_id": batch_candidate["event_id"],
                    "event_ids": batch_candidate.get("event_ids", []),
                    "event_count": batch_candidate.get("event_count", 1),
                    "decision": "save_clip",
                    "clip_saved": False,
                    "clip_save_requested": False,
                    "clip_save_backend": "aitum_vertical_backtrack",
                    "qwen_error": f"Falha ao pedir Backtrack ao Aitum no encerramento: {exc}",
                    "visual_confirmation": False,
                    "kill_confirmed": False,
                    "saved_during_shutdown": True,
                })
        executor.shutdown(wait=True, cancel_futures=True)
        if worker is not None:
            worker.close()
        obs.close()
        emit_dashboard("DASHBOARD_STOPPED", {"stop_reason": stop_reason})
        write_jsonl(run_dir / "session.jsonl", {
            "ended_at": utc_now(),
            "stop_reason": stop_reason,
            "auto_save": auto_save and not benchmark_mode,
            "benchmark_mode": benchmark_mode,
            "media_clock_enabled": benchmark_media_clock,
            "media_duration_seconds": benchmark_media_duration_seconds,
            "last_media_time_seconds": last_media_log_seconds,
            "recording_mode": recording_mode,
            "obs_source": source_name,
            "model": config["ollama"]["model"],
        })
        print(f"Registos da sessão: {run_dir}")

    return 0


def auto_save_enabled(observe_only: bool) -> bool:
    """Auto-save is the normal startup mode; observation-only is explicit opt-out."""
    return not observe_only


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Observador local de Warzone com OBS WebSocket, Windows OCR e Qwen-VL."
    )
    parser.add_argument("command", choices=("configure", "list-sources", "doctor", "run"))
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--password-stdin", action="store_true", help=argparse.SUPPRESS)
    mode = parser.add_mutually_exclusive_group()
    # --auto-save is retained for compatibility; saving is now the default.
    mode.add_argument("--auto-save", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument(
        "--observe-only",
        action="store_true",
        help="Só OCR e registo de texto; não executa análise Qwen nem clips.",
    )
    mode.add_argument(
        "--benchmark",
        action="store_true",
        help="Executa OCR ordinal e sequências V6 sem iniciar/alterar Aitum nem pedir clips.",
    )
    args = parser.parse_args()
    try:
        if args.command == "configure":
            configure(args.config.expanduser())
            return 0
        if args.password_stdin:
            password = sys.stdin.readline().rstrip("\r\n")
            if not password:
                raise RuntimeError("Não foi recebida a palavra-passe OBS pelo canal privado.")
        else:
            password = getpass.getpass("Palavra-passe OBS WebSocket (não será guardada): ")
        if args.command == "list-sources":
            list_sources(args.config.expanduser(), password)
            return 0
        if args.command == "doctor":
            return doctor(args.config.expanduser(), password)
        if args.command == "run":
            benchmark_mode = bool(args.benchmark)
            auto_save = True if benchmark_mode else auto_save_enabled(args.observe_only)
            if benchmark_mode:
                print("\n[BENCHMARK] OCR ordinal + sequências V6 ativos; Qwen e todas as ações Aitum estão bloqueados.")
            elif auto_save:
                print(
                    "\n[AUTO-SAVE] Gravação automática ativa: os eventos aprovados "
                    "serão enviados ao Backtrack do Aitum."
                )
            else:
                print("\n[OBSERVAÇÃO] Só OCR; análise Qwen e gravação automática desativadas.")
            return run_observer(
                args.config.expanduser(), password, auto_save,
                benchmark_mode=benchmark_mode,
            )
    except Exception as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
