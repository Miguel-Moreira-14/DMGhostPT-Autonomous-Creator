import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from review_vertical_candidates import (
    build_review_tasks,
    make_review_record,
    validate_response,
)


class ReviewVerticalCandidatesTests(unittest.TestCase):
    def test_build_review_tasks_sorts_and_preserves_group_metadata(self):
        data = {
            "region": "downed_elimination_banner",
            "groups": [
                {
                    "group_id": "VHG-002",
                    "selected_frames": [
                        {"frame_index": 20, "time_seconds": 5.0, "crop_file": "crops/0020.png"}
                    ],
                },
                {
                    "group_id": "VHG-001",
                    "selected_frames": [
                        {"frame_index": 4, "time_seconds": 1.0, "crop_file": "crops/0004.png"}
                    ],
                },
            ]
        }
        tasks = build_review_tasks(data)
        self.assertEqual([task["frame_index"] for task in tasks], [4, 20])
        self.assertEqual(tasks[0]["group_ids"], ["VHG-001"])
        self.assertEqual(tasks[1]["group_ids"], ["VHG-002"])

    def test_build_review_tasks_merges_duplicate_frame_membership(self):
        data = {
            "region": "downed_elimination_banner",
            "groups": [
                {
                    "group_id": "VHG-001",
                    "selected_frames": [
                        {"frame_index": 8, "time_seconds": 2.0, "crop_file": "crops/0008.png"}
                    ],
                },
                {
                    "group_id": "VHG-002",
                    "selected_frames": [
                        {"frame_index": 8, "time_seconds": 2.0, "crop_file": "crops/0008.png"}
                    ],
                },
            ]
        }
        tasks = build_review_tasks(data)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["group_ids"], ["VHG-001", "VHG-002"])

    def test_validate_response_accepts_empty_hud(self):
        self.assertEqual(
            validate_response({"lines": [], "uncertain_fragments": []}),
            [],
        )

    def test_validate_response_rejects_unknown_color(self):
        errors = validate_response({
            "lines": [{"text": "ELIMINATION", "color": "green"}],
            "uncertain_fragments": [],
        })
        self.assertIn("invalid_line_color", errors)

    def test_validate_response_rejects_non_object_line(self):
        errors = validate_response({
            "lines": ["ENEMY DOWNED"],
            "uncertain_fragments": [],
        })
        self.assertIn("line_not_object", errors)

    def test_make_review_record_uses_explicit_source_offset(self):
        task = {
            "frame_index": 17,
            "relative_time_seconds": 4.25,
            "group_ids": ["VHG-001"],
        }
        payload = {
            "lines": [{"text": "ENEMY DOWNED", "color": "yellow"}],
            "uncertain_fragments": [],
        }
        raw = {
            "done_reason": "stop",
            "message": {"content": "{\"lines\":[],\"uncertain_fragments\":[]}"},
            "prompt_eval_count": 800,
            "eval_count": 30,
        }
        result = make_review_record(
            task,
            "abc123",
            {"name": "qwen3-vl:4b-instruct", "digest": "digest"},
            payload,
            raw,
            1.25,
            620.0,
            [],
        )
        self.assertEqual(result["frame"], 17)
        self.assertEqual(result["relative_time_seconds"], 4.25)
        self.assertEqual(result["source_video_time_seconds"], 624.25)
        self.assertEqual(result["group_ids"], ["VHG-001"])
        self.assertTrue(result["valid"])
        self.assertEqual(result["image_sha256"], "abc123")


if __name__ == "__main__":
    unittest.main()
