import unittest
from unittest.mock import patch

from obs_ws import (
    ObsWebSocketError,
    build_aitum_canvas_request,
    build_authentication,
    parse_aitum_vendor_response,
    validate_obs_url,
)


class ObsWebSocketTests(unittest.TestCase):
    def test_aitum_canvas_request_includes_explicit_resolution(self):
        self.assertEqual(
            build_aitum_canvas_request(1080, 1920),
            {"width": 1080, "height": 1920},
        )

    def test_aitum_canvas_request_can_include_filename_override(self):
        self.assertEqual(
            build_aitum_canvas_request(1080, 1920, "DMGhost_%CCYY-%MM-%DD"),
            {
                "width": 1080,
                "height": 1920,
                "filename": "DMGhost_%CCYY-%MM-%DD",
            },
        )

    def test_aitum_canvas_request_rejects_nonpositive_resolution(self):
        with self.assertRaises(ValueError):
            build_aitum_canvas_request(0, 1920)
        with self.assertRaises(ValueError):
            build_aitum_canvas_request(1080, -1)

    def test_aitum_vendor_success_response_is_unwrapped(self):
        response = {
            "vendorName": "aitum-vertical-canvas",
            "requestType": "status",
            "responseData": {
                "success": True,
                "backtrack": True,
                "recording": False,
            },
        }
        result = parse_aitum_vendor_response(response, "status")
        self.assertTrue(result["backtrack"])

    def test_aitum_vendor_failure_response_is_reported(self):
        response = {
            "responseData": {
                "success": False,
                "error": "No vertical canvas found",
            },
        }
        with self.assertRaisesRegex(ObsWebSocketError, "No vertical canvas found"):
            parse_aitum_vendor_response(response, "save_backtrack")

    def test_aitum_vendor_missing_response_data_is_rejected(self):
        with self.assertRaises(ObsWebSocketError):
            parse_aitum_vendor_response({}, "status")

    def test_start_aitum_backtrack_calls_canvas_vendor_command(self):
        client = object.__new__(__import__("obs_ws").ObsWebSocket)
        with patch.object(client, "call_aitum_request", return_value={"success": True}) as call:
            result = client.start_aitum_backtrack(1080, 1920)
        self.assertTrue(result["success"])
        call.assert_called_once_with("start_backtrack", {"width": 1080, "height": 1920})

    def test_stop_aitum_backtrack_calls_canvas_vendor_command(self):
        client = object.__new__(__import__("obs_ws").ObsWebSocket)
        with patch.object(client, "call_aitum_request", return_value={"success": True}) as call:
            result = client.stop_aitum_backtrack(1080, 1920)
        self.assertTrue(result["success"])
        call.assert_called_once_with("stop_backtrack", {"width": 1080, "height": 1920})

    def test_start_aitum_recording_calls_canvas_vendor_command(self):
        client = object.__new__(__import__("obs_ws").ObsWebSocket)
        with patch.object(client, "call_aitum_request", return_value={"success": True}) as call:
            result = client.start_aitum_recording(1080, 1920)
        self.assertTrue(result["success"])
        call.assert_called_once_with("start_recording", {"width": 1080, "height": 1920})

    def test_stop_aitum_recording_calls_canvas_vendor_command(self):
        client = object.__new__(__import__("obs_ws").ObsWebSocket)
        with patch.object(client, "call_aitum_request", return_value={"success": True}) as call:
            result = client.stop_aitum_recording(1080, 1920)
        self.assertTrue(result["success"])
        call.assert_called_once_with("stop_recording", {"width": 1080, "height": 1920})


    def test_get_media_input_status_reads_source_position(self):
        client = object.__new__(__import__("obs_ws").ObsWebSocket)
        status = {
            "mediaState": "OBS_MEDIA_STATE_PLAYING",
            "mediaCursor": 12345,
            "mediaDuration": 900010,
        }
        with patch.object(client, "request", return_value=status) as request:
            self.assertEqual(client.get_media_input_status("DMG_V6_BENCHMARK_VOD"), status)
        request.assert_called_once_with(
            "GetMediaInputStatus",
            {"inputName": "DMG_V6_BENCHMARK_VOD"},
        )

    def test_get_media_input_status_rejects_empty_source_name(self):
        client = object.__new__(__import__("obs_ws").ObsWebSocket)
        with self.assertRaises(ValueError):
            client.get_media_input_status(" ")

    def test_get_record_directory_requires_path_from_obs(self):
        client = object.__new__(__import__("obs_ws").ObsWebSocket)
        with patch.object(client, "request", return_value={"recordDirectory": "D:/Recordings"}):
            self.assertEqual(client.get_record_directory(), "D:/Recordings")
        with patch.object(client, "request", return_value={}):
            with self.assertRaises(ObsWebSocketError):
                client.get_record_directory()

    def test_authentication_is_deterministic_and_base64(self):
        token = build_authentication("secret", "salt", "challenge")
        self.assertEqual(len(token), 44)
        self.assertTrue(token.endswith("="))
        self.assertEqual(token, build_authentication("secret", "salt", "challenge"))

    def test_local_websocket_url_is_accepted(self):
        self.assertEqual(validate_obs_url("ws://127.0.0.1:4455"), "ws://127.0.0.1:4455")
        self.assertEqual(validate_obs_url("ws://localhost:4455"), "ws://localhost:4455")

    def test_remote_host_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_obs_url("ws://192.168.1.25:4455")

    def test_url_without_port_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_obs_url("ws://127.0.0.1")

    def test_credentials_in_url_are_rejected(self):
        with self.assertRaises(ValueError):
            validate_obs_url("ws://user:pass@127.0.0.1:4455")


if __name__ == "__main__":
    unittest.main()
