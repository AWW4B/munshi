"""Agent configuration and secret storage.

config.json holds non-secret settings. The agent token is stored separately and,
on Windows, encrypted with DPAPI in machine scope, so a copied file is useless on
another PC. On other platforms (development, CI) it is a 0600 file.
"""

from __future__ import annotations

import base64
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path


def default_home() -> Path:
    base = os.environ.get("PROGRAMDATA") if sys.platform == "win32" else None
    return Path(os.environ.get("MUNSHI_AGENT_HOME") or (Path(base) / "Munshi" / "Agent" if base else Path.home() / ".munshi-agent"))


@dataclass
class AgentConfig:
    cloud_url: str
    agent_id: str
    db_path: str
    query_timeout_s: float = 5.0
    adapter_path: str | None = None

    @property
    def ws_url(self) -> str:
        return self.cloud_url.replace("https://", "wss://", 1).replace("http://", "ws://", 1).rstrip("/") + "/agent/ws"


class ConfigStore:
    def __init__(self, home: Path | None = None):
        self.home = home or default_home()
        self.config_path = self.home / "config.json"
        self.token_path = self.home / "agent.token"

    def load(self) -> AgentConfig:
        return AgentConfig(**json.loads(self.config_path.read_text(encoding="utf-8")))

    def save(self, config: AgentConfig) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        atomic_write(self.config_path, json.dumps(asdict(config), indent=2).encode())

    def load_token(self) -> str:
        return _unprotect(self.token_path.read_bytes()).decode()

    def save_token(self, token: str) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        atomic_write(self.token_path, _protect(token.encode()))
        if sys.platform != "win32":
            os.chmod(self.token_path, 0o600)


def atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _CRYPTPROTECT_UI_FORBIDDEN = 0x1
    _CRYPTPROTECT_LOCAL_MACHINE = 0x4

    def _dpapi(data: bytes, encrypt: bool) -> bytes:
        crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
        buffer = ctypes.create_string_buffer(data, len(data))
        blob_in, blob_out = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), _Blob()
        flags = _CRYPTPROTECT_UI_FORBIDDEN | _CRYPTPROTECT_LOCAL_MACHINE
        fn = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
        if not fn(ctypes.byref(blob_in), None, None, None, None, flags, ctypes.byref(blob_out)):
            raise OSError("DPAPI operation failed")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            kernel32.LocalFree(blob_out.pbData)

    def _protect(data: bytes) -> bytes:
        return b"dpapi:" + base64.b64encode(_dpapi(data, True))

    def _unprotect(data: bytes) -> bytes:
        if not data.startswith(b"dpapi:"):
            raise OSError("Agent token is not DPAPI-protected; re-enroll the agent.")
        return _dpapi(base64.b64decode(data[6:]), False)

else:

    def _protect(data: bytes) -> bytes:
        return b"plain:" + data

    def _unprotect(data: bytes) -> bytes:
        return data.removeprefix(b"plain:")
