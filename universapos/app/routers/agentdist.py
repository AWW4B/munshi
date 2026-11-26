"""Distribution of the standalone UniversaPOS AI Agent (the ``pos-agent`` app).

An AI-only customer signs up at ``/agent/signup`` - but the assistant has to run
on *their* computer, next to *their* database, not in this browser. These
endpoints are that path:

* ``GET /install/agent.sh``  - one-line installer source for Linux / macOS
* ``GET /install/agent.ps1`` - one-line installer source for Windows
* ``GET /api/agent/package`` - the agent as a ZIP (bearer token required)
* ``GET /api/agent/package/{file}`` - a single agent file (bearer token required)

The two installer sources are public on purpose: they contain no secrets, and
they prompt the customer for the username/password of their own AI-only account.
The package itself is behind the same ``ua_...`` bearer token that the agent uses
for its AI calls (``.agents._auth_agent``), so only an active agent account can
download the product code.

The files live in the sibling ``pos-agent`` folder; ``POS_AGENT_DIR`` overrides
that for deployments which ship the agent somewhere else.
"""
from __future__ import annotations

import io
import os
import re
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from .agents import _auth_agent

router = APIRouter(tags=["agent-dist"])

AGENT_FILES = (
    "agent.py",
    "rag.py",
    "index.html",
    "requirements.txt",
    "run.sh",
    "run.bat",
    "README.md",
    "install-agent.sh",
    "install-agent.ps1",
)

# Origin characters that are inert inside the shell/string contexts we print
# them in. Request headers are attacker-controlled, so anything else is a 500
# rather than a silently mangled command.
_ORIGIN_RE = re.compile(r"^[A-Za-z0-9.\-:\[\]/_]+$")


def agent_dir() -> Path:
    """Folder that holds the agent source (``pos-agent`` by default)."""
    override = (os.getenv("POS_AGENT_DIR") or "").strip()
    if override:
        return Path(override).expanduser()
    # .../<repo>/universapos/app/routers/agentdist.py -> .../<repo>/pos-agent
    return Path(__file__).resolve().parents[3] / "pos-agent"


def _require_agent_dir() -> Path:
    directory = agent_dir()
    missing = [name for name in AGENT_FILES if not (directory / name).is_file()]
    if missing:
        raise HTTPException(
            503,
            "The AI Agent package is not available on this server. Set "
            "POS_AGENT_DIR to the pos-agent folder (missing: "
            + ", ".join(missing) + ").",
        )
    return directory


def platform_base_url(request: Request) -> str:
    """Public origin of this platform, used to build install commands."""
    configured = (os.getenv("PUBLIC_BASE_URL") or "").strip()
    raw = configured or str(request.base_url)
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise HTTPException(500, "PUBLIC_BASE_URL must be an absolute HTTP(S) URL")
    origin = f"{parts.scheme}://{parts.netloc}".rstrip("/")
    if not _ORIGIN_RE.fullmatch(origin):
        raise HTTPException(500, "PUBLIC_BASE_URL contains invalid characters")
    return origin


def _installer(name: str, media_type: str, request: Request) -> Response:
    directory = _require_agent_dir()
    template = (directory / name).read_text(encoding="utf-8")
    body = template.replace("__PLATFORM_URL__", platform_base_url(request))
    return Response(
        content=body,
        media_type=media_type,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'inline; filename="{name}"',
        },
    )


@router.get("/install/agent.sh", include_in_schema=False)
def install_sh(request: Request):
    """``curl -fsSL <platform>/install/agent.sh | bash``"""
    return _installer("install-agent.sh", "text/x-shellscript", request)


@router.get("/install/agent.ps1", include_in_schema=False)
def install_ps1(request: Request):
    """``irm <platform>/install/agent.ps1 | iex``"""
    return _installer("install-agent.ps1", "text/plain", request)


@router.get("/api/agent/package")
def package_zip(agent: dict = Depends(_auth_agent)):
    """The whole agent app as a ZIP (for the manual "copy the folder" route)."""
    directory = _require_agent_dir()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in AGENT_FILES:
            archive.write(directory / name, arcname=f"pos-agent/{name}")
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="pos-agent.zip"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/api/agent/package/{name}")
def package_file(name: str, agent: dict = Depends(_auth_agent)):
    """One agent file, used by the installers (and for updates)."""
    if name not in AGENT_FILES:
        raise HTTPException(404, "File not found")
    directory = _require_agent_dir()
    return Response(
        content=(directory / name).read_text(encoding="utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={"Cache-Control": "no-store",
                 "X-Content-Type-Options": "nosniff"},
    )
