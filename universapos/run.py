#!/usr/bin/env python3
"""Run UniversaPOS:  python run.py  (then open http://127.0.0.1:8600)"""
import os
from pathlib import Path

import uvicorn


def _load_env_file(path: Path) -> None:
    """Minimal .env loader so secrets (e.g. OPENAI_API_KEY) live in `.env`,
    not in shell history. Existing environment variables always win.
    """
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("'\"")
        if key and key not in os.environ:
            os.environ[key] = value


_load_env_file(Path(__file__).resolve().parent / ".env")

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=8600, log_level="info")

