"""The shop computer's side of the relay (cloud/munshi_cloud/relay.py): lets a paired phone reach the Wi-Fi listener from anywhere.

It keeps a control socket open to the Munshi cloud. When the cloud says a phone wants in, it opens a second socket to the cloud and a
TCP connection to this computer's own TLS listener and copies bytes between them. The TLS handshake, the phone's certificate and every
check in server.py happen inside those bytes, so the cloud sees only ciphertext."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

import aiohttp
from aiohttp import web

from .server import _PAIRING_PATHS

log = logging.getLogger("munshi.relay")
RECHECK_S = 30          # how often an unlinked computer looks again for a link


class RelayClient:
    def __init__(self, directory: Path, state):
        self.path, self.state = Path(directory) / "cloud_link.json", state
        self._task: asyncio.Task | None = None
        self._bridges: set[asyncio.Task] = set()

    def _link(self) -> dict | None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if data.get("agent_id") and data.get("token") and data.get("cloud_url") else None

    @web.middleware
    async def no_pairing_over_relay(self, request: web.Request, handler):
        """Relayed connections arrive from 127.0.0.1, so pairing is refused from there while the computer is linked to the cloud:
        pairing happens on the shop Wi-Fi, where the phone's address is real."""
        tls = request.transport is not None and request.transport.get_extra_info("ssl_object") is not None
        if (tls and request.remote in ("127.0.0.1", "::1") and (request.path in _PAIRING_PATHS or request.path.startswith("/v1/pairing/"))
                and self._link() is not None):
            return web.json_response({"code": "pair_on_wifi", "error": "Pair this phone on the shop Wi-Fi first."}, status=403)
        return await handler(request)

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        tasks = [t for t in [self._task, *self._bridges] if t]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _run(self) -> None:
        delay = 1
        while True:
            link = self._link()
            if link is None:
                await asyncio.sleep(RECHECK_S)
                continue
            base = "ws" + link["cloud_url"].rstrip("/")[4:]         # http(s):// -> ws(s)://
            headers = {"X-Munshi-Agent": link["agent_id"], "Authorization": f"Bearer {link['token']}"}
            try:
                async with aiohttp.ClientSession() as session, session.ws_connect(
                        f"{base}/v1/relay/hub", params={"hub_id": self.state.hub_id}, headers=headers, heartbeat=30) as control:
                    delay = 1
                    async for msg in control:
                        if msg.type == aiohttp.WSMsgType.TEXT and (sid := json.loads(msg.data).get("open")):
                            task = asyncio.create_task(self._bridge(session, f"{base}/v1/relay/hub/stream/{sid}", headers))
                            self._bridges.add(task)
                            task.add_done_callback(self._bridges.discard)
            except (aiohttp.ClientError, OSError, ValueError, asyncio.TimeoutError) as exc:
                log.info("relay link is down: %s", exc.__class__.__name__)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)

    async def _bridge(self, session: aiohttp.ClientSession, url: str, headers: dict) -> None:
        writer = None
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", self.state.lan_port)
            async with session.ws_connect(url, headers=headers) as ws:
                async def up():
                    async for msg in ws:
                        if msg.type != aiohttp.WSMsgType.BINARY:
                            break
                        writer.write(msg.data)
                        await writer.drain()

                async def down():
                    while chunk := await reader.read(65536):
                        await ws.send_bytes(chunk)

                tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
                try:
                    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for t in tasks:
                        t.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
        except (aiohttp.ClientError, OSError):
            pass
        finally:
            if writer is not None:
                writer.close()
