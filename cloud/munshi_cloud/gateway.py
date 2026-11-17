"""Agent gateway: authenticated, persistent WebSocket connections from shop agents.

One live connection per shop. Requests carry a random request_id and resolve a
future when the matching reply arrives; a dropped connection fails every pending
request immediately instead of letting callers wait for their timeout.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from dataclasses import dataclass, field

from aiohttp import WSMsgType, web
from munshi_protocol import CATALOG_VERSION, PROTOCOL_VERSION, DATASETS, parse_version
from munshi_protocol.spec import available_spec
from munshi_protocol import messages as m

from .store import Store

log = logging.getLogger("munshi.gateway")

HELLO_TIMEOUT_S = 10


class AgentUnavailable(Exception):
    """The shop's agent is not connected (shop PC off or offline)."""


class AgentError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class AgentConnection:
    agent_id: str
    shop_id: str
    version: str
    ws: web.WebSocketResponse
    pending: dict[str, asyncio.Future] = field(default_factory=dict)
    interactive_approval: bool = False
    tenant_id: str | None = None
    datasets: dict[str, list[str]] | None = None


@dataclass
class UpdateOffer:
    version: str
    url: str
    sha256: str


def _version(text: str) -> tuple[int, ...]:
    try:
        return parse_version(text)
    except ValueError:
        return (0,)


class AgentHub:
    def __init__(self, store: Store, min_agent_version: str = "1.0.0", update: UpdateOffer | None = None):
        self.store = store
        self.min_agent_version = min_agent_version
        self.update = update
        self._by_shop: dict[str, AgentConnection] = {}
        self.relay = None     # a relay.Relay when several API processes share Redis (see enable_relay)

    def enable_relay(self, client, instance_id: str | None = None, ttl_s: int = 60):
        from .relay import Relay

        self.relay = Relay(self, client, instance_id or secrets.token_hex(6), ttl_s)
        return self.relay

    def is_connected(self, shop_id: str) -> bool:
        return shop_id in self._by_shop

    def available_datasets(self, shop_id: str) -> dict[str, list[str]] | None:
        conn = self._by_shop.get(shop_id)
        return conn.datasets if conn else None

    def connected_agent_ids(self) -> set[str]:
        return {c.agent_id for c in self._by_shop.values()}

    async def is_online(self, shop_id: str) -> bool:
        """Connected to this process or, with a shared Redis, to any API process."""
        if self.is_connected(shop_id):
            return True
        return bool(self.relay and await self.relay.owner_of("shop", shop_id))

    async def all_connected_agent_ids(self, agent_ids) -> set[str]:
        live = self.connected_agent_ids()
        if self.relay:
            for agent_id in agent_ids:
                if agent_id not in live and await self.relay.owner_of("agent", agent_id):
                    live.add(agent_id)
        return live

    async def handle(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=30, max_msg_size=m.MAX_MESSAGE_BYTES)
        await ws.prepare(request)
        conn = await self._authenticate(ws, request.remote)
        if conn is None:
            await ws.close()
            return ws

        previous = self._by_shop.get(conn.shop_id)
        self._by_shop[conn.shop_id] = conn
        if self.relay:
            await self.relay.announce(conn)
        if previous:
            await previous.ws.close(message=b"replaced")
        log.info("agent %s connected for shop %s (v%s)", conn.agent_id, conn.shop_id, conn.version)

        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    self._dispatch(conn, msg.json())
        finally:
            if self._by_shop.get(conn.shop_id) is conn:
                del self._by_shop[conn.shop_id]
                if self.relay:
                    await self.relay.withdraw(conn)
            for future in conn.pending.values():
                if not future.done():
                    future.set_exception(AgentUnavailable())
            self.store.touch_agent(conn.agent_id, conn.version)
            log.info("agent %s disconnected", conn.agent_id)
        return ws

    async def _authenticate(self, ws: web.WebSocketResponse, remote: str | None) -> AgentConnection | None:
        try:
            hello = await ws.receive_json(timeout=HELLO_TIMEOUT_S)
        except (asyncio.TimeoutError, TypeError, ValueError):
            return None

        async def reject(reason: str) -> None:
            log.warning("agent hello rejected (%s) from %s", reason, remote)
            await ws.send_json({"type": m.HELLO_REJECTED, "reason": reason})

        if not isinstance(hello, dict) or hello.get("type") != m.HELLO:
            await reject(m.REJECT_BAD_HELLO)
            return None
        if hello.get("protocol_version") != PROTOCOL_VERSION or hello.get("catalog_version") != CATALOG_VERSION:
            await reject(m.REJECT_INCOMPATIBLE)
            return None
        agent = self.store.authenticate_agent(str(hello.get("agent_id", "")), str(hello.get("token", "")))
        if agent is None:
            await reject(m.REJECT_INVALID_CREDENTIALS)
            return None
        if agent["status"] != "active" or agent["tenant_status"] != "active":
            await reject(m.REJECT_REVOKED)
            return None

        interactive = hello.get("interactive_approval") is True
        if interactive and not self.store.pos_discovery_permission(agent["tenant_id"])["allowed"]:
            await reject("discovery_permission_required")
            return None
        datasets = None
        if interactive:
            raw_datasets = hello.get("datasets")
            if not isinstance(raw_datasets, dict) or not raw_datasets or any(
                name not in DATASETS or not isinstance(columns, list) or not columns or
                any(not isinstance(c, str) or DATASETS[name].column(c) is None for c in columns)
                for name, columns in raw_datasets.items()
            ):
                await reject(m.REJECT_BAD_HELLO)
                return None
            datasets = {name: list(dict.fromkeys(columns)) for name, columns in raw_datasets.items()}

        version = str(hello.get("agent_version", "0"))
        if _version(version) < _version(self.min_agent_version) and self.update is None:
            await reject(m.REJECT_UPGRADE_REQUIRED)
            return None

        self.store.touch_agent(agent["id"], version)
        await ws.send_json({"type": m.HELLO_OK})
        conn = AgentConnection(agent["id"], agent["shop_id"], version, ws, interactive_approval=interactive, tenant_id=agent["tenant_id"], datasets=datasets)
        if self.update and _version(version) < _version(self.update.version):
            await conn.ws.send_json({"type": m.UPDATE, "version": self.update.version, "url": self.update.url, "sha256": self.update.sha256})
        return conn

    def _dispatch(self, conn: AgentConnection, message: dict) -> None:
        kind = message.get("type")
        if kind == m.ROTATE_TOKEN_ACK:
            self.store.confirm_token_rotation(conn.agent_id)
        elif kind == m.UPDATE_ACK:
            log.info("agent %s update ack: %s", conn.agent_id, message.get("ok"))
            return
        future = conn.pending.get(str(message.get("request_id")))
        if future and not future.done():
            future.set_result(message)

    async def _request(self, conn: AgentConnection, payload: dict, timeout_s: float) -> dict:
        request_id = secrets.token_hex(12)
        future = asyncio.get_running_loop().create_future()
        conn.pending[request_id] = future
        try:
            await conn.ws.send_json({**payload, "request_id": request_id})
            return await asyncio.wait_for(future, timeout_s)
        except asyncio.TimeoutError:
            raise AgentError("timeout", "The shop computer did not answer in time.") from None
        finally:
            conn.pending.pop(request_id, None)

    async def query(self, shop_id: str, spec: dict, timeout_s: float = 20.0) -> dict:
        conn = self._by_shop.get(shop_id)
        if conn is None:
            if self.relay:
                return await self.relay.forward("query", "shop", shop_id, {"spec": spec}, timeout_s)
            raise AgentUnavailable()
        if conn.interactive_approval and not self.store.pos_discovery_permission(conn.tenant_id)["allowed"]:
            raise AgentError("permission_required", "The owner revoked POS discovery permission.")
        if not available_spec(spec, conn.datasets):
            raise AgentError("unmapped", "This question needs fields that have not been mapped for your POS. Review the mapping on the POS computer.")
        reply = await self._request(conn, {"type": m.QUERY, "spec": spec}, max(timeout_s, 75) if conn.interactive_approval else timeout_s)
        if conn.interactive_approval and not self.store.pos_discovery_permission(conn.tenant_id)["allowed"]:
            raise AgentError("permission_required", "The owner revoked POS discovery permission.")
        if reply.get("type") == m.ERROR:
            raise AgentError(reply.get("code", "error"), reply.get("message", "Query failed."))
        return reply

    async def rotate_token(self, agent_id: str) -> bool:
        conn = self._find(agent_id)
        if conn is None:
            if self.relay:
                try:
                    return bool((await self.relay.forward("rotate_token", "agent", agent_id, {}, 15)).get("ok"))
                except AgentUnavailable:
                    return False
            return False
        token = self.store.begin_token_rotation(agent_id)
        await self._request(conn, {"type": m.ROTATE_TOKEN, "token": token}, 15)
        return True

    async def disconnect(self, agent_id: str) -> None:
        conn = self._find(agent_id)
        if conn is not None:
            await conn.ws.close(message=b"revoked")
        elif self.relay:
            with contextlib.suppress(AgentUnavailable):
                await self.relay.forward("disconnect", "agent", agent_id, {}, 10)

    async def revoke_discovery(self, tenant_id: str) -> None:
        """Cancel in-flight interactive queries when the owner withdraws permission."""
        for conn in list(self._by_shop.values()):
            if conn.interactive_approval and conn.tenant_id == tenant_id:
                await conn.ws.close(message=b"discovery permission revoked")

    def _find(self, agent_id: str) -> AgentConnection | None:
        return next((c for c in self._by_shop.values() if c.agent_id == agent_id), None)
