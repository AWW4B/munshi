"""The POS agent inside the shop server: its link to the Munshi cloud, and the routes the desktop app uses to set it up.

The link. The shop computer holds no API key. To reach the model it holds an agent token, obtained once by trading a
one-time code (an owner asks the cloud for one at /api/shop/agent-code, and the desktop app does this for them) at the
cloud's /api/agent/enroll. The token is kept in <shop folder>/cloud_link.json and put into this process's environment
for the munshi-cloud model provider (llm.py), which then sends every model call -- the agent's and the assistant's --
through the cloud's AI proxy.

The routes (desktop only: the shop's Wi-Fi listener does not serve them):

    GET  /api/pos/status            what is connected, which screens work, what needs review
    GET  /api/pos/candidates        POS files found on this computer (table names only are read)
    POST /api/pos/source            {"kind": "shop" | "file", "path": ...}  use this database
    GET  /api/pos/mapping           the mapping review screen's data
    POST /api/pos/mapping           {"edits": {...}}  the owner confirms or corrects the mapping
    POST /api/pos/tables            {"tables": [...]}  which tables free-text questions may read
    POST /api/pos/glossary          {"text": ...}  the shop's own business definitions
    POST /api/pos/feedback          {"question", "sql"}  a thumbs-up: remember this as a verified example
    GET  /api/pos/link              whether this computer is linked to a Munshi account
    POST /api/pos/link              {"code", "cloud_url"?}  link it
    DELETE /api/pos/link            unlink it

Questions themselves go through /api/ask like every other question, so the paired phones get answers too.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path
from urllib.parse import urlparse

import aiohttp
from aiohttp import web

from munshi_agent.pos.agent import AgentError, AgentUnavailable, PosAgent

from ..incidents import INCIDENTS
from ..api import CLOUD_AUTH, POS, STORE, USER, _error, _json_body, requires

log = logging.getLogger("munshi.hub.pos")

DEFAULT_CLOUD_URL = "https://munshi-api-fast.duckdns.org"
OFFICIAL_HOST = urlparse(DEFAULT_CLOUD_URL).hostname
ENV_KEYS = ("MUNSHI_CLOUD_URL", "MUNSHI_CLOUD_AGENT_ID", "MUNSHI_CLOUD_AGENT_TOKEN")
OWNER_ROLES = ("owner",)
READER_ROLES = ("owner", "accountant", "salesman", "viewer")


class CloudLink:
    """This shop computer's identity with the Munshi cloud."""

    def __init__(self, directory: Path):
        self.path = Path(directory) / "cloud_link.json"
        self.data: dict = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except ValueError:
                self.data = {}
        self._export()

    @property
    def linked(self) -> bool:
        return bool(self.data.get("agent_id") and self.data.get("token"))

    def _export(self) -> None:
        """The model provider reads these at call time. Only this process sees them; nothing is written to disk but the file."""
        if self.linked:
            os.environ["MUNSHI_CLOUD_URL"] = self.data["cloud_url"]
            os.environ["MUNSHI_CLOUD_AGENT_ID"] = self.data["agent_id"]
            os.environ["MUNSHI_CLOUD_AGENT_TOKEN"] = self.data["token"]
        else:
            for key in ENV_KEYS:
                os.environ.pop(key, None)

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(self.path)
        self._export()

    async def enroll(self, code: str, cloud_url: str | None = None, session_factory=aiohttp.ClientSession) -> dict:
        base = (cloud_url or self.data.get("cloud_url") or os.environ.get("MUNSHI_CLOUD_URL") or DEFAULT_CLOUD_URL).rstrip("/")
        if not (base.startswith("https://") or base.startswith("http://127.0.0.1") or base.startswith("http://localhost")):
            raise AgentError("bad_link", "The Munshi address must start with https://.")
        from munshi_agent import __version__

        async with session_factory(timeout=aiohttp.ClientTimeout(total=20)) as session:
            async with session.post(base + "/api/agent/enroll", json={"code": code.strip(), "agent_version": __version__}) as resp:
                body = await resp.json(content_type=None)
                if resp.status != 200:
                    raise AgentError("bad_code", (body or {}).get("error") or "That code did not work. Ask for a new one.")
        self.data = {"cloud_url": base, "agent_id": body["agent_id"], "token": body["token"], "shop_name": body.get("shop_name"),
                     "linked_at": time.time()}
        self._save()
        return self.status()

    def unlink(self) -> None:
        self.data = {}
        self.path.unlink(missing_ok=True)
        self._export()

    def status(self) -> dict:
        return {"linked": self.linked, "cloud_url": self.data.get("cloud_url"), "shop_name": self.data.get("shop_name"),
                "linked_at": self.data.get("linked_at")}

    async def report(self, level: str, message: str, event: str | None = None, session_factory=aiohttp.ClientSession) -> None:
        """One activity line to the cloud's agent log. Best effort: a shop computer offline is not an error."""
        if not self.linked:
            return
        from munshi_agent import __version__

        headers = {"Authorization": f"Bearer {self.data['token']}", "X-Munshi-Agent": self.data["agent_id"],
                   "X-Munshi-Agent-Version": __version__}
        try:
            async with session_factory(timeout=aiohttp.ClientTimeout(total=10)) as session:
                async with session.post(self.data["cloud_url"] + "/api/agent/logs", headers=headers,
                                        json={"level": level, "message": message[:500], "event": event}):
                    pass
        except (aiohttp.ClientError, asyncio.TimeoutError):
            log.debug("could not report to the cloud", exc_info=True)


LINK = web.AppKey("cloud_link", CloudLink)


def make_chat(app: web.Application):
    """The agent's model calls, made on the event loop through the munshi-cloud provider, from the agent's worker thread."""
    loop = asyncio.get_event_loop()

    def chat(*, messages, json_mode=False, temperature=0, json_schema=None, schema_name="reply"):
        from ..aiconfig import ModelConfig
        from ..llm import LLMClient

        client = LLMClient(ModelConfig(provider="munshi-cloud", model="munshi-cloud", max_output_tokens=1500, timeout_s=60), "agent")
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        rest = [m for m in messages if m["role"] != "system"]
        coroutine = client.complete(rest, system=system, json_schema=json_schema, schema_name=schema_name, temperature=temperature)
        return asyncio.run_coroutine_threadsafe(coroutine, loop).result(timeout=120).text

    return chat


def install(app: web.Application, directory: Path, shop_reader) -> PosAgent:
    """Give the shop server its POS agent and the cloud link. Called from hub/server.install."""
    link = CloudLink(directory)
    app[LINK] = link
    agent = PosAgent(Path(directory) / "pos_agent", shop_reader=shop_reader)
    app[POS].agent = agent

    async def bind_chat(app_: web.Application) -> None:
        agent.chat = make_chat(app_)                  # needs the running loop, so it is bound at start-up
    app.on_startup.append(bind_chat)
    add_routes(app)
    return agent


# ---------------------------------------------------------------------------- routes
def _agent(request: web.Request) -> PosAgent:
    agent = request.app[POS].agent
    if agent is None:
        raise web.HTTPServiceUnavailable(text=json.dumps({"error": "The POS agent is not running."}), content_type="application/json")
    return agent


async def _run(fn, *args):
    try:
        return web.json_response(await asyncio.to_thread(fn, *args))
    except AgentUnavailable:
        return _error(409, "Choose the shop's database first.")
    except AgentError as exc:
        return web.json_response({"error": exc.message, "code": exc.code}, status=400)


@requires(*READER_ROLES)
async def status(request: web.Request) -> web.Response:
    agent = _agent(request)
    out = await asyncio.to_thread(agent.status)
    return web.json_response({**out, "link": request.app[LINK].status()})


@requires(*OWNER_ROLES)
async def candidates(request: web.Request) -> web.Response:
    return await _run(_agent(request).candidates)


@requires(*OWNER_ROLES)
async def source(request: web.Request) -> web.Response:
    body = await _json_body(request)
    response = await _run(_agent(request).use, str(body.get("kind", "")), body.get("path"))
    if response.status == 200:
        _audit(request, "pos.source", {"kind": body.get("kind")})
        await request.app[LINK].report("info", f"Connected a {body.get('kind')} database.", "source")
    return response


@requires(*OWNER_ROLES)
async def mapping(request: web.Request) -> web.Response:
    agent = _agent(request)
    if request.method == "GET":
        return await _run(agent.refresh)
    body = await _json_body(request)
    edits = body.get("edits") if isinstance(body.get("edits"), dict) else {}
    response = await _run(agent.confirm_mapping, edits)
    if response.status == 200:
        _audit(request, "pos.mapping_confirmed", {"concepts": sorted(edits)})
    return response


@requires(*OWNER_ROLES)
async def tables(request: web.Request) -> web.Response:
    body = await _json_body(request)
    chosen = body.get("tables") if isinstance(body.get("tables"), list) else []
    return await _run(_agent(request).allow_tables, [str(t) for t in chosen][:200])


@requires(*OWNER_ROLES)
async def glossary(request: web.Request) -> web.Response:
    body = await _json_body(request)
    agent = _agent(request)

    def save() -> dict:
        agent.set_glossary(str(body.get("text") or ""))
        return {"ok": True}

    return await _run(save)


@requires(*READER_ROLES)
async def feedback(request: web.Request) -> web.Response:
    body = await _json_body(request)
    question, sql = str(body.get("question") or "")[:500], str(body.get("sql") or "")[:4000]
    try:
        await asyncio.to_thread(_agent(request).feedback, question, sql)
    except Exception as exc:  # noqa: BLE001 - a refused example is a 400, never a crash
        return _error(400, str(exc)[:200])
    return web.json_response({"ok": True})


@requires(*OWNER_ROLES)
async def link(request: web.Request) -> web.Response:
    cloud_link = request.app[LINK]
    if request.method == "GET":
        return web.json_response(cloud_link.status())
    if request.method == "DELETE":
        cloud_link.unlink()
        _audit(request, "pos.unlinked", {})
        return web.json_response(cloud_link.status())
    body = await _json_body(request)
    code = str(body.get("code") or "")[:32]
    if not code:
        return _error(400, "Enter the code from your Munshi account.")
    try:
        out = await cloud_link.enroll(code, body.get("cloud_url") if isinstance(body.get("cloud_url"), str) else None)
    except AgentError as exc:
        return web.json_response({"error": exc.message, "code": exc.code}, status=400)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return _error(503, "Munshi could not be reached. Check the internet connection and try again.")
    _audit(request, "pos.linked", {"cloud_url": out["cloud_url"]})
    return web.json_response(out)


async def check_server(base_url: str, linked_url: str | None = None, session_factory=aiohttp.ClientSession) -> dict:
    """Is this computer talking to the real Munshi server? Green only when all of these hold: the address it uses (for sign-in, and for the
    AI link when there is one) is the official https address; the server answers over a verified TLS connection (aiohttp checks the certificate
    for that name); and its /healthz says it is up. Anything else (a test server, a typo, a proxy, no internet) is not connected."""
    host = urlparse(base_url).hostname or ""
    for url in (base_url, linked_url):
        if url and not (url.startswith("https://") and urlparse(url).hostname == OFFICIAL_HOST):
            return {"connected": False, "host": urlparse(url).hostname or "", "reason": "not_official"}
    try:
        async with session_factory(timeout=aiohttp.ClientTimeout(total=6)) as session:
            async with session.get(base_url.rstrip("/") + "/healthz") as resp:
                body = await resp.json(content_type=None)
                ok = resp.status == 200 and isinstance(body, dict) and body.get("status") == "ok"
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError):
        return {"connected": False, "host": host, "reason": "unreachable"}
    return {"connected": ok, "host": host, "reason": None if ok else "bad_answer"}


@requires(*READER_ROLES)
async def server_check(request: web.Request) -> web.Response:
    auth = request.app.get(CLOUD_AUTH)
    base = auth.base_url if auth else DEFAULT_CLOUD_URL
    return web.json_response(await check_server(base, request.app[LINK].data.get("cloud_url")))


@requires(*OWNER_ROLES)
async def incident_list(request: web.Request) -> web.Response:
    """What went wrong on this computer recently (server errors, and start-up failures the desktop app noted). Newest first."""
    return web.json_response({"incidents": request.app[INCIDENTS].recent(100)})


def _audit(request: web.Request, action: str, detail: dict) -> None:
    user = request.get(USER) or {}
    request.app[STORE].audit(action, detail, actor_id=user.get("id"), tenant_id=user.get("tenant_id"))


def add_routes(app: web.Application) -> None:
    r = app.router
    r.add_get("/api/pos/status", status)
    r.add_get("/api/pos/candidates", candidates)
    r.add_post("/api/pos/source", source)
    r.add_get("/api/pos/mapping", mapping)
    r.add_post("/api/pos/mapping", mapping)
    r.add_post("/api/pos/tables", tables)
    r.add_post("/api/pos/glossary", glossary)
    r.add_post("/api/pos/feedback", feedback)
    r.add_get("/api/server/check", server_check)
    r.add_get("/api/incidents", incident_list)
    r.add_get("/api/pos/link", link)
    r.add_post("/api/pos/link", link)
    r.add_delete("/api/pos/link", link)
