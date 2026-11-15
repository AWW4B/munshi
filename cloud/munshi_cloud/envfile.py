"""Small .env loader for local deployments.

The cloud service is configured from environment variables. In development it is
convenient to keep those variables in a git-ignored .env file next to the repo.
This loader intentionally supports only the simple KEY=VALUE form used by
.env.example and never overwrites variables already set by the host.
"""

from __future__ import annotations

import os
import shlex
from pathlib import Path


def load_env_file(path: str | os.PathLike[str] = ".env") -> None:
    file = Path(path)
    if not file.exists():
        return
    for raw in file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key or key in os.environ:
            continue
        os.environ[key] = _clean_value(value)


def _clean_value(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    try:
        parts = shlex.split(value, comments=True, posix=True)
    except ValueError:
        return value
    return parts[0] if parts else ""
