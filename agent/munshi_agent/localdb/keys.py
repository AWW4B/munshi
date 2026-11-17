"""Keys for the shop's own database (product plan 04 section 3.1).

Three keys are involved:
  database key     32 random bytes. Opens the encrypted database file. Never stored in the clear.
  machine seal     The database key, protected by Windows DPAPI in machine scope (so the Munshi service account can open the
                   database at boot with nobody logged in, and a copied file or key file is useless on another PC). On systems
                   without DPAPI (development, CI) a 0600 key file is used and `protection` says so, so the UI can show
                   "lower protection".
  recovery key     Shown once at setup. It wraps a second copy of the database key (scrypt + AES-256-GCM). It is the ONLY way to
                   open a backup on a new PC. Munshi never sees it.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import sys
from pathlib import Path

ENTROPY = b"munshi.shop-db.v1"       # binds a sealed blob to this application, not just to the machine
_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"      # no 0/O/1/I/L/U: easy to read aloud and to copy from paper
RECOVERY_GROUPS, GROUP_LEN = 8, 4                 # 32 characters of a 30-symbol alphabet is about 157 bits


class KeyError_(RuntimeError):
    """Never carries key material."""


def new_database_key() -> bytes:
    return secrets.token_bytes(32)


def new_recovery_key() -> str:
    chars = "".join(secrets.choice(_ALPHABET) for _ in range(RECOVERY_GROUPS * GROUP_LEN))
    return "-".join(chars[i:i + GROUP_LEN] for i in range(0, len(chars), GROUP_LEN))


def normalise_recovery_key(text: str) -> str:
    cleaned = "".join(ch for ch in text.upper() if ch.isalnum())
    cleaned = cleaned.translate(str.maketrans({"O": "0", "I": "1", "L": "1", "U": "V"}))     # forgive common reading mistakes
    return cleaned


def _kek(recovery_key: str, salt: bytes) -> bytes:
    normal = normalise_recovery_key(recovery_key)
    if len(normal) != RECOVERY_GROUPS * GROUP_LEN:
        raise KeyError_("That recovery key has the wrong length.")
    return hashlib.scrypt(normal.encode(), salt=salt, n=2 ** 15, r=8, p=1, dklen=32, maxmem=64 * 1024 * 1024)


def _aesgcm():
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    return AESGCM


def wrap_with_recovery_key(database_key: bytes, recovery_key: str) -> dict:
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    blob = _aesgcm()(_kek(recovery_key, salt)).encrypt(nonce, database_key, b"munshi-recovery-v1")
    return {"v": 1, "salt": base64.b64encode(salt).decode(), "nonce": base64.b64encode(nonce).decode(), "blob": base64.b64encode(blob).decode()}


def unwrap_with_recovery_key(wrapped: dict, recovery_key: str) -> bytes:
    try:
        salt, nonce, blob = (base64.b64decode(wrapped[k]) for k in ("salt", "nonce", "blob"))
        return _aesgcm()(_kek(recovery_key, salt)).decrypt(nonce, blob, b"munshi-recovery-v1")
    except KeyError_:
        raise
    except Exception:  # noqa: BLE001
        raise KeyError_("That recovery key does not open this database.") from None


# ---------------------------------------------------------------- machine sealing
def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def blob(b: bytes):
        buffer = ctypes.create_string_buffer(b, len(b))
        return Blob(len(b), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    source, keep1 = blob(data)
    entropy, keep2 = blob(ENTROPY)
    out = Blob()
    flags = 0x4 | 0x1                                  # CRYPTPROTECT_LOCAL_MACHINE | CRYPTPROTECT_UI_FORBIDDEN
    function = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    args = (ctypes.byref(source), None, ctypes.byref(entropy), None, None, flags, ctypes.byref(out))
    if not function(*args):
        raise KeyError_("The operating system could not " + ("protect" if protect else "unlock") + " the key on this computer.")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)
        del keep1, keep2


def machine_protection() -> str:
    return "dpapi-machine" if sys.platform == "win32" else "file"


def seal(database_key: bytes, protection: str | None = None) -> dict:
    protection = protection or machine_protection()
    if protection == "dpapi-machine":
        return {"v": 1, "protection": protection, "blob": base64.b64encode(_dpapi(database_key, True)).decode()}
    return {"v": 1, "protection": "file", "blob": base64.b64encode(database_key).decode()}     # protected only by the file's permissions


def unseal(sealed: dict) -> bytes:
    raw = base64.b64decode(sealed["blob"])
    if sealed["protection"] == "dpapi-machine":
        if sys.platform != "win32":
            raise KeyError_("This key was sealed on Windows and cannot be opened here. Restore with the recovery key.")
        return _dpapi(raw, False)
    return raw


class KeyFile:
    """keys.json next to the database: the machine-sealed key and the recovery-wrapped key. Neither alone reveals the database key
    to anyone without this machine or the recovery key."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def exists(self) -> bool:
        return self.path.exists()

    def create(self) -> tuple[bytes, str]:
        """Returns (database key, recovery key). The recovery key is shown to the owner once and not stored."""
        key, recovery = new_database_key(), new_recovery_key()
        self.write(sealed=seal(key), recovery=wrap_with_recovery_key(key, recovery))
        return key, recovery

    def write(self, sealed: dict, recovery: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"sealed": sealed, "recovery": recovery}), encoding="utf-8")
        try:
            tmp.chmod(0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)

    def read(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def database_key(self) -> bytes:
        return unseal(self.read()["sealed"])

    def protection(self) -> str:
        return self.read()["sealed"]["protection"]

    def reseal_from_recovery(self, recovery_key: str) -> bytes:
        """New PC after a restore: open with the recovery key, then protect the key for this machine."""
        data = self.read()
        key = unwrap_with_recovery_key(data["recovery"], recovery_key)
        self.write(sealed=seal(key), recovery=data["recovery"])
        return key
