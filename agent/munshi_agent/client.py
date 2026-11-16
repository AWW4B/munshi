"""Outbound WebSocket connection from the shop PC to the Munshi cloud.

The agent always dials out (no port forwarding), authenticates with its agent id
and token, then serves query requests until the connection drops, reconnecting
with capped exponential backoff and jitter.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import random

import aiohttp
from munshi_protocol import CATALOG_VERSION, PROTOCOL_VERSION, SpecError
from munshi_protocol import messages as m

from . import __version__, updater
from .config import AgentConfig, ConfigStore
from .executor import Executor, QueryTimeout
from .adapters import MappedExecutor, load_adapter
from pathlib import Path

log = logging.getLogger("munshi.agent")

MAX_CONCURRENT_QUERIES = 2
RESTART_EXIT_CODE = 75  # the Windows service treats this as "restart me"


class RestartRequested(Exception):
    pass


class FatalAuthError(Exception):
    pass


class AgentClient:
    def __init__(self, store: ConfigStore, config: AgentConfig | None = None, *, approval_callback=None):
        self.store = store
        self.config = config or store.load()
        self.approval_callback = approval_callback
        if self.config.adapter_path:
            adapter = load_adapter(self.config.adapter_path)
            if Path(adapter["database"]["path"]).resolve() != Path(self.config.db_path).resolve():
                raise ValueError("Adapter does not match the enrolled database.")
            self.executor = MappedExecutor(adapter, self.config.query_timeout_s)
        else:
            self.executor = Executor(self.config.db_path, self.config.query_timeout_s)
        self._slots = asyncio.Semaphore(MAX_CONCURRENT_QUERIES)
        self._stopping = asyncio.Event()
        self._restart_requested = False
        self.connected = asyncio.Event()

    def stop(self) -> None:
        self._stopping.set()

    async def run_forever(self) -> None:
        delay = 1.0
        async with aiohttp.ClientSession() as session:
            while not self._stopping.is_set():
                try:
                    await self._session(session)
                    delay = 1.0
                except (FatalAuthError, RestartRequested):
                    raise
                except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
                    log.warning("connection failed: %s", exc)
                self.connected.clear()
                if self._stopping.is_set():
                    break
                sleep_for = delay * (0.5 + random.random())
                log.info("reconnecting in %.1fs", sleep_for)
                try:
                    await asyncio.wait_for(self._stopping.wait(), timeout=sleep_for)
                except asyncio.TimeoutError:
                    pass
                delay = min(delay * 2, 60.0)
        if self._restart_requested:
            raise RestartRequested()

    async def _session(self, session: aiohttp.ClientSession) -> None:
        async with session.ws_connect(self.config.ws_url, heartbeat=25, max_msg_size=m.MAX_MESSAGE_BYTES) as ws:
            await ws.send_json(
                {
                    "type": m.HELLO,
                    "agent_id": self.config.agent_id,
                    "token": self.store.load_token(),
                    "agent_version": __version__,
                    "protocol_version": PROTOCOL_VERSION,
                    "catalog_version": CATALOG_VERSION,
                    "interactive_approval": bool(self.config.adapter_path),
                    **({"datasets": {name: list(entry["columns"]) for name, entry in self.executor.mapping.items()}} if self.config.adapter_path else {}),
                }
            )
            reply = await ws.receive_json(timeout=15)
            if reply.get("type") != m.HELLO_OK:
                reason = reply.get("reason", "rejected")
                log.error("cloud rejected agent: %s", reason)
                if reason in m.FATAL_REJECTIONS or reason == "discovery_permission_required":
                    raise FatalAuthError(reason)
                return
            log.info("connected to cloud as %s", self.config.agent_id)
            updater.confirm_running_version(self.store.home)
            self.connected.set()

            tasks: set[asyncio.Task] = set()
            stop_wait = asyncio.ensure_future(self._stopping.wait())
            try:
                while True:
                    receive = asyncio.ensure_future(ws.receive())
                    done, _ = await asyncio.wait({receive, stop_wait}, return_when=asyncio.FIRST_COMPLETED)
                    if stop_wait in done:
                        receive.cancel()
                        return
                    msg = receive.result()
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        return
                    task = asyncio.create_task(self._handle(ws, msg.json(), session))
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)
            finally:
                stop_wait.cancel()
                for task in tasks:
                    task.cancel()

    async def _handle(self, ws, message: dict, session: aiohttp.ClientSession) -> None:
        kind = message.get("type")
        if kind == m.QUERY:
            await ws.send_json(await self._answer(message))
        elif kind == m.ROTATE_TOKEN:
            self.store.save_token(message["token"])
            log.info("agent token rotated")
            await ws.send_json({"type": m.ROTATE_TOKEN_ACK, "request_id": message.get("request_id")})
        elif kind == m.UPDATE:
            if self.config.adapter_path:
                await ws.send_json({"type": m.UPDATE_ACK, "request_id": message.get("request_id"), "ok": False,
                                    "message": "Interactive discovery agents require a locally approved software update."})
            else:
                await self._update(ws, message, session)
        else:
            log.warning("ignored unknown message type %r", kind)

    async def _answer(self, message: dict) -> dict:
        request_id = message.get("request_id")
        try:
            spec = copy.deepcopy(message.get("spec"))
            if self.config.adapter_path:
                self.executor.compile(spec)
                if self.approval_callback is None or not await self.approval_callback(spec):
                    raise SpecError("Query was not approved on the POS computer. Open the local agent setup screen and try again.")
            async with self._slots:
                result = await asyncio.to_thread(self.executor.run, spec)
            log.info("query %s on %s: %d rows in %dms", request_id, message.get("spec", {}).get("dataset"), len(result.rows), result.elapsed_ms)
            return {
                "type": m.RESULT,
                "request_id": request_id,
                "columns": result.columns,
                "rows": result.rows,
                "truncated": result.truncated,
                "elapsed_ms": result.elapsed_ms,
            }
        except SpecError as exc:
            log.warning("query %s rejected locally: %s", request_id, exc)
            return {"type": m.ERROR, "request_id": request_id, "code": "rejected", "message": str(exc)}
        except QueryTimeout:
            return {"type": m.ERROR, "request_id": request_id, "code": "timeout", "message": "Query took too long."}
        except Exception:  # every request gets a reply, so the cloud never waits out its timeout
            log.exception("query %s failed", request_id)
            return {"type": m.ERROR, "request_id": request_id, "code": "db_error", "message": "The shop database could not answer."}

    async def _update(self, ws, message: dict, session: aiohttp.ClientSession) -> None:
        request_id = message.get("request_id")
        try:
            async with session.get(message["url"], timeout=aiohttp.ClientTimeout(total=300)) as response:
                response.raise_for_status()
                package = await response.content.read(updater.MAX_PACKAGE_BYTES + 1)
            await asyncio.to_thread(updater.install_package, self.store.home, message["version"], package, message["sha256"], __version__)
        except (updater.UpdateError, aiohttp.ClientError, KeyError) as exc:
            log.error("update to %s failed: %s", message.get("version"), exc)
            await ws.send_json({"type": m.UPDATE_ACK, "request_id": request_id, "ok": False, "message": str(exc)})
            return
        log.info("update %s staged; restarting", message["version"])
        await ws.send_json({"type": m.UPDATE_ACK, "request_id": request_id, "ok": True})
        self._restart_requested = True
        self._stopping.set()
