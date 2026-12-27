import sys, ctypes
from ctypes import wintypes

OBS_CREDENTIAL_TARGET = "DMGhostClipperObserver/OBS WebSocket"
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2


class _CredentialW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


def read_obs_password() -> str | None:
    """Read the OBS WebSocket password from the current Windows user's Credential Manager."""
    if sys.platform != "win32":
        raise RuntimeError("O armazenamento de credenciais só está disponível no Windows.")
    advapi32 = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
    advapi32.CredReadW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_CredentialW)),
    ]
    advapi32.CredReadW.restype = wintypes.BOOL
    advapi32.CredFree.argtypes = [ctypes.c_void_p]
    credential = ctypes.POINTER(_CredentialW)()
    if not advapi32.CredReadW(
        OBS_CREDENTIAL_TARGET, CRED_TYPE_GENERIC, 0, ctypes.byref(credential)
    ):
        error = ctypes.get_last_error()
        if error == 1168:  # ERROR_NOT_FOUND
            return None
        raise ctypes.WinError(error)
    try:
        blob = ctypes.string_at(
            credential.contents.CredentialBlob,
            credential.contents.CredentialBlobSize,
        )
        return blob.decode("utf-8")
    finally:
        advapi32.CredFree(credential)


def write_obs_password(password: str) -> None:
    """Store the OBS WebSocket password in Windows Credential Manager."""
    if sys.platform != "win32":
        raise RuntimeError("O armazenamento de credenciais só está disponível no Windows.")
    raw = password.encode("utf-8")
    if len(raw) > 2560:
        raise ValueError("A palavra-passe excede o limite do Gestor de Credenciais.")
    blob = ctypes.create_string_buffer(raw)
    credential = _CredentialW()
    credential.Type = CRED_TYPE_GENERIC
    credential.TargetName = OBS_CREDENTIAL_TARGET
    credential.CredentialBlobSize = len(raw)
    credential.CredentialBlob = ctypes.cast(
        blob, ctypes.POINTER(ctypes.c_ubyte)
    )
    credential.Persist = CRED_PERSIST_LOCAL_MACHINE
    credential.UserName = "OBS WebSocket"
    advapi32 = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
    advapi32.CredWriteW.argtypes = [ctypes.POINTER(_CredentialW), wintypes.DWORD]
    advapi32.CredWriteW.restype = wintypes.BOOL
    if not advapi32.CredWriteW(ctypes.byref(credential), 0):
        raise ctypes.WinError(ctypes.get_last_error())


def delete_obs_password() -> None:
    """Remove the saved OBS WebSocket password from Windows Credential Manager."""
    if sys.platform != "win32":
        raise RuntimeError("O armazenamento de credenciais só está disponível no Windows.")
    advapi32 = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
    advapi32.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    advapi32.CredDeleteW.restype = wintypes.BOOL
    if not advapi32.CredDeleteW(OBS_CREDENTIAL_TARGET, CRED_TYPE_GENERIC, 0):
        error = ctypes.get_last_error()
        if error != 1168:  # Missing credential is already the desired state.
            raise ctypes.WinError(error)
