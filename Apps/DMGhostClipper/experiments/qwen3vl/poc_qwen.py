from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import math
import os
import random
import re
import subprocess
import threading
import time
from pathlib import Path
from statistics import median
from typing import Any

import httpx
from PIL import Image, ImageChops, ImageStat

EXP = Path(__file__).resolve().parent
OUT_OVERRIDE = os.environ.get("DMGHOST_QWEN_OUT", "").strip()
OUT = Path(OUT_OVERRIDE).expanduser().resolve() if OUT_OVERRIDE else EXP / "output"
OLLAMA = "http://127.0.0.1:11434"
NUM_CTX = 16384
NUM_PREDICT = 1200
SEED = 14062026
MODELS = {"qwen": "qwen3-vl:4b-instruct", "gemma": "gemma3:4b"}
SCHEMA = {
    "type": "object",
    "properties": {
        "perspective": {"type": "string", "enum": ["own_gameplay", "killcam", "spectator", "own_death", "unknown"]},
        "observations": {"type": "array", "maxItems": 12, "items": {
            "type": "object", "properties": {
                "frame_indices": {"type": "array", "items": {"type": "integer", "minimum": 0, "maximum": 6}},
                "region": {"type": "string", "maxLength": 80},
                "literal_text": {"type": ["string", "null"], "maxLength": 200},
                "description": {"type": "string", "maxLength": 500}
            }, "required": ["frame_indices", "region", "literal_text", "description"], "additionalProperties": False
        }},
        "proposals": {"type": "array", "maxItems": 8, "items": {
            "type": "object", "properties": {
                "category": {"type": "string", "enum": ["kill", "double_kill", "triple_kill", "team_wipe", "intense_combat", "clutch", "victory", "funny", "unknown"]},
                "evidence_indices": {"type": "array", "items": {"type": "integer", "minimum": 0, "maximum": 6}},
                "actor": {"type": "string", "maxLength": 100},
                "uncertainty": {"type": "string", "maxLength": 300},
                "contradictions": {"type": "array", "items": {"type": "string", "maxLength": 200}}
            }, "required": ["category", "evidence_indices", "actor", "uncertainty", "contradictions"], "additionalProperties": False
        }}
    }, "required": ["perspective", "observations", "proposals"], "additionalProperties": False
}
PROMPT = """Observa as sete imagens cronológicas desta gravação de Call of Duty.
São imagens de um único intervalo de gameplay. Não recebes a categoria esperada nem timestamps de referência.
Descreve apenas o que é diretamente observável. Distingue a perspetiva do jogador, killcam, espectador e morte própria.
Transcreve apenas texto literalmente legível. Não inventes texto, nomes, vítimas, eventos ou tempos.
Podes propor hipóteses de kill, double_kill, triple_kill, team_wipe, intense_combat, clutch, victory, funny ou unknown.
Não confundas disparos, dano, XP, assistência, derrube ou killcam com uma kill do jogador.
Não infiras squad wipe por simples contagem. Clutch exige contexto de desvantagem e resolução observável.
Não classifiques um momento como engraçado apenas por haver ruído ou fala.
Liga cada observação e hipótese aos índices das imagens que realmente a suportam.
Apresenta contradições e incerteza; usa unknown quando não for possível concluir.
Responde em português de Portugal e exclusivamente no JSON exigido."""

def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

def run_ffmpeg(args: list[str], timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin", *args],
                          capture_output=True, text=True, timeout=timeout, shell=False)

def probe(path: Path) -> dict[str, Any]:
    p = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True,
                       text=True, timeout=45, shell=False)
    text = p.stderr
    match = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if not match:
        raise ValueError(f"Duração indisponível: {path}")
    duration = int(match.group(1))*3600 + int(match.group(2))*60 + float(match.group(3))
    video = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", text)
    return {"duration_seconds": duration,
            "width": int(video.group(1)) if video else None,
            "height": int(video.group(2)) if video else None,
            "has_audio": "Audio:" in text}

def extract_frame(source: Path, timestamp: float, output: Path, max_side: int = 1280) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    p = run_ffmpeg(["-y", "-protocol_whitelist", "file,pipe", "-ss", f"{timestamp:.3f}",
                    "-i", str(source), "-frames:v", "1",
                    "-vf", f"scale=w='min({max_side},iw)':h=-2", "-q:v", "3", str(output)], 180)
    if p.returncode or not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError(f"Extração de frame falhou em {timestamp:.3f}s: {p.stderr[-1000:]}")

def light_activity(source: Path, duration: float) -> list[tuple[float, float]]:
    scratch = OUT / "scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    for old in scratch.glob("sample-*.jpg"):
        old.unlink()
    p = run_ffmpeg(["-y", "-protocol_whitelist", "file,pipe", "-i", str(source),
                    "-vf", "fps=1/20,scale=96:54", "-an", "-q:v", "5",
                    str(scratch / "sample-%03d.jpg")], max(300, int(duration / 2)))
    if p.returncode:
        raise RuntimeError("A amostragem de atividade visual falhou: " + p.stderr[-1200:])
    samples = sorted(scratch.glob("sample-*.jpg"))
    scores: list[tuple[float, float]] = []
    previous = None
    for i, path in enumerate(samples):
        with Image.open(path) as image:
            current = image.convert("L")
            if previous is None:
                score = 0.0
            else:
                difference = ImageChops.difference(previous, current)
                score = float(ImageStat.Stat(difference).mean[0]) / 255.0
            previous = current.copy()
        center = min(duration - 0.1, (i + 0.5) * 20.0)
        scores.append((max(0.0, center), score))
        path.unlink(missing_ok=True)
    return scores

def choose_vod_centers(source: Path, duration: float) -> list[dict[str, Any]]:
    # Keep windows meaningfully separated. The 12-second clips then cannot
    # become near-duplicates from the same short engagement.
    min_gap = 60.0
    uniform = [duration * 0.18, duration * 0.48, duration * 0.78]
    activity = light_activity(source, duration)
    selected = list(uniform)

    def is_separated(center: float, existing: list[float]) -> bool:
        return all(abs(center - other) >= min_gap for other in existing)

    ranked = sorted(activity, key=lambda item: (-item[1], item[0]))
    activity_picks: list[float] = []
    for center, _score in ranked:
        if is_separated(center, selected + activity_picks):
            activity_picks.append(center)
            if len(activity_picks) == 2:
                break

    if len(activity_picks) < 2:
        # Deterministic broad fallbacks; never accept a window that violates
        # the same separation rule used for activity-selected windows.
        for fraction in (0.08, 0.32, 0.62, 0.92, 0.90, 0.25, 0.55, 0.85):
            center = duration * fraction
            if is_separated(center, selected + activity_picks):
                activity_picks.append(center)
            if len(activity_picks) == 2:
                break
    if len(activity_picks) < 2:
        raise RuntimeError("Não foi possível selecionar duas janelas de atividade com separação mínima de 60 segundos.")

    median_score = sorted(score for _, score in activity)[len(activity)//2] if activity else 0.0
    ambiguity_pool = [(center, score) for center, score in activity
                      if is_separated(center, selected + activity_picks)]
    if ambiguity_pool:
        ambiguous = min(ambiguity_pool, key=lambda item: (abs(item[1] - median_score), item[0]))[0]
    else:
        fallback = [duration * f for f in (0.04, 0.26, 0.40, 0.58, 0.88, 0.96)]
        choices = [center for center in fallback if is_separated(center, selected + activity_picks)]
        if not choices:
            raise RuntimeError("Não foi possível selecionar uma janela exploratória independente com separação mínima de 60 segundos.")
        ambiguous = choices[0]

    centers = selected + activity_picks + [ambiguous]
    if any(abs(a - b) < min_gap for index, a in enumerate(centers) for b in centers[index + 1:]):
        raise RuntimeError("A seleção automática contém janelas demasiado próximas.")
    return ([{"center": round(t, 3), "reason": f"uniform_{i+1}"} for i, t in enumerate(uniform)] +
            [{"center": round(t, 3), "reason": "visual_activity"} for t in activity_picks] +
            [{"center": round(ambiguous, 3), "reason": "median_activity_ambiguity_proxy"}])

def make_manifest(vod_path: Path, clips: list[Path]) -> dict[str, Any]:
    if len(clips) != 6:
        raise ValueError("É necessário fornecer um VOD e exatamente seis clips.")
    records = []
    for index, original in enumerate([vod_path, *clips]):
        path = original.expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError(f"Não é ficheiro: {path}")
        meta = probe(path)
        records.append({"id": "vod" if index == 0 else f"clip{index}",
                        "path": str(path), "filename": path.name,
                        "size_bytes": path.stat().st_size, "sha256": digest(path), **meta})
    return {"created_unix": time.time(), "sources": records, "inputs_read_only": True,
            "media_uploads": False, "seed": SEED}

def select_windows(manifest: dict[str, Any]) -> dict[str, Any]:
    vod = next(item for item in manifest["sources"] if item["id"] == "vod")
    chosen = choose_vod_centers(Path(vod["path"]), float(vod["duration_seconds"]))
    windows = [{"source_id": "vod", **item} for item in chosen]
    for clip in (item for item in manifest["sources"] if item["id"] != "vod"):
        windows.append({"source_id": clip["id"], "center": round(float(clip["duration_seconds"]) / 2, 3),
                        "reason": "clip_midpoint"})
    if len(windows) != 12:
        raise RuntimeError(f"Esperadas 12 janelas, obtidas {len(windows)}.")
    return {"seed": SEED, "selection_frozen": True,
            "selection_note": "Sem referências humanas; a janela ambígua é um proxy de atividade mediana, não um rótulo histórico.",
            "windows": [{"window_id": f"W{i+1:02d}", **window} for i, window in enumerate(windows)]}

def extract_windows(manifest: dict[str, Any], selection: dict[str, Any]) -> list[dict[str, Any]]:
    for item in manifest["sources"]:
        if digest(Path(item["path"])) != item["sha256"]:
            raise RuntimeError(f"Hash do original mudou antes da extração: {item['filename']}")
    sources = {item["id"]: item for item in manifest["sources"]}
    results = []
    for window in selection["windows"]:
        source_info = sources[window["source_id"]]
        source = Path(source_info["path"])
        duration = float(source_info["duration_seconds"])
        span = min(12.0, max(0.1, duration - 0.1))
        start = max(0.0, min(duration - span, float(window["center"]) - span / 2))
        stamps = [round(start + span * i / 6, 3) for i in range(7)]
        frames = []
        folder = OUT / "frames" / window["window_id"]
        for index, stamp in enumerate(stamps):
            target = folder / f"frame-{index}.jpg"
            extract_frame(source, stamp, target)
            frames.append({"index": index, "pts_seconds": stamp,
                           "file": str(target.relative_to(OUT)).replace("\\", "/"),
                           "sha256": digest(target), "size_bytes": target.stat().st_size})
        clip = OUT / "review-clips" / f"{window['window_id']}.mp4"
        clip.parent.mkdir(parents=True, exist_ok=True)
        encoded = run_ffmpeg(["-y", "-protocol_whitelist", "file,pipe", "-ss", f"{start:.3f}",
                              "-i", str(source), "-t", f"{span:.3f}", "-map", "0:v:0", "-map", "0:a:0?",
                              "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
                              "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
                              "-movflags", "+faststart", str(clip)], 300)
        if encoded.returncode or not clip.is_file() or clip.stat().st_size == 0:
            raise RuntimeError(f"Falha ao criar excerto local de revisão para {window['window_id']}: {encoded.stderr[-800:]}")
        results.append({"window_id": window["window_id"], "source_id": window["source_id"],
                        "center": window["center"], "reason": window["reason"], "frames": frames,
                        "review_clip": str(clip.relative_to(OUT)).replace("\\", "/"),
                        "review_clip_sha256": digest(clip)})
    for item in manifest["sources"]:
        if digest(Path(item["path"])) != item["sha256"]:
            raise RuntimeError(f"Hash do original mudou durante a extração: {item['filename']}")
    return results

def request_json(method: str, path: str, payload: dict | None = None, timeout: float = 240) -> dict[str, Any]:
    # Fixed loopback endpoint; ignore proxy environment variables.
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=5), trust_env=False) as client:
        if method == "GET":
            response = client.get(OLLAMA + path)
        else:
            response = client.post(OLLAMA + path, json=payload or {})
        if response.is_error:
            # Keep Ollama's diagnostic body: the status line alone is not actionable.
            try:
                error_payload = response.json()
                if isinstance(error_payload, dict):
                    detail = str(error_payload.get("error") or json.dumps(error_payload, ensure_ascii=False))
                else:
                    detail = str(error_payload)
            except ValueError:
                detail = response.text.strip()
            detail = detail[:4000] if detail else "(corpo de resposta vazio)"
            raise RuntimeError(f"Ollama HTTP {response.status_code} em {path}: {detail}")
        return response.json()

def model_catalog() -> dict[str, Any]:
    tags = request_json("GET", "/api/tags")
    result = {}
    for key, name in MODELS.items():
        match = next((m for m in tags.get("models", []) if m.get("name") == name or m.get("name", "").startswith(name + ":")), None)
        if not match:
            result[key] = {"installed": False, "name": name}
            continue
        detail = request_json("POST", "/api/show", {"model": match["name"]})
        result[key] = {"installed": True, "name": match["name"], "digest": match.get("digest"),
                       "size_bytes": match.get("size"), "capabilities": detail.get("capabilities", []),
                       "vision": "vision" in detail.get("capabilities", [])}
    return result

def validate_payload(obj: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(obj, dict):
        return ["root_not_object"]
    if obj.get("perspective") not in {"own_gameplay", "killcam", "spectator", "own_death", "unknown"}:
        errors.append("invalid_perspective")
    observations = obj.get("observations")
    proposals = obj.get("proposals")
    if not isinstance(observations, list) or len(observations) > 12:
        errors.append("observations_not_valid_array")
        observations = []
    if not isinstance(proposals, list) or len(proposals) > 8:
        errors.append("proposals_not_valid_array")
        proposals = []
    for row in observations:
        if not isinstance(row, dict):
            errors.append("observation_not_object")
            continue
        indices = row.get("frame_indices")
        if not isinstance(indices, list) or not indices:
            errors.append("observations_missing_indices")
        elif any(type(i) is not int or i < 0 or i > 6 for i in indices) or len(set(indices)) != len(indices):
            errors.append("observations_invalid_indices")
        if "region" not in row or "description" not in row or not isinstance(row.get("region"), str) or not isinstance(row.get("description"), str):
            errors.append("observations_invalid_text_fields")
        if "literal_text" not in row or (row.get("literal_text") is not None and not isinstance(row.get("literal_text"), str)):
            errors.append("observations_invalid_literal_text")
    allowed = {"kill", "double_kill", "triple_kill", "team_wipe", "intense_combat", "clutch", "victory", "funny", "unknown"}
    for row in proposals:
        if not isinstance(row, dict):
            errors.append("proposal_not_object")
            continue
        indices = row.get("evidence_indices")
        if not isinstance(indices, list) or not indices:
            errors.append("proposals_missing_indices")
        elif any(type(i) is not int or i < 0 or i > 6 for i in indices) or len(set(indices)) != len(indices):
            errors.append("proposals_invalid_indices")
        if row.get("category") not in allowed:
            errors.append("proposals_invalid_category")
        if not isinstance(row.get("actor"), str) or not isinstance(row.get("uncertainty"), str):
            errors.append("proposals_invalid_text_fields")
        if not isinstance(row.get("contradictions"), list) or any(not isinstance(x, str) for x in row.get("contradictions", [])):
            errors.append("proposals_invalid_contradictions")
    return errors

def resource_snapshot() -> dict[str, Any]:
    if os.name != "nt":
        return {"available": False, "reason": "Windows counters unavailable"}
    command = r"""
$names = @('ollama','ollama_llama_server')
$p = @(Get-Process -Name $names -ErrorAction SilentlyContinue)
$mem = ($p | Measure-Object WorkingSet64 -Sum).Sum
$ids = @($p | ForEach-Object { $_.Id })
$counter = Get-Counter '\GPU Process Memory(*)\Dedicated Usage' -ErrorAction SilentlyContinue
$vram = $null
if ($counter) {
  $vals = @($counter.CounterSamples | Where-Object {
    $_.InstanceName -match '^pid_(\d+)_' -and [int]$Matches[1] -in $ids
  } | Measure-Object CookedValue -Sum)
  if ($vals.Count -gt 0) { $vram = $vals[0].Sum }
}
[pscustomobject]@{ollama_working_set_bytes=$mem;ollama_dedicated_gpu_bytes=$vram;ollama_pids=$ids} | ConvertTo-Json -Compress
"""
    try:
        p = subprocess.run(["powershell.exe", "-NoProfile", "-Command", command],
                           capture_output=True, text=True, timeout=12, shell=False)
        if p.returncode:
            return {"available": False, "reason": p.stderr[-500:]}
        data = json.loads(p.stdout)
        data["available"] = True
        return data
    except Exception as exc:
        return {"available": False, "reason": str(exc)}

class ResourceSampler:
    def __init__(self) -> None:
        self.stop_event = threading.Event()
        self.samples: list[dict[str, Any]] = []
        self.thread = threading.Thread(target=self._loop, name="qwen-poc-resource-monitor", daemon=True)

    def _sample(self) -> None:
        item = resource_snapshot()
        item["timestamp_unix"] = time.time()
        self.samples.append(item)

    def _loop(self) -> None:
        while not self.stop_event.wait(5):
            self._sample()

    def start(self) -> None:
        self._sample()
        self.thread.start()

    def stop(self) -> list[dict[str, Any]]:
        self.stop_event.set()
        self.thread.join(timeout=15)
        self._sample()
        return self.samples

def infer_one(model_key: str, model_info: dict[str, Any], window: dict[str, Any], repeat: int) -> dict[str, Any]:
    images = [base64.b64encode((OUT / item["file"]).read_bytes()).decode("ascii") for item in window["frames"]]
    pts = [{"index": item["index"], "pts_seconds": item["pts_seconds"]} for item in window["frames"]]
    prompt = PROMPT + "\nTabela local índice→PTS (não inventar timestamps): " + json.dumps(pts)
    before = resource_snapshot()
    ps_before = request_json("GET", "/api/ps")
    started = time.perf_counter()
    raw = request_json("POST", "/api/chat", {
        "model": model_info["name"], "stream": False, "format": SCHEMA, "keep_alive": "5m",
        "options": {"temperature": 0, "num_ctx": NUM_CTX, "num_predict": NUM_PREDICT},
        "messages": [{"role": "user", "content": prompt, "images": images}]
    })
    elapsed = time.perf_counter() - started
    after = resource_snapshot()
    ps_after = request_json("GET", "/api/ps")
    text = raw.get("message", {}).get("content", "")
    try:
        payload = json.loads(text)
        errors = validate_payload(payload)
    except Exception as exc:
        payload = None
        errors = [f"json_error:{exc}"]
    if raw.get("done_reason") == "length":
        errors.append("response_truncated")
    return {"model_key": model_key, "model": model_info["name"], "model_digest": model_info["digest"],
            "window_id": window["window_id"], "repeat": repeat, "elapsed_seconds": elapsed,
            "num_ctx": NUM_CTX, "num_predict": NUM_PREDICT,
            "done_reason": raw.get("done_reason"), "prompt_eval_count": raw.get("prompt_eval_count"),
            "eval_count": raw.get("eval_count"), "total_duration_ns": raw.get("total_duration"),
            "load_duration_ns": raw.get("load_duration"), "prompt_eval_duration_ns": raw.get("prompt_eval_duration"),
            "eval_duration_ns": raw.get("eval_duration"), "response": payload, "raw_content": text,
            "validation_errors": errors, "valid": not errors,
            "resource_before": before, "resource_after": after,
            "ollama_ps_before": ps_before, "ollama_ps_after": ps_after,
            "frame_hashes": [item["sha256"] for item in window["frames"]]}

def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")

def run_pilot() -> dict[str, Any]:
    """Run one paired diagnostic window without touching prior full-run results."""
    target = OUT / "pilot-results.jsonl"
    if target.exists():
        raise RuntimeError("pilot-results.jsonl já existe; não vou sobrescrever o piloto.")
    if (OUT / "results.jsonl").exists():
        raise RuntimeError("results.jsonl já existe nesta pasta. Usa uma pasta de saída nova para o piloto.")

    manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    selection = json.loads((OUT / "selection.json").read_text(encoding="utf-8"))
    frames = json.loads((OUT / "frames.json").read_text(encoding="utf-8"))
    if len(selection.get("windows", [])) != 12 or len(frames) != 12:
        raise RuntimeError("Manifesto experimental inválido: são obrigatórias 12 janelas.")

    for source in manifest["sources"]:
        path = Path(source["path"])
        if digest(path) != source["sha256"]:
            raise RuntimeError(f"Hash do original não coincide com o manifesto: {path.name}")

    # W07 was the first window that failed with HTTP 400 in the previous run.
    window = next((item for item in frames if item.get("window_id") == "W07"), None)
    if window is None or len(window.get("frames", [])) != 7:
        raise RuntimeError("A janela-piloto W07 não contém os sete frames esperados.")
    for item in window["frames"]:
        path = OUT / item["file"]
        if not path.is_file() or digest(path) != item["sha256"]:
            raise RuntimeError(f"Hash do frame-piloto não coincide: {item['file']}")
    clip = OUT / window["review_clip"]
    if not clip.is_file() or digest(clip) != window["review_clip_sha256"]:
        raise RuntimeError(f"Hash do excerto-piloto não coincide: {window['review_clip']}")

    catalog = model_catalog()
    if not catalog["qwen"]["installed"] or not catalog["qwen"]["vision"]:
        raise RuntimeError("Qwen3-VL 4B não está instalado ou não declara visão.")
    if not str(catalog["qwen"].get("digest") or "").startswith("84f7ed8042fa"):
        raise RuntimeError("O digest do Qwen não corresponde ao prefixo fixado na auditoria; piloto bloqueado.")
    if not catalog["gemma"]["installed"] or not catalog["gemma"]["vision"]:
        raise RuntimeError("Gemma 3 4B com visão não está disponível; piloto emparelhado cancelado.")
    write_json(OUT / "model-catalog.json", catalog)

    completed = 0
    sampler = ResourceSampler()
    sampler.start()
    try:
        with target.open("x", encoding="utf-8") as stream:
            for key in ("qwen", "gemma"):
                try:
                    result = infer_one(key, catalog[key], window, 1)
                except Exception as exc:
                    failure = {
                        "model_key": key, "window_id": window["window_id"], "repeat": 1,
                        "fatal_error": str(exc), "timestamp_unix": time.time()
                    }
                    stream.write(json.dumps(failure, ensure_ascii=False) + "\n")
                    stream.flush()
                    write_json(OUT / "partial-pilot.json", {
                        "completed_calls": completed, "failure": failure,
                        "warning": "Piloto interrompido no primeiro erro; resultados anteriores preservados."
                    })
                    print(f"Piloto interrompido em {key} {window['window_id']}: {exc}")
                    break
                stream.write(json.dumps(result, ensure_ascii=False) + "\n")
                stream.flush()
                completed += 1
                print(f"Piloto {completed}/2: {key} {window['window_id']} — "
                      f"{'JSON válido' if result['valid'] else 'inválido'} — {result['elapsed_seconds']:.1f}s")
    finally:
        write_json(OUT / "pilot-resource-samples.json", sampler.stop())
    return {"calls_completed": completed, "results_path": str(target)}

def run_experiment() -> dict[str, Any]:
    if (OUT / "results.jsonl").exists():
        raise RuntimeError("results.jsonl já existe. Não vou sobrescrever resultados de uma execução anterior.")
    manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    selection = json.loads((OUT / "selection.json").read_text(encoding="utf-8"))
    frames = json.loads((OUT / "frames.json").read_text(encoding="utf-8"))
    for source in manifest["sources"]:
        path = Path(source["path"])
        if digest(path) != source["sha256"]:
            raise RuntimeError(f"Hash do original não coincide com o manifesto: {path.name}")
    if len(selection.get("windows", [])) != 12 or len(frames) != 12:
        raise RuntimeError("Manifesto experimental inválido: são obrigatórias 12 janelas.")
    for window in frames:
        if len(window.get("frames", [])) != 7:
            raise RuntimeError(f"A janela {window.get('window_id')} não contém sete frames.")
        for item in window["frames"]:
            path = OUT / item["file"]
            if not path.is_file() or digest(path) != item["sha256"]:
                raise RuntimeError(f"Hash do frame não coincide: {item['file']}")
        clip = OUT / window["review_clip"]
        if not clip.is_file() or digest(clip) != window["review_clip_sha256"]:
            raise RuntimeError(f"Hash do excerto de revisão não coincide: {window['review_clip']}")
    catalog = model_catalog()
    if not catalog["qwen"]["installed"] or not catalog["qwen"]["vision"]:
        raise RuntimeError("Qwen3-VL 4B não está instalado ou não declara visão.")
    if not str(catalog["qwen"].get("digest") or "").startswith("84f7ed8042fa"):
        raise RuntimeError("O digest do Qwen não corresponde ao prefixo fixado na auditoria; execução bloqueada.")
    selected_models = [key for key in ("qwen", "gemma") if catalog[key].get("vision")]
    if "qwen" not in selected_models:
        raise RuntimeError("Qwen não está disponível para a experiência.")
    if "gemma" not in selected_models:
        raise RuntimeError("Gemma 3 4B com visão não está disponível. Comparação emparelhada cancelada antes de qualquer inferência.")
    write_json(OUT / "model-catalog.json", catalog)
    result_count = 0
    sampler = ResourceSampler()
    sampler.start()
    try:
        with (OUT / "results.jsonl").open("x", encoding="utf-8") as stream:
            for key in selected_models:
                for window in frames:
                    for repeat in (1, 2):
                        try:
                            result = infer_one(key, catalog[key], window, repeat)
                        except Exception as exc:
                            failure = {"model_key": key, "window_id": window["window_id"], "repeat": repeat,
                                       "fatal_error": str(exc), "timestamp_unix": time.time()}
                            stream.write(json.dumps(failure, ensure_ascii=False) + "\n")
                            stream.flush()
                            write_json(OUT / "partial-run.json", {"completed_calls": result_count,
                                        "failure": failure, "warning": "Execução interrompida no primeiro erro de inferência."})
                            raise RuntimeError(f"PoC interrompida na chamada {result_count+1}: {exc}") from exc
                        stream.write(json.dumps(result, ensure_ascii=False) + "\n")
                        stream.flush()
                        result_count += 1
                        print(f"{result_count}: {key} {window['window_id']} repetição {repeat} — "
                              f"{'JSON válido' if result['valid'] else 'inválido'} — {result['elapsed_seconds']:.1f}s")
    finally:
        samples = sampler.stop()
        write_json(OUT / "resource-samples.json", samples)
    for source in manifest["sources"]:
        if digest(Path(source["path"])) != source["sha256"]:
            raise RuntimeError(f"Hash do original mudou durante a experiência: {source['path']}")
    return {"calls": result_count, "models": catalog, "selection": selection}

def load_results() -> list[dict[str, Any]]:
    path = OUT / "results.jsonl"
    if not path.exists():
        raise FileNotFoundError("Ainda não existem resultados em results.jsonl.")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

def report_summary() -> dict[str, Any]:
    rows = load_results()
    summary: dict[str, Any] = {}
    for key in ("qwen", "gemma"):
        valid_rows = [r for r in rows if r.get("model_key") == key and "elapsed_seconds" in r]
        latencies = [r["elapsed_seconds"] for r in valid_rows]
        n = len(valid_rows)
        ordered = sorted(latencies)
        p95 = ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)] if ordered else None
        summary[key] = {"calls": n, "valid_json": sum(bool(r.get("valid")) for r in valid_rows),
                        "valid_rate": sum(bool(r.get("valid")) for r in valid_rows) / n if n else None,
                        "median_seconds": median(latencies) if latencies else None, "p95_seconds": p95,
                        "mean_output_tokens": sum(r.get("eval_count") or 0 for r in valid_rows) / n if n else None,
                        "errors": [r.get("fatal_error") or r.get("validation_errors") for r in rows
                                   if r.get("model_key") == key and (r.get("fatal_error") or r.get("validation_errors"))]}
    resource_path = OUT / "resource-samples.json"
    if resource_path.exists():
        samples = json.loads(resource_path.read_text(encoding="utf-8"))
        ram = [x.get("ollama_working_set_bytes") for x in samples
               if x.get("available") and x.get("ollama_working_set_bytes") is not None]
        vram = [x.get("ollama_dedicated_gpu_bytes") for x in samples
                if x.get("available") and x.get("ollama_dedicated_gpu_bytes") is not None]
        summary["resources"] = {
            "sample_count": len(samples),
            "ollama_working_set_peak_sampled_bytes": max(ram) if ram else None,
            "ollama_dedicated_vram_peak_sampled_bytes": max(vram) if vram else None,
            "sampling_interval_seconds": 5,
            "limitations": "Picos amostrados, não máximos garantidos; apenas processos Ollama/llama server; Get-Counter pode não expor todos os adaptadores."
        }
    review_path = OUT / "review-results.json"
    if review_path.exists():
        review = json.loads(review_path.read_text(encoding="utf-8"))
        by_model: dict[str, dict[str, int]] = {"qwen": {}, "gemma": {}}
        keymap = json.loads((OUT / "blind-key.json").read_text(encoding="utf-8"))
        for item in review:
            model = keymap.get(item.get("blind_id"))
            if model and item.get("verdict"):
                by_model[model][item["verdict"]] = by_model[model].get(item["verdict"], 0) + 1
        summary["blind_review"] = by_model
    summary["interpretation"] = "Validade estrutural e estabilidade não demonstram compreensão factual. Sem revisão cega, não declarar eficácia, precisão ou recall."
    write_json(OUT / "report-summary.json", summary)

    manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    selection = json.loads((OUT / "selection.json").read_text(encoding="utf-8"))
    catalog_path = OUT / "model-catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8")) if catalog_path.exists() else {}
    lines = [
        "# Relatório — DMGhost Qwen3-VL PoC",
        "",
        "Gerado em: " + time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
        "",
        "## Modelos e desempenho",
        "",
        "| Modelo | Digest | Chamadas | JSON válido | Mediana (s) | p95 (s) |",
        "|---|---|---:|---:|---:|---:|"
    ]
    for key in ("qwen", "gemma"):
        model = catalog.get(key, {})
        metrics = summary.get(key, {})
        digest_value = model.get("digest") or "não disponível"
        lines.append("| {0} | {1} | {2} | {3} | {4} | {5} |".format(
            key, digest_value, metrics.get("calls", 0), metrics.get("valid_json", 0),
            metrics.get("median_seconds"), metrics.get("p95_seconds")))
    lines.extend(["", "## Memória e GPU", ""])
    resources = summary.get("resources", {})
    lines.append("- Amostras: " + str(resources.get("sample_count", 0)))
    lines.append("- Pico amostrado de RAM do Ollama (bytes): " + str(resources.get("ollama_working_set_peak_sampled_bytes")))
    lines.append("- Pico amostrado de VRAM dedicada do Ollama (bytes): " + str(resources.get("ollama_dedicated_vram_peak_sampled_bytes")))
    lines.append("- Limitações: " + str(resources.get("limitations", "Medição não disponível.")))
    lines.extend(["", "## Seleção das janelas", ""])
    sources = {item["id"]: item for item in manifest["sources"]}
    for window in selection["windows"]:
        source = sources[window["source_id"]]
        lines.append("- {0}: {1}; centro {2}s; método {3}.".format(
            window["window_id"], source["filename"], window["center"], window["reason"]))
    lines.extend(["", "## Revisão cega", ""])
    if "blind_review" in summary:
        for model, verdicts in summary["blind_review"].items():
            lines.append("- {0}: {1}".format(model, ", ".join(
                "{0}={1}".format(verdict, count) for verdict, count in sorted(verdicts.items()))))
    else:
        lines.append("Ainda não foi importada a revisão humana cega.")
    lines.extend([
        "",
        "## Integridade, limites e interpretação",
        "",
        "- Os hashes SHA-256 dos vídeos de origem foram verificados antes/depois da extração e inferência.",
        "- A inferência usa exclusivamente o endpoint Ollama local 127.0.0.1:11434.",
        "- Foram analisadas apenas 12 janelas; isto não é uma varredura integral do VOD.",
        "- A janela de ambiguidade é um proxy de atividade mediana, não um rótulo histórico.",
        "- Validade estrutural, estabilidade e mais propostas não demonstram compreensão factual.",
        "- Sem revisão humana, não declarar eficácia, precisão ou recall.",
        "- Respostas completas: results.jsonl; tempos e hashes: frames.json; seleção: selection.json.",
        ""
    ])
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return summary

def generate_review() -> Path:
    if (OUT / "blind-key.json").exists():
        raise RuntimeError("blind-key.json já existe; não vou alterar a correspondência dos identificadores.")
    rows = [r for r in load_results() if r.get("response") is not None]
    frames = json.loads((OUT / "frames.json").read_text(encoding="utf-8"))
    frame_by_id = {w["window_id"]: w for w in frames}
    rng = random.SystemRandom()
    keymap: dict[str, str] = {}
    cards = []
    blind_ids = [f"X{i:03d}" for i in range(1, len(rows) + 1)]
    rng.shuffle(blind_ids)
    for row, blind_id in zip(rows, blind_ids):
        keymap[blind_id] = row["model_key"]
        window = frame_by_id[row["window_id"]]
        images = "".join(f'<img src="frames/{html.escape(window["window_id"])}/{html.escape(Path(frame["file"]).name)}" alt="Frame {frame["index"]}">'
                         for frame in window["frames"])
        video = f'<video controls preload="metadata" src="{html.escape(window["review_clip"])}"></video>'
        payload = html.escape(json.dumps(row["response"], ensure_ascii=False, indent=2))
        cards.append(f"""<section><h2>{row["window_id"]} · repetição {row["repeat"]} · {blind_id}</h2>
{video}<div class="frames">{images}</div><details><summary>Observações e propostas</summary><pre>{payload}</pre></details>
<label>Classificação global <select data-id="{blind_id}"><option value="">Por avaliar</option><option value="correto">Correto</option><option value="incerto">Incerto</option><option value="errado">Errado</option></select></label></section>""")
    rng.shuffle(cards)
    write_json(OUT / "blind-key.json", keymap)
    page = """<!doctype html><html lang="pt"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Revisão cega — DMGhost</title><style>
body{font:15px system-ui;max-width:1200px;margin:2rem auto;padding:0 1rem;background:#151515;color:#eee}
section{border:1px solid #555;border-radius:8px;padding:1rem;margin:1rem 0;background:#202020}
video{width:100%;max-height:420px;background:#000}.frames{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:5px}.frames img{width:100%;height:auto;object-fit:contain;background:#080808}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#111;padding:1rem}select,button{padding:.5rem;margin:.5rem}
@media(max-width:700px){.frames{grid-template-columns:repeat(2,minmax(0,1fr))}}</style>
<h1>Revisão cega de gameplay</h1><p>Os identificadores são aleatórios e não mostram o nome do modelo. Vê o excerto local e avalia se a descrição/hipótese é sustentada pelas imagens. Não marques uma kill só porque o modelo a afirma. Não introduzas timestamps.</p>""" + "".join(cards) + """
<button id="export">Exportar avaliações JSON</button>
<script>document.getElementById('export').onclick=()=>{const a=[...document.querySelectorAll('select[data-id]')].map(x=>({blind_id:x.dataset.id,verdict:x.value}));const b=new Blob([JSON.stringify(a,null,2)],{type:'application/json'});const u=URL.createObjectURL(b);const link=document.createElement('a');link.href=u;link.download='review-results.json';link.click();URL.revokeObjectURL(u)}</script></html>"""
    target = OUT / "review.html"
    target.write_text(page, encoding="utf-8")
    return target

def main() -> None:
    parser = argparse.ArgumentParser(description="PoC local isolada Qwen3-VL/Gemma")
    sub = parser.add_subparsers(dest="command", required=True)
    p_manifest = sub.add_parser("manifest")
    p_manifest.add_argument("--vod", required=True)
    p_manifest.add_argument("--clips", nargs=6, required=True)
    sub.add_parser("select")
    sub.add_parser("extract")
    sub.add_parser("pilot")
    sub.add_parser("run")
    sub.add_parser("report")
    sub.add_parser("review")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.command == "manifest":
        if (OUT / "manifest.json").exists():
            raise RuntimeError("manifest.json já existe; não vou substituir a identidade/hashes desta experiência.")
        obj = make_manifest(Path(args.vod), [Path(path) for path in args.clips])
        write_json(OUT / "manifest.json", obj)
        print("Manifesto criado com hashes SHA-256.")
    elif args.command == "select":
        if (OUT / "selection.json").exists():
            raise RuntimeError("selection.json já existe e está congelado; não vou substituí-lo.")
        manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
        selection = select_windows(manifest)
        write_json(OUT / "selection.json", selection)
        print("12 janelas congeladas. Confirma selection.json antes de extrair.")
    elif args.command == "extract":
        if (OUT / "frames.json").exists():
            raise RuntimeError("frames.json já existe; não vou substituir frames/excertos desta experiência.")
        manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
        selection = json.loads((OUT / "selection.json").read_text(encoding="utf-8"))
        if not selection.get("selection_frozen") or len(selection.get("windows", [])) != 12:
            raise RuntimeError("A seleção não está congelada ou não contém 12 janelas.")
        frames = extract_windows(manifest, selection)
        write_json(OUT / "frames.json", frames)
        print("Frames extraídos e verificados.")
    elif args.command == "pilot":
        result = run_pilot()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "run":
        result = run_experiment()
        print(json.dumps({"calls_completed": result["calls"], "models": result["models"]},
                         ensure_ascii=False, indent=2))
    elif args.command == "report":
        print(json.dumps(report_summary(), ensure_ascii=False, indent=2))
    elif args.command == "review":
        print(generate_review())
if __name__ == "__main__":
    main()
