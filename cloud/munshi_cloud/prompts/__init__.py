"""Prompts are versioned artifacts: plain text files, loaded here, hashed into PROMPT_VERSION.

The version is stored with every request in the request log, so a change in behaviour can be traced to the prompt
that produced it.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

_DIR = Path(__file__).parent


def load(name: str) -> str:
    return (_DIR / f"{name}.txt").read_text(encoding="utf-8")


def version() -> str:
    digest = hashlib.sha256()
    for path in sorted(_DIR.glob("*.txt")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


PROMPT_VERSION = version()
