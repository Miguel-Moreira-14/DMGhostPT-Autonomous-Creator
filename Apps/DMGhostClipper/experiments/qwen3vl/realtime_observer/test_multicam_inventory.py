import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import multicam_inventory as inventory
from multicam_inventory import (
    READ_ONLY_AITUM_REQUESTS,
    READ_ONLY_OBS_REQUESTS,
    ReadOnlyAitum,
    ReadOnlyObs,
    ReadOnlyViolation,
    collect_inventory,
    main,
)
from obs_ws import ObsWebSocketError

SECRET = "NAO-PODE-SAIR-123"


def copy(value):
    return json.loads(json.dumps(value))


class FakeObs:
    url = "ws://127.0.0.1:4455"

    def __init__(self, responses=None, aitum=None, fail=None):
        self.responses = responses if responses is not None else {}
        self.aitum = aitum if aitum is not None else {}
        self.fail = fail or {}
        self.calls = []
        self.aitum_calls = []
        self.connected = False
        self.closed = False

    def connect(self):
        self.connected = True

    def close(self):
        self.closed = True

    def request(self, request_type, request_data=None):
        data = dict(request_data or {})
        self.calls.append((request_type, data))
        if request_type in self.fail:
            raise ObsWebSocketError(self.fail[request_type])
        response = self.responses.get(request_type)
        if callable(response):
            response = response(data)
        if response is None:
            raise ObsWebSocketError("sem resposta para " + request_type)
        return copy(response)

    def call_aitum_request(self, request_type, request_data=None):
        data = dict(request_data or {})
        self.aitum_calls.append((request_type, data))
        if request_type in self.fail:
            raise ObsWebSocketError(self.fail[request_type])
        response = self.aitum.get(request_type)
        if response is None:
            raise ObsWebSocketError("sem resposta Aitum para " + request_type)
        return copy(response)


def full_responses():
    return {
        "GetVersion": {
            "obsVersion": "33.0.3",
            "obsWebSocketVersion": "5.5.2",
            "rpcVersion": 1,
            "platform": "windows",
            "platformDescription": "Windows 11",
            "password": SECRET,
        },
        "GetVideoSettings": {
            "baseWidth": 1920,
            "baseHeight": 1080,
            "outputWidth": 1920,
            "outputHeight": 1080,
            "fpsNumerator": 60,
            "fpsDenominator": 1,
            "secret": SECRET,
        },
        "GetRecordDirectory": {"recordDirectory": "D:\\OBS\\Gravacoes"},
        "GetRecordStatus": {
            "outputActive": False,
            "outputPaused": False,
            "outputTimecode": "00:00:00.000",
            "outputDuration": 0,
            "outputBytes": 0,
        },
        "GetReplayBufferStatus": {"outputActive": False},
        "GetStreamStatus": {
            "outputActive": False,
            "outputReconnecting": False,
            "streamKey": SECRET,
        },
        "GetVirtualCamStatus": {"outputActive": False},
        "GetProfileList": {
            "currentProfileName": "Aitum Vertical",
            "profiles": ["Aitum Vertical"],
        },
        "GetSceneCollectionList": {
            "currentSceneCollectionName": "Principal",
            "sceneCollections": ["Principal"],
        },
        "GetCurrentProgramScene": {"currentProgramSceneName": "Cena"},
        "GetSceneList": {
            "currentProgramSceneName": "Cena",
            "scenes": [
                {"sceneName": "Cena", "sceneIndex": 0},
                {"sceneName": "Vertical Aitum", "sceneIndex": 1},
            ],
        },
        "GetSceneItemList": lambda data: {
            "sceneItems": [
                {
                    "sceneItemId": 1,
                    "sourceName": "Elgato",
                    "sceneItemEnabled": True,
                    "sceneItemLocked": False,
                    "sceneItemIndex": 0,
                    "sceneItemTransform": {
                        "positionX": 0.0,
                        "positionY": 0.0,
                        "scaleX": 1.0,
                        "scaleY": 1.0,
                        "width": 1920,
                        "height": 1080,
                        "secret": SECRET,
                    },
                },
                {
                    "sceneItemId": 2,
                    "sourceName": "W8GS",
                    "sceneItemEnabled": True,
                    "sceneItemLocked": False,
                    "sceneItemIndex": 1,
                },
            ]
        }
        if data.get("sceneName") == "Cena"
        else {"sceneItems": []},
        "GetSceneItemTransform": {
            "sceneItemTransform": {
                "positionX": 1400.0,
                "positionY": 40.0,
                "scaleX": 0.25,
                "scaleY": 0.25,
                "secret": SECRET,
            }
        },
        "GetSourceFilterList": lambda data: {
            "filters": {
                "Elgato": [
                    {
                        "filterName": "POC_ISO_Game",
                        "filterKind": "source_record_filter",
                        "filterEnabled": False,
                        "filterIndex": 0,
                        "filterSettings": {"path": SECRET},
                    }
                ],
                "W8GS": [
                    {
                        "filterName": "POC_ISO_Webcam",
                        "filterKind": "source_record_filter",
                        "filterEnabled": False,
                        "filterIndex": 0,
                    }
                ],
            }.get(data.get("sourceName"), [])
        },
        "GetInputList": {
            "inputs": [
                {"inputName": "Elgato", "inputKind": "dshow_input", "settings": {"secret": SECRET}},
                {"inputName": "W8GS", "inputKind": "dshow_input"},
                {"inputName": "Mic Streamplify", "inputKind": "wasapi_input_capture"},
                {"inputName": "Desktop Audio", "inputKind": "wasapi_output_capture"},
            ]
        },
        "GetInputAudioTracks": lambda data: {
            "inputAudioTracks": {
                "1": data.get("inputName") in ("Desktop Audio",),
                "2": data.get("inputName") == "Mic Streamplify",
                "3": data.get("inputName") == "Elgato",
            }
        },
        "GetInputAudioSyncOffset": lambda data: {
            "inputAudioSyncOffset": 150 if data.get("inputName") == "Elgato" else 0
        },
        "GetInputAudioMonitorType": {
            "monitorType": "OBS_MONITORING_TYPE_NONE"
        },
        "GetSourceActive": lambda data: {
            "videoActive": data.get("sourceName") in ("Elgato", "W8GS"),
            "videoShowing": data.get("sourceName") in ("Elgato", "W8GS"),
        },
        "GetSourceFilterKindList": {
            "sourceFilterKinds": ["source_record_filter", "gain_filter", "color_filter_v2"]
        },
        "GetOutputList": {
            "outputs": [
                {
                    "outputName": "simple_record",
                    "outputKind": "ffmpeg_output",
                    "outputActive": False,
                    "outputFlags": {"video": True, "audio": True},
                    "outputWidth": 1920,
                    "outputHeight": 1080,
                }
            ]
        },
        "GetStats": {
            "cpuUsage": 3.2,
            "memoryUsage": 512.0,
            "availableDiskSpace": 900000.0,
            "activeFps": 60.0,
            "averageFrameRenderTime": 2.1,
            "renderSkippedFrames": 0,
            "renderTotalFrames": 100,
            "outputSkippedFrames": 0,
            "outputTotalFrames": 0,
            "secret": SECRET,
        },
    }


def full_aitum():
    return {
        "version": {"version": "1.6.9", "success": True},
        "status": {
            "success": True,
            "streaming": False,
            "recording": False,
            "backtrack": False,
            "virtual_camera": False,
            "secret": SECRET,
        },
        "get_scenes": {"success": True, "scenes": [{"name": "Vertical Aitum"}]},
        "current_scene": {"success": True, "scene": "Vertical Aitum"},
    }


class MulticamInventoryTests(unittest.TestCase):
    def test_full_inventory_is_read_only_redacted_and_complete(self):
        fake = FakeObs(full_responses(), full_aitum())
        report = collect_inventory(fake, (1080, 1920))

        for request_type, _ in fake.calls:
            self.assertIn(request_type, READ_ONLY_OBS_REQUESTS)
        for request_type, _ in fake.aitum_calls:
            self.assertIn(request_type, READ_ONLY_AITUM_REQUESTS)
        self.assertTrue(fake.calls)
        self.assertTrue(fake.aitum_calls)
        self.assertTrue(report["read_only"])
        self.assertEqual(report["schema"], 1)
        self.assertEqual(report["obs"]["version"]["obsVersion"], "33.0.3")
        self.assertEqual(report["obs"]["record_directory"], "D:\\OBS\\Gravacoes")
        self.assertEqual(report["obs"]["profile"], "Aitum Vertical")
        self.assertEqual(report["obs"]["scene_collection"], "Principal")
        self.assertEqual(report["program_scene"], "Cena")
        self.assertEqual(report["summary"]["obs_version"], "33.0.3")
        self.assertEqual(report["summary"]["aitum_version"], "1.6.9")
        self.assertTrue(report["source_record"]["installed"])
        self.assertEqual(
            report["summary"]["source_record_filters"],
            ["Elgato::POC_ISO_Game", "W8GS::POC_ISO_Webcam"],
        )
        self.assertEqual(report["summary"]["scene_count"], 2)
        self.assertEqual(report["summary"]["input_count"], 4)
        self.assertEqual(report["summary"]["error_count"], 0)
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["obs"]["record_status"]["outputActive"], False)
        self.assertEqual(report["aitum"]["version"], "1.6.9")
        self.assertEqual(report["aitum"]["status"]["backtrack"], False)
        self.assertEqual(report["aitum"]["scenes"], ["Vertical Aitum"])
        self.assertEqual(report["aitum"]["current_scene"], "Vertical Aitum")

        scene = report["scenes"][0]
        self.assertEqual(scene["name"], "Cena")
        self.assertEqual(len(scene["items"]), 2)
        self.assertEqual(scene["items"][0]["transform"]["scaleX"], 1.0)
        self.assertEqual(scene["items"][1]["transform"]["positionX"], 1400.0)
        self.assertEqual(
            [name for name, _ in fake.calls].count("GetSceneItemTransform"), 1
        )

        inputs = {row["name"]: row for row in report["inputs"]}
        game = inputs["Elgato"]
        self.assertEqual(
            game["filters"][0]["kind"], "source_record_filter"
        )
        self.assertEqual(game["audio_tracks"], {"1": False, "2": False, "3": True})
        self.assertEqual(game["audio_sync_offset_ms"], 150)
        self.assertTrue(game["video_active"])
        self.assertEqual(game["monitor_type"], "OBS_MONITORING_TYPE_NONE")
        self.assertEqual(inputs["W8GS"]["filters"][0]["name"], "POC_ISO_Webcam")
        self.assertEqual(
            fake.aitum_calls[1], ("status", {"width": 1080, "height": 1920})
        )

        dumped = json.dumps(report, ensure_ascii=False)
        self.assertNotIn(SECRET, dumped)
        self.assertNotIn("filterSettings", dumped)
        self.assertNotIn("settings", dumped)
        self.assertNotIn("streamKey", dumped)

    def test_guard_blocks_every_mutating_request(self):
        fake = FakeObs()
        obs = ReadOnlyObs(fake)
        for request_type in (
            "StartRecord",
            "StopRecord",
            "StartStream",
            "SetSceneItemTransform",
            "SetInputAudioTracks",
            "SetCurrentProgramScene",
            "CallVendorRequest",
        ):
            with self.assertRaises(ReadOnlyViolation):
                obs.request(request_type)
            self.assertFalse(fake.calls)

        aitum = ReadOnlyAitum(fake)
        for request_type in (
            "start_recording",
            "stop_recording",
            "save_backtrack",
            "set_scene_item_transform",
            "set_input_audio_tracks",
            "invoke",
        ):
            with self.assertRaises(ReadOnlyViolation):
                aitum.call(request_type)
            self.assertFalse(fake.aitum_calls)

        for request_type in READ_ONLY_OBS_REQUESTS:
            self.assertFalse(
                request_type.startswith(
                    ("Set", "Start", "Stop", "Trigger", "Call", "Create", "Remove", "Save")
                ),
                request_type,
            )
        self.assertNotIn("start_recording", READ_ONLY_AITUM_REQUESTS)
        self.assertNotIn("stop_recording", READ_ONLY_AITUM_REQUESTS)
        self.assertNotIn("save_backtrack", READ_ONLY_AITUM_REQUESTS)

    def test_survives_missing_source_record_and_aitum(self):
        responses = full_responses()
        responses["GetSourceFilterKindList"] = {"sourceFilterKinds": ["gain_filter"]}
        responses["GetSourceFilterList"] = {"filters": []}
        fake = FakeObs(
            responses,
            {},
            fail={
                "version": "Aitum indisponível",
                "status": "Aitum indisponível",
                "get_scenes": "Aitum indisponível",
                "current_scene": "Aitum indisponível",
            },
        )
        report = collect_inventory(fake)

        self.assertFalse(report["source_record"]["installed"])
        self.assertEqual(report["source_record"]["filters"], [])
        self.assertNotIn("version", report["aitum"])
        self.assertEqual(report["aitum"]["status"], {})
        steps = {row["step"] for row in report["errors"]}
        self.assertEqual(
            steps,
            {
                "aitum.version",
                "aitum.status",
                "aitum.get_scenes",
                "aitum.current_scene",
            },
        )
        self.assertEqual(report["summary"]["error_count"], 4)
        self.assertEqual(report["summary"]["scene_count"], 2)
        self.assertIsNone(report["summary"]["aitum_version"])
        # The report is still valid JSON for the POC dossier.
        json.dumps(report, ensure_ascii=False)

    def test_optional_obs_request_errors_are_tolerated(self):
        responses = full_responses()
        del responses["GetVirtualCamStatus"]
        fake = FakeObs(responses, full_aitum())
        report = collect_inventory(fake)
        self.assertIn(
            "GetVirtualCamStatus", {row["step"] for row in report["errors"]}
        )
        self.assertEqual(report["obs"]["version"]["obsVersion"], "33.0.3")
        self.assertEqual(report["summary"]["input_count"], 4)

    def test_version_failure_is_fatal(self):
        fake = FakeObs(full_responses(), full_aitum(), fail={"GetVersion": "sem ligação"})
        with self.assertRaises(ObsWebSocketError):
            collect_inventory(fake)

    def test_invalid_canvas_is_rejected(self):
        fake = FakeObs(full_responses(), full_aitum())
        for canvas in ((0, 1920), (1080, -1)):
            with self.assertRaises(ValueError):
                collect_inventory(fake, canvas)

    def test_cli_writes_report_and_refuses_overwrite(self):
        fake = FakeObs(full_responses(), full_aitum())
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "inventory.json"
            with patch.object(inventory, "ObsWebSocket", return_value=fake) as ws_cls, patch.object(
                inventory, "load_obs_password", return_value=""
            ):
                with redirect_stdout(StringIO()) as out:
                    self.assertEqual(main(["--out", str(target), "--canvas", "1080", "1920"]), 0)
                ws_cls.assert_called_once_with("ws://127.0.0.1:4455", "", timeout=5)
                self.assertTrue(fake.connected)
                self.assertTrue(fake.closed)
                self.assertIn("Inventário gravado em", out.getvalue())
                self.assertIn("Source Record instalado: sim", out.getvalue())
                saved = json.loads(target.read_text(encoding="utf-8"))
                self.assertEqual(saved["summary"]["obs_version"], "33.0.3")
                self.assertNotIn(SECRET, target.read_text(encoding="utf-8"))

                with redirect_stderr(StringIO()):
                    with self.assertRaises(SystemExit) as context:
                        main(["--out", str(target)])
                self.assertEqual(context.exception.code, 2)

                fake.closed = False
                with redirect_stdout(StringIO()):
                    self.assertEqual(main(["--out", str(target), "--force"]), 0)
                self.assertTrue(fake.closed)


if __name__ == "__main__":
    unittest.main()
