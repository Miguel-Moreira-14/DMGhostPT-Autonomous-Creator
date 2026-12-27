import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import interpret_hud_scan


class HudInterpretationTests(unittest.TestCase):
    def make_row(self, timestamp, region, text):
        return {
            "time_seconds": timestamp,
            "region": region,
            "text": text,
            "crop_file": f"{int(timestamp * 4):04d}-{region}.png",
            "frame_index": int(timestamp * 4),
        }

    def test_two_kill_counters_are_two_candidates_and_repeats_are_grouped(self):
        rows = [
            self.make_row(9.0, "center_kill_card", "17TH KILL"),
            self.make_row(9.75, "center_kill_card", "17TH KILL"),
            self.make_row(10.0, "center_kill_card", "17TH KILL"),
            self.make_row(10.25, "center_kill_card", "17TH KILL"),
            self.make_row(11.75, "center_kill_card", "18TH KILL ELIMINATED:"),
            self.make_row(9.0, "full_frame", "ELIMINATED: PlayerA"),
        ]
        result = interpret_hud_scan.interpret_records(rows)
        self.assertEqual(result["distinct_kill_counters"], [17, 18])
        self.assertEqual(result["summary"]["candidate_kills"], 2)
        self.assertEqual(result["summary"]["strong_candidates"], 2)
        self.assertEqual([e["counter_read_count"] for e in result["candidate_kills"]], [4, 1])
        self.assertIsNone(result["candidate_kills"][0]["counter_progression"])
        self.assertEqual(result["candidate_kills"][1]["counter_progression"]["increment"], 1)

    def test_ocr_confusion_i7_is_preserved_as_ambiguous_17_candidate(self):
        rows = [
            self.make_row(34.0, "full_frame", "/)i7TH KILL ELIMINATED:"),
            self.make_row(35.5, "center_kill_card", "18TH KILL ELIMINATED:"),
            self.make_row(35.0, "full_frame", "ELIMINATED: PlayerB"),
        ]
        result = interpret_hud_scan.interpret_records(rows, window_id="CLIP1_FULL")
        self.assertEqual(result["distinct_kill_counters"], [17, 18])
        first, second = result["candidate_kills"]
        self.assertEqual(first["counter_value"], 17)
        self.assertEqual(first["status"], "ambiguous_counter_review_required")
        self.assertEqual(first["counter_ambiguous_read_count"], 1)
        self.assertEqual(first["counter_exact_read_count"], 0)
        self.assertIsNone(first["counter_progression"])
        self.assertEqual(second["counter_value"], 18)
        self.assertEqual(second["status"], "strong_candidate")
        self.assertEqual(second["counter_progression"]["increment"], 1)
        self.assertEqual(result["summary"]["ambiguous_counter_candidates"], 1)

    def test_persistent_eliminated_overlay_is_not_shared_between_kills(self):
        rows = [
            self.make_row(10.0, "kill_confirmation_bottom_center", "17TH KILL ELIMINATED:"),
            self.make_row(11.0, "full_frame", "ELIMINATED:"),
            self.make_row(11.5, "full_frame", "ELIMINATED:"),
            self.make_row(12.0, "kill_confirmation_bottom_center", "18TH KILL ELIMINATED:"),
        ]
        result = interpret_hud_scan.interpret_records(rows, window_id="CLIP1_FULL")
        first, second = result["candidate_kills"]
        self.assertEqual(first["status"], "strong_candidate")
        self.assertEqual(second["status"], "strong_candidate")
        self.assertEqual(
            [row["time_seconds"] for row in first["elimination_support"]],
            [10.0],
        )
        self.assertEqual(
            [row["time_seconds"] for row in second["elimination_support"]],
            [12.0],
        )

    def test_same_persistent_counter_is_one_event_even_over_long_gap(self):
        rows = [
            self.make_row(1.0, "center_kill_card", "17TH KILL"),
            self.make_row(4.0, "center_kill_card", "17TH KILL"),
            self.make_row(8.0, "center_kill_card", "17TH KILL"),
            self.make_row(1.0, "full_frame", "ELIMINATED"),
        ]
        result = interpret_hud_scan.interpret_records(rows)
        self.assertEqual(result["summary"]["candidate_kills"], 1)
        self.assertEqual(result["candidate_kills"][0]["counter_read_count"], 3)

    def test_downed_signals_are_never_counted_as_kills(self):
        rows = [
            self.make_row(4.0, "full_frame", "+150 Enemy Downed"),
            self.make_row(6.0, "full_frame", "+150 Enemy Downed"),
        ]
        result = interpret_hud_scan.interpret_records(rows)
        self.assertEqual(result["summary"]["candidate_kills"], 0)
        self.assertEqual(result["summary"]["downed_signals_not_counted"], 2)

    def test_persistent_downed_reads_across_regions_become_one_notification(self):
        rows = [
            self.make_row(28.0, "full_frame", "+150 Enemy Downed"),
            self.make_row(29.0, "full_frame", "+150 Enemy Downed"),
            self.make_row(30.0, "full_frame", "+150 Enemy Downed"),
            self.make_row(31.0, "full_frame", "+150 Enemy Downed"),
            self.make_row(32.0, "full_frame", "+150 Enemy Downed"),
            self.make_row(35.0, "full_frame", "+100 Elimination\n+150 Enemy Downed"),
            self.make_row(32.25, "score_notifications_right", "+100 Elimination\n+150 Enemy Downed"),
            self.make_row(32.5, "score_notifications_right", "+100 Elimination\n+150 Enemy Downed"),
            self.make_row(33.5, "score_notifications_right", "+10 Elimination\n+150 Enemy Downed"),
            self.make_row(34.25, "score_notifications_right", "+100 Elimination\n+150 Enemy Downed"),
            self.make_row(34.5, "score_notifications_right", "+100 Elimination\n+150 Enemy Downed"),
            self.make_row(34.75, "score_notifications_right", "+100 Elimination\n+150 Enemy Downed"),
            self.make_row(35.0, "score_notifications_right", "+100 Elimination\n+150 Enemy Downed"),
            self.make_row(35.25, "score_notifications_right", "+100 Elimination\n+150 Enemy Downed"),
        ]
        result = interpret_hud_scan.interpret_records(rows, window_id="CLIP1_FULL")
        self.assertEqual(result["summary"]["downed_signal_reads"], 14)
        self.assertEqual(result["summary"]["downed_notification_groups"], 1)
        self.assertEqual(result["summary"]["downed_signals_not_counted"], 1)
        group = result["downed_notification_groups"][0]
        self.assertEqual(group["read_count"], 14)
        self.assertEqual(group["first_seen_seconds"], 28.0)
        self.assertEqual(group["last_seen_seconds"], 35.25)
        self.assertEqual(
            result["summary"]["elimination_points_notification_groups"], 1
        )

    def test_elimination_points_and_enemy_downed_are_separate_signal_types(self):
        rows = [
            self.make_row(
                32.25,
                "score_notifications_right",
                "+100 Elimination\n+150 Enemy Downed",
            ),
            self.make_row(
                32.5,
                "full_frame",
                "+10 Elimination\n+150 Enemy Downed",
            ),
            self.make_row(
                32.75,
                "score_notifications_right",
                "+100 Elimination\n+150 Enemy Downed",
            ),
        ]
        result = interpret_hud_scan.interpret_records(rows, window_id="CLIP1_FULL")
        self.assertEqual(result["summary"]["downed_notification_groups"], 1)
        self.assertEqual(result["summary"]["elimination_points_notification_groups"], 1)
        downed = result["downed_notification_groups"][0]
        points = result["elimination_points_notification_groups"][0]
        self.assertEqual(downed["signal_type"], "enemy_downed")
        self.assertEqual(points["signal_type"], "elimination_points")
        self.assertEqual(points["signal_value"], 100)
        self.assertEqual(points["observed_values"], [10, 100])
        self.assertEqual(points["value_read_counts"], {"100": 2, "10": 1})
        self.assertFalse(points["value_ambiguous"])
        self.assertEqual(downed["group_id"], "DOWNED-001")
        self.assertEqual(points["group_id"], "ELIM-PTS-001")

    def test_kill_counter_reports_temporal_downed_context_without_claiming_target_match(self):
        rows = [
            self.make_row(28.0, "full_frame", "+150 Enemy Downed"),
            self.make_row(29.0, "full_frame", "+150 Enemy Downed"),
            self.make_row(30.0, "full_frame", "+150 Enemy Downed"),
            self.make_row(31.0, "full_frame", "+150 Enemy Downed"),
            self.make_row(32.0, "full_frame", "+150 Enemy Downed"),
            self.make_row(32.25, "score_notifications_right", "+150 Enemy Downed"),
            self.make_row(32.5, "kill_confirmation_bottom_center", "17TH KILL ELIMINATED:"),
        ]
        result = interpret_hud_scan.interpret_records(rows, window_id="CLIP1_FULL")
        event = result["candidate_kills"][0]
        self.assertEqual(
            event["downed_context"]["relation"],
            "notificacao_downed_visivel_antes_ou_durante_o_contador",
        )
        self.assertFalse(event["downed_context"]["target_identity_confirmed"])
        self.assertEqual(
            event["downed_context"]["related_notification_group_ids"],
            ["DOWNED-001"],
        )

    def test_gap_between_downed_notifications_creates_two_groups(self):
        rows = [
            self.make_row(1.0, "full_frame", "+150 Enemy Downed"),
            self.make_row(3.0, "full_frame", "+150 Enemy Downed"),
        ]
        result = interpret_hud_scan.interpret_records(rows)
        self.assertEqual(result["summary"]["downed_notification_groups"], 2)

    def test_wrong_ordinal_suffix_is_rejected(self):
        rows = [
            self.make_row(9.0, "center_kill_card", "17ST KILL"),
            self.make_row(9.0, "full_frame", "ELIMINATED"),
        ]
        result = interpret_hud_scan.interpret_records(rows)
        self.assertEqual(result["candidate_kills"], [])

    def test_standalone_full_clip_uses_zero_offset(self):
        import json
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            scan_dir = root / "hud-scan"
            scan_dir.mkdir()
            (scan_dir / "summary.json").write_text(json.dumps({
                "source_video": r"D:\\OBS\\full-clip.mkv"
            }), encoding="utf-8")
            with patch.object(interpret_hud_scan, "OUT", root):
                source = interpret_hud_scan.source_clip_offset("CLIP1_FULL")
        self.assertEqual(source["source_clip_offset_seconds"], 0.0)
        self.assertEqual(source["source_filename"], "full-clip.mkv")

    def test_counter_only_is_not_marked_strong(self):
        rows = [self.make_row(9.0, "center_kill_card", "17TH KILL")]
        result = interpret_hud_scan.interpret_records(rows)
        self.assertEqual(result["candidate_kills"][0]["status"], "counter_only_review_required")


if __name__ == "__main__":
    unittest.main()
