import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from vertical_hud_candidates import (
    analyze_yellow_mask,
    group_candidates,
    is_candidate,
    select_representative_frames,
)


class VerticalHudCandidateTests(unittest.TestCase):
    def make_image(self, path: Path, box, color=(255, 190, 0), size=(100, 100)):
        image = Image.new("RGB", size, (20, 20, 20))
        draw = ImageDraw.Draw(image)
        draw.rectangle(box, fill=color)
        image.save(path)

    def test_strict_yellow_mask_counts_pixels_and_bbox(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "yellow.png"
            self.make_image(path, (20, 30, 59, 39))
            result = analyze_yellow_mask(path)
            self.assertEqual(result["yellow_pixels"], 400)
            self.assertEqual(result["bbox"], [20, 30, 60, 40])

    def test_non_yellow_pixels_are_ignored(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "cyan.png"
            self.make_image(path, (10, 10, 90, 90), color=(0, 220, 255))
            result = analyze_yellow_mask(path)
            self.assertEqual(result["yellow_pixels"], 0)
            self.assertIsNone(result["bbox"])

    def test_compact_yellow_notification_passes_candidate_gate(self):
        metrics = {
            "yellow_pixels": 1800,
            "bbox_area_ratio": 0.20,
        }
        self.assertTrue(is_candidate(metrics))

    def test_large_map_like_yellow_area_fails_candidate_gate(self):
        metrics = {
            "yellow_pixels": 3000,
            "bbox_area_ratio": 0.48,
        }
        self.assertFalse(is_candidate(metrics))

    def test_low_yellow_count_fails_candidate_gate(self):
        metrics = {
            "yellow_pixels": 699,
            "bbox_area_ratio": 0.02,
        }
        self.assertFalse(is_candidate(metrics))

    def test_candidates_are_grouped_by_temporal_gap(self):
        candidates = [
            {"time_seconds": 1.00, "frame_index": 4},
            {"time_seconds": 1.25, "frame_index": 5},
            {"time_seconds": 1.75, "frame_index": 7},
            {"time_seconds": 3.00, "frame_index": 12},
        ]
        groups = group_candidates(candidates, max_gap_seconds=0.75)
        self.assertEqual(
            [[row["frame_index"] for row in group] for group in groups],
            [[4, 5, 7], [12]],
        )

    def test_representative_sampling_keeps_first_middle_peak_and_last(self):
        group = [
            {"frame_index": i, "time_seconds": i / 4, "yellow_pixels": score}
            for i, score in enumerate([100, 150, 200, 900, 300, 250, 400, 180])
        ]
        selected = select_representative_frames(group)
        self.assertEqual(
            [row["frame_index"] for row in selected],
            [0, 3, 4, 7],
        )

    def test_short_group_keeps_all_candidates(self):
        group = [
            {"frame_index": 1, "time_seconds": 0.25, "yellow_pixels": 800},
            {"frame_index": 2, "time_seconds": 0.50, "yellow_pixels": 900},
        ]
        self.assertEqual(select_representative_frames(group), group)


if __name__ == "__main__":
    unittest.main()
