"""How the rest of the Munshi service reaches the shop's POS data: through the POS agent in this same process.

Before, the service sent query specs over a WebSocket (/agent/ws) to a separate connector agent on the shop computer.
Now the agent (agent/munshi_agent/pos) lives inside the shop server itself, so this is a plain in-process call. The
interface the screens, the assistant and the reminder job were written against stays the same -- `query`, `is_online`,
`available_datasets` -- so none of them had to learn a new shape.

On the shop computer (the hub) the shop server sets `port.agent` when it starts. On the shared cloud server there is
no agent at all, by design: shop data never reaches the cloud, so every POS read there is unavailable and the web
portal offers account and settings only. A shop's POS questions are answered by its desktop and its paired phones.

The agent's work is synchronous (SQLite, and the model through the cloud proxy), so it runs in a worker thread, off
the event loop.
"""

from __future__ import annotations

import asyncio

from typing import TYPE_CHECKING

from munshi_protocol import AgentError, AgentUnavailable

if TYPE_CHECKING:                       # the shop-side agent is not installed on the shared cloud server
    from munshi_agent.pos.agent import PosAgent


class PosPort:
    def __init__(self, agent: "PosAgent | None" = None):
        self.agent = agent

    def _need(self) -> "PosAgent":
        if self.agent is None:
            raise AgentUnavailable()
        return self.agent

    async def query(self, shop_id: str | None, spec: dict) -> dict:
        """A fixed-screen query, from the confirmed mapping, with no model. `shop_id` is accepted for the callers written
        against the old gateway; a shop server serves exactly one shop."""
        agent = self._need()
        return await asyncio.to_thread(agent.query, spec)

    async def ask(self, shop_id: str | None, question: str) -> dict:
        """A question in the owner's own words: SQL written by the model through the cloud proxy, run here."""
        agent = self._need()
        return await asyncio.to_thread(agent.ask, question)

    async def is_online(self, shop_id: str | None) -> bool:
        return self.agent is not None and await asyncio.to_thread(self.agent.is_online)

    def available_datasets(self, shop_id: str | None) -> dict[str, list[str]] | None:
        """The datasets this shop's mapping can answer, or None when there is no agent (the cloud)."""
        if self.agent is None:
            return None
        try:
            return self.agent.available()
        except Exception:  # noqa: BLE001 - an unreadable source means nothing is available, not an error page
            return {}


__all__ = ["AgentError", "AgentUnavailable", "PosPort"]
