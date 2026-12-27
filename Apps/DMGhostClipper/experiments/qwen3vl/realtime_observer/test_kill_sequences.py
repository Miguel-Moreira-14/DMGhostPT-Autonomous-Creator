import unittest

from kill_sequences import (
    KillSequenceTracker,
    candidate_kill_ordinal,
    has_individual_kill_signal,
    is_individual_elimination,
    is_sequence_modifier,
)


def ordinal_suffix(number):
    if 10 <= number % 100 <= 13:
        return "TH"
    return {1: "ST", 2: "ND", 3: "RD"}.get(number % 10, "TH")


def candidate(event_id, observed_at, monotonic, ordinal, signals=None):
    signature = (
        f"ORDINAL:{ordinal}{ordinal_suffix(ordinal)}KILL"
        if ordinal is not None else ""
    )
    return {
        "event_id": event_id,
        "kill_ordinal": ordinal,
        "individual_kill_signature": signature,
        "observed_at": observed_at,
        "elapsed_seconds": monotonic,
        "first_seen_monotonic": monotonic,
        "last_seen_monotonic": monotonic + 0.25,
        "signals": list(signals if signals is not None else ["ordinal_kill"]),
        "decision_source": "hud_ocr",
    }


def kill_result():
    return {
        "decision": "save_clip",
        "category": "elimination",
        "event_summary": "Eliminação individual confirmada pelo contador ordinal.",
    }


class KillSequenceTrackerTests(unittest.TestCase):
    def test_two_ordinal_kills_in_two_seconds_produce_one_double_kill_clip(self):
        tracker = KillSequenceTracker(gap_seconds=10)
        tracker.add_kill(candidate("K1", "T313", 313, 1), kill_result())
        tracker.add_kill(candidate("K2", "T315", 315, 2), kill_result())
        self.assertEqual(tracker.active_event_count, 2)
        self.assertEqual(tracker.active_event_ids, ["K1", "K2"])
        self.assertIsNone(tracker.flush(325.0))
        sequence = tracker.flush(325.001)
        self.assertEqual(sequence["record_type"], "sequence")
        self.assertEqual(sequence["category"], "double_kill")
        self.assertEqual(sequence["event_count"], 2)
        self.assertEqual(sequence["event_ids"], ["K1", "K2"])

    def test_exact_ten_second_gap_is_inclusive(self):
        tracker = KillSequenceTracker()
        tracker.add_kill(candidate("K1", "T1", 1, 1), kill_result())
        self.assertIsNone(tracker.add_kill(candidate("K2", "T11", 11, 2), kill_result()))
        sequence = tracker.close_now()
        self.assertEqual(sequence["category"], "double_kill")
        self.assertEqual(sequence["event_ids"], ["K1", "K2"])

    def test_gap_over_ten_seconds_splits_into_two_clips(self):
        tracker = KillSequenceTracker()
        tracker.add_kill(candidate("K1", "T10", 10, 1), kill_result())
        first = tracker.add_kill(candidate("K2", "T20.01", 20.01, 2), kill_result())
        second = tracker.close_now()
        self.assertEqual(first["record_type"], "elimination_clip")
        self.assertEqual(first["event_ids"], ["K1"])
        self.assertEqual(second["record_type"], "elimination_clip")
        self.assertEqual(second["event_ids"], ["K2"])

    def test_three_four_and_five_kills_group_even_when_total_sequence_exceeds_ten_seconds(self):
        cases = [
            ([0, 8, 16], "triple_kill", 3),
            ([0, 10, 20, 30], "quad_kill", 4),
            ([0, 8, 16, 24, 32], "multi_kill", 5),
        ]
        for times, expected, count in cases:
            with self.subTest(expected=expected):
                tracker = KillSequenceTracker()
                for index, timestamp in enumerate(times, start=1):
                    tracker.add_kill(candidate(f"K{index}", f"T{timestamp}", timestamp, index), kill_result())
                sequence = tracker.close_now()
                self.assertEqual(sequence["category"], expected)
                self.assertEqual(sequence["event_count"], count)
                self.assertGreater(sequence["end_seconds"] - sequence["start_seconds"], 10)

    def test_lone_ordinal_kill_closes_after_more_than_ten_quiet_seconds(self):
        tracker = KillSequenceTracker()
        tracker.add_kill(candidate("K1", "T1", 1, 1), kill_result())
        self.assertIsNone(tracker.flush(11.0))
        clip = tracker.flush(11.001)
        self.assertEqual(clip["record_type"], "elimination_clip")
        self.assertEqual(clip["category"], "elimination")
        self.assertIsNone(clip["sequence_id"])
        self.assertEqual(clip["event_count"], 1)

    def test_double_kill_banner_is_a_modifier_not_a_kill(self):
        tracker = KillSequenceTracker()
        modifier_candidate = candidate("M1", "T100", 100, None, ["double_kill"])
        modifier = {"decision": "save_clip", "category": "double_kill"}
        self.assertTrue(is_sequence_modifier(modifier))
        self.assertFalse(is_individual_elimination(modifier))
        self.assertFalse(has_individual_kill_signal(modifier_candidate))
        self.assertFalse(tracker.add_modifier(modifier_candidate, modifier))
        self.assertEqual(tracker.active_event_count, 0)
        tracker.add_kill(candidate("K1", "T101", 101, 1), kill_result())
        sequence = tracker.close_now()
        self.assertEqual(sequence["event_count"], 1)
        self.assertEqual(sequence["modifiers"][0]["category"], "double_kill")

    def test_fury_kill_banner_is_a_modifier(self):
        self.assertTrue(is_sequence_modifier({"decision": "save_clip", "category": "fury_kill"}))

    def test_banner_and_ordinal_toast_are_distinct_concepts(self):
        item = candidate("K1", "T1", 1, 1, ["ordinal_kill", "double_kill"])
        self.assertTrue(has_individual_kill_signal(item))
        self.assertEqual(candidate_kill_ordinal(item), 1)
        tracker = KillSequenceTracker()
        tracker.add_kill(item, kill_result())
        self.assertEqual(tracker.active_event_count, 1)

    def test_repeated_ordinal_with_a_new_event_id_does_not_duplicate_a_kill(self):
        tracker = KillSequenceTracker()
        tracker.add_kill(candidate("K1", "T1", 1, 1), kill_result())
        tracker.close_now()
        self.assertIsNone(tracker.add_kill(candidate("K1-REPLAY", "T20", 20, 1), kill_result()))
        self.assertEqual(tracker.active_event_count, 0)

    def test_out_of_order_lower_ordinal_is_rejected(self):
        tracker = KillSequenceTracker()
        tracker.add_kill(candidate("K3", "T10", 10, 3), kill_result())
        self.assertIsNone(tracker.add_kill(candidate("K2-LATE", "T11", 11, 2), kill_result()))
        self.assertEqual(tracker.active_event_count, 1)
        self.assertEqual(tracker.active_event_ids, ["K3"])

    def test_reset_clears_ordinal_history_for_a_new_match_or_source(self):
        tracker = KillSequenceTracker()
        tracker.add_kill(candidate("K1", "T10", 10, 1), kill_result())
        tracker.reset()
        tracker.add_kill(candidate("K1-NEW-MATCH", "T12", 12, 1), kill_result())
        clip = tracker.close_now()
        self.assertEqual(clip["record_type"], "elimination_clip")
        self.assertEqual(clip["event_ids"], ["K1-NEW-MATCH"])


if __name__ == "__main__":
    unittest.main()
