"""Routes a request for a shop's agent to whichever API process holds that agent's WebSocket (product plan M1.7).

Redis holds only (a) routing entries `route:<shop|agent>:<id>` -> instance id, with a TTL that each process refreshes while the agent
stays connected (a crashed process's entries expire by themselves), and (b) pub/sub messages in flight for a few seconds: one channel
per instance for requests and one for replies. A request is executed by the owning process through the same code path as a local
one (`AgentHub.query`), so the agent protocol and every safety check are unchanged.

Redis must be reached over TLS with authentication in production (rediss:// and an auth token): query specs and results pass
through it while in flight.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import secrets

from .gateway import AgentConnection, AgentError, AgentHub, AgentUnavailable

log = logging.getLogger("munshi.relay")


class Relay:
    def __init__(self, hub: AgentHub, client, instance_id: str, ttl_s: int = 60):
        self.hub, self.client, self.instance, self.ttl_s = hub, client, instance_id, ttl_s
        self.requests_channel, self.replies_channel = f"relay:{instance_id}", f"relay-reply:{instance_id}"
        self._pending: dict[str, asyncio.Future] = {}
        self._tasks: list[asyncio.Task] = []
        self._pubsub = None

    # ---- lifecycle
    async def start(self) -> None:
        self._pubsub = self.client.pubsub()
        await self._pubsub.subscribe(self.requests_channel, self.replies_channel)
        self._tasks = [asyncio.create_task(self._listen()), asyncio.create_task(self._heartbeat())]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        for conn in list(self.hub._by_shop.values()):
            await self.withdraw(conn)
        if self._pubsub is not None:
            with contextlib.suppress(Exception):
                await self._pubsub.aclose()

    # ---- routing table
    @staticmethod
    def _key(kind: str, ident: str) -> str:
        return f"route:{kind}:{ident}"

    async def announce(self, conn: AgentConnection) -> None:
        for kind, ident in (("shop", conn.shop_id), ("agent", conn.agent_id)):
            await self.client.set(self._key(kind, ident), self.instance, ex=self.ttl_s)

    async def withdraw(self, conn: AgentConnection) -> None:
        for kind, ident in (("shop", conn.shop_id), ("agent", conn.agent_id)):
            with contextlib.suppress(Exception):
                if await self.client.get(self._key(kind, ident)) == self.instance:   # never remove another process's newer claim
                    await self.client.delete(self._key(kind, ident))

    async def owner_of(self, kind: str, ident: str) -> str | None:
        try:
            return await self.client.get(self._key(kind, ident))
        except Exception:  # noqa: BLE001 - Redis down: treat as not reachable rather than failing the caller
            log.warning("relay lookup failed; treating %s %s as offline", kind, ident)
            return None

    async def _heartbeat(self) -> None:
        while True:
            await asyncio.sleep(max(1.0, self.ttl_s / 3))
            for conn in list(self.hub._by_shop.values()):
                with contextlib.suppress(Exception):
                    await self.announce(conn)

    # ---- requesting side
    async def forward(self, action: str, kind: str, ident: str, body: dict, timeout_s: float) -> dict:
        owner = await self.owner_of(kind, ident)
        if not owner or owner == self.instance:      # unknown, expired, or ours (and the caller just found no local connection)
            raise AgentUnavailable()
        request_id = secrets.token_hex(12)
        future = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        message = {"id": request_id, "action": action, "kind": kind, "ident": ident, "body": body, "timeout": timeout_s, "reply_to": self.replies_channel}
        try:
            await self.client.publish(f"relay:{owner}", json.dumps(message))
            reply = await asyncio.wait_for(future, timeout_s + 5)
        except asyncio.TimeoutError:
            raise AgentError("timeout", "The shop computer did not answer in time.") from None
        finally:
            self._pending.pop(request_id, None)
        if reply.get("error"):
            error = reply["error"]
            if error.get("code") == "unavailable":
                raise AgentUnavailable()
            raise AgentError(error.get("code", "error"), error.get("message", "Query failed."))
        return reply.get("result") or {}

    # ---- owning side
    async def _listen(self) -> None:
        async for item in self._pubsub.listen():
            if item.get("type") != "message":
                continue
            try:
                message = json.loads(item["data"])
            except (TypeError, ValueError):
                continue
            if item["channel"] == self.replies_channel:
                future = self._pending.get(str(message.get("id")))
                if future and not future.done():
                    future.set_result(message)
            elif item["channel"] == self.requests_channel:
                asyncio.create_task(self._serve(message))

    async def _serve(self, message: dict) -> None:
        reply_to = str(message.get("reply_to", ""))
        if not reply_to.startswith("relay-reply:"):
            return
        out: dict = {"id": message.get("id")}
        try:
            action, ident, body = message.get("action"), str(message.get("ident", "")), message.get("body") or {}
            timeout = min(float(message.get("timeout", 20)), 120.0)
            if action == "query" and message.get("kind") == "shop":
                out["result"] = await self.hub.query(ident, body.get("spec"), timeout)
            elif action == "rotate_token" and message.get("kind") == "agent":
                out["result"] = {"ok": await self.hub.rotate_token(ident)}
            elif action == "disconnect" and message.get("kind") == "agent":
                await self.hub.disconnect(ident)
                out["result"] = {}
            else:
                out["error"] = {"code": "bad_request", "message": "Unknown relay request."}
        except AgentUnavailable:
            out["error"] = {"code": "unavailable", "message": "The shop computer is not connected."}
        except AgentError as exc:
            out["error"] = {"code": exc.code, "message": str(exc)}
        except Exception:  # noqa: BLE001 - the requesting process must always get an answer
            log.exception("relay request failed")
            out["error"] = {"code": "error", "message": "Query failed."}
        with contextlib.suppress(Exception):
            await self.client.publish(reply_to, json.dumps(out))
