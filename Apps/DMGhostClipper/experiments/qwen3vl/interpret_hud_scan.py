from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

EXP = Path(__file__).resolve().parent
OUT_OVERRIDE = __import__("os").environ.get("DMGHOST_QWEN_OUT", "").strip()
OUT = Path(OUT_OVERRIDE).expanduser().resolve() if OUT_OVERRIDE else EXP / "output"

# Exact reads are preferred. A second, deliberately conservative pattern
# preserves common OCR confusions such as I7TH -> 17TH.
COUNTER_RE = re.compile(r"\b(\d{1,2})(ST|ND|RD|TH)\s*KILL\b", re.IGNORECASE)
FUZZY_COUNTER_RE = re.compile(
    r"(?<![A-Z0-9])[^A-Z0-9]{0,3}([IL][0-9])\s*(ST|ND|RD|TH)\s*KILL\b",
    re.IGNORECASE,
)
ELIMINATION_RE = re.compile(
    r"\b(?:ELIMINAT(?:ED|ION|IONS)|\+\s*100\s+ELIMINATION)\b",
    re.IGNORECASE,
)
ELIMINATED_CONFIRMATION_RE = re.compile(r"\bELIMINATED\b", re.IGNORECASE)
DOWNED_RE = re.compile(r"\b(?:ENEMY\s+DOWNED|DOWNED)\b", re.IGNORECASE)
ELIMINATION_POINTS_RE = re.compile(
    r"\+\s*(\d{1,3})\s+ELIMINATION\b", re.IGNORECASE
)

# Consecutive OCR frames are observations of a persistent HUD toast, not
# separate game events. A >1.25 s gap starts a new notification group.
SIGNAL_GROUP_MAX_GAP_SECONDS = 1.25
DOWNED_CONTEXT_AFTER_SECONDS = 1.25
# A broad +/-1.5 s window can reuse one persistent ELIMINATED overlay for
# multiple kill counters. Require near-simultaneous OCR evidence instead.
ELIMINATION_SUPPORT_WINDOW_SECONDS = 0.30


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().upper()


def ordinal_is_valid(value: int, suffix: str) -> bool:
    suffix = suffix.upper()
    if 10 <= value % 100 <= 20:
        expected = "TH"
    else:
        expected = {1: "ST", 2: "ND", 3: "RD"}.get(value % 10, "TH")
    return suffix == expected


def parse_counter_matches(text: str) -> list[dict[str, Any]]:
    """Return exact and cautiously recovered OCR kill-counter readings."""
    normalized = normalize(text)
    matches: list[dict[str, Any]] = []
    occupied_spans: list[tuple[int, int]] = []

    for match in COUNTER_RE.finditer(normalized):
        value = int(match.group(1))
        suffix = match.group(2).upper()
        if ordinal_is_valid(value, suffix):
            matches.append({
                "value": value,
                "suffix": suffix,
                "match_type": "exact",
                "matched_text": match.group(0),
            })
            occupied_spans.append(match.span())

    for match in FUZZY_COUNTER_RE.finditer(normalized):
        if any(
            match.start() < end and match.end() > start
            for start, end in occupied_spans
        ):
            continue
        raw_digits = match.group(1).upper()
        value = int("1" + raw_digits[1])
        suffix = match.group(2).upper()
        if ordinal_is_valid(value, suffix):
            matches.append({
                "value": value,
                "suffix": suffix,
                "match_type": "ocr_ambiguous",
                "matched_text": match.group(0),
            })

    matches.sort(key=lambda item: (item["value"], item["match_type"]))
    return matches


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def source_clip_offset(window_id: str) -> dict[str, Any]:
    manifest_path = OUT / "manifest.json"
    frames_path = OUT / "frames.json"
    if manifest_path.is_file() and frames_path.is_file():
        manifest = load_json(manifest_path)
        frames = load_json(frames_path)
        window = next((item for item in frames if item.get("window_id") == window_id), None)
        if window:
            source = next((item for item in manifest.get("sources", [])
                           if item.get("id") == window.get("source_id")), None)
            if source:
                duration = float(source["duration_seconds"])
                span = min(12.0, max(0.1, duration - 0.1))
                start = max(0.0, min(duration - span, float(window["center"]) - span / 2))
                return {
                    "source_id": source["id"],
                    "source_filename": source.get("filename"),
                    "source_path": source.get("path"),
                    "source_clip_offset_seconds": round(start, 3),
                }

    # For a full, standalone clip scan, OCR timestamps already use the source
    # clip's own clock: its offset is zero.
    scan_summary = OUT / "hud-scan" / "summary.json"
    if scan_summary.is_file():
        summary = load_json(scan_summary)
        source_path = summary.get("source_video")
        if source_path:
            return {
                "source_id": "standalone_input",
                "source_filename": Path(source_path).name,
                "source_path": source_path,
                "source_clip_offset_seconds": 0.0,
            }
    return {}


def extract_signal_reads(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract distinct semantic signals; one OCR row may contain several."""
    signal_reads: list[dict[str, Any]] = []
    for row in records:
        text = str(row.get("text", ""))
        normalized = normalize(text)
        try:
            timestamp = round(float(row["time_seconds"]), 3)
        except (KeyError, TypeError, ValueError):
            continue

        base = {
            "time_seconds": timestamp,
            "region": str(row.get("region", "")),
            "text": text,
            "normalized_text": normalized,
            "crop_file": row.get("crop_file"),
            "frame_index": row.get("frame_index"),
        }

        if DOWNED_RE.search(normalized):
            signal_reads.append({
                **base,
                "signal_type": "enemy_downed",
                "signal_value": "enemy_downed",
            })

        for match in ELIMINATION_POINTS_RE.finditer(normalized):
            signal_reads.append({
                **base,
                "signal_type": "elimination_points",
                "signal_value": int(match.group(1)),
            })

        if ELIMINATED_CONFIRMATION_RE.search(normalized):
            signal_reads.append({
                **base,
                "signal_type": "elimination_confirmation",
                "signal_value": "eliminated",
            })

    return signal_reads


def group_signal_reads(
    signal_reads: list[dict[str, Any]],
    max_gap_seconds: float = SIGNAL_GROUP_MAX_GAP_SECONDS,
) -> list[dict[str, Any]]:
    """Collapse repeated OCR observations of the same visible HUD signal."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for read in signal_reads:
        grouped.setdefault(str(read["signal_type"]), []).append(read)

    result: list[dict[str, Any]] = []
    id_prefix = {
        "enemy_downed": "DOWNED",
        "elimination_points": "ELIM-PTS",
        "elimination_confirmation": "ELIM-CARD",
    }

    for signal_type, reads in grouped.items():
        reads.sort(key=lambda item: (item["time_seconds"], item["region"]))
        clusters: list[list[dict[str, Any]]] = []
        for read in reads:
            if (
                not clusters
                or read["time_seconds"] - clusters[-1][-1]["time_seconds"] > max_gap_seconds
            ):
                clusters.append([read])
            else:
                clusters[-1].append(read)

        for index, cluster in enumerate(clusters, start=1):
            value_counts: dict[str, int] = {}
            for read in cluster:
                value = str(read["signal_value"])
                value_counts[value] = value_counts.get(value, 0) + 1
            values = sorted(value_counts, key=lambda value: (int(value) if value.isdigit() else value))
            highest_count = max(value_counts.values())
            dominant_values = sorted(
                value for value, count in value_counts.items()
                if count == highest_count
            )
            dominant_value = (
                int(dominant_values[0]) if len(dominant_values) == 1
                and dominant_values[0].isdigit()
                else dominant_values[0] if len(dominant_values) == 1
                else None
            )
            result.append({
                "group_id": f"{id_prefix.get(signal_type, signal_type.upper())}-{index:03d}",
                "signal_type": signal_type,
                "signal_value": dominant_value,
                "observed_values": [
                    int(value) if value.isdigit() else value for value in values
                ],
                "value_read_counts": value_counts,
                "value_ambiguous": len(dominant_values) != 1,
                "first_seen_seconds": cluster[0]["time_seconds"],
                "last_seen_seconds": cluster[-1]["time_seconds"],
                "read_count": len(cluster),
                "unique_frame_count": len({
                    read.get("frame_index") for read in cluster
                    if read.get("frame_index") is not None
                }),
                "regions": sorted({read["region"] for read in cluster}),
                "evidence": cluster,
                "interpretation": (
                    "grupo_de_leituras_da_mesma_notificacao_visivel; "
                    "nao equivale a varios operadores derrubados/eliminados"
                ),
            })

    result.sort(key=lambda item: (item["first_seen_seconds"], item["signal_type"]))
    return result


def interpret_records(records: list[dict[str, Any]], window_id: str = "W07") -> dict[str, Any]:
    counter_reads: dict[int, list[dict[str, Any]]] = {}
    elimination_reads: list[dict[str, Any]] = []

    for row in records:
        text = str(row.get("text", ""))
        normalized = normalize(text)
        try:
            timestamp = float(row["time_seconds"])
        except (KeyError, TypeError, ValueError):
            continue
        item = {
            "time_seconds": round(timestamp, 3),
            "region": str(row.get("region", "")),
            "text": text,
            "normalized_text": normalized,
            "crop_file": row.get("crop_file"),
            "frame_index": row.get("frame_index"),
        }

        for parsed in parse_counter_matches(normalized):
            evidence = dict(item)
            evidence["counter_match_type"] = parsed["match_type"]
            evidence["counter_matched_text"] = parsed["matched_text"]
            evidence["counter_suffix"] = parsed["suffix"]
            counter_reads.setdefault(parsed["value"], []).append(evidence)

        if ELIMINATION_RE.search(normalized):
            elimination_reads.append(item)

    signal_reads = extract_signal_reads(records)
    signal_groups = group_signal_reads(signal_reads)
    downed_groups = [
        group for group in signal_groups if group["signal_type"] == "enemy_downed"
    ]
    elimination_points_groups = [
        group for group in signal_groups if group["signal_type"] == "elimination_points"
    ]
    elimination_confirmation_groups = [
        group for group in signal_groups
        if group["signal_type"] == "elimination_confirmation"
    ]

    counter_groups = []
    for value, reads in sorted(counter_reads.items()):
        # A kill counter is persistent HUD state, not a transient notification.
        reads.sort(key=lambda item: (item["time_seconds"], item["region"]))
        exact_count = sum(
            item.get("counter_match_type") == "exact" for item in reads
        )
        counter_groups.append({
            "counter_value": value,
            "cluster": 1,
            "first_seen_seconds": reads[0]["time_seconds"],
            "last_seen_seconds": reads[-1]["time_seconds"],
            "read_count": len(reads),
            "exact_read_count": exact_count,
            "ambiguous_read_count": len(reads) - exact_count,
            "reads": reads,
        })

    counter_groups.sort(key=lambda item: (item["first_seen_seconds"], item["counter_value"]))

    events = []
    for index, group in enumerate(counter_groups):
        first_seen = group["first_seen_seconds"]
        supporting = [
            row for row in elimination_reads
            if abs(row["time_seconds"] - first_seen)
            <= ELIMINATION_SUPPORT_WINDOW_SECONDS
        ]
        previous = counter_groups[index - 1] if index > 0 else None
        progression = None
        if previous and previous["first_seen_seconds"] < first_seen:
            delta = group["counter_value"] - previous["counter_value"]
            progression = {
                "from": previous["counter_value"],
                "to": group["counter_value"],
                "increment": delta,
                "consecutive": delta == 1,
            }

        if group["exact_read_count"] == 0:
            status = "ambiguous_counter_review_required"
            rationale = (
                "O OCR leu um possível contador ordinal, mas confundiu o primeiro "
                "dígito (I/L com 1). O texto de eliminação próximo ajuda a localizar "
                "o acontecimento, mas a imagem original tem de ser revista."
                if supporting else
                "O OCR leu um possível contador ordinal com um primeiro dígito "
                "ambíguo (I/L com 1). Rever a imagem original antes de contar como kill."
            )
        elif supporting:
            status = "strong_candidate"
            rationale = (
                "Contador ordinal de kill acompanhado por leitura OCR explícita "
                "de ELIMINATED/ELIMINATION na mesma observação ou até 0,30 s."
            )
        else:
            status = "counter_only_review_required"
            rationale = (
                "Foi lido um contador ordinal de kill, mas não apareceu texto "
                "ELIMINATED/ELIMINATION suficientemente próximo."
            )

        related_downed = [
            signal for signal in downed_groups
            if signal["first_seen_seconds"] <= first_seen
            and first_seen <= signal["last_seen_seconds"] + DOWNED_CONTEXT_AFTER_SECONDS
        ]

        events.append({
            "event_id": f"{window_id}-K{group['counter_value']}-{group['cluster']}",
            "category": "kill",
            "counter_value": group["counter_value"],
            "status": status,
            "rationale": rationale,
            "first_seen_seconds_in_excerpt": first_seen,
            "counter_last_seen_seconds_in_excerpt": group["last_seen_seconds"],
            "source_time_seconds_interval": None,
            "counter_read_count": group["read_count"],
            "counter_exact_read_count": group["exact_read_count"],
            "counter_ambiguous_read_count": group["ambiguous_read_count"],
            "counter_evidence": group["reads"],
            "elimination_support": supporting,
            "counter_progression": progression,
            "downed_context": {
                "related_notification_group_ids": [
                    signal["group_id"] for signal in related_downed
                ],
                "relation": (
                    "notificacao_downed_visivel_antes_ou_durante_o_contador"
                    if related_downed else "no_temporal_downed_context_detected"
                ),
                "target_identity_confirmed": False,
                "warning": (
                    "A proximidade temporal nao prova que a kill pertence ao operador "
                    "anteriormente derrubado."
                    if related_downed else None
                ),
            },
        })

    offset = source_clip_offset(window_id)
    offset_seconds = float(offset.get("source_clip_offset_seconds", 0.0))
    for event in events:
        first = event["first_seen_seconds_in_excerpt"]
        if offset:
            event["first_seen_seconds_in_source_clip"] = round(
                offset_seconds + first, 3
            )
            event["source_time_seconds_interval"] = [
                round(offset_seconds +
                      min([first] + [r["time_seconds"] for r in event["elimination_support"]]), 3),
                round(offset_seconds +
                      max([first] + [r["time_seconds"] for r in event["elimination_support"]]), 3),
            ]

    def public_group(group: dict[str, Any]) -> dict[str, Any]:
        return {
            key: value for key, value in group.items()
            if key != "evidence"
        } | {
            "evidence": group["evidence"]
        }

    timeline_events = []
    for group in signal_groups:
        timeline_events.append({
            "event_type": group["signal_type"],
            "event_id": group["group_id"],
            "time_seconds": group["first_seen_seconds"],
            "last_seen_seconds": group["last_seen_seconds"],
            "status": "notification_grouped",
            "read_count": group["read_count"],
            "regions": group["regions"],
            "target_identity_confirmed": False,
        })
    for event in events:
        timeline_events.append({
            "event_type": "kill_counter",
            "event_id": event["event_id"],
            "time_seconds": event["first_seen_seconds_in_excerpt"],
            "last_seen_seconds": event["counter_last_seen_seconds_in_excerpt"],
            "status": event["status"],
            "counter_value": event["counter_value"],
            "downed_context": event["downed_context"],
        })
    timeline_events.sort(key=lambda item: (item["time_seconds"], item["event_type"]))

    downed_summary = [
        {
            **public_group(group),
            "classification": "notification_group_not_kill_count",
        }
        for group in downed_groups
    ]

    distinct_values = sorted(counter_reads)
    return {
        "window_id": window_id,
        "interpretation": (
            "Contadores ordinais produzem candidatos a kill. Leituras persistentes de "
            "Enemy Downed, pontuação de eliminação e cartões ELIMINATED são agrupadas "
            "por continuidade temporal. Um grupo de notificações nao equivale a um "
            "operador distinto. A relação downed/finish é apenas contextual; a identidade "
            "do alvo não pode ser inferida apenas pela proximidade temporal."
        ),
        "source": offset,
        "distinct_kill_counters": distinct_values,
        "distinct_counter_groups": len(counter_groups),
        "candidate_kills": events,
        "hud_notification_groups": signal_groups,
        "downed_notification_groups": downed_summary,
        "elimination_points_notification_groups": [
            public_group(group) for group in elimination_points_groups
        ],
        "elimination_confirmation_groups": [
            public_group(group) for group in elimination_confirmation_groups
        ],
        "event_timeline": timeline_events,
        "downed_signals_excluded_from_kill_count": downed_summary,
        "summary": {
            "candidate_kills": len(events),
            "strong_candidates": sum(e["status"] == "strong_candidate" for e in events),
            "counter_only_candidates": sum(
                e["status"] == "counter_only_review_required" for e in events
            ),
            "ambiguous_counter_candidates": sum(
                e["status"] == "ambiguous_counter_review_required" for e in events
            ),
            "downed_signal_reads": sum(
                1 for read in signal_reads if read["signal_type"] == "enemy_downed"
            ),
            "downed_notification_groups": len(downed_groups),
            "downed_signals_not_counted": len(downed_groups),
            "elimination_points_notification_groups": len(elimination_points_groups),
            "elimination_confirmation_groups": len(elimination_confirmation_groups),
        },
    }


def write_report(result: dict[str, Any]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    json_path = OUT / "hud-scan" / "event-report.json"
    csv_path = OUT / "hud-scan" / "event-report.csv"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    with csv_path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "event_id", "category", "counter_value", "status",
            "first_seen_seconds_in_excerpt", "first_seen_seconds_in_source_clip",
            "counter_read_count", "supporting_elimination_reads",
            "downed_context_notification_groups",
        ])
        writer.writeheader()
        for event in result["candidate_kills"]:
            writer.writerow({
                "event_id": event["event_id"],
                "category": event["category"],
                "counter_value": event["counter_value"],
                "status": event["status"],
                "first_seen_seconds_in_excerpt": event["first_seen_seconds_in_excerpt"],
                "first_seen_seconds_in_source_clip": event.get("first_seen_seconds_in_source_clip"),
                "counter_read_count": event["counter_read_count"],
                "supporting_elimination_reads": len(event["elimination_support"]),
                "downed_context_notification_groups": len(
                    event["downed_context"]["related_notification_group_ids"]
                ),
            })


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(
        description="Interpreta contadores e agrupa notificações persistentes de HUD, sem IA."
    )
    parser.add_argument("--window", default="W07")
    args = parser.parse_args()
    scan_file = OUT / "hud-scan" / "ocr.jsonl"
    if not scan_file.is_file():
        raise FileNotFoundError(f"Ficheiro OCR em falta: {scan_file}")
    records = [
        json.loads(line)
        for line in scan_file.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    result = interpret_records(records, args.window)
    write_report(result)
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    for event in result["candidate_kills"]:
        print(
            f"{event['event_id']}: contador {event['counter_value']} — "
            f"{event['status']} — {event['first_seen_seconds_in_excerpt']:.2f}s"
        )
    print(f"Relatório JSON: {OUT / 'hud-scan' / 'event-report.json'}")
    print(f"Relatório CSV: {OUT / 'hud-scan' / 'event-report.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
