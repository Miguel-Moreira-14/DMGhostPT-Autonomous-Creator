import json
import tempfile
import time
import unittest
from pathlib import Path

from match_recording import (
    build_match_analyzer_command,
    discover_aitum_recording_directory,
    read_aitum_backtrack_auto_start,
    deduplicate_remuxed_recordings,
    snapshot_video_files,
    wait_for_new_recordings,
)


class MatchRecordingHelpersTests(unittest.TestCase):
    def test_reads_backtrack_auto_start_for_exact_canvas(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            plugin = root / "AppData" / "obs-studio" / "plugin_config" / "vertical-canvas"
            plugin.mkdir(parents=True)
            config_file = plugin / "config.json"
            config_file.write_text(json.dumps({
                "canvas": [
                    {"width": 720, "height": 1280, "backtrack": False},
                    {"width": 1080, "height": 1920, "backtrack": True},
                ]
            }), encoding="utf-8")
            enabled, source = read_aitum_backtrack_auto_start(
                root / "AppData", 1080, 1920
            )
        self.assertIs(enabled, True)
        self.assertEqual(source, str(config_file))

    def test_reads_disabled_backtrack_auto_start_for_exact_canvas(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            plugin = root / "AppData" / "obs-studio" / "plugin_config" / "vertical-canvas"
            plugin.mkdir(parents=True)
            (plugin / "config.json").write_text(json.dumps({
                "canvas": [{"width": 1080, "height": 1920, "backtrack": False}]
            }), encoding="utf-8")
            enabled, _source = read_aitum_backtrack_auto_start(
                root / "AppData", 1080, 1920
            )
        self.assertIs(enabled, False)

    def test_missing_aitum_config_returns_unknown_not_false(self):
        with tempfile.TemporaryDirectory() as folder:
            enabled, source = read_aitum_backtrack_auto_start(folder, 1080, 1920)
        self.assertIsNone(enabled)
        self.assertIn("não encontrada", source)

    def test_discovers_record_path_for_matching_aitum_canvas(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            appdata = root / "AppData"
            plugin = appdata / "obs-studio" / "plugin_config" / "vertical-canvas"
            plugin.mkdir(parents=True)
            recordings = root / "VerticalRecordings"
            recordings.mkdir()
            (plugin / "config.json").write_text(json.dumps({
                "canvas": [
                    {"width": 1080, "height": 1920, "record_path": str(recordings)},
                    {"width": 720, "height": 1280, "record_path": str(root / "other")},
                ]
            }), encoding="utf-8")
            found, source = discover_aitum_recording_directory(appdata, 1080, 1920)
        self.assertEqual(found, recordings.resolve())
        self.assertIn("config.json", source)

    def test_uses_obs_directory_fallback_when_aitum_uses_main_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            appdata = root / "AppData"
            plugin = appdata / "obs-studio" / "plugin_config" / "vertical-canvas"
            plugin.mkdir(parents=True)
            (plugin / "config.json").write_text(json.dumps({
                "canvas": [{"width": 1080, "height": 1920, "record_path": ""}]
            }), encoding="utf-8")
            recordings = root / "OBSRecordings"
            recordings.mkdir()
            found, source = discover_aitum_recording_directory(
                appdata, 1080, 1920, fallback=lambda: str(recordings)
            )
        self.assertEqual(found, recordings.resolve())
        self.assertEqual(source, "OBS profile fallback")

    def test_advanced_aitum_recording_requires_its_own_path(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            appdata = root / "AppData"
            plugin = appdata / "obs-studio" / "plugin_config" / "vertical-canvas"
            plugin.mkdir(parents=True)
            profile = root / "OBSRecordings"
            profile.mkdir()
            (plugin / "config.json").write_text(json.dumps({
                "canvas": [{
                    "width": 1080, "height": 1920,
                    "record_path": "",
                    "record_advanced_settings": True,
                }]
            }), encoding="utf-8")
            found, reason = discover_aitum_recording_directory(
                appdata, 1080, 1920,
                fallback=lambda: str(profile),
            )
        self.assertIsNone(found)
        self.assertIn("definições avançadas", reason)
        self.assertIn("Recording Path", reason)

    def test_deduplicates_original_and_remuxed_recording_by_basename(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original = root / "match-vertical.mkv"
            remuxed = root / "match-vertical.mp4"
            original.write_bytes(b"mkv")
            remuxed.write_bytes(b"mp4")
            selected = deduplicate_remuxed_recordings([original, remuxed])
        self.assertEqual(selected, [remuxed])

    def test_snapshot_and_wait_find_recordings_inside_subfolders(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old_dir = root / "2026" / "12"
            old_dir.mkdir(parents=True)
            old_file = old_dir / "old.mkv"
            old_file.write_bytes(b"old")
            baseline = snapshot_video_files(root)

            new_dir = root / "2026" / "12" / "10"
            new_dir.mkdir(parents=True)
            started = time.time() - 1
            new_file = new_dir / "full-match-vertical.mp4"
            new_file.write_bytes(b"new-recording")
            stopped = time.time() + 1
            files = wait_for_new_recordings(
                root, baseline, started, stopped,
                timeout_seconds=3, stable_polls=1, poll_interval=0.1,
            )

        self.assertIn(str(old_file.resolve()).casefold(), baseline)
        self.assertEqual(files, [new_file.resolve()])

    def test_snapshot_and_wait_accept_delayed_final_file_after_stop(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            baseline = snapshot_video_files(directory)
            started = time.time() - 60
            stopped = time.time() - 25
            delayed_file = directory / "delayed-final-mux.mp4"
            delayed_file.write_bytes(b"finalized-after-stop")
            files = wait_for_new_recordings(
                directory, baseline, started, stopped,
                timeout_seconds=3, stable_polls=1, poll_interval=0.1,
            )
        self.assertEqual(files, [delayed_file.resolve()])

    def test_snapshot_and_wait_only_return_files_created_during_session(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            old_file = directory / "old.mkv"
            old_file.write_bytes(b"old")
            baseline = snapshot_video_files(directory)
            started = time.time()
            new_file = directory / "new-vertical.mkv"
            new_file.write_bytes(b"new-recording")
            stopped = time.time() + 0.1
            files = wait_for_new_recordings(
                directory, baseline, started - 1, stopped + 1,
                timeout_seconds=3, stable_polls=1, poll_interval=0.1,
            )
        self.assertEqual(files, [new_file.resolve()])

    def test_analyzer_command_uses_full_vertical_frame_and_individual_clips(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = root / "match.mkv"
            video.write_bytes(b"placeholder")
            command = build_match_analyzer_command(
                "python.exe", "auto_highlights.py", [video],
                root / "Highlights", "qwen3-vl:4b-instruct",
            )
        self.assertIn("--gameplay-region", command)
        self.assertEqual(command[command.index("--gameplay-region") + 1], "full")
        self.assertIn("--individual-clips", command)
        self.assertIn("--no-montage", command)
        self.assertIn(str(video.resolve()), command)


if __name__ == "__main__":
    unittest.main()
