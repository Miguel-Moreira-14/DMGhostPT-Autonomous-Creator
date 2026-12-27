"""Build with the exact dependencies listed in creator.lock on x64 Windows."""

import os, sys, zipfile, tempfile, subprocess, hashlib
from pathlib import Path
from importlib.metadata import distribution

root = Path(__file__).resolve().parent
app = root.parents[2]
assert sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32
out = Path(sys.argv[1]).resolve()
compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
with tempfile.TemporaryDirectory() as d:
    payload = Path(d) / "app.zip"
    host = Path(d) / "DMGhostPT.exe"
    icon = root / "assets/DMGhostPT.ico"
    subprocess.run(
        [
            compiler,
            "/nologo",
            "/optimize+",
            "/target:winexe",
            "/platform:x64",
            "/r:System.Windows.Forms.dll",
            "/win32icon:" + str(icon),
            "/out:" + str(host),
            root / "CreatorHost.cs",
        ],
        check=True,
    )
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as z:

        def add(source, target):
            info = zipfile.ZipInfo(Path(target).as_posix(), (2026, 1, 1, 0, 0, 0))
            z.writestr(info, source.read_bytes(), zipfile.ZIP_DEFLATED)

        add(host, host.name)
        add(icon, icon.relative_to(app))
        for f in sorted(root.glob("*.py")):
            if not f.name.startswith(("test_", "dashboard", "build_")):
                add(f, f.relative_to(app))
        for f in [
            root.parent / "windows_ocr_worker.ps1",
            app / "backend/app/analysis/whisper_worker.py",
            root / "creator.lock",
            root / "config.example.json",
        ]:
            add(f, f.relative_to(app))
        for line in (root / "creator.lock").read_text().splitlines():
            name, version = line.split("==")
            dist = distribution(name)
            if dist.version != version:
                raise ValueError(line)
            for item in sorted(dist.files):
                if ".." in item.parts or item.suffix == ".pyc":
                    continue
                add(
                    Path(dist.locate_file(item)),
                    root.relative_to(app) / "vendor" / item,
                )
    subprocess.run(
        [
            compiler,
            "/nologo",
            "/optimize+",
            "/target:winexe",
            "/platform:x64",
            "/r:System.IO.Compression.dll",
            "/r:System.IO.Compression.FileSystem.dll",
            "/r:System.Windows.Forms.dll",
            "/win32icon:" + str(icon),
            "/resource:" + str(payload) + ",app.zip",
            "/out:" + str(out),
            root / "CreatorSetup.cs",
        ],
        check=True,
    )
    print(hashlib.sha256(out.read_bytes()).hexdigest())
