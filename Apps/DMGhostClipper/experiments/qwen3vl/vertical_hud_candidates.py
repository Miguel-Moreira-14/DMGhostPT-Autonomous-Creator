from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops

MIN_YELLOW_PIXELS = 700
MAX_BBOX_AREA_RATIO = 0.30
MAX_CLUSTER_GAP_SECONDS = 0.75
SAMPLES_PER_GROUP = 4
TARGET_REGION = "downed_elimination_banner"


def _threshold_channel(image: Image.Image, predicate: Any) -> Image.Image:
    return image.point(lambda value: 255 if predicate(value) else 0)


def analyze_yellow_mask(path: Path) -> dict[str, Any]:
    """Measure strict yellow pixels and their spatial bounding box using Pillow only."""
    with Image.open(path) as source:
        image = source.convert("RGB")
        red, green, blue = image.split()

        mask = ImageChops.multiply(
            _threshold_channel(red, lambda value: value > 140),
            _threshold_channel(green, lambda value: value > 110),
        )
        mask = ImageChops.multiply(
            mask,
            _threshold_channel(blue, lambda value: value < 120),
        )
        mask = ImageChops.multiply(
            mask,
            _threshold_channel(ImageChops.subtract(red, blue), lambda value: value > 45),
        )
        mask = ImageChops.multiply(
            mask,
            _threshold_channel(ImageChops.subtract(green, blue), lambda value: value > 30),
        )

        histogram = mask.histogram()
        yellow_pixels = int(histogram[255])
        bbox = mask.getbbox()
        width, height = image.size

    bbox_area_ratio = None
    if bbox is not None:
        left, top, right, bottom = bbox
        bbox_area_ratio = ((right - left) * (bottom - top)) / (width * height)

    return {
        "width": width,
        "height": height,
        "yellow_pixels": yellow_pixels,
        "yellow_ratio": yellow_pixels / (width * height),
        "bbox": list(bbox) if bbox else None,
        "bbox_area_ratio": bbox_area_ratio,
    }


def is_candidate(
    metrics: dict[str, Any],
    min_yellow_pixels: int = MIN_YELLOW_PIXELS,
    max_bbox_area_ratio: float = MAX_BBOX_AREA_RATIO,
) -> bool:
    bbox_ratio = metrics.get("bbox_area_ratio")
    return (
        int(metrics.get("yellow_pixels", 0)) >= min_yellow_pixels
        and bbox_ratio is not None
        and float(bbox_ratio) <= max_bbox_area_ratio
    )


def group_candidates(
    candidates: list[dict[str, Any]],
    max_gap_seconds: float = MAX_CLUSTER_GAP_SECONDS,
) -> list[list[dict[str, Any]]]:
    ordered = sorted(candidates, key=lambda item: float(item["time_seconds"]))
    groups: list[list[dict[str, Any]]] = []
    for item in ordered:
        if (
            not groups
            or float(item["time_seconds"]) - float(groups[-1][-1]["time_seconds"])
            > max_gap_seconds
        ):
            groups.append([item])
        else:
            groups[-1].append(item)
    return groups


def select_representative_frames(
    group: list[dict[str, Any]],
    max_samples: int = SAMPLES_PER_GROUP,
) -> list[dict[str, Any]]:
    """Select boundaries, midpoint and strongest yellow evidence without duplicates."""
    if not group:
        return []
    ordered = sorted(group, key=lambda item: float(item["time_seconds"]))
    if len(ordered) <= max_samples:
        return ordered

    indexes = {
        0,
        len(ordered) // 2,
        max(
            range(len(ordered)),
            key=lambda index: int(ordered[index]["yellow_pixels"]),
        ),
        len(ordered) - 1,
    }
    selected = [ordered[index] for index in sorted(indexes)]
    return selected[:max_samples]


def build_candidates(scan_dir: Path) -> dict[str, Any]:
    scan_dir = scan_dir.expanduser().resolve(strict=True)
    records_path = scan_dir / "ocr.jsonl"
    if not records_path.is_file():
        raise FileNotFoundError(f"Ficheiro OCR em falta: {records_path}")

    candidates: list[dict[str, Any]] = []
    analyzed = 0

    with records_path.open("r", encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"JSON inválido na linha {line_number}: {exc}") from exc

            if record.get("region") != TARGET_REGION:
                continue

            crop_relative = record.get("crop_file")
            if not isinstance(crop_relative, str) or not crop_relative:
                continue

            crop_path = (scan_dir / crop_relative).resolve()
            if not crop_path.is_relative_to(scan_dir):
                raise ValueError(f"Crop fora da pasta de análise: {crop_relative}")
            if not crop_path.is_file():
                raise FileNotFoundError(crop_path)

            metrics = analyze_yellow_mask(crop_path)
            analyzed += 1
            if not is_candidate(metrics):
                continue

            candidates.append({
                "frame_index": int(record["frame_index"]),
                "time_seconds": round(float(record["time_seconds"]), 3),
                "yellow_pixels": metrics["yellow_pixels"],
                "yellow_ratio_percent": round(metrics["yellow_ratio"] * 100, 4),
                "bbox": metrics["bbox"],
                "bbox_area_percent": round(
                    float(metrics["bbox_area_ratio"]) * 100, 3
                ),
                "crop_file": crop_relative,
            })

    groups = group_candidates(candidates)
    public_groups = []
    for index, group in enumerate(groups, start=1):
        selected = select_representative_frames(group)
        public_groups.append({
            "group_id": f"VHG-{index:03d}",
            "first_seen_seconds": group[0]["time_seconds"],
            "last_seen_seconds": group[-1]["time_seconds"],
            "candidate_frame_count": len(group),
            "selected_frame_count": len(selected),
            "selected_frames": selected,
            "all_candidate_frames": group,
            "classification": "unclassified_visual_candidate_only",
        })

    return {
        "scan_dir": str(scan_dir),
        "region": TARGET_REGION,
        "frames_analyzed": analyzed,
        "candidate_frames": len(candidates),
        "candidate_groups": len(public_groups),
        "criteria": {
            "minimum_yellow_pixels": MIN_YELLOW_PIXELS,
            "maximum_bbox_area_ratio": MAX_BBOX_AREA_RATIO,
            "maximum_gap_seconds": MAX_CLUSTER_GAP_SECONDS,
            "maximum_samples_per_group": SAMPLES_PER_GROUP,
            "yellow_definition": (
                "R>140, G>110, B<120, R-B>45, G-B>30"
            ),
        },
        "groups": public_groups,
        "warning": (
            "Isto é apenas um filtro visual experimental. Não reconhece texto "
            "nem confirma derrubes, eliminações ou kills."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Filtro experimental de candidatos HUD vertical (Pillow, sem NumPy)."
    )
    parser.add_argument("--scan-dir", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    result = build_candidates(args.scan_dir)
    output = args.output or (args.scan_dir / "vertical-candidates.json")
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(json.dumps({
        "frames_analyzed": result["frames_analyzed"],
        "candidate_frames": result["candidate_frames"],
        "candidate_groups": result["candidate_groups"],
        "output": str(output),
        "criteria": result["criteria"],
    }, ensure_ascii=False, indent=2))
    for group in result["groups"]:
        selected = ", ".join(
            f"{item['frame_index']}@{item['time_seconds']:.2f}s"
            for item in group["selected_frames"]
        )
        print(
            f"{group['group_id']}: "
            f"{group['first_seen_seconds']:.2f}s–"
            f"{group['last_seen_seconds']:.2f}s; "
            f"{group['candidate_frame_count']} frames; amostras: {selected}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
