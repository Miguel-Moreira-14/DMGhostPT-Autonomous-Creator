import unittest
from pathlib import Path

from auto_highlights import (
    Frame, Pick, build_hud_picks, build_video_filter, detect_hud_signals,
    DEFAULT_AFTER_SECONDS, compact_retry_schema, detected_kill_count,
    hud_focus_box, merge_overlaps, is_menu_or_map_screen, clip_output_name,
    match_backtracks_to_events, select_anchor_frames,
    select_ocr_anchor_frames, select_qwen_frames, validate,
    allocate_recording_folder,
)


class AutoHighlightsTests(unittest.TestCase):
    def setUp(self):
        self.source = Path("D:/OBS/Backtrack sample.mp4")
        self.frames = [
            Frame("F0001", 0.0, Path("f1.jpg")),
            Frame("F0002", 2.0, Path("f2.jpg")),
            Frame("F0003", 4.0, Path("f3.jpg")),
        ]

    def test_individual_clip_filename_is_safe_and_includes_category_and_timestamp(self):
        pick = Pick(
            Path("D:/OBS/Match.mkv"), "F0001", 42.6, "double_kill",
            5, "Dupla eliminação", "DOUBLE KILL", 34.0, 51.0, True,
        )
        self.assertEqual(clip_output_name(2, pick), "02_double_kill_000043s.mp4")

    def test_validate_maps_exact_frame_id_and_bounds_segment(self):
        data = {"highlights": [{
            "frame_id": "F0002", "category": "double_kill", "score": 5,
            "reason": "Dupla eliminação visível.", "visible_evidence": "DOUBLE KILL no HUD."
        }]}
        picks = validate(data, self.frames, self.source, 58, 6, 6, 3, True)
        self.assertEqual(len(picks), 1)
        self.assertEqual(picks[0].seconds, 2)
        self.assertEqual(picks[0].start, 0)
        self.assertEqual(picks[0].end, 8)
        self.assertTrue(picks[0].audio)

    def test_validate_discards_unknown_frame_low_score_and_unknown_category(self):
        data = {"highlights": [
            {"frame_id": "F9999", "category": "double_kill", "score": 5, "reason": "x", "visible_evidence": "x"},
            {"frame_id": "F0001", "category": "unknown", "score": 5, "reason": "x", "visible_evidence": "x"},
            {"frame_id": "F0003", "category": "enemy_downed", "score": 2, "reason": "x", "visible_evidence": "x"},
        ]}
        self.assertEqual(validate(data, self.frames, self.source, 58, 6, 6, 3, True), [])

    def test_validate_respects_minimum_score_and_audio(self):
        data = {"highlights": [{
            "frame_id": "F0002", "category": "elimination", "score": 3,
            "reason": "Eliminação visível.", "visible_evidence": "Notificação HUD."
        }]}
        self.assertEqual(validate(data, self.frames, self.source, 58, 6, 6, 4, False), [])
        picks = validate(data, self.frames, self.source, 58, 6, 6, 3, False)
        self.assertEqual(len(picks), 1)
        self.assertFalse(picks[0].audio)

    def test_hud_ocr_detects_headshot_elimination(self):
        signals = detect_hud_signals("220 XP ONE SHOT ONE KILL LONGSHOT HEADSHOT ELIMINATION")
        self.assertIn("elimination", signals)
        self.assertIn("headshot", signals)
        self.assertIn("one_shot_one_kill", signals)
        self.assertNotIn("squad_wipe", signals)

    def test_hud_ocr_keeps_enemy_downed_separate_from_elimination(self):
        frame = Frame("F0004", 32.0, Path("f4.jpg"), "ENEMY DOWNED")
        picks, detections = build_hud_picks(
            [frame], self.source, 58.0, 6.0, 6.0, True
        )
        self.assertEqual(picks, [])
        self.assertEqual(detections[0]["category"], "enemy_downed")
        self.assertEqual(detections[0]["signals"], ["enemy_downed"])
        self.assertFalse(detections[0]["accepted"])
        self.assertEqual(detections[0]["suppression_reason"], "downed_without_kill_confirmation")

    def test_hud_ocr_builds_confirmed_elimination_candidate(self):
        frame = Frame("F0005", 33.0, Path("f5.jpg"), "HEADSHOT ELIMINATION")
        picks, detections = build_hud_picks(
            [frame], self.source, 58.0, 6.0, 6.0, True
        )
        self.assertEqual(len(picks), 1)
        self.assertEqual(picks[0].category, "elimination")
        self.assertEqual(picks[0].score, 4)
        self.assertEqual((picks[0].start, picks[0].end), (27.0, 39.0))
        self.assertIn("HEADSHOT ELIMINATION", detections[0]["text"])

    def test_hud_minimum_score_is_respected(self):
        frame = Frame("F0006", 20.0, Path("f6.jpg"), "HEADSHOT")
        picks, detections = build_hud_picks(
            [frame], self.source, 58.0, 6.0, 6.0, True, minimum=4
        )
        self.assertEqual(picks, [])
        self.assertFalse(detections[0]["accepted"])

    def test_bottom_half_filter_crops_webcam_and_keeps_gameplay(self):
        cropped = build_video_filter(1.0, "bottom-half")
        full = build_video_filter(1.0, "full")
        self.assertIn("crop=iw:ih/2:0:ih/2", cropped)
        self.assertIn("scale=1080:960", cropped)
        self.assertIn("scale=1080:1920", full)
        self.assertNotIn("crop=", full)

    def test_dmg_vertical_overlay_filter_crops_gameplay_viewport(self):
        cropped = build_video_filter(1.0, "dmg-vertical-overlay")
        self.assertIn("crop=trunc(iw*0.91/2)*2:trunc(ih*0.495/2)*2", cropped)
        self.assertIn("scale=990:960", cropped)
        self.assertNotIn("crop=iw:ih/2:0:ih/2", cropped)

    def test_ocr_anchor_sampling_includes_frames_around_accepted_hud_event(self):
        frames = [
            Frame(f"F{i + 1:04d}", float(i), Path(f"f{i + 1}.jpg"))
            for i in range(30)
        ]
        detections = [{
            "frame_id": "F0020", "time_seconds": 19.0,
            "accepted": True, "category": "double_kill",
        }]
        selected = select_ocr_anchor_frames(frames, detections, count=4)
        self.assertEqual([frame.seconds for frame in selected], [17.0, 18.0, 19.0, 20.0])

    def test_ocr_anchor_sampling_ignores_rejected_detections(self):
        detections = [{
            "frame_id": "F0002", "time_seconds": 2.0,
            "accepted": False, "category": "enemy_downed",
        }]
        self.assertEqual(select_ocr_anchor_frames(self.frames, detections), [])

    def test_qwen_uses_one_sample_every_four_seconds(self):
        frames = [
            Frame(f"F{i + 1:04d}", float(i), Path(f"f{i + 1}.jpg"))
            for i in range(9)
        ]
        selected = select_qwen_frames(frames, 1.0, 4.0)
        self.assertEqual([x.seconds for x in selected], [0.0, 4.0, 8.0])

    def test_qwen_one_second_sampling_includes_short_hud_events(self):
        frames = [
            Frame(f"F{i + 1:04d}", float(i), Path(f"f{i + 1}.jpg"))
            for i in range(57)
        ]
        selected = select_qwen_frames(frames, 1.0, 1.0)
        self.assertIn(33.0, [x.seconds for x in selected])
        self.assertEqual(len(selected), 57)

    def test_qwen_two_second_sampling_reduces_vision_calls(self):
        frames = [
            Frame(f"F{i + 1:04d}", float(i), Path(f"f{i + 1}.jpg"))
            for i in range(57)
        ]
        selected = select_qwen_frames(frames, 1.0, 2.0)
        self.assertEqual(len(selected), 29)
        self.assertEqual([x.seconds for x in selected[:4]], [0.0, 2.0, 4.0, 6.0])

    def test_qwen_interval_must_be_a_multiple_of_ocr_interval(self):
        with self.assertRaises(ValueError):
            select_qwen_frames(self.frames, 2.0, 3.0)

    def test_hud_focus_crop_contains_lower_centre_kill_counter(self):
        x0, y0, x1, y1 = hud_focus_box(1080, 960)
        self.assertLessEqual(x0, 520)
        self.assertGreaterEqual(x1, 620)
        self.assertLessEqual(y0, 730)
        self.assertGreaterEqual(y1, 730)

    def test_detects_ordinal_kill_count(self):
        self.assertIn("ordinal_kill", detect_hud_signals("470 XP ENEMY DOWNED 4TH KILL"))
        self.assertEqual(detected_kill_count("2ND KILL 3RD KILL 4TH KILL"), 4)
        self.assertIn("ordinal_kill", detect_hud_signals("10TH KILL"))
        self.assertEqual(detected_kill_count("8TH KILL 10TH KILL"), 10)
        self.assertIn("ordinal_kill", detect_hud_signals("1ST: KILL"))
        self.assertEqual(detected_kill_count("1ST: KILL"), 1)
        self.assertEqual(detected_kill_count("1ST: KILL 10TH KILL"), 10)

    def test_default_postroll_ends_four_seconds_after_last_hud_signal(self):
        frame = Frame("F0002", 10.0, Path("f2.jpg"), "HEADSHOT ELIMINATION")
        picks, _ = build_hud_picks(
            [frame], self.source, 58.0, 6.0, DEFAULT_AFTER_SECONDS, True
        )
        self.assertEqual(len(picks), 1)
        self.assertEqual(picks[0].start, 4.0)
        self.assertEqual(picks[0].end, 14.0)

    def test_fourth_kill_creates_candidate_with_extended_postroll(self):
        frame = Frame(
            "F0046", 45.0, Path("f46.jpg"),
            "470 XP ENEMY DOWNED SENT TO GULAG 4TH KILL",
        )
        picks, detections = build_hud_picks(
            [frame], self.source, 56.768, 6.0, 14.0, True
        )
        self.assertEqual(len(picks), 1)
        self.assertEqual(picks[0].category, "elimination")
        self.assertEqual(picks[0].score, 5)
        self.assertEqual(picks[0].start, 39.0)
        self.assertEqual(picks[0].end, 56.768)
        self.assertEqual(detections[0]["kill_count"], 4)

    def test_qwen_down_only_is_not_selected_as_a_highlight(self):
        data = {"highlights": [{
            "frame_id": "F0002", "category": "enemy_downed", "score": 5,
            "reason": "Inimigo derrubado.",
            "visible_evidence": "ENEMY DOWNED, 50 XP."
        }]}
        self.assertEqual(validate(data, self.frames, self.source, 58, 6, 14, 3, True), [])

    def test_explicit_ordinal_kill_is_kept_as_confirmed_elimination(self):
        data = {"highlights": [{
            "frame_id": "F0002", "category": "elimination", "score": 5,
            "reason": "Quarta eliminação.",
            "visible_evidence": "4TH KILL, SENT TO GULAG."
        }]}
        picks = validate(data, self.frames, self.source, 58, 6, 14, 3, True)
        self.assertEqual(len(picks), 1)
        self.assertEqual(picks[0].category, "elimination")

    def test_map_scoreboard_text_is_suppressed_by_hud_detector(self):
        text = "MATCH STATUS SCOREBOARD GULAG TIMER CIRCLE TIMER LEGEND Squad Ping Eliminated"
        self.assertTrue(is_menu_or_map_screen(text))
        self.assertEqual(detect_hud_signals(text), [])
        self.assertNotIn("elimination", detect_hud_signals("SQUAD Eliminated"))

    def test_most_wanted_complete_is_not_a_match_victory(self):
        frame = Frame("F0002", 2.0, Path("f2.jpg"), "MOST WANTED COMPLETE! 3200 XP")
        data = {"highlights": [{
            "frame_id": "F0002", "category": "victory", "score": 5,
            "reason": "Vitória da partida.",
            "visible_evidence": "MOST WANTED COMPLETE! 3200 XP."
        }]}
        self.assertEqual(validate(data, [frame], self.source, 58, 6, 4, 3, True), [])

    def test_explicit_warzone_victory_remains_eligible(self):
        frame = Frame("F0002", 2.0, Path("f2.jpg"), "WARZONE VICTORY")
        data = {"highlights": [{
            "frame_id": "F0002", "category": "victory", "score": 5,
            "reason": "Vitória da partida.",
            "visible_evidence": "WARZONE VICTORY."
        }]}
        self.assertEqual(len(validate(data, [frame], self.source, 58, 6, 4, 3, True)), 1)

    def test_backtracks_are_matched_one_to_one_to_recent_event_groups(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            events = root / "events.jsonl"
            records = [
                {"clip_save_requested": True, "event_ids": ["EVT-1"], "event_details": [
                    {"observed_at": "2026-12-08T15:41:02"}]},
                {"clip_save_requested": True, "event_ids": ["EVT-2"], "event_details": [
                    {"observed_at": "2026-12-08T15:41:54"}]},
                {"clip_save_requested": True, "event_ids": ["EVT-OUTLIER"], "event_details": [
                    {"observed_at": "2026-12-08T15:42:11"}]},
            ]
            events.write_text("\n".join(json.dumps(item) for item in records), encoding="utf-8")
            files = [
                root / "Backtrack 2026-12-08 15-41-16.mp4",
                root / "Backtrack 2026-12-08 15-42-10.mp4",
                root / "Backtrack 2026-12-08 15-42-50.mp4",
            ]
            matches = match_backtracks_to_events(files, events)
        self.assertEqual(set(matches), {files[0].name, files[1].name})
        self.assertEqual(matches[files[0].name]["event_ids"], ["EVT-1"])
        self.assertEqual(matches[files[1].name]["event_ids"], ["EVT-2"])
        self.assertGreaterEqual(matches[files[0].name]["confidence"], 0.7)

    def test_v6_kill_sequence_backtrack_uses_five_second_closure_offset(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            events = root / "events.jsonl"
            record = {
                "record_type": "clip",
                "category": "double_kill",
                "clip_save_requested": True,
                "sequence_id": "SEQ-DOUBLE-01",
                "event_ids": ["KILL-313", "KILL-315"],
                "event_details": [
                    {"observed_at": "2026-12-08T15:41:02"},
                    {"observed_at": "2026-12-08T15:41:04"},
                ],
            }
            events.write_text(json.dumps(record), encoding="utf-8")
            backtrack = root / "Backtrack 2026-12-08 15-41-12.mp4"
            matches = match_backtracks_to_events([backtrack], events)

        self.assertIn(backtrack.name, matches)
        self.assertEqual(matches[backtrack.name]["event_ids"], ["KILL-313", "KILL-315"])
        self.assertEqual(matches[backtrack.name]["category"], "double_kill")
        self.assertEqual(matches[backtrack.name]["delay_seconds"], 8.0)
        self.assertEqual(matches[backtrack.name]["expected_delay_seconds"], 8.0)

    def test_anchor_sampling_selects_four_frames_around_event(self):
        frames = [Frame(f"F{i:04d}", float(i), Path(f"f{i}.jpg")) for i in range(11)]
        selected = select_anchor_frames(frames, 5.0, count=4)
        self.assertEqual([frame.seconds for frame in selected], [3.0, 4.0, 5.0, 6.0])
        self.assertIn(5.0, [frame.seconds for frame in selected])

    def test_compact_qwen_retry_schema_reduces_output_size(self):
        schema = compact_retry_schema()
        self.assertEqual(schema["properties"]["highlights"]["maxItems"], 2)
        properties = schema["properties"]["highlights"]["items"]["properties"]
        self.assertEqual(properties["reason"]["maxLength"], 100)
        self.assertEqual(properties["visible_evidence"]["maxLength"], 100)

    def test_merge_overlapping_picks_and_keep_highest_priority(self):
        first = Pick(self.source, "F0002", 10, "elimination", 3, "Kill", "HUD", 4, 16, True)
        second = Pick(self.source, "F0003", 12, "double_kill", 4, "Double Kill", "HUD text", 6, 18, True)
        result = merge_overlaps([first, second])
        self.assertEqual(len(result), 1)
        self.assertEqual((result[0].start, result[0].end), (4, 18))
        self.assertEqual(result[0].category, "double_kill")
        self.assertEqual(result[0].score, 4)

    def test_different_source_files_are_not_merged(self):
        first = Pick(self.source, "F0002", 10, "elimination", 3, "Kill", "HUD", 4, 16, True)
        other = Pick(Path("D:/OBS/other.mp4"), "F0003", 12, "double_kill", 4, "Double Kill", "HUD", 6, 18, True)
        self.assertEqual(len(merge_overlaps([first, other])), 2)


class RecordingFolderTests(unittest.TestCase):
    def test_backtracks_are_grouped_by_recording_date(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = root / "Backtrack 2026-12-26 14-30-00.mp4"
            second = root / "Backtrack 2026-12-26 18-45-00.mp4"
            first.touch()
            second.touch()

            first_dir, first_is_backtrack = allocate_recording_folder(first, root / "Output")
            second_dir, second_is_backtrack = allocate_recording_folder(second, root / "Output")

            self.assertTrue(first_is_backtrack)
            self.assertTrue(second_is_backtrack)
            self.assertEqual(first_dir, second_dir)
            self.assertEqual(first_dir, root / "Output" / "Backtrack" / "2026-12-26")

    def test_full_recordings_get_sequential_game_folders_and_preserve_originals(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            output = root / "Output"
            first = root / "match-one.mkv"
            second = root / "match-two.mp4"
            first.write_bytes(b"original recording one")
            second.write_bytes(b"original recording two")

            first_clips, first_is_backtrack = allocate_recording_folder(first, output)
            second_clips, second_is_backtrack = allocate_recording_folder(second, output)

            self.assertFalse(first_is_backtrack)
            self.assertFalse(second_is_backtrack)
            self.assertEqual(first_clips, output / "Jogos" / "Jogo 1" / "Clips")
            self.assertEqual(second_clips, output / "Jogos" / "Jogo 2" / "Clips")
            self.assertEqual((output / "Jogos" / "Jogo 1" / "Original.mkv").read_bytes(),
                             b"original recording one")
            self.assertEqual((output / "Jogos" / "Jogo 2" / "Original.mp4").read_bytes(),
                             b"original recording two")

    def test_full_recording_numbering_continues_after_existing_game_folder(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            output = root / "Output"
            existing = output / "Jogos" / "Jogo 7"
            existing.mkdir(parents=True)
            source = root / "match.mkv"
            source.write_bytes(b"recording")

            clips_dir, is_backtrack = allocate_recording_folder(source, output)

            self.assertFalse(is_backtrack)
            self.assertEqual(clips_dir, output / "Jogos" / "Jogo 8" / "Clips")


if __name__ == "__main__":
    unittest.main()
