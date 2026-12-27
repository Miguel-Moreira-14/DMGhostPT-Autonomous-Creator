import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from vertical_hud_semantics import build_report, classify_frame, classify_group


def frame_result(frame, time_seconds, group_ids, lines):
    return {
        "frame": frame,
        "relative_time_seconds": time_seconds,
        "source_video_time_seconds": 620 + time_seconds,
        "group_ids": group_ids,
        "response": {
            "lines": [
                {"text": text, "color": color, "position": "center"}
                for text, color in lines
            ],
            "uncertain_fragments": [],
        },
    }


class VerticalHudSemanticsTests(unittest.TestCase):
    def test_downned_only_is_not_a_kill(self):
        result = classify_frame(frame_result(
            14, 3.5, ["VHG-001"],
            [("216 XP", "cyan"), ("ENEMY DOWNED", "yellow")],
        ))
        self.assertEqual(result["classification"], "downed_notification_only")
        self.assertFalse(result["kill_confirmed_by_this_stage"])
        self.assertFalse(result["target_identity_confirmed"])

    def test_armor_break_is_not_a_downed_or_elimination(self):
        result = classify_frame(frame_result(
            63, 15.75, ["VHG-002"],
            [("36 XP", "cyan"), ("ARMOR BREAK", "yellow")],
        ))
        self.assertEqual(result["classification"], "armor_break_only")
        self.assertFalse(result["signals"]["enemy_downed"])
        self.assertFalse(result["signals"]["elimination"])

    def test_downed_and_elimination_notifications_stay_separate_signals(self):
        result = classify_frame(frame_result(
            69, 17.25, ["VHG-002"],
            [("ENEMY DOWNED", "yellow"), ("ELIMINATION", "yellow")],
        ))
        self.assertTrue(result["signals"]["enemy_downed"])
        self.assertTrue(result["signals"]["elimination"])
        self.assertEqual(
            result["classification"],
            "downed_and_elimination_notifications",
        )

    def test_explicit_enemy_killed_text_is_classified_as_notification_only(self):
        result = classify_frame(frame_result(
            120, 30.0, ["VHG-008"], [("ENEMY KILLED", "yellow")]
        ))
        self.assertEqual(result["classification"], "enemy_killed_notification_only")
        self.assertTrue(result["signals"]["enemy_killed"])
        self.assertFalse(result["kill_confirmed_by_this_stage"])

    def test_standalone_killed_word_is_not_promoted_to_enemy_killed(self):
        result = classify_frame(frame_result(
            121, 30.25, ["VHG-009"], [("150 XP", "cyan"), ("KILLED", "yellow")]
        ))
        self.assertFalse(result["signals"]["enemy_killed"])
        self.assertEqual(
            result["classification"],
            "other_hud_text_or_unclassified",
        )

    def test_short_enemy_down_text_is_recognized_as_downed_notification(self):
        result = classify_frame(frame_result(
            122, 30.5, ["VHG-010"], [("ENEMY DOWN", "yellow")]
        ))
        self.assertTrue(result["signals"]["enemy_downed"])
        self.assertEqual(result["classification"], "downed_notification_only")
        self.assertFalse(result["kill_confirmed_by_this_stage"])

    def test_enemy_killed_plus_elimination_keeps_both_signals(self):
        result = classify_frame(frame_result(
            123, 30.75, ["VHG-011"],
            [("ENEMY KILLED", "yellow"), ("ELIMINATION", "yellow")],
        ))
        self.assertTrue(result["signals"]["enemy_killed"])
        self.assertTrue(result["signals"]["elimination"])
        self.assertEqual(
            result["classification"],
            "enemy_killed_and_elimination_notifications",
        )
        self.assertFalse(result["kill_confirmed_by_this_stage"])

    def test_explicit_double_kill_text_is_classified_without_temporal_inference(self):
        result = classify_frame(frame_result(
            110, 27.5, ["VHG-005"], [("DOUBLE KILL", "yellow")]
        ))
        self.assertEqual(result["classification"], "double_kill_notification_only")
        self.assertTrue(result["signals"]["double_kill"])
        self.assertFalse(result["kill_confirmed_by_this_stage"])

    def test_explicit_triple_kill_text_is_classified(self):
        result = classify_frame(frame_result(
            114, 28.5, ["VHG-006"], [("TRIPLE KILL", "yellow")]
        ))
        self.assertEqual(result["classification"], "triple_kill_notification_only")
        self.assertTrue(result["signals"]["triple_kill"])

    def test_explicit_team_wiped_text_is_classified_as_squad_wipe_notice(self):
        result = classify_frame(frame_result(
            118, 29.5, ["VHG-007"], [("TEAM WIPED", "yellow")]
        ))
        self.assertEqual(result["classification"], "squad_wipe_notification_only")
        self.assertTrue(result["signals"]["squad_wipe"])
        self.assertFalse(result["kill_confirmed_by_this_stage"])

    def test_looted_is_not_an_elimination(self):
        result = classify_frame(frame_result(
            87, 21.75, ["VHG-003"],
            [("144 XP", "cyan"), ("LOOTED", "yellow")],
        ))
        self.assertEqual(result["classification"], "loot_notification_only")
        self.assertFalse(result["signals"]["elimination"])

    def test_map_distance_and_numbers_are_unclassified_hud(self):
        result = classify_frame(frame_result(
            100, 25.0, ["VHG-004"],
            [("152m", "white"), ("212m", "white"), ("2", "white")],
        ))
        self.assertEqual(
            result["classification"],
            "other_hud_text_or_unclassified",
        )

    def test_ambiguous_text_is_not_promoted_to_a_kill_signal(self):
        result = classify_frame(frame_result(
            94, 23.5, ["VHG-003"],
            [("LDBITCH", "yellow")],
        ))
        self.assertEqual(
            result["classification"],
            "other_hud_text_or_unclassified",
        )
        self.assertFalse(result["signals"]["elimination"])

    def test_group_aggregation_does_not_infer_same_target(self):
        results = [
            frame_result(67, 16.75, ["VHG-002"], [
                ("ARMOR BREAK", "yellow"),
                ("ENEMY DOWNED", "yellow"),
            ]),
            frame_result(69, 17.25, ["VHG-002"], [
                ("ENEMY DOWNED", "yellow"),
                ("ELIMINATION", "yellow"),
            ]),
            frame_result(74, 18.5, ["VHG-002"], [
                ("ELIMINATION", "yellow"),
            ]),
        ]
        group = classify_group("VHG-002", results, {
            "first_seen_seconds": 15.75,
            "last_seen_seconds": 18.5,
            "candidate_frame_count": 12,
        })
        self.assertEqual(
            group["classification"],
            "downed_and_elimination_notifications",
        )
        self.assertFalse(group["target_identity_confirmed"])
        self.assertFalse(group["kill_confirmed_by_this_stage"])
        self.assertEqual(group["first_seen_source_seconds"], 635.75)

    def test_report_counts_notification_groups_not_kills(self):
        candidates = {
            "groups": [
                {
                    "group_id": "VHG-001",
                    "first_seen_seconds": 3.5,
                    "last_seen_seconds": 4.75,
                    "candidate_frame_count": 6,
                },
                {
                    "group_id": "VHG-002",
                    "first_seen_seconds": 15.75,
                    "last_seen_seconds": 18.5,
                    "candidate_frame_count": 12,
                },
            ]
        }
        results = [
            frame_result(14, 3.5, ["VHG-001"], [("ENEMY DOWNED", "yellow")]),
            frame_result(67, 16.75, ["VHG-002"], [("ENEMY DOWNED", "yellow")]),
            frame_result(69, 17.25, ["VHG-002"], [("ELIMINATION", "yellow")]),
        ]
        report = build_report(candidates, results)
        self.assertEqual(report["frames_reviewed"], 3)
        self.assertEqual(report["candidate_groups"], 2)
        self.assertIsNone(report["safety"]["automatic_kill_count"])
        self.assertFalse(report["safety"]["kill_counter_checked"])
        self.assertEqual(
            report["group_classification_counts"]["downed_notification_only"],
            1,
        )
        self.assertEqual(
            report["group_classification_counts"]["downed_and_elimination_notifications"],
            1,
        )

    def test_unrecognized_group_remains_unclassified(self):
        group = classify_group(
            "VHG-004",
            [
                frame_result(100, 25.0, ["VHG-004"], [
                    ("152m", "white"),
                    ("2", "white"),
                ])
            ],
            {"first_seen_seconds": 25.0, "last_seen_seconds": 26.25},
        )
        self.assertEqual(
            group["classification"],
            "other_hud_text_or_unclassified",
        )
        self.assertFalse(group["target_identity_confirmed"])


if __name__ == "__main__":
    unittest.main()
