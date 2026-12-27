import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from manual_vertical_kill_review import build_html, build_review_windows


def classified_frame(time_seconds, text, enemy_killed=False, classification="other_hud_text_or_unclassified"):
    return {
        "source_video_time_seconds": time_seconds,
        "classification": classification,
        "signals": {"enemy_killed": enemy_killed},
        "recognized_lines": [{"text": text, "color": "yellow"}] if text else [],
        "group_ids": ["VHG-001"],
    }


class ManualVerticalKillReviewTests(unittest.TestCase):
    def test_duplicate_enemy_killed_readings_form_one_review_window(self):
        report = {
            "frame_classifications": [
                classified_frame(168.0, "ENEMY DOWN", False, "downed_notification_only"),
                classified_frame(168.25, "ENEMY KILLED", True, "enemy_killed_notification_only"),
                classified_frame(221.25, "ENEMY KILLED", True, "enemy_killed_notification_only"),
                classified_frame(221.50, "ENEMY KILLED", True, "enemy_killed_notification_only"),
                classified_frame(462.0, "ENEMY KILLED", True, "enemy_killed_notification_only"),
            ]
        }
        windows = build_review_windows(report)
        self.assertEqual(len(windows), 3)
        self.assertEqual(windows[0]["reading_count"], 1)
        self.assertEqual(windows[1]["reading_count"], 2)
        self.assertEqual(windows[1]["first_reading_seconds"], 221.25)
        self.assertEqual(windows[1]["last_reading_seconds"], 221.5)
        self.assertTrue(any("ENEMY DOWN" in item["text"] for item in windows[0]["nearby_evidence"]))

    def test_non_kill_signals_do_not_create_review_windows(self):
        report = {
            "frame_classifications": [
                classified_frame(10.0, "ENEMY DOWNED", False, "downed_notification_only"),
                classified_frame(11.0, "ELIMINATION", False, "elimination_notification_only"),
            ]
        }
        self.assertEqual(build_review_windows(report), [])

    def test_review_windows_have_requested_video_padding(self):
        report = {
            "frame_classifications": [
                classified_frame(10.0, "ENEMY KILLED", True, "enemy_killed_notification_only"),
            ]
        }
        item = build_review_windows(report, before_seconds=2.5, after_seconds=3.5)[0]
        self.assertEqual(item["video_start_seconds"], 7.5)
        self.assertEqual(item["video_end_seconds"], 13.5)

    def test_first_review_window_never_starts_before_video_zero(self):
        report = {
            "frame_classifications": [
                classified_frame(1.0, "ENEMY KILLED", True, "enemy_killed_notification_only"),
            ]
        }
        item = build_review_windows(report, before_seconds=2.5)[0]
        self.assertEqual(item["video_start_seconds"], 0.0)


    def test_html_asks_for_visual_notification_review_not_kill_counter(self):
        report = {
            "frame_classifications": [
                classified_frame(10.0, "ENEMY KILLED", True, "enemy_killed_notification_only"),
            ]
        }
        windows = build_review_windows(report)
        page = build_html(windows, "../input/video.mp4", "report.json", "video.mp4")
        self.assertIn("ENEMY KILLED visível no vídeo", page)
        self.assertIn("A leitura está incorreta", page)
        self.assertNotIn("Contador antes", page)
        self.assertNotIn("Contador depois", page)
        self.assertIn("não é pedido qualquer valor de contador", page)

    def test_html_escapes_report_data_before_embedding(self):
        report = {
            "frame_classifications": [
                classified_frame(10.0, "</script><script>alert(1)</script>", True),
            ]
        }
        windows = build_review_windows(report)
        page = build_html(windows, "../input/video.mp4", "report.json", "video.mp4")
        self.assertNotIn("</script><script>alert(1)</script>", page)
        self.assertIn(r"\u003c/script\u003e", page)
        self.assertIn("Exportar revisão JSON", page)


if __name__ == "__main__":
    unittest.main()
