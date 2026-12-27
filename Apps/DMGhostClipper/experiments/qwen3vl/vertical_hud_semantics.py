from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


PATTERNS = {
    "enemy_downed": re.compile(r"\bENEMY\s+DOWN(?:ED)?\b", re.IGNORECASE),
    "enemy_killed": re.compile(r"\bENEMY\s+KILLED\b", re.IGNORECASE),
    "elimination": re.compile(r"\bELIMINAT(?:ION|ED)\b", re.IGNORECASE),
    "double_kill": re.compile(r"\bDOUBLE\s+KILL\b", re.IGNORECASE),
    "triple_kill": re.compile(r"\bTRIPLE\s+KILL\b", re.IGNORECASE),
    "squad_wipe": re.compile(r"\b(?:SQUAD|TEAM)\s+(?:WIPE|WIPED)\b", re.IGNORECASE),
    "armor_break": re.compile(r"\bARMOR\s+BREAK\b", re.IGNORECASE),
    "looted": re.compile(r"\bLOOTED\b", re.IGNORECASE),
}


def classify_frame(result: dict[str, Any]) -> dict[str, Any]:
    """Classify literal OCR transcription; never infer kills or target identity."""
    response = result.get("response")
    if not isinstance(response, dict):
        response = {}

    lines = response.get("lines")
    if not isinstance(lines, list):
        lines = []

    normalized_lines: list[dict[str, str]] = []
    texts: list[str] = []
    for line in lines:
        if not isinstance(line, dict):
            continue
        text = line.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        clean = re.sub(r"\s+", " ", text).strip()
        texts.append(clean)
        color = line.get("color")
        normalized_lines.append({
            "text": clean,
            "color": color if isinstance(color, str) else "unknown",
        })

    combined = "\n".join(texts)
    signals = {
        name: bool(pattern.search(combined))
        for name, pattern in PATTERNS.items()
    }

    if signals["squad_wipe"]:
        classification = "squad_wipe_notification_only"
    elif signals["triple_kill"]:
        classification = "triple_kill_notification_only"
    elif signals["double_kill"]:
        classification = "double_kill_notification_only"
    elif signals["enemy_killed"] and signals["elimination"]:
        classification = "enemy_killed_and_elimination_notifications"
    elif signals["enemy_killed"]:
        classification = "enemy_killed_notification_only"
    elif signals["enemy_downed"] and signals["elimination"]:
        classification = "downed_and_elimination_notifications"
    elif signals["enemy_downed"]:
        classification = "downed_notification_only"
    elif signals["elimination"]:
        classification = "elimination_notification_only"
    elif signals["armor_break"]:
        classification = "armor_break_only"
    elif signals["looted"]:
        classification = "loot_notification_only"
    else:
        classification = "other_hud_text_or_unclassified"

    return {
        "frame": result.get("frame"),
        "relative_time_seconds": result.get("relative_time_seconds"),
        "source_video_time_seconds": result.get("source_video_time_seconds"),
        "group_ids": result.get("group_ids", []),
        "recognized_lines": normalized_lines,
        "signals": signals,
        "classification": classification,
        "target_identity_confirmed": False,
        "kill_counter_checked": False,
        "kill_confirmed_by_this_stage": False,
        "uncertain_fragments": (
            response.get("uncertain_fragments", [])
            if isinstance(response.get("uncertain_fragments", []), list)
            else []
        ),
        "image_sha256": result.get("image_sha256"),
    }


def classify_group(
    group_id: str,
    frame_results: list[dict[str, Any]],
    group_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Aggregate repeated frame readings into one notification-level summary."""
    ordered = sorted(
        frame_results,
        key=lambda item: (
            float(item.get("source_video_time_seconds") or 0),
            int(item.get("frame") or 0),
        ),
    )
    # Accept both already-classified frame records and raw Qwen review
    # records. Tests and callers may pass the latter directly.
    frame_signals = [
        item.get("signals")
        if isinstance(item.get("signals"), dict)
        else classify_frame(item)["signals"]
        for item in ordered
    ]
    signals = {
        name: any(item_signals.get(name, False) for item_signals in frame_signals)
        for name in PATTERNS
    }

    if signals["squad_wipe"]:
        classification = "squad_wipe_notification_only"
        interpretation = (
            "Foi reconhecido texto explícito SQUAD/TEAM WIPE no HUD. "
            "Isto é uma notificação textual; não é inferido a partir da proximidade de kills."
        )
    elif signals["triple_kill"]:
        classification = "triple_kill_notification_only"
        interpretation = (
            "Foi reconhecido texto explícito TRIPLE KILL no HUD. "
            "A categoria deriva do texto, não de uma contagem temporal de eventos."
        )
    elif signals["double_kill"]:
        classification = "double_kill_notification_only"
        interpretation = (
            "Foi reconhecido texto explícito DOUBLE KILL no HUD. "
            "A categoria deriva do texto, não de uma contagem temporal de eventos."
        )
    elif signals["enemy_killed"] and signals["elimination"]:
        classification = "enemy_killed_and_elimination_notifications"
        interpretation = (
            "Foram reconhecidos ENEMY KILLED e ELIMINATION no texto do HUD. "
            "Isto continua a ser evidência de notificação, não uma kill confirmada pelo contador."
        )
    elif signals["enemy_killed"]:
        classification = "enemy_killed_notification_only"
        interpretation = (
            "Foi reconhecido texto explícito ENEMY KILLED no HUD. "
            "É uma notificação candidata, não uma contagem verificada de kills."
        )
    elif signals["enemy_downed"] and signals["elimination"]:
        classification = "downed_and_elimination_notifications"
        interpretation = (
            "Foram reconhecidos avisos de derrube e eliminação no mesmo grupo "
            "temporal. A proximidade não prova que se trata do mesmo operador."
        )
    elif signals["enemy_downed"]:
        classification = "downed_notification_only"
        interpretation = (
            "Foi reconhecida uma notificação de inimigo derrubado; não foi "
            "reconhecida uma notificação de eliminação neste grupo."
        )
    elif signals["elimination"]:
        classification = "elimination_notification_only"
        interpretation = (
            "Foi reconhecida uma notificação de eliminação, sem notificação "
            "de derrube reconhecida neste grupo."
        )
    elif signals["armor_break"]:
        classification = "armor_break_only"
        interpretation = "Foi reconhecido apenas Armor Break; não é uma kill."
    elif signals["looted"]:
        classification = "loot_notification_only"
        interpretation = "Foi reconhecida uma notificação de saque; não é uma kill."
    else:
        classification = "other_hud_text_or_unclassified"
        interpretation = (
            "O filtro visual selecionou este grupo, mas a transcrição não contém "
            "nenhuma das notificações semânticas reconhecidas."
        )

    metadata = group_metadata or {}
    return {
        "group_id": group_id,
        "first_seen_relative_seconds": metadata.get("first_seen_seconds"),
        "last_seen_relative_seconds": metadata.get("last_seen_seconds"),
        "first_seen_source_seconds": (
            round(float(metadata["first_seen_seconds"]) + _source_offset(frame_results), 3)
            if metadata.get("first_seen_seconds") is not None
            else None
        ),
        "last_seen_source_seconds": (
            round(float(metadata["last_seen_seconds"]) + _source_offset(frame_results), 3)
            if metadata.get("last_seen_seconds") is not None
            else None
        ),
        "candidate_frame_count": metadata.get("candidate_frame_count"),
        "reviewed_frame_count": len(ordered),
        "reviewed_frames": [item.get("frame") for item in ordered],
        "signals": signals,
        "classification": classification,
        "target_identity_confirmed": False,
        "kill_counter_checked": False,
        "kill_confirmed_by_this_stage": False,
        "interpretation": interpretation,
    }


def _source_offset(frame_results: list[dict[str, Any]]) -> float:
    for item in frame_results:
        source = item.get("source_video_time_seconds")
        relative = item.get("relative_time_seconds")
        if isinstance(source, (int, float)) and isinstance(relative, (int, float)):
            return float(source) - float(relative)
    return 0.0


def build_report(
    candidate_data: dict[str, Any],
    qwen_results: list[dict[str, Any]],
) -> dict[str, Any]:
    groups = candidate_data.get("groups")
    if not isinstance(groups, list):
        raise ValueError("vertical-candidates.json não contém uma lista de grupos.")

    classified_frames = [classify_frame(item) for item in qwen_results]
    by_group: dict[str, list[dict[str, Any]]] = {}
    for item in classified_frames:
        group_ids = item.get("group_ids")
        if not isinstance(group_ids, list):
            continue
        for group_id in group_ids:
            if isinstance(group_id, str):
                by_group.setdefault(group_id, []).append(item)

    metadata_by_id = {
        item.get("group_id"): item
        for item in groups
        if isinstance(item, dict) and isinstance(item.get("group_id"), str)
    }

    group_reports = []
    for group_id, metadata in metadata_by_id.items():
        group_reports.append(
            classify_group(
                group_id,
                by_group.get(group_id, []),
                metadata,
            )
        )

    counts: dict[str, int] = {}
    for group in group_reports:
        key = group["classification"]
        counts[key] = counts.get(key, 0) + 1

    source_offsets = [
        float(item["source_video_time_seconds"]) - float(item["relative_time_seconds"])
        for item in qwen_results
        if isinstance(item.get("source_video_time_seconds"), (int, float))
        and isinstance(item.get("relative_time_seconds"), (int, float))
    ]
    source_offset = source_offsets[0] if source_offsets else None
    if source_offsets and any(abs(value - source_offsets[0]) > 0.001 for value in source_offsets):
        raise ValueError("Os resultados Qwen incluem offsets de vídeo inconsistentes.")

    return {
        "source_offset_seconds": source_offset,
        "frames_reviewed": len(classified_frames),
        "candidate_groups": len(group_reports),
        "group_classification_counts": counts,
        "frame_classifications": classified_frames,
        "groups": group_reports,
        "safety": {
            "automatic_kill_count": None,
            "kill_counter_checked": False,
            "target_identity_confirmed": False,
            "warning": (
                "Este relatório classifica texto reconhecido pelo Qwen. Não confirma "
                "kills, contagem de kills, autoria ou identidade do operador."
            ),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Classificação semântica conservadora das transcrições Qwen de HUD vertical."
    )
    parser.add_argument("--scan-dir", required=True, type=Path)
    parser.add_argument("--source-offset-seconds", type=float)
    parser.add_argument(
        "--output",
        type=Path,
        help="Escreve o relatório num novo caminho sem substituir relatórios existentes.",
    )
    args = parser.parse_args()

    scan_dir = args.scan_dir.expanduser().resolve(strict=True)
    candidates_path = scan_dir / "vertical-candidates.json"
    qwen_path = scan_dir / "qwen-candidate-review.json"
    output_path = (
        args.output.expanduser().resolve()
        if args.output is not None
        else scan_dir / "vertical-semantic-report.json"
    )

    if output_path.exists():
        raise FileExistsError(f"Não vou substituir resultados existentes: {output_path}")

    candidate_data = json.loads(candidates_path.read_text(encoding="utf-8"))
    qwen_results = json.loads(qwen_path.read_text(encoding="utf-8"))

    if not isinstance(qwen_results, list):
        raise ValueError("qwen-candidate-review.json tem de conter uma lista.")

    report = build_report(candidate_data, qwen_results)

    if args.source_offset_seconds is not None:
        offset = args.source_offset_seconds
        report["source_offset_seconds"] = offset
        for group in report["groups"]:
            if group["first_seen_relative_seconds"] is not None:
                group["first_seen_source_seconds"] = round(
                    group["first_seen_relative_seconds"] + offset, 3
                )
            if group["last_seen_relative_seconds"] is not None:
                group["last_seen_source_seconds"] = round(
                    group["last_seen_relative_seconds"] + offset, 3
                )

    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(json.dumps({
        "source_offset_seconds": report["source_offset_seconds"],
        "frames_reviewed": report["frames_reviewed"],
        "candidate_groups": report["candidate_groups"],
        "group_classification_counts": report["group_classification_counts"],
        "output": str(output_path),
    }, ensure_ascii=False, indent=2))

    for group in report["groups"]:
        first = group["first_seen_source_seconds"]
        last = group["last_seen_source_seconds"]
        time_text = (
            f"{first:.2f}s–{last:.2f}s"
            if first is not None and last is not None
            else "tempo indisponível"
        )
        print(
            f"{group['group_id']}: {time_text} | "
            f"{group['classification']} | "
            f"frames revistos: {group['reviewed_frames']}"
        )
        print(f"  {group['interpretation']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
