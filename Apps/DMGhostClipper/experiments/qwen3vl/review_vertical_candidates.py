from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

import httpx

OLLAMA = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3-vl:4b-instruct"
NUM_CTX = 4096
NUM_PREDICT = 350

PROMPT = """Lê apenas o texto que está literalmente visível nesta imagem recortada do HUD de Call of Duty.
Não adivinhes palavras a partir do contexto e não completes texto cortado ou pouco legível.
Separa cada linha de texto legível. Para cada linha indica a cor predominante: yellow, cyan, white, other ou unknown.
Se não houver texto legível, devolve lines como lista vazia.
Coloca em uncertain_fragments apenas fragmentos que estejam parcialmente visíveis ou sejam genuinamente ambíguos.
Não classifiques o acontecimento, não digas se foi uma kill e não inventes nomes, XP ou tempos.
Responde exclusivamente no JSON exigido."""

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "lines": {
            "type": "array",
            "maxItems": 20,
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "maxLength": 160},
                    "color": {
                        "type": "string",
                        "enum": ["yellow", "cyan", "white", "other", "unknown"],
                    },
                },
                "required": ["text", "color"],
                "additionalProperties": False,
            },
        },
        "uncertain_fragments": {
            "type": "array",
            "maxItems": 10,
            "items": {"type": "string", "maxLength": 160},
        },
    },
    "required": ["lines", "uncertain_fragments"],
    "additionalProperties": False,
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def request_json(
    method: str,
    endpoint: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 240,
) -> dict[str, Any]:
    """Call only the fixed local Ollama endpoint, ignoring proxy environment variables."""
    with httpx.Client(
        timeout=httpx.Timeout(timeout, connect=5),
        trust_env=False,
    ) as client:
        if method == "GET":
            response = client.get(OLLAMA + endpoint)
        else:
            response = client.post(OLLAMA + endpoint, json=payload or {})
        if response.is_error:
            try:
                error_payload = response.json()
                detail = (
                    str(error_payload.get("error") or json.dumps(error_payload, ensure_ascii=False))
                    if isinstance(error_payload, dict)
                    else str(error_payload)
                )
            except ValueError:
                detail = response.text.strip()
            raise RuntimeError(
                f"Ollama HTTP {response.status_code} em {endpoint}: "
                f"{detail[:3000] or '(sem detalhe)'}"
            )
        result = response.json()
        if not isinstance(result, dict):
            raise RuntimeError(f"Resposta não-objeto do Ollama em {endpoint}.")
        return result


def require_local_vision_model(model: str) -> dict[str, Any]:
    tags = request_json("GET", "/api/tags")
    installed = next(
        (
            item for item in tags.get("models", [])
            if item.get("name") == model or item.get("name", "").startswith(model + ":")
        ),
        None,
    )
    if installed is None:
        raise RuntimeError(
            f"O modelo {model} não está instalado localmente. "
            "Não vou descarregar modelos nem recorrer a serviços externos."
        )
    exact_name = str(installed["name"])
    details = request_json("POST", "/api/show", {"model": exact_name})
    capabilities = details.get("capabilities", [])
    if "vision" not in capabilities:
        raise RuntimeError(f"O modelo local {exact_name} não declara capacidade de visão.")
    return {
        "name": exact_name,
        "digest": installed.get("digest"),
        "size_bytes": installed.get("size"),
        "capabilities": capabilities,
    }


def build_review_tasks(candidate_data: dict[str, Any]) -> list[dict[str, Any]]:
    if candidate_data.get("region") != "downed_elimination_banner":
        raise ValueError("O ficheiro de candidatos não corresponde à região vertical esperada.")
    groups = candidate_data.get("groups")
    if not isinstance(groups, list):
        raise ValueError("vertical-candidates.json não contém uma lista de grupos.")

    tasks_by_key: dict[tuple[int, str], dict[str, Any]] = {}
    for group in groups:
        if not isinstance(group, dict):
            continue
        group_id = group.get("group_id")
        selected = group.get("selected_frames")
        if not isinstance(group_id, str) or not isinstance(selected, list):
            continue
        for frame in selected:
            if not isinstance(frame, dict):
                continue
            frame_index = frame.get("frame_index")
            crop_file = frame.get("crop_file")
            time_seconds = frame.get("time_seconds")
            if (
                type(frame_index) is not int
                or not isinstance(crop_file, str)
                or not crop_file
                or not isinstance(time_seconds, (int, float))
            ):
                continue
            key = (frame_index, crop_file)
            task = tasks_by_key.setdefault(
                key,
                {
                    "frame_index": frame_index,
                    "relative_time_seconds": round(float(time_seconds), 3),
                    "crop_file": crop_file,
                    "group_ids": [],
                },
            )
            if group_id not in task["group_ids"]:
                task["group_ids"].append(group_id)

    return sorted(
        tasks_by_key.values(),
        key=lambda item: (item["relative_time_seconds"], item["frame_index"]),
    )


def validate_response(payload: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["root_not_object"]
    lines = payload.get("lines")
    fragments = payload.get("uncertain_fragments")
    if not isinstance(lines, list) or len(lines) > 20:
        errors.append("invalid_lines_array")
        lines = []
    if not isinstance(fragments, list) or len(fragments) > 10:
        errors.append("invalid_uncertain_fragments")
        fragments = []
    for line in lines:
        if not isinstance(line, dict):
            errors.append("line_not_object")
            continue
        if not isinstance(line.get("text"), str) or len(line["text"]) > 160:
            errors.append("invalid_line_text")
        if line.get("color") not in {"yellow", "cyan", "white", "other", "unknown"}:
            errors.append("invalid_line_color")
    if any(not isinstance(item, str) or len(item) > 160 for item in fragments):
        errors.append("invalid_uncertain_fragment")
    return errors


def make_review_record(
    task: dict[str, Any],
    image_hash: str,
    model_info: dict[str, Any],
    payload: dict[str, Any] | None,
    raw: dict[str, Any],
    elapsed: float,
    source_offset_seconds: float,
    errors: list[str],
) -> dict[str, Any]:
    relative_time = float(task["relative_time_seconds"])
    return {
        "frame": int(task["frame_index"]),
        "relative_time_seconds": relative_time,
        "source_video_time_seconds": round(relative_time + source_offset_seconds, 3),
        "group_ids": list(task["group_ids"]),
        "response": payload,
        "uncertain_fragments": (
            payload.get("uncertain_fragments", []) if isinstance(payload, dict) else []
        ),
        "image_sha256": image_hash,
        "model": model_info["name"],
        "model_digest": model_info.get("digest"),
        "elapsed_seconds": round(elapsed, 3),
        "done_reason": raw.get("done_reason"),
        "prompt_eval_count": raw.get("prompt_eval_count"),
        "eval_count": raw.get("eval_count"),
        "valid": not errors,
        "validation_errors": errors,
        "raw_content": raw.get("message", {}).get("content", ""),
    }


def review_one(
    scan_dir: Path,
    task: dict[str, Any],
    model_info: dict[str, Any],
    timeout: float,
    source_offset_seconds: float,
) -> dict[str, Any]:
    crop_path = (scan_dir / task["crop_file"]).resolve()
    if not crop_path.is_relative_to(scan_dir):
        raise ValueError(f"Imagem fora da pasta de análise: {task['crop_file']}")
    if not crop_path.is_file():
        raise FileNotFoundError(crop_path)

    image_hash = sha256(crop_path)
    image_b64 = base64.b64encode(crop_path.read_bytes()).decode("ascii")
    started = time.perf_counter()
    raw = request_json(
        "POST",
        "/api/chat",
        {
            "model": model_info["name"],
            "stream": False,
            "format": RESPONSE_SCHEMA,
            "keep_alive": "5m",
            "options": {
                "temperature": 0,
                "num_ctx": NUM_CTX,
                "num_predict": NUM_PREDICT,
            },
            "messages": [
                {
                    "role": "user",
                    "content": PROMPT,
                    "images": [image_b64],
                }
            ],
        },
        timeout=timeout,
    )
    elapsed = time.perf_counter() - started
    raw_content = raw.get("message", {}).get("content", "")
    try:
        payload = json.loads(raw_content)
        errors = validate_response(payload)
    except (TypeError, json.JSONDecodeError) as exc:
        payload = None
        errors = [f"json_error:{exc}"]
    if raw.get("done_reason") == "length":
        errors.append("response_truncated")

    return make_review_record(
        task,
        image_hash,
        model_info,
        payload,
        raw,
        elapsed,
        source_offset_seconds,
        errors,
    )


def atomic_write_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)


def load_existing(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError(f"Formato inválido em {path}; esperava uma lista de resultados.")
    return value


def run_review(
    scan_dir: Path,
    model: str = DEFAULT_MODEL,
    timeout: float = 240,
    source_offset_seconds: float = 0.0,
    resume: bool = False,
) -> dict[str, Any]:
    scan_dir = scan_dir.expanduser().resolve(strict=True)
    progress_path = scan_dir / "progress.json"
    source_path = scan_dir / "source.json"
    candidates_path = scan_dir / "vertical-candidates.json"
    output_path = scan_dir / "qwen-candidate-review.json"

    if not progress_path.is_file() or not source_path.is_file():
        raise FileNotFoundError("Faltam progress.json ou source.json no scan.")
    progress = json.loads(progress_path.read_text(encoding="utf-8"))
    source = json.loads(source_path.read_text(encoding="utf-8"))
    if progress.get("status") != "completed":
        raise RuntimeError("O scan OCR não está completo; não vou rever resultados parciais.")
    if source.get("profile") != "vertical_banner":
        raise RuntimeError("O scan não foi produzido com o perfil vertical_banner.")
    if source.get("video_filter") != "crop=1080:1398:0:522":
        raise RuntimeError("O recorte do vídeo não corresponde ao perfil vertical esperado.")
    if not source.get("extraction_complete", True):
        raise RuntimeError("A extração de frames não ficou concluída.")
    if not candidates_path.is_file():
        raise FileNotFoundError(f"Falta {candidates_path}")

    candidate_data = json.loads(candidates_path.read_text(encoding="utf-8"))
    tasks = build_review_tasks(candidate_data)

    if output_path.exists() and not resume:
        raise FileExistsError(
            f"{output_path} já existe. Usa --resume para continuar sem perder resultados."
        )
    existing = load_existing(output_path) if resume else []
    if not tasks:
        if existing:
            raise RuntimeError("Existem resultados Qwen antigos, mas a seleção atual não contém imagens.")
        atomic_write_json(output_path, [])
        summary = {
            "scan_dir": str(scan_dir),
            "model": None,
            "candidate_groups": len(candidate_data.get("groups", [])),
            "selected_images": 0,
            "reviewed_images": 0,
            "valid_json_images": 0,
            "invalid_json_images": 0,
            "new_inferences_this_run": 0,
            "elapsed_seconds_this_run": 0.0,
            "source_offset_seconds": source_offset_seconds,
            "ollama_endpoint": OLLAMA,
            "network_policy": "loopback_only; trust_env=false; no cloud fallback; no model downloads",
            "output": str(output_path),
            "note": "Nenhum candidato visual foi selecionado; não foi chamada inferência.",
        }
        atomic_write_json(scan_dir / "qwen-candidate-review-summary.json", summary)
        return summary

    model_info = require_local_vision_model(model)
    if existing:
        for item in existing:
            if item.get("model") != model_info["name"]:
                raise RuntimeError("Não vou misturar resultados de modelos diferentes num resume.")
            if item.get("model_digest") != model_info.get("digest"):
                raise RuntimeError("O digest do modelo mudou; inicia uma revisão numa pasta nova.")
            offset = float(item.get("source_video_time_seconds", 0)) - float(item.get("relative_time_seconds", 0))
            if abs(offset - source_offset_seconds) > 0.001:
                raise RuntimeError("O offset temporal mudou; não vou misturar timestamps.")

    completed_hashes = {
        (int(item["frame"]), str(item["image_sha256"]))
        for item in existing
        if item.get("valid") is True
        and isinstance(item.get("frame"), int)
        and isinstance(item.get("image_sha256"), str)
    }
    by_frame: dict[int, dict[str, Any]] = {
        int(item["frame"]): item
        for item in existing
        if isinstance(item.get("frame"), int)
    }

    started_all = time.perf_counter()
    completed_now = 0
    for index, task in enumerate(tasks, start=1):
        crop_path = (scan_dir / task["crop_file"]).resolve()
        if not crop_path.is_relative_to(scan_dir) or not crop_path.is_file():
            raise FileNotFoundError(f"Imagem candidata inválida: {task['crop_file']}")
        image_hash = sha256(crop_path)
        key = (int(task["frame_index"]), image_hash)
        if key in completed_hashes:
            continue

        result = review_one(
            scan_dir,
            task,
            model_info,
            timeout,
            source_offset_seconds,
        )
        by_frame[int(result["frame"])] = result
        existing = sorted(
            by_frame.values(),
            key=lambda item: (
                float(item.get("source_video_time_seconds") or 0),
                int(item.get("frame") or 0),
            ),
        )
        atomic_write_json(output_path, existing)
        completed_now += 1
        print(
            f"Qwen {index}/{len(tasks)} | frame {result['frame']} | "
            f"{result['source_video_time_seconds']:.2f}s | "
            f"{'JSON válido' if result['valid'] else 'JSON inválido'} | "
            f"{result['elapsed_seconds']:.1f}s",
            flush=True,
        )

    final_rows = sorted(
        by_frame.values(),
        key=lambda item: (
            float(item.get("source_video_time_seconds") or 0),
            int(item.get("frame") or 0),
        ),
    )
    valid_count = sum(item.get("valid") is True for item in final_rows)
    summary = {
        "scan_dir": str(scan_dir),
        "model": model_info,
        "candidate_groups": len(candidate_data.get("groups", [])),
        "selected_images": len(tasks),
        "reviewed_images": len(final_rows),
        "valid_json_images": valid_count,
        "invalid_json_images": len(final_rows) - valid_count,
        "new_inferences_this_run": completed_now,
        "elapsed_seconds_this_run": round(time.perf_counter() - started_all, 3),
        "source_offset_seconds": source_offset_seconds,
        "ollama_endpoint": OLLAMA,
        "network_policy": "loopback_only; trust_env=false; no cloud fallback; no model downloads",
        "output": str(output_path),
    }
    atomic_write_json(scan_dir / "qwen-candidate-review-summary.json", summary)
    if len(final_rows) != len(tasks) or valid_count != len(tasks):
        raise RuntimeError(
            f"Revisão incompleta: {valid_count}/{len(tasks)} respostas válidas. "
            "Os resultados parciais foram guardados; volta a executar com --resume."
        )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Revisão literal, local e retomável dos candidatos HUD verticais com Qwen3-VL."
    )
    parser.add_argument("--scan-dir", type=Path)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--timeout", type=float, default=240)
    parser.add_argument("--source-offset-seconds", type=float, default=0.0)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--check-model",
        action="store_true",
        help="Confirma que o Qwen3-VL já está instalado localmente, sem iniciar inferências.",
    )
    args = parser.parse_args()

    if args.check_model:
        info = require_local_vision_model(args.model)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    if args.scan_dir is None:
        parser.error("--scan-dir é obrigatório, exceto com --check-model.")

    summary = run_review(
        args.scan_dir,
        model=args.model,
        timeout=args.timeout,
        source_offset_seconds=args.source_offset_seconds,
        resume=args.resume,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERRO: {exc}", file=os.sys.stderr, flush=True)
        raise SystemExit(1)
