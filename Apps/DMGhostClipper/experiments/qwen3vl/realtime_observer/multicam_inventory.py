"""Read-only OBS/Aitum inventory for the multicam proof of concept.

This tool is deliberately read-only: every obs-websocket request goes through
an allowlist that contains no mutating request. It never reads input settings,
stream settings or filter settings, and it never stores passwords or keys.
No recording, streaming, scene change or plugin call that changes state is made.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from obs_ws import ObsWebSocket, ObsWebSocketError

SCHEMA = 1
DEFAULT_URL = "ws://127.0.0.1:4455"
DEFAULT_CANVAS = (1080, 1920)

# Whitelist of read-only obs-websocket requests used by this tool.
READ_ONLY_OBS_REQUESTS = frozenset(
    {
        "GetVersion",
        "GetVideoSettings",
        "GetRecordDirectory",
        "GetRecordStatus",
        "GetReplayBufferStatus",
        "GetStreamStatus",
        "GetVirtualCamStatus",
        "GetProfileList",
        "GetSceneCollectionList",
        "GetCurrentProgramScene",
        "GetSceneList",
        "GetSceneItemList",
        "GetSceneItemTransform",
        "GetInputList",
        "GetSourceActive",
        "GetSourceFilterKindList",
        "GetSourceFilterList",
        "GetInputAudioTracks",
        "GetInputAudioSyncOffset",
        "GetInputAudioMonitorType",
        "GetOutputList",
        "GetStats",
    }
)

# Whitelist of read-only Aitum Vertical vendor requests.
READ_ONLY_AITUM_REQUESTS = frozenset(
    {"version", "status", "get_scenes", "current_scene"}
)

VERSION_FIELDS = (
    "obsVersion",
    "obsWebSocketVersion",
    "rpcVersion",
    "platform",
    "platformDescription",
)
VIDEO_FIELDS = (
    "baseWidth",
    "baseHeight",
    "outputWidth",
    "outputHeight",
    "fpsNumerator",
    "fpsDenominator",
    "scaleType",
    "fpsType",
)
RECORD_STATUS_FIELDS = (
    "outputActive",
    "outputPaused",
    "outputTimecode",
    "outputDuration",
    "outputBytes",
)
STREAM_STATUS_FIELDS = (
    "outputActive",
    "outputReconnecting",
    "outputTimecode",
    "outputDuration",
    "outputCongestion",
    "outputBytes",
    "outputSkippedFrames",
    "outputTotalFrames",
)
STATS_FIELDS = (
    "cpuUsage",
    "memoryUsage",
    "availableDiskSpace",
    "activeFps",
    "averageFrameRenderTime",
    "renderSkippedFrames",
    "renderTotalFrames",
    "outputSkippedFrames",
    "outputTotalFrames",
)
TRANSFORM_FIELDS = (
    "positionX",
    "positionY",
    "rotation",
    "scaleX",
    "scaleY",
    "width",
    "height",
    "sourceWidth",
    "sourceHeight",
    "cropLeft",
    "cropRight",
    "cropTop",
    "cropBottom",
    "boundsType",
    "boundsAlignment",
    "boundsWidth",
    "boundsHeight",
)
OUTPUT_FIELDS = (
    "outputName",
    "outputKind",
    "outputActive",
    "outputFlags",
    "outputWidth",
    "outputHeight",
)
AITUM_STATUS_FIELDS = ("success", "streaming", "recording", "backtrack", "virtual_camera")


class ReadOnlyViolation(PermissionError):
    """Raised when code tries to send a request outside the read-only allowlist."""


def _pick(data: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    return {key: data[key] for key in fields if key in data}


def _utcnow() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


class ReadOnlyObs:
    """Guard that only lets whitelisted read-only OBS requests through."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def request(
        self, request_type: str, request_data: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if request_type not in READ_ONLY_OBS_REQUESTS:
            raise ReadOnlyViolation(
                f"Pedido OBS bloqueado no inventário só de leitura: {request_type}"
            )
        return self._client.request(request_type, request_data or {})


class ReadOnlyAitum:
    """Guard that only lets whitelisted read-only Aitum vendor requests through."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def call(
        self, request_type: str, request_data: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if request_type not in READ_ONLY_AITUM_REQUESTS:
            raise ReadOnlyViolation(
                f"Pedido Aitum bloqueado no inventário só de leitura: {request_type}"
            )
        return self._client.call_aitum_request(request_type, request_data or {})


def _attempt(
    errors: list[dict[str, str]],
    step: str,
    action: Callable[[], Any],
) -> Any:
    try:
        return action()
    except Exception as exc:  # A single unsupported request must not hide the rest.
        errors.append({"step": step, "type": type(exc).__name__, "error": str(exc)[:200]})
        return None


def _filters(response: Any) -> list[dict[str, Any]]:
    if not isinstance(response, dict):
        return []
    rows = response.get("filters", [])
    if not isinstance(rows, list):
        return []
    return [
        {
            "name": row.get("filterName"),
            "kind": row.get("filterKind"),
            "enabled": row.get("filterEnabled"),
            "index": row.get("filterIndex"),
        }
        for row in rows
        if isinstance(row, dict)
    ]


def _scene_item(
    obs: ReadOnlyObs,
    scene_name: str,
    item: dict[str, Any],
    errors: list[dict[str, str]],
) -> dict[str, Any]:
    transform = item.get("sceneItemTransform")
    if not isinstance(transform, dict):
        item_id = item.get("sceneItemId")
        response = _attempt(
            errors,
            f"GetSceneItemTransform:{scene_name}:{item.get('sourceName')}",
            lambda: obs.request(
                "GetSceneItemTransform",
                {"sceneName": scene_name, "sceneItemId": item_id},
            ),
        )
        transform = response.get("sceneItemTransform") if isinstance(response, dict) else None
    return {
        "scene_item_id": item.get("sceneItemId"),
        "source": item.get("sourceName"),
        "enabled": item.get("sceneItemEnabled"),
        "locked": item.get("sceneItemLocked"),
        "index": item.get("sceneItemIndex"),
        "transform": _pick(transform, TRANSFORM_FIELDS),
    }


def collect_inventory(
    client: Any,
    canvas: tuple[int, int] = DEFAULT_CANVAS,
) -> dict[str, Any]:
    """Collect a redacted, read-only inventory from a connected OBS client."""
    try:
        canvas_width, canvas_height = int(canvas[0]), int(canvas[1])
    except (TypeError, ValueError, IndexError) as exc:
        raise ValueError("Canvas inválida: indicar largura e altura positivas.") from exc
    if canvas_width <= 0 or canvas_height <= 0:
        raise ValueError("Canvas inválida: indicar largura e altura positivas.")

    obs = ReadOnlyObs(client)
    aitum = ReadOnlyAitum(client)
    errors: list[dict[str, str]] = []

    # A broken connection must fail the whole inventory, not be hidden as an error.
    version = _pick(obs.request("GetVersion"), VERSION_FIELDS)
    if not version:
        raise ObsWebSocketError("OBS não devolveu a versão.")

    def get(request_type: str, request_data: dict[str, Any] | None = None) -> Any:
        return _attempt(
            errors,
            request_type,
            lambda: obs.request(request_type, request_data or {}),
        )

    obs_data: dict[str, Any] = {
        "version": version,
        "video": _pick(get("GetVideoSettings"), VIDEO_FIELDS),
        "record_status": _pick(get("GetRecordStatus"), RECORD_STATUS_FIELDS),
    }

    # Read each simple value once, with a safe fallback when unsupported.
    record_directory = get("GetRecordDirectory")
    obs_data["record_directory"] = (
        record_directory.get("recordDirectory")
        if isinstance(record_directory, dict)
        else None
    )
    replay = get("GetReplayBufferStatus")
    obs_data["replay_buffer_active"] = replay.get("outputActive") if isinstance(replay, dict) else None
    stream = get("GetStreamStatus")
    obs_data["stream_status"] = _pick(stream, STREAM_STATUS_FIELDS)
    virtual_cam = get("GetVirtualCamStatus")
    obs_data["virtual_cam_active"] = (
        virtual_cam.get("outputActive") if isinstance(virtual_cam, dict) else None
    )
    profiles = get("GetProfileList")
    obs_data["profile"] = (
        profiles.get("currentProfileName") if isinstance(profiles, dict) else None
    )
    collections = get("GetSceneCollectionList")
    obs_data["scene_collection"] = (
        collections.get("currentSceneCollectionName")
        if isinstance(collections, dict)
        else None
    )
    obs_data["stats"] = _pick(get("GetStats"), STATS_FIELDS)

    # Scenes and their items/filters (only main OBS scenes; Aitum canvases are separate).
    scene_list = get("GetSceneList")
    program_scene = None
    if isinstance(scene_list, dict):
        program_scene = scene_list.get("currentProgramSceneName")
    if not program_scene:
        current = get("GetCurrentProgramScene")
        if isinstance(current, dict):
            program_scene = current.get("currentProgramSceneName")

    scenes: list[dict[str, Any]] = []
    raw_scenes = scene_list.get("scenes", []) if isinstance(scene_list, dict) else []
    for scene in raw_scenes:
        if not isinstance(scene, dict):
            continue
        scene_name = scene.get("sceneName")
        if not isinstance(scene_name, str) or not scene_name:
            continue
        items_response = get("GetSceneItemList", {"sceneName": scene_name})
        items = items_response.get("sceneItems", []) if isinstance(items_response, dict) else []
        projected_items = [
            _scene_item(obs, scene_name, item, errors)
            for item in items
            if isinstance(item, dict)
        ]
        scenes.append(
            {
                "name": scene_name,
                "filters": _filters(
                    get("GetSourceFilterList", {"sourceName": scene_name})
                ),
                "items": projected_items,
            }
        )

    # Inputs with audio routing and filters. No GetInputSettings call is made.
    inputs_list = get("GetInputList")
    raw_inputs = inputs_list.get("inputs", []) if isinstance(inputs_list, dict) else []
    inputs: list[dict[str, Any]] = []
    for row in raw_inputs:
        if not isinstance(row, dict):
            continue
        name = row.get("inputName")
        if not isinstance(name, str) or not name:
            continue
        filters = _filters(get("GetSourceFilterList", {"sourceName": name}))
        tracks = get("GetInputAudioTracks", {"inputName": name})
        track_map = tracks.get("inputAudioTracks") if isinstance(tracks, dict) else None
        if isinstance(track_map, dict):
            track_map = {str(key): bool(value) for key, value in track_map.items()}
        sync_offset = get("GetInputAudioSyncOffset", {"inputName": name})
        monitor = get("GetInputAudioMonitorType", {"inputName": name})
        active = get("GetSourceActive", {"sourceName": name})
        inputs.append(
            {
                "name": name,
                "kind": row.get("inputKind"),
                "unversioned_kind": row.get("unversionedInputKind"),
                "filters": filters,
                "audio_tracks": track_map,
                "audio_sync_offset_ms": (
                    sync_offset.get("inputAudioSyncOffset")
                    if isinstance(sync_offset, dict)
                    else None
                ),
                "monitor_type": (
                    monitor.get("monitorType") if isinstance(monitor, dict) else None
                ),
                "video_active": (
                    active.get("videoActive") if isinstance(active, dict) else None
                ),
                "video_showing": (
                    active.get("videoShowing") if isinstance(active, dict) else None
                ),
            }
        )

    filter_kinds_response = get("GetSourceFilterKindList")
    raw_kinds = (
        filter_kinds_response.get("sourceFilterKinds", [])
        if isinstance(filter_kinds_response, dict)
        else []
    )
    filter_kinds = sorted(str(kind) for kind in raw_kinds) if isinstance(raw_kinds, list) else []
    source_record_filters = [
        {"source": source, "filter": item["name"], "enabled": item["enabled"]}
        for source, items in (
            [(scene["name"], scene["filters"]) for scene in scenes]
            + [(entry["name"], entry["filters"]) for entry in inputs]
        )
        for item in items
        if item.get("kind") == "source_record_filter"
    ]

    outputs_response = get("GetOutputList")
    raw_outputs = (
        outputs_response.get("outputs", []) if isinstance(outputs_response, dict) else []
    )
    outputs = [
        _pick(row, OUTPUT_FIELDS) for row in raw_outputs if isinstance(row, dict)
    ]

    # Aitum Vertical vendor calls: version and canvas state are read-only.
    aitum_data: dict[str, Any] = {"canvas": [canvas_width, canvas_height]}
    version_response = _attempt(
        errors, "aitum.version", lambda: aitum.call("version")
    )
    if isinstance(version_response, dict):
        aitum_data["version"] = version_response.get("version")

    canvas_request = {"width": canvas_width, "height": canvas_height}
    status_response = _attempt(
        errors, "aitum.status", lambda: aitum.call("status", canvas_request)
    )
    aitum_data["status"] = _pick(status_response, AITUM_STATUS_FIELDS)
    scenes_response = _attempt(
        errors, "aitum.get_scenes", lambda: aitum.call("get_scenes", canvas_request)
    )
    if isinstance(scenes_response, dict):
        raw_names = scenes_response.get("scenes", [])
        aitum_data["scenes"] = [
            row.get("name") for row in raw_names if isinstance(row, dict) and row.get("name")
        ]
    current_response = _attempt(
        errors, "aitum.current_scene", lambda: aitum.call("current_scene", canvas_request)
    )
    if isinstance(current_response, dict):
        aitum_data["current_scene"] = current_response.get("scene")

    report: dict[str, Any] = {
        "schema": SCHEMA,
        "tool": "multicam_inventory",
        "read_only": True,
        "generated_utc": _utcnow(),
        "obs_url": getattr(client, "url", ""),
        "obs": obs_data,
        "program_scene": program_scene,
        "scenes": scenes,
        "inputs": inputs,
        "outputs": outputs,
        "filter_kinds": filter_kinds,
        "source_record": {
            "installed": bool(source_record_filters) or "source_record_filter" in filter_kinds,
            "filters": source_record_filters,
        },
        "aitum": aitum_data,
        "errors": errors,
    }
    report["summary"] = {
        "obs_version": version.get("obsVersion"),
        "websocket_version": version.get("obsWebSocketVersion"),
        "aitum_version": aitum_data.get("version"),
        "source_record_installed": report["source_record"]["installed"],
        "source_record_filters": [
            f"{row['source']}::{row['filter']}" for row in source_record_filters
        ],
        "program_scene": program_scene,
        "scene_count": len(scenes),
        "input_count": len(inputs),
        "recording_active": obs_data.get("record_status", {}).get("outputActive"),
        "backtrack_active": aitum_data.get("status", {}).get("backtrack"),
        "error_count": len(errors),
    }
    return report


def default_home() -> Path:
    configured = os.getenv("DMG_HOME")
    if configured:
        return Path(configured)
    if os.name == "nt":
        return Path(os.environ["LOCALAPPDATA"]) / "DMGhostPT/Library"
    return Path.home() / "DMGhostPT/Library"


def load_obs_password(home: Path | None = None) -> str:
    """Read the existing OBS password without printing or copying it anywhere."""
    library = Path(home) if home else default_home()
    try:
        from studio_capture import saved_password

        return saved_password(library / "data/obs.dpapi") or ""
    except Exception:
        pass
    try:
        from obs_credentials import read_obs_password

        return read_obs_password() or ""
    except Exception:
        return ""


def write_report(report: dict[str, Any], out: Path, force: bool = False) -> Path:
    target = Path(out)
    if target.exists() and not force:
        raise FileExistsError(
            f"{target} já existe. Escolhe outro caminho ou usa --force."
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(target)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inventário só de leitura do OBS/Aitum para a prova multicamada."
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="OBS WebSocket local.")
    parser.add_argument(
        "--home",
        type=Path,
        default=None,
        help="Biblioteca do Creator (para ler a senha OBS existente).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("multicam_inventory.json"),
        help="Ficheiro JSON de saída.",
    )
    parser.add_argument(
        "--canvas",
        type=int,
        nargs=2,
        default=list(DEFAULT_CANVAS),
        metavar=("WIDTH", "HEIGHT"),
        help="Canvas Aitum vertical (por omissão 1080 1920).",
    )
    parser.add_argument(
        "--force", action="store_true", help="Substituir o ficheiro de saída existente."
    )
    args = parser.parse_args(argv)

    if Path(args.out).exists() and not args.force:
        parser.error(f"{args.out} já existe. Escolhe outro caminho ou usa --force.")
    try:
        canvas = (int(args.canvas[0]), int(args.canvas[1]))
        client = ObsWebSocket(args.url, load_obs_password(args.home), timeout=5)
        try:
            client.connect()
            report = collect_inventory(client, canvas)
        finally:
            client.close()
        target = write_report(report, args.out, force=args.force)
    except Exception as exc:
        print(f"Inventário falhou: {exc}", file=sys.stderr)
        return 1

    summary = report["summary"]
    print(f"Inventário gravado em {target}")
    print(
        "OBS "
        + str(summary.get("obs_version"))
        + " · WebSocket "
        + str(summary.get("websocket_version"))
        + " · Aitum "
        + str(summary.get("aitum_version"))
    )
    print(
        "Source Record instalado: "
        + ("sim" if summary.get("source_record_installed") else "não")
        + (
            " · filtros: " + ", ".join(summary["source_record_filters"])
            if summary.get("source_record_filters")
            else ""
        )
    )
    print(
        "Cenas: "
        + str(summary.get("scene_count"))
        + " · Fontes: "
        + str(summary.get("input_count"))
        + " · Erros tolerados: "
        + str(summary.get("error_count"))
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
