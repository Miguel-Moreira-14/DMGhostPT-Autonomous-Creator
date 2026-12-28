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


def boot_test(home, stage, boot):
    from studio_core import Library

    marker = home / "creator-boot-test.txt"
    if stage == "before":
        home.mkdir(parents=True, exist_ok=False)
        marker.write_text(str(boot), "ascii")
    elif not marker.is_file() or int(marker.read_text("ascii")) >= boot:
        raise ValueError("É necessário um novo arranque do Windows")
    l = Library(home)
    try:
        if stage == "before":
            l.enqueue("fixture", "test", 30)
            l.change(
                "update jobs set status='running',checkpoint=30 where id='fixture'"
            )
            return "Estado de teste guardado"
        if tuple(
            l.rows("select status,checkpoint from jobs where id='fixture'")[0]
        ) != ("running", 30):
            raise RuntimeError("Estado inesperado")
        l.recover()
        done = []
        if (
            not l.step({"test": done.append})
            or done != [30]
            or tuple(l.rows("select status,checkpoint from jobs where id='fixture'")[0])
            != ("done", 30)
        ):
            raise RuntimeError("Não foi possível retomar o trabalho")
        return "Trabalho de teste retomado"
    finally:
        l.db.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--obs", action="store_true")
    p.add_argument("--amf", action="store_true")
    p.add_argument("--boot", choices=["before", "after"])
    p.add_argument("--sandbox", type=Path)
    a = p.parse_args()
    if a.boot:
        if not a.sandbox:
            p.error("Indica uma nova pasta de ensaio com --sandbox")
        boot = int(
            run(
                "powershell.exe",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToUniversalTime().Ticks",
            )
        )
        print(boot_test(a.sandbox, a.boot, boot))
        raise SystemExit(0)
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
