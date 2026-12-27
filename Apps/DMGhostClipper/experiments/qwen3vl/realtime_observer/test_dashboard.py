import json
import tempfile
import unittest
from pathlib import Path

from dashboard import (
    CATEGORY_STYLE,
    format_source_options,
    parse_dashboard_line,
    save_selected_source,
    save_recording_directory,
    next_recording_mode,
    event_display_label,
    clip_display_label,
    clip_thumbnail_cache_path,
    merge_recent_clip_paths,
    load_recent_clip_paths,
    save_recent_clip_paths,
    append_jsonl_record,
)


class DashboardProtocolTests(unittest.TestCase):
    def test_backtrack_button_toggles_between_backtrack_and_off(self):
        self.assertEqual(next_recording_mode("off", "backtrack"), "backtrack")
        self.assertEqual(next_recording_mode("backtrack", "backtrack"), "off")

    def test_full_match_button_toggles_between_full_and_off(self):
        self.assertEqual(next_recording_mode("off", "full"), "full")
        self.assertEqual(next_recording_mode("full", "full"), "off")

    def test_clicking_other_mode_switches_exclusively(self):
        self.assertEqual(next_recording_mode("backtrack", "full"), "full")
        self.assertEqual(next_recording_mode("full", "backtrack"), "backtrack")

    def test_source_options_identify_game_capture_and_capture_card(self):
        options = format_source_options([
            {"inputName": "PS5 Capture", "inputKind": "dshow_input"},
            {"inputName": "Warzone", "inputKind": "game_capture"},
            {"inputName": "", "inputKind": "game_capture"},
        ])
        self.assertEqual(len(options), 2)
        by_name = {item["name"]: item for item in options}
        self.assertEqual(by_name["Warzone"]["kind"], "game_capture")
        self.assertIn("Captura de jogo", by_name["Warzone"]["label"])
        self.assertEqual(by_name["PS5 Capture"]["kind"], "dshow_input")
        self.assertIn("capturadora", by_name["PS5 Capture"]["label"])

    def test_source_change_event_is_parsed(self):
        marker, payload = parse_dashboard_line(
            '[DASHBOARD_SOURCE] {"status":"changed","source_name":"PS5 Capture"}'
        )
        self.assertEqual(marker, "DASHBOARD_SOURCE")
        self.assertEqual(payload["source_name"], "PS5 Capture")

    def test_save_selected_source_preserves_other_config_values(self):
        original = {
            "schema_version": 1,
            "obs": {"url": "ws://127.0.0.1:4455", "source_name": "Warzone"},
            "aitum": {"canvas_width": 1080},
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            path.write_text(json.dumps(original), encoding="utf-8")
            save_selected_source(path, "PS5 Capture")
            saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved["obs"]["source_name"], "PS5 Capture")
        self.assertEqual(saved["obs"]["url"], original["obs"]["url"])
        self.assertEqual(saved["aitum"], original["aitum"])

    def test_save_recording_directory_preserves_other_config_values(self):
        original = {
            "schema_version": 1,
            "obs": {"url": "ws://127.0.0.1:4455", "source_name": "MIRABOX"},
            "recording": {"analysis_interval_seconds": 1.0, "directory": ""},
            "aitum": {"canvas_width": 1080, "canvas_height": 1920},
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config_path = root / "config.json"
            recordings = root / "AitumRecordings"
            recordings.mkdir()
            config_path.write_text(json.dumps(original), encoding="utf-8")
            save_recording_directory(config_path, recordings)
            saved = json.loads(config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["recording"]["directory"], str(recordings.resolve()))
        self.assertEqual(saved["recording"]["analysis_interval_seconds"], 1.0)
        self.assertEqual(saved["obs"], original["obs"])
        self.assertEqual(saved["aitum"], original["aitum"])

    def test_dashboard_parses_full_match_and_analysis_events(self):
        marker, payload = parse_dashboard_line(
            '[DASHBOARD_MATCH] {"status":"recording","event":"started"}'
        )
        self.assertEqual(marker, "DASHBOARD_MATCH")
        self.assertEqual(payload["status"], "recording")
        marker, payload = parse_dashboard_line(
            '[DASHBOARD_MATCH_ANALYSIS] {"status":"completed","clips":3}'
        )
        self.assertEqual(marker, "DASHBOARD_MATCH_ANALYSIS")
        self.assertEqual(payload["clips"], 3)

    def test_ready_message_parses_json_payload(self):
        marker, payload = parse_dashboard_line(
            '[DASHBOARD_READY] {"observer":true,"backtrack":true,"recording":false}'
        )
        self.assertEqual(marker, "DASHBOARD_READY")
        self.assertTrue(payload["observer"])
        self.assertTrue(payload["backtrack"])
        self.assertFalse(payload["recording"])

    def test_event_message_parses_category_and_summary(self):
        marker, payload = parse_dashboard_line(
            '[DASHBOARD_EVENT] {"category":"enemy_downed","summary":"Derrube observado"}'
        )
        self.assertEqual(marker, "DASHBOARD_EVENT")
        self.assertEqual(payload["category"], "enemy_downed")
        self.assertEqual(payload["summary"], "Derrube observado")

    def test_unknown_marker_is_ignored(self):
        self.assertIsNone(parse_dashboard_line('[OTHER_EVENT] {"ok":true}'))

    def test_invalid_json_is_ignored(self):
        self.assertIsNone(parse_dashboard_line("[DASHBOARD_STATUS] {invalid"))

    def test_non_object_json_is_ignored(self):
        self.assertIsNone(parse_dashboard_line("[DASHBOARD_STATUS] []"))

    def test_recent_event_labels_are_short_and_do_not_include_ai_summary(self):
        self.assertEqual(event_display_label("victory"), "VICTORY")
        self.assertEqual(event_display_label("elimination"), "ELIMINATION")
        self.assertEqual(event_display_label("double_kill"), "DOUBLE KILL")
        self.assertEqual(event_display_label("squad_wipe"), "SQUAD WIPE")
        self.assertEqual(event_display_label("enemy_downed"), "DOWNED")

    def test_generated_clip_filename_maps_to_short_category(self):
        self.assertEqual(
            clip_display_label("01_double_kill_000023s.mp4"),
            "DOUBLE KILL",
        )
        self.assertEqual(
            clip_display_label("02_squad_wipe_000045s.mp4"),
            "SQUAD WIPE",
        )
        self.assertEqual(
            clip_display_label("03_other_000010s.mp4"),
            "HIGHLIGHT",
        )

    def test_thumbnail_cache_key_changes_when_clip_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "01_double_kill_000023s.mp4"
            clip.write_bytes(b"first")
            first = clip_thumbnail_cache_path(clip)
            clip.write_bytes(b"second version")
            second = clip_thumbnail_cache_path(clip)
        self.assertNotEqual(first, second)
        self.assertEqual(first.suffix, ".jpg")

    def test_match_audit_jsonl_writes_one_valid_json_object_per_line(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "matches.jsonl"
            append_jsonl_record(path, {"match_id": "M1", "event": "analysis_started"})
            append_jsonl_record(path, {"match_id": "M1", "event": "analysis_completed"})
            lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0])["event"], "analysis_started")
        self.assertEqual(json.loads(lines[1])["event"], "analysis_completed")

    def test_recent_generated_videos_are_persisted_and_deduplicated(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = root / "01_double_kill_000023s.mp4"
            second = root / "02_victory_000050s.mp4"
            first.write_bytes(b"mp4")
            second.write_bytes(b"mp4")
            missing = root / "missing.mp4"
            recent = merge_recent_clip_paths([], [str(first), str(first), str(missing)])
            self.assertEqual(recent, [str(first.resolve())])
            recent = merge_recent_clip_paths(recent, [str(second)])
            index = root / "recent-clips.json"
            save_recent_clip_paths(index, recent)
            loaded = load_recent_clip_paths(index)
        self.assertEqual(loaded, [str(second.resolve()), str(first.resolve())])


if __name__ == "__main__":
    unittest.main()
