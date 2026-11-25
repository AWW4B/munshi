"""Authenticated central gateway and monitoring server for local POS agents.

Agent identity is derived only from the configured bearer secret.  Client supplied
IDs/timestamps are never trusted for monitoring or audit attribution.
"""
from __future__ import annotations

import hmac
import html
import json
import os
import shlex
import threading
import time
from collections import deque
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from openai import OpenAI
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
app = FastAPI(title="POS Central Cloud Server")


def _configured_secrets() -> dict[str, str]:
    """AGENT_SECRETS may be a JSON object or a file containing that object."""
    raw = os.getenv("AGENT_SECRETS", "").strip()
    secrets_file = os.getenv("AGENT_SECRETS_FILE", "").strip()
    if secrets_file and not raw:
        try:
            raw = Path(secrets_file).read_text(encoding="utf-8")
        except OSError as exc:
            raise RuntimeError(f"Cannot read AGENT_SECRETS_FILE: {exc}") from exc
    if raw:
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("AGENT_SECRETS must be a JSON object of {agent_id: secret}") from exc
        if not isinstance(value, dict) or not all(
            isinstance(k, str) and k and isinstance(v, str) and len(v) >= 16
            for k, v in value.items()
        ):
            raise RuntimeError("Each agent ID needs a non-empty secret of at least 16 characters")
        return value
    secret = os.getenv("AGENT_SECRET", "")
    agent_id = os.getenv("AGENT_ID") or os.getenv("AGENT_TOKEN") or "default"
    return {agent_id: secret} if len(secret) >= 16 else {}


AGENT_SECRETS = _configured_secrets()
AGENT_LOGS: deque[dict] = deque(maxlen=1000)
CONNECTED_AGENTS: dict[str, dict] = {}
_STATE_LOCK = threading.Lock()
_RATE_LOCK = threading.Lock()
_RATE_EVENTS: dict[str, deque[float]] = {}
OFFLINE_AFTER_S = float(os.getenv("AGENT_OFFLINE_SECONDS", "60"))
CHAT_RATE_LIMIT = int(os.getenv("AGENT_CHAT_RATE_LIMIT", "30"))
CHAT_RATE_WINDOW_S = float(os.getenv("AGENT_CHAT_RATE_WINDOW", "60"))
ALLOWED_MODELS = {
    m.strip() for m in os.getenv("ALLOWED_CHAT_MODELS", "gpt-4o-mini").split(",") if m.strip()
}
MAX_MESSAGE_CHARS = int(os.getenv("MAX_MESSAGE_CHARS", "16000"))
MAX_TOTAL_MESSAGE_CHARS = int(os.getenv("MAX_TOTAL_MESSAGE_CHARS", "50000"))


class AgentLog(BaseModel):
    # agent_token remains accepted for old agents but is deliberately ignored.
    agent_token: str | None = None
    level: Literal["debug", "info", "warning", "error"] = "info"
    message: str = Field(min_length=1, max_length=4000)
    timestamp: float | None = None
    database: str | None = Field(default=None, max_length=500)
    steps: dict | None = None


class Heartbeat(BaseModel):
    database: str | None = Field(default=None, max_length=500)
    steps: dict | None = None


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class ChatRequest(BaseModel):
    model: str = Field(default="gpt-4o-mini", max_length=100)
    messages: list[ChatMessage] = Field(min_length=1, max_length=32)
    json_mode: bool = False
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


def authenticate_agent(authorization: str | None) -> str:
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not supplied:
        raise HTTPException(401, "Valid agent bearer credentials required")
    for agent_id, expected in AGENT_SECRETS.items():
        if hmac.compare_digest(supplied, expected):
            return agent_id
    raise HTTPException(401, "Valid agent bearer credentials required")


def _check_rate_limit(agent_id: str) -> None:
    now = time.monotonic()
    with _RATE_LOCK:
        events = _RATE_EVENTS.setdefault(agent_id, deque())
        while events and events[0] <= now - CHAT_RATE_WINDOW_S:
            events.popleft()
        if len(events) >= CHAT_RATE_LIMIT:
            raise HTTPException(429, "Agent chat rate limit exceeded")
        events.append(now)


def _touch_agent(agent_id: str, database: str | None, steps: dict | None) -> None:
    with _STATE_LOCK:
        previous = CONNECTED_AGENTS.get(agent_id, {})
        CONNECTED_AGENTS[agent_id] = {
            "last_seen": time.time(),  # server receive time, never client time
            "db": database if database is not None else previous.get("db"),
            "steps": steps if steps is not None else previous.get("steps"),
        }


def _public_base_url(request: Request) -> str:
    """Prefer the configured external URL, avoiding Host-header installer poisoning."""
    value = (os.getenv("PUBLIC_BASE_URL") or str(request.base_url)).rstrip("/")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(500, "PUBLIC_BASE_URL must be an absolute HTTP(S) URL")
    if any(c in value for c in "\r\n\"'<>`\\"):
        raise HTTPException(500, "PUBLIC_BASE_URL contains invalid characters")
    return value


def _script_response(text: str, media_type: str = "text/plain") -> Response:
    return Response(content=text, media_type=media_type, headers={
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    })


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    host_url = html.escape(_public_base_url(request), quote=True)
    now = time.time()
    with _STATE_LOCK:
        agents = dict(CONNECTED_AGENTS)
        logs = list(AGENT_LOGS)[-50:]
    agent_rows = "".join(
        "<tr><td><b>{}</b></td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
            html.escape(agent_id), html.escape(str(v.get("db") or "scanning...")),
            html.escape(time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(v.get("last_seen", 0)))),
            "<span style='color:#3fb950'>Online</span>"
            if now - v.get("last_seen", 0) <= OFFLINE_AFTER_S
            else "<span style='color:#f85149'>Offline</span>",
        ) for agent_id, v in sorted(agents.items())
    ) or "<tr><td colspan='4' style='color:#888'>No authenticated agents connected yet.</td></tr>"
    log_rows = "".join(
        "<tr><td style='white-space:nowrap;color:#888'>{}</td><td><b>{}</b></td><td>[{}] {}</td></tr>".format(
            html.escape(time.strftime("%H:%M:%S", time.localtime(l["timestamp"]))),
            html.escape(l["agent_id"]), html.escape(l["level"].upper()), html.escape(l["message"]),
        ) for l in reversed(logs)
    ) or "<tr><td colspan='3' style='color:#888'>No logs received yet.</td></tr>"

    content = f"""<!doctype html><html><head><meta charset="utf-8"><title>POS Central Dashboard</title>
<style>body{{font-family:system-ui,sans-serif;margin:0;padding:24px;background:#0d1117;color:#c9d1d9}}h1,h2{{color:#58a6ff}}.card{{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:16px;margin-bottom:20px}}table{{width:100%;border-collapse:collapse;font-size:14px}}th,td{{border-bottom:1px solid #21262d;padding:8px;text-align:left}}.install-box{{background:#0d1117;padding:12px;border:1px solid #30363d;font-family:monospace;overflow-wrap:anywhere}}a{{color:#79c0ff}}</style></head><body>
<h1>POS Central Cloud Platform</h1><p>Authenticated LLM gateway and agent monitoring.</p>
<div class="card"><h2>Install on a client POS machine</h2>
<p>Provision a unique secret (at least 16 characters) in the server's AGENT_SECRETS map, then supply it to the installer. Do not reuse secrets between stores.</p>
<h3>macOS / Linux</h3><div class="install-box">curl -sSL {host_url}/install.sh | AGENT_TOKEN='store-id' AGENT_SECRET='per-agent-secret' bash</div>
<h3>Windows PowerShell</h3><div class="install-box">$env:AGENT_TOKEN='store-id'; $env:AGENT_SECRET='per-agent-secret'; irm {host_url}/install.ps1 | iex</div>
<p><a href="{host_url}/install.sh">install.sh</a> · <a href="{host_url}/install.ps1">install.ps1</a> · <a href="{host_url}/connect-pos.bat">connect-pos.bat</a></p></div>
<div class="card"><h2>Connected POS Agents ({len(agents)})</h2><table><tr><th>Agent / Store</th><th>Database</th><th>Last Heartbeat</th><th>Status</th></tr>{agent_rows}</table></div>
<div class="card"><h2>Central Audit Logs ({len(logs)})</h2><table><tr><th>Time</th><th>Store</th><th>Activity</th></tr>{log_rows}</table></div>
</body></html>"""
    return HTMLResponse(content, headers={
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    })


@app.post("/api/agent/logs")
def receive_logs(log: AgentLog, authorization: str | None = Header(None)):
    agent_id = authenticate_agent(authorization)
    _touch_agent(agent_id, log.database, log.steps)
    record = log.model_dump(exclude={"agent_token"})
    record.update(agent_id=agent_id, timestamp=time.time())
    with _STATE_LOCK:
        AGENT_LOGS.append(record)
    return {"status": "ok"}


@app.post("/api/agent/heartbeat")
def heartbeat(beat: Heartbeat, authorization: str | None = Header(None)):
    agent_id = authenticate_agent(authorization)
    _touch_agent(agent_id, beat.database, beat.steps)
    return {"status": "ok", "server_time": time.time()}


@app.post("/api/agent/chat")
def proxy_chat(req: ChatRequest, authorization: str | None = Header(None)):
    agent_id = authenticate_agent(authorization)
    _check_rate_limit(agent_id)
    if req.model not in ALLOWED_MODELS:
        raise HTTPException(400, "Model is not allowed")
    if sum(len(m.content) for m in req.messages) > MAX_TOTAL_MESSAGE_CHARS:
        raise HTTPException(413, "Total message size exceeded")
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(503, "Central LLM API key is not configured")
    kw = {
        "model": req.model,
        "messages": [m.model_dump() for m in req.messages],
        "temperature": req.temperature,
    }
    if req.json_mode:
        kw["response_format"] = {"type": "json_object"}
    try:
        res = OpenAI(api_key=key).chat.completions.create(**kw)
        return {"content": res.choices[0].message.content}
    except Exception as exc:  # noqa: BLE001 - provider details stay server-side
        print(f"Central LLM inference failed for {agent_id}: {exc}")
        raise HTTPException(502, "Central LLM inference failed") from exc


@app.get("/install.sh")
def serve_install_script(request: Request):
    text = (BASE_DIR / "install.sh").read_text(encoding="utf-8")
    text = text.replace('SERVER_URL="${SERVER_URL:-}"', f"SERVER_URL={shlex.quote(_public_base_url(request))}", 1)
    return _script_response(text)


@app.get("/install.ps1")
def serve_install_ps1_script(request: Request):
    text = (BASE_DIR / "install.ps1").read_text(encoding="utf-8")
    quoted = _public_base_url(request).replace("'", "''")
    text = text.replace("$ServerUrl = $env:SERVER_URL", f"$ServerUrl = '{quoted}'", 1)
    return _script_response(text)


@app.get("/install.bat")
@app.get("/connect-pos.bat")
def serve_connect_bat(request: Request):
    url = _public_base_url(request)
    content = f"""@echo off
setlocal
if "%AGENT_SECRET%"=="" (
  echo Set AGENT_SECRET and AGENT_TOKEN before running this installer.
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$env:SERVER_URL='{url}'; $script=(New-Object Net.WebClient).DownloadString('{url}/install.ps1'); Invoke-Expression $script"
if %errorlevel% neq 0 pause
"""
    return _script_response(content, "application/x-bat")


@app.get("/download/{file_name}")
def download_file(file_name: str):
    valid = {"agent.py", "rag.py", "index.html", "requirements.txt", "run.sh", "run.bat",
             "install.sh", "install.ps1", "install.bat", "connect-pos.bat"}
    if file_name not in valid:
        raise HTTPException(404, "File not found")
    return _script_response((BASE_DIR / file_name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    if not AGENT_SECRETS:
        raise RuntimeError("Configure AGENT_SECRETS (or AGENT_ID and AGENT_SECRET) before starting")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host=os.getenv("HOST", "0.0.0.0"), port=port)
