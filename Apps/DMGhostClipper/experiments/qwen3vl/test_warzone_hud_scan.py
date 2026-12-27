import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import warzone_hud_scan


class WarzoneHudScanTests(unittest.TestCase):
    def test_killfeed_roi_scales_to_expected_top_right_area(self):
        self.assertEqual(
            warzone_hud_scan.crop_box(1920, 1080, warzone_hud_scan.REGIONS["killfeed_top_right"]),
            (1056, 22, 1920, 464),
        )

    def test_center_kill_card_roi_is_clamped_inside_frame(self):
        left, top, right, bottom = warzone_hud_scan.crop_box(
            1920, 1080, warzone_hud_scan.REGIONS["center_kill_card"]
        )
        self.assertGreaterEqual(left, 0)
        self.assertGreaterEqual(top, 0)
        self.assertLessEqual(right, 1920)
        self.assertLessEqual(bottom, 1080)
        self.assertLess(left, right)
        self.assertLess(top, bottom)

    def test_lower_kill_confirmation_roi_covers_bottom_center(self):
        self.assertEqual(
            warzone_hud_scan.crop_box(
                1920, 1080,
                warzone_hud_scan.REGIONS["kill_confirmation_bottom_center"],
            ),
            (288, 950, 1632, 1075),
        )

    def test_score_notifications_roi_covers_right_side_overlay(self):
        self.assertEqual(
            warzone_hud_scan.crop_box(
                1920, 1080,
                warzone_hud_scan.REGIONS["score_notifications_right"],
            ),
            (1382, 637, 1910, 778),
        )

    def test_vertical_downed_banner_roi_covers_right_side_notification(self):
        self.assertEqual(
            warzone_hud_scan.crop_box(
                1080, 1398,
                warzone_hud_scan.REGIONS["downed_elimination_banner"],
            ),
            (626, 573, 1037, 783),
        )

    def test_standard_profile_preserves_all_legacy_regions(self):
        regions, pre_filter, full_frame_every = warzone_hud_scan.scan_profile("standard")
        self.assertIs(regions, warzone_hud_scan.REGIONS)
        self.assertIsNone(pre_filter)
        self.assertEqual(full_frame_every, warzone_hud_scan.FULL_FRAME_EVERY)

    def test_vertical_banner_profile_crops_webcam_and_scans_only_target_banner(self):
        regions, pre_filter, full_frame_every = warzone_hud_scan.scan_profile("vertical_banner")
        self.assertEqual(set(regions), {"downed_elimination_banner"})
        self.assertEqual(pre_filter, "crop=1080:1398:0:522")
        self.assertEqual(full_frame_every, 0)
        self.assertEqual(
            warzone_hud_scan.crop_box(1080, 1398, regions["downed_elimination_banner"]),
            (626, 573, 1037, 783),
        )

    def test_unknown_scan_profile_is_rejected(self):
        with self.assertRaises(ValueError):
            warzone_hud_scan.scan_profile("unknown")

    def test_event_hint_recognizes_new_warzone_kill_card(self):
        self.assertTrue(warzone_hud_scan.EVENT_HINT.search("EnemyName 4TH KILL"))
        self.assertTrue(warzone_hud_scan.EVENT_HINT.search("ENEMY DOWNED EnemyName"))

    def test_event_hint_recognizes_killfeed_and_death_context(self):
        self.assertTrue(warzone_hud_scan.EVENT_HINT.search("KILLED BY EnemyName"))
        self.assertTrue(warzone_hud_scan.EVENT_HINT.search("DOUBLE KILL"))

    def test_event_hint_does_not_match_unrelated_text(self):
        self.assertIsNone(warzone_hud_scan.EVENT_HINT.search("VERDANSK STADIUM SAFE AREA"))

    def test_normalize_preserves_words_and_collapses_whitespace(self):
        self.assertEqual(
            warzone_hud_scan.normalize("  Enemy   Downed\nPlayer "),
            "ENEMY DOWNED PLAYER",
        )

    def test_completed_tasks_identifies_frame_and_region_pairs(self):
        records = [
            {"frame_index": 0, "region": "killfeed_top_right"},
            {"frame_index": 0, "region": "center_kill_card"},
            {"frame_index": 0, "region": "kill_confirmation_bottom_center"},
            {"frame_index": 1, "region": "score_notifications_right"},
        ]
        self.assertEqual(
            warzone_hud_scan.completed_tasks(records),
            {
                (0, "killfeed_top_right"),
                (0, "center_kill_card"),
                (0, "kill_confirmation_bottom_center"),
                (1, "score_notifications_right"),
            },
        )

    def test_load_existing_records_ignores_incomplete_trailing_line(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ocr.jsonl"
            valid = {"frame_index": 7, "region": "center_kill_card", "text": "18TH KILL"}
            path.write_text(json.dumps(valid) + "\n" + '{"frame_index":', encoding="utf-8")
            self.assertEqual(warzone_hud_scan.load_existing_records(path), [valid])


if __name__ == "__main__":
    unittest.main()
