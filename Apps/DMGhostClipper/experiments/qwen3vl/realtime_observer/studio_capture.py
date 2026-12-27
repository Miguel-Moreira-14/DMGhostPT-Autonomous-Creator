from studio_core import run, time, uuid, Path
from obs_ws import ObsWebSocket
from obs_credentials import read_obs_password
import subprocess, base64


def protect(text, decode=False):
    # DPAPI CurrentUser through the Windows PowerShell framework. Secret only on stdin.
    op = "Unprotect" if decode else "Protect"
    script = (
        "Add-Type -AssemblyName System.Security; $b=[Convert]::FromBase64String([Console]::ReadLine());[Convert]::ToBase64String([Security.Cryptography.ProtectedData]::"
        + op
        + "($b,$null,'CurrentUser'))"
    )
    raw = text if decode else base64.b64encode(text.encode()).decode()
    p = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        input=raw.encode(),
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=15,
    )
    if p.returncode or not p.stdout.strip():
        raise RuntimeError("DPAPI indisponível")
    return base64.b64decode(p.stdout).decode() if decode else p.stdout.decode().strip()


def saved_password(secret):
    if secret.exists():
        return protect(secret.read_text(), True)
    try:
        return read_obs_password() or ""
    except OSError:
        return ""


class Capture:
    def __init__(self, lib):
        self.lib = lib
        self.obs = None
        self.status = "A ligar"
        self.url = None
        self.recording = None
        self.worker = None
        self.last_request = 0
        self.archive_scan = None
        self.archive_time = 0
        self.owned = False

    def command(self, command, c):
        if not self.obs:
            raise ValueError("OBS indisponível · confirma Configurações → Senha OBS")
        if command == "diagnose":
            folder = Path(self.obs.get_record_directory())
            self.lib.log("OBS autenticado · " + self.status + " · " + str(folder))
            if folder.resolve() != Path(c["recordings"]).resolve():
                self.lib.log(
                    "A pasta de gravações difere da pasta do OBS. Confirma em Configurações.",
                    "warning",
                )
            version = self.obs.get_aitum_version()
            active = self.obs.get_aitum_status(*c["canvas"]).get("backtrack")
            self.lib.log(
                f"Aitum {version} · Backtrack {active} · pasta válida {bool(c['backtrack']) and Path(c['backtrack']).is_dir()}"
            )
            return
        if command == "backtrack":
            return self.backtrack(c)
        active = self.obs.request("GetRecordStatus")["outputActive"]
        if command == "StartRecord" and not active:
            self.obs.request(command)
            self.owned = True
        elif command == "StopRecord" and active and self.owned:
            self.obs.request(command)
            self.owned = False
        else:
            raise ValueError(
                "Só é possível parar uma gravação iniciada nesta sessão do Creator."
            )
        self.lib.log("OBS · " + command)

    def live(self, c):
        from studio_ai import (
            WindowsOCR,
            signals,
            Observation,
            extract_ocr_text,
            build_ocr_request,
        )

        if not c["live_source"] or not self.obs or not c["backtrack"]:
            if self.worker:
                self.worker.close()
                self.worker = None
            return
        if time.monotonic() - self.last_request < 25:
            return
        if not self.worker:
            self.worker = WindowsOCR(self.lib.settings()["IA"]["ocr"] or "en-US")
        image = self.obs.get_source_screenshot(c["live_source"], 1280, 720)
        text = extract_ocr_text(
            self.worker.request(build_ocr_request(image), timeout=15)
        )
        kinds = signals(Observation(0, text, 0, 0, 50))
        if kinds and kinds[0] in (
            "double_kill",
            "triple_kill",
            "victory",
            "squad_wipe",
            "quad_kill",
            "multi_kill",
        ):
            self.last_request = time.monotonic()
            self.lib.log("HUD em direto · " + kinds[0])
            self.backtrack(c)

    def close(self):
        self.owned = False
        if self.worker:
            self.worker.close()
            self.worker = None
        if self.obs:
            self.obs.close()
        self.obs = None

    def poll(self, c):
        try:
            secret = self.lib.home / "data/obs.dpapi"
            key = (c["obs"], secret.stat().st_mtime_ns if secret.exists() else None)
            if self.obs is None or self.url != key:
                self.close()
                self.url = key
                self.obs = ObsWebSocket(
                    c["obs"],
                    saved_password(secret),
                    timeout=3,
                )
                self.obs.connect()
            s = self.obs.request("GetRecordStatus")
            self.recording = s["outputActive"]
            if not self.recording:
                self.owned = False
            self.status = (
                "Pausa"
                if s.get("outputPaused")
                else "A gravar" if self.recording else "Ligado"
            )
        except Exception as exc:
            self.close()
            self.recording = None
            self.status = "Offline · " + str(exc)[:110]
        self.lib.change(
            "update requests set status='expired' where status in ('unknown','accepted') and at<?",
            time.time() - 300,
        )
        folders = {c["backtrack"]} if c["backtrack"] else set()
        if not self.recording:
            folders.add(c["recordings"])
        for f in folders:
            if f:
                shared_active = (
                    self.recording
                    and Path(f).resolve() == Path(c["recordings"]).resolve()
                )
                self.lib.scan(f, c["stable_seconds"], backtracks_only=shared_active)

        if c.get("archive_root"):
            from studio_archive import dated_folders

            root = Path(c["archive_root"])
            now = time.monotonic()
            full = self.archive_scan != root or now - self.archive_time >= 60
            for folder, role in dated_folders(root, full=full):
                if role == "game" and self.recording:
                    continue
                self.lib.scan(folder, c["stable_seconds"], kind=role)
            if full:
                self.archive_scan, self.archive_time = root, now

    def backtrack(self, c):
        if not self.obs or not Path(c["backtrack"]).is_dir() or not c["backtrack"]:
            raise ValueError("Verifica OBS e a pasta Backtrack")
        if not self.obs.get_aitum_status(*c["canvas"]).get("backtrack"):
            raise ValueError("Backtrack inativo")
        token = "DMG-" + uuid.uuid4().hex
        self.lib.change(
            "insert into requests values(?,?,'unknown','')", token, time.time()
        )
        name = token
        if (
            c.get("archive_root")
            and Path(c["backtrack"]).resolve() == Path(c["archive_root"]).resolve()
        ):
            name = "%CCYY-%MM-%DD/" + token
        response = self.obs.save_aitum_backtrack(*c["canvas"], name)
        status = "accepted" if response.get("success") is True else "rejected"
        self.lib.change("update requests set status=? where token=?", status, token)
        self.lib.log(token + " · " + status)
        return token
