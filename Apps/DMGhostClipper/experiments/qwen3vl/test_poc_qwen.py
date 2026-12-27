import ast
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import poc_qwen


class ContractTests(unittest.TestCase):
    def valid_payload(self):
        return {
            "perspective": "own_gameplay",
            "observations": [{
                "frame_indices": [0, 1], "region": "center",
                "literal_text": None, "description": "HUD visível"
            }],
            "proposals": [{
                "category": "unknown", "evidence_indices": [1, 2],
                "actor": "unknown", "uncertainty": "Sem evidência suficiente",
                "contradictions": []
            }]
        }

    def test_valid_contract_accepts_valid_indices(self):
        self.assertEqual(poc_qwen.validate_payload(self.valid_payload()), [])

    def test_invalid_frame_index_is_rejected(self):
        payload = self.valid_payload()
        payload["proposals"][0]["evidence_indices"] = [7]
        self.assertIn("proposals_invalid_indices", poc_qwen.validate_payload(payload))

    def test_missing_evidence_indices_are_rejected(self):
        payload = self.valid_payload()
        payload["observations"][0]["frame_indices"] = []
        self.assertIn("observations_missing_indices", poc_qwen.validate_payload(payload))

    def test_non_object_response_is_rejected(self):
        self.assertEqual(poc_qwen.validate_payload([]), ["root_not_object"])

    def test_vod_window_selection_is_six_and_seed_independent(self):
        activity = [(float(i * 20 + 10), (i % 7) / 7) for i in range(40)]
        source = Path("unused-read-only-source.mp4")
        with patch.object(poc_qwen, "light_activity", return_value=activity):
            first = poc_qwen.choose_vod_centers(source, 900.0)
        with patch.object(poc_qwen, "light_activity", return_value=activity):
            second = poc_qwen.choose_vod_centers(source, 900.0)
        self.assertEqual(len(first), 6)
        self.assertEqual(first, second)
        self.assertEqual([x["reason"] for x in first[:3]],
                         ["uniform_1", "uniform_2", "uniform_3"])

    def test_vod_windows_enforce_60_second_minimum_separation(self):
        # Dense high visual activity around 350–390 s must not produce
        # three nearly adjacent windows in the same engagement.
        activity = [
            (float(i * 10 + 5), 0.95 if 340 <= i * 10 + 5 <= 400 else 0.2 + (i % 5) * 0.01)
            for i in range(90)
        ]
        with patch.object(poc_qwen, "light_activity", return_value=activity):
            chosen = poc_qwen.choose_vod_centers(Path("unused.mp4"), 900.0)
        centers = [row["center"] for row in chosen]
        self.assertEqual(len(centers), 6)
        for index, center in enumerate(centers):
            for other in centers[index + 1:]:
                self.assertGreaterEqual(abs(center - other), 60.0)

    def test_selection_contains_six_vod_windows_and_one_per_clip(self):
        sources = [{"id": "vod", "path": "unused.mp4", "duration_seconds": 900.0}]
        sources.extend({"id": f"clip{i}", "duration_seconds": 60.0} for i in range(1, 7))
        activity = [(float(i * 20 + 10), (i % 7) / 7) for i in range(40)]
        with patch.object(poc_qwen, "light_activity", return_value=activity):
            result = poc_qwen.select_windows({"sources": sources})
        self.assertEqual(len(result["windows"]), 12)
        self.assertEqual(sum(row["source_id"] == "vod" for row in result["windows"]), 6)
        self.assertEqual(sum(row["source_id"].startswith("clip") for row in result["windows"]), 6)
        self.assertTrue(result["selection_frozen"])

    def test_script_does_not_import_product_application(self):
        source = (HERE / "poc_qwen.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.append(node.module or "")
        self.assertFalse(any(name.startswith("backend.app") for name in imports))

    def test_inference_endpoint_is_loopback_literal(self):
        self.assertEqual(poc_qwen.OLLAMA, "http://127.0.0.1:11434")

    def test_retry_context_reserves_generation_headroom(self):
        self.assertEqual(poc_qwen.NUM_CTX, 16384)
        self.assertEqual(poc_qwen.NUM_PREDICT, 1200)
        self.assertGreater(poc_qwen.NUM_CTX, 8192)

    def test_request_json_includes_ollama_error_body(self):
        class FakeResponse:
            is_error = True
            status_code = 400
            text = '{"error":"prompt exceeds available context"}'

            def json(self):
                return {"error": "prompt exceeds available context"}

        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def post(self, url, json):
                return FakeResponse()

        with patch.object(poc_qwen.httpx, "Client", return_value=FakeClient()):
            with self.assertRaisesRegex(
                RuntimeError,
                r"Ollama HTTP 400 em /api/chat: prompt exceeds available context"
            ):
                poc_qwen.request_json("POST", "/api/chat", {"model": "test"})


if __name__ == "__main__":
    unittest.main()
