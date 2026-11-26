"""A dumb byte pipe between a phone and its shop computer, over WebSocket (docs/DESKTOP_HUB.md, "Away from the shop Wi-Fi").

TLS runs end to end between the phone and the shop computer; this server only copies binary frames and never looks inside them.
Payloads are never logged."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass, field

import aiohttp
from aiohttp import web

from .agentproxy import _authenticate
from .api import LIMITER

MAX_FRAME = 1 << 20
MAX_STREAMS = 32
IDLE_S = 300
OPEN_WAIT_S = 10
OPENS_PER_MINUTE = 60
RELAY = web.AppKey("relay", dict)


@dataclass
class _Hub:
    agent_id: str
    ws: web.WebSocketResponse
    waiting: dict = field(default_factory=dict)     # sid -> future the hub's stream socket answers
    streams: int = 0


async def _pump(src, dst, seen: list) -> None:
    while True:
        try:
            msg = await asyncio.wait_for(src.receive(), 30)
        except asyncio.TimeoutError:
            if time.monotonic() - seen[0] > IDLE_S:
                return
            continue
        if msg.type != aiohttp.WSMsgType.BINARY:
            return
        seen[0] = time.monotonic()
        await dst.send_bytes(msg.data)


async def _splice(a, b) -> None:
    seen = [time.monotonic()]
    tasks = [asyncio.create_task(_pump(a, b, seen)), asyncio.create_task(_pump(b, a, seen))]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(a.close(), b.close(), return_exceptions=True)


async def hub_control(request: web.Request):
    agent = await _authenticate(request)
    if isinstance(agent, web.Response):
        return agent
    hub_id = request.query.get("hub_id", "")[:64]
    hubs = request.app[RELAY]
    held = hubs.get(hub_id)
    if not hub_id or (held and held.agent_id != agent["id"] and not held.ws.closed):
        return web.json_response({"error": "That shop computer is already connected from another link."}, status=409)
    ws = web.WebSocketResponse(heartbeat=30, max_msg_size=MAX_FRAME)
    await ws.prepare(request)
    mine = hubs[hub_id] = _Hub(agent["id"], ws)
    if held and held is not mine:
        await held.ws.close()
    try:
        async for _ in ws:      # the hub only listens; anything it sends is ignored
            pass
    finally:
        if hubs.get(hub_id) is mine:
            del hubs[hub_id]
    return ws


async def hub_stream(request: web.Request):
    agent = await _authenticate(request)
    if isinstance(agent, web.Response):
        return agent
    sid = request.match_info["sid"]
    for hub in request.app[RELAY].values():
        fut = hub.waiting.get(sid)
        if fut is not None:
            break
    else:
        return web.json_response({"error": "No phone is waiting for that connection."}, status=404)
    if hub.agent_id != agent["id"]:
        return web.json_response({"error": "That connection belongs to another shop computer."}, status=403)
    ws = web.WebSocketResponse(max_msg_size=MAX_FRAME)
    await ws.prepare(request)
    done = asyncio.Event()
    if fut.done():
        return ws
    fut.set_result((ws, done))
    await done.wait()
    return ws


async def phone(request: web.Request):
    app = request.app
    ws = web.WebSocketResponse(max_msg_size=MAX_FRAME)
    await ws.prepare(request)
    hub = app[RELAY].get(request.match_info["hub_id"])
    if not await app[LIMITER].allow(f"relay-open:{request.remote}", OPENS_PER_MINUTE, 60):
        await ws.close(code=4429, message=b"too many connections")
    elif hub is None or hub.ws.closed:
        await ws.close(code=4404, message=b"shop computer offline")
    elif hub.streams >= MAX_STREAMS:
        await ws.close(code=4503, message=b"too many connections")
    else:
        sid = uuid.uuid4().hex
        fut = hub.waiting[sid] = asyncio.get_running_loop().create_future()
        hub.streams += 1
        try:
            await hub.ws.send_str(json.dumps({"open": sid}))
            stream, done = await asyncio.wait_for(fut, OPEN_WAIT_S)
            try:
                await _splice(ws, stream)
            finally:
                done.set()
        except (asyncio.TimeoutError, ConnectionError):
            await ws.close(code=4504, message=b"shop computer did not answer")
        finally:
            hub.waiting.pop(sid, None)
            hub.streams -= 1
    return ws


def add_relay_routes(app: web.Application) -> None:
    app[RELAY] = {}
    app.router.add_get("/v1/relay/hub", hub_control)
    app.router.add_get("/v1/relay/hub/stream/{sid}", hub_stream)
    app.router.add_get("/v1/relay/phone/{hub_id}", phone)
