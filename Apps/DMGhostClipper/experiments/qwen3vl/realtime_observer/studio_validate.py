"""Ensaios locais explícitos sem iniciar gravações ou alterar a biblioteca."""

import argparse, os
from pathlib import Path
from studio_capture import saved_password, ObsWebSocket
from studio_core import run, dump
from studio_ai import availability


def inspect_obs():
    home = Path(
        os.getenv("DMG_HOME", Path(os.environ["LOCALAPPDATA"]) / "DMGhostPT/Library")
    )
    obs = ObsWebSocket("ws://127.0.0.1:4455", saved_password(home / "data/obs.dpapi"))
    try:
        obs.connect()
        folder = Path(obs.get_record_directory()).resolve()
        return dict(
            archive=folder.is_relative_to(Path("D:/OBS").resolve()),
            aitum=obs.get_aitum_version(),
            backtrack=obs.get_aitum_status(1080, 1920).get("backtrack"),
        )
    finally:
        obs.close()


def amf():
    run(
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-init_hw_device",
        "d3d11va=gpu:AMD Radeon RX 9070 XT",
        "-filter_hw_device",
        "gpu",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=1920x1080:rate=30",
        "-vf",
        "format=nv12,hwupload",
        "-frames:v",
        60,
        "-c:v",
        "h264_amf",
        "-f",
        "null",
        "-",
        timeout=60,
    )
    return "60 fotogramas 1080p"


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--obs", action="store_true")
    p.add_argument("--amf", action="store_true")
    a = p.parse_args()
    print(dump(availability()))
    failed = False
    for name, enabled, fn in [("OBS", a.obs, inspect_obs), ("AMF", a.amf, amf)]:
        if enabled:
            try:
                print(name, dump(fn()))
            except Exception as exc:
                print(name, type(exc).__name__)
                failed = True
    raise SystemExit(int(failed))
