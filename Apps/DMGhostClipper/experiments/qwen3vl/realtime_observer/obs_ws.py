from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
import uuid
from typing import Any
from urllib.parse import urlparse


class ObsWebSocketError(RuntimeError):
    """Raised when OBS WebSocket cannot complete a protocol operation."""


class ObsRequestError(ObsWebSocketError):
    def __init__(self, request_type: str, code: int, comment: str) -> None:
        self.request_type = request_type
        self.code = code
        self.comment = comment
        super().__init__(
            f"OBS rejeitou {request_type} (código {code}): "
            f"{comment or 'sem descrição'}"
        )


def build_authentication(password: str, salt: str, challenge: str) -> str:
    """Build the OBS WebSocket v5 SHA-256 authentication response."""
    secret = base64.b64encode(
        hashlib.sha256((password + salt).encode("utf-8")).digest()
    ).decode("ascii")
    return base64.b64encode(
        hashlib.sha256((secret + challenge).encode("utf-8")).digest()
    ).decode("ascii")


def validate_obs_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"ws", "wss"}:
        raise ValueError("O endereço OBS tem de começar por ws:// ou wss://.")
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError(
            "Por segurança, este observador só permite OBS na própria máquina."
        )
    if parsed.username or parsed.password:
        raise ValueError("Não coloques credenciais no endereço WebSocket.")
    if not parsed.port:
        raise ValueError("O endereço OBS tem de indicar uma porta, normalmente 4455.")
    return url


def build_aitum_canvas_request(
    width: int,
    height: int,
    filename: str = "",
) -> dict[str, Any]:
    """Build the Aitum request data for one exact Vertical canvas."""
    width = int(width)
    height = int(height)
    if width <= 0 or height <= 0:
        raise ValueError("A resolução da canvas Aitum tem de ser positiva.")
    request_data: dict[str, Any] = {"width": width, "height": height}
    if filename:
        request_data["filename"] = filename
    return request_data


def parse_aitum_vendor_response(response: dict[str, Any], request_type: str) -> dict[str, Any]:
    """Validate the nested response returned by Aitum's OBS vendor API."""
    vendor_data = response.get("responseData")
    if not isinstance(vendor_data, dict):
        raise ObsWebSocketError(
            f"Aitum não devolveu responseData para {request_type}."
        )
    if vendor_data.get("success") is not True:
        detail = vendor_data.get("error") or (
            "O Aitum não encontrou uma canvas vertical compatível."
        )
        raise ObsWebSocketError(f"Aitum {request_type} falhou: {detail}")
    return vendor_data


class ObsWebSocket:
    """Small synchronous client for the OBS WebSocket 5.x JSON protocol."""

    def __init__(self, url: str, password: str = "", timeout: float = 8.0) -> None:
        self.url = validate_obs_url(url)
        self.password = password
        self.timeout = max(1.0, float(timeout))
        self._socket: Any = None
        self._request_lock = threading.Lock()
        self.obs_version = ""
        self.websocket_version = ""
        self.rpc_version = 1

    @property
    def connected(self) -> bool:
        return self._socket is not None

    def connect(self) -> None:
        if self.connected:
            return
        try:
            import websocket
        except ImportError as exc:
            raise ObsWebSocketError(
                "Falta websocket-client. Executa primeiro install.ps1."
            ) from exc

        try:
            self._socket = websocket.create_connection(
                self.url,
                timeout=self.timeout,
                enable_multithread=True,
                suppress_origin=True,
            )
            hello = self._receive()
            if hello.get("op") != 0:
                raise ObsWebSocketError("OBS não enviou a mensagem Hello esperada.")
            data = hello.get("d", {})
            if not isinstance(data, dict):
                raise ObsWebSocketError("Mensagem Hello inválida.")

            self.obs_version = str(data.get("obsStudioVersion", ""))
            self.websocket_version = str(data.get("obsWebSocketVersion", ""))
            server_rpc = int(data.get("rpcVersion", 1))
            self.rpc_version = min(server_rpc, 1)

            identify: dict[str, Any] = {
                "rpcVersion": self.rpc_version,
                "eventSubscriptions": 0,
            }
            auth = data.get("authentication")
            if isinstance(auth, dict):
                salt = auth.get("salt")
                challenge = auth.get("challenge")
                if not isinstance(salt, str) or not isinstance(challenge, str):
                    raise ObsWebSocketError("Desafio de autenticação OBS inválido.")
                if not self.password:
                    raise ObsWebSocketError(
                        "O OBS exige palavra-passe. Inicia o script e introduz "
                        "a palavra-passe WebSocket."
                    )
                identify["authentication"] = build_authentication(
                    self.password, salt, challenge
                )

            self._send({"op": 1, "d": identify})
            identified = self._receive()
            if identified.get("op") != 2:
                raise ObsWebSocketError(
                    "O OBS não confirmou a identificação WebSocket."
                )
        except Exception as exc:
            self.close()
            if isinstance(exc, ObsWebSocketError):
                raise
            raise ObsWebSocketError(f"Falha na ligação ao OBS: {exc}") from exc

    def _send(self, payload: dict[str, Any]) -> None:
        if not self.connected:
            raise ObsWebSocketError("A ligação OBS não está aberta.")
        self._socket.send(json.dumps(payload, separators=(",", ":")))

    def _receive(self) -> dict[str, Any]:
        if not self.connected:
            raise ObsWebSocketError("A ligação OBS não está aberta.")
        raw = self._socket.recv()
        if not isinstance(raw, str):
            raise ObsWebSocketError("OBS enviou uma mensagem que não é JSON textual.")
        try:
            message = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ObsWebSocketError("OBS enviou JSON inválido.") from exc
        if not isinstance(message, dict):
            raise ObsWebSocketError("Mensagem OBS inválida.")
        return message

    def request(
        self,
        request_type: str,
        request_data: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        if not self.connected:
            raise ObsWebSocketError("Liga primeiro ao OBS.")
        request_id = str(uuid.uuid4())
        wait_seconds = max(1.0, float(timeout or self.timeout))
        deadline = time.monotonic() + wait_seconds

        with self._request_lock:
            self._send({
                "op": 6,
                "d": {
                    "requestType": request_type,
                    "requestId": request_id,
                    "requestData": request_data or {},
                },
            })
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ObsWebSocketError(
                        f"Timeout à espera da resposta OBS: {request_type}."
                    )
                try:
                    self._socket.settimeout(remaining)
                    message = self._receive()
                except Exception as exc:
                    try:
                        import websocket
                        timeout_types = (websocket.WebSocketTimeoutException, TimeoutError)
                    except ImportError:
                        timeout_types = (TimeoutError,)
                    if isinstance(exc, timeout_types):
                        raise ObsWebSocketError(
                            f"Timeout à espera da resposta OBS: {request_type}."
                        ) from exc
                    raise

                if message.get("op") != 7:
                    # Events and other protocol messages are not request replies.
                    continue
                data = message.get("d", {})
                if not isinstance(data, dict) or data.get("requestId") != request_id:
                    continue

                status = data.get("requestStatus", {})
                if not isinstance(status, dict):
                    raise ObsWebSocketError("Resposta OBS sem requestStatus.")
                if status.get("result") is not True:
                    raise ObsRequestError(
                        request_type,
                        int(status.get("code", 0)),
                        str(status.get("comment", "")),
                    )
                response = data.get("responseData", {})
                if not isinstance(response, dict):
                    raise ObsWebSocketError("responseData OBS não é um objeto.")
                return response

    def get_version(self) -> dict[str, Any]:
        return self.request("GetVersion")

    def call_aitum_request(
        self,
        request_type: str,
        request_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Call a request exposed by the Aitum Vertical OBS plugin."""
        response = self.request(
            "CallVendorRequest",
            {
                "vendorName": "aitum-vertical-canvas",
                "requestType": request_type,
                "requestData": request_data or {},
            },
        )
        return parse_aitum_vendor_response(response, request_type)

    def get_aitum_version(self) -> str:
        response = self.call_aitum_request("version")
        version = response.get("version")
        if not isinstance(version, str) or not version.strip():
            raise ObsWebSocketError("Aitum não devolveu a versão do plugin.")
        return version.strip()

    def get_aitum_status(self, width: int, height: int) -> dict[str, Any]:
        """Return the state of one exact Aitum canvas."""
        request_data = build_aitum_canvas_request(width, height)
        return self.call_aitum_request("status", request_data)

    def save_aitum_backtrack(
        self,
        width: int,
        height: int,
        filename: str = "",
    ) -> dict[str, Any]:
        """Save Backtrack from one exact Aitum canvas."""
        request_data = build_aitum_canvas_request(width, height, filename)
        return self.call_aitum_request("save_backtrack", request_data)

    def start_aitum_backtrack(self, width: int, height: int) -> dict[str, Any]:
        """Start the Backtrack buffer of one exact Aitum Vertical canvas."""
        request_data = build_aitum_canvas_request(width, height)
        return self.call_aitum_request("start_backtrack", request_data)

    def stop_aitum_backtrack(self, width: int, height: int) -> dict[str, Any]:
        """Stop the Backtrack buffer of one exact Aitum Vertical canvas."""
        request_data = build_aitum_canvas_request(width, height)
        return self.call_aitum_request("stop_backtrack", request_data)

    def start_aitum_recording(self, width: int, height: int) -> dict[str, Any]:
        """Start the recording output of one exact Aitum Vertical canvas."""
        request_data = build_aitum_canvas_request(width, height)
        return self.call_aitum_request("start_recording", request_data)

    def stop_aitum_recording(self, width: int, height: int) -> dict[str, Any]:
        """Stop the recording output of one exact Aitum Vertical canvas."""
        request_data = build_aitum_canvas_request(width, height)
        return self.call_aitum_request("stop_recording", request_data)

    def get_record_directory(self) -> str:
        """Read the normal OBS profile recording directory as Aitum fallback."""
        response = self.request("GetRecordDirectory")
        directory = response.get("recordDirectory")
        if not isinstance(directory, str) or not directory.strip():
            raise ObsWebSocketError("OBS não devolveu a pasta de gravação do perfil.")
        return directory.strip()

    def get_inputs(self) -> list[dict[str, Any]]:
        response = self.request("GetInputList")
        inputs = response.get("inputs", [])
        if not isinstance(inputs, list):
            raise ObsWebSocketError("GetInputList não devolveu a lista de fontes.")
        return [item for item in inputs if isinstance(item, dict)]

    def get_source_screenshot(
        self,
        source_name: str,
        width: int = 1600,
        height: int = 900,
        quality: int = 80,
    ) -> bytes:
        response = self.request(
            "GetSourceScreenshot",
            {
                "sourceName": source_name,
                "imageFormat": "jpg",
                "imageWidth": int(width),
                "imageHeight": int(height),
                "imageCompressionQuality": int(quality),
            },
            timeout=max(self.timeout, 15.0),
        )
        image_data = response.get("imageData")
        if not isinstance(image_data, str):
            raise ObsWebSocketError("OBS não devolveu imageData.")
        encoded = image_data.split(",", 1)[-1]
        try:
            image_bytes = base64.b64decode(encoded, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise ObsWebSocketError("Imagem devolvida pelo OBS não é Base64 válida.") from exc
        if len(image_bytes) < 100:
            raise ObsWebSocketError("A imagem devolvida pelo OBS está vazia ou incompleta.")
        return image_bytes


    def get_media_input_status(self, input_name: str) -> dict[str, Any]:
        """Return the OBS Media Source playback position and state in milliseconds."""
        input_name = str(input_name or "").strip()
        if not input_name:
            raise ValueError("O nome da fonte Media Source não pode ficar vazio.")
        return self.request("GetMediaInputStatus", {"inputName": input_name})

    def get_replay_buffer_status(self) -> bool:
        response = self.request("GetReplayBufferStatus")
        return response.get("outputActive") is True

    def start_replay_buffer(self) -> None:
        self.request("StartReplayBuffer")

    def stop_replay_buffer(self) -> None:
        self.request("StopReplayBuffer")

    def save_replay_buffer(self) -> str | None:
        # SaveReplayBuffer has no response fields in OBS WebSocket v5.
        previous = self.request("GetLastReplayBufferReplay").get("savedReplayPath")
        self.request("SaveReplayBuffer", timeout=max(self.timeout, 15.0))
        deadline = time.monotonic() + 8.0
        latest: str | None = None
        while time.monotonic() < deadline:
            response = self.request("GetLastReplayBufferReplay")
            current = response.get("savedReplayPath")
            if isinstance(current, str) and current and current != previous:
                latest = current
                break
            time.sleep(0.25)
        if latest is not None:
            return latest
        response = self.request("GetLastReplayBufferReplay")
        path = response.get("savedReplayPath")
        return str(path) if path else None

    def close(self) -> None:
        socket = self._socket
        self._socket = None
        if socket is not None:
            try:
                socket.close()
            except Exception:
                pass

    def __enter__(self) -> "ObsWebSocket":
        self.connect()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
