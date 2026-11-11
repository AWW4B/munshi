"""Staged agent updates with automatic rollback.

An update is a zip holding the munshi_agent and munshi_protocol packages. It is
downloaded, checked against the SHA-256 the cloud announced, unpacked into
versions/<version>/, and marked pending. On the next start the service loads the
pending version; once that version authenticates with the cloud it is confirmed.
If it fails to confirm twice in a row, the service falls back to the previous version.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import zipfile
from pathlib import Path

from munshi_protocol import parse_version as _parse_version

from .config import atomic_write

MAX_PACKAGE_BYTES = 50 * 1024 * 1024
MAX_UNCONFIRMED_STARTS = 2


class UpdateError(Exception):
    pass


def parse_version(text: str) -> tuple[int, ...]:
    try:
        return _parse_version(text)
    except ValueError as exc:
        raise UpdateError(str(exc)) from exc


def install_package(home: Path, version: str, package: bytes, expected_sha256: str, current_version: str) -> Path:
    if parse_version(version) <= parse_version(current_version):
        raise UpdateError("Refusing to install an older or equal version.")
    if len(package) > MAX_PACKAGE_BYTES:
        raise UpdateError("Update package is too large.")
    if hashlib.sha256(package).hexdigest() != expected_sha256.lower():
        raise UpdateError("Update package checksum mismatch.")

    target = home / "versions" / version
    staging = target.with_name(version + ".staging")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        for member in archive.namelist():
            resolved = (staging / member).resolve()
            if staging.resolve() not in resolved.parents and resolved != staging.resolve():
                raise UpdateError("Update package contains an unsafe path.")
        archive.extractall(staging)
    if not (staging / "munshi_agent" / "__init__.py").exists():
        raise UpdateError("Update package does not contain munshi_agent.")
    shutil.rmtree(target, ignore_errors=True)
    os.replace(staging, target)

    state = _read_state(home)
    _write_state(home, {"version": version, "previous": state.get("version"), "pending": True, "unconfirmed_starts": 0})
    return target


def select_code_path(home: Path) -> Path | None:
    """Called once per service start. Returns the directory to import the agent from, or None for the base install."""
    state = _read_state(home)
    if not state.get("version"):
        return None
    if state.get("pending"):
        state["unconfirmed_starts"] = state.get("unconfirmed_starts", 0) + 1
        if state["unconfirmed_starts"] > MAX_UNCONFIRMED_STARTS:
            state = {"version": state.get("previous"), "previous": None, "pending": False, "unconfirmed_starts": 0, "rolled_back_from": state["version"]}
        _write_state(home, state)
    version = state.get("version")
    path = home / "versions" / version if version else None
    return path if path and path.exists() else None


def confirm_running_version(home: Path) -> None:
    state = _read_state(home)
    if state.get("pending"):
        state.update(pending=False, unconfirmed_starts=0)
        _write_state(home, state)


def _read_state(home: Path) -> dict:
    path = home / "current.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_state(home: Path, state: dict) -> None:
    home.mkdir(parents=True, exist_ok=True)
    atomic_write(home / "current.json", json.dumps(state).encode())
