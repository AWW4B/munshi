"""Keeping several devices consistent (docs/DESKTOP_HUB.md, "Data consistency").

* Idempotency. A phone on shop Wi-Fi loses connections; the app then retries. Every write the shop app sends carries an
  `Idempotency-Key` (a random id per user action). The first request with a key runs; any repeat with the same key and the same
  session gets the stored answer instead of running again, so a retried "save sale" or "stock -3" is recorded once. A repeat
  that arrives while the first is still running waits for it (same process) or is told to try again (another process).
* Change events. After a successful write, every signed-in device of the same business is told what changed (`GET /api/events`,
  a Server-Sent Events stream), so the desktop and the other phones refresh instead of showing stale numbers. Events say only
  WHAT kind of record changed, never the record itself; each device then reads it through the normal, permission-checked routes.

The database stays the single source of truth: events are hints to re-read, never data to apply.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from collections import defaultdict

from aiohttp import web

from .api import TENANT_ROLES, USER, requires

SCHEMA = """
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key_hash TEXT PRIMARY KEY, path TEXT NOT NULL, status INTEGER, body TEXT, created_at REAL NOT NULL, done INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idempotency_keys_time ON idempotency_keys(created_at);
"""

KEY_RE = re.compile(r"^[A-Za-z0-9_-]{16,80}$")
KEEP_S = 24 * 3600
# POSTs that only read, or that change nothing another device shows. They are not announced (and need no idempotency).
_NOT_CHANGES = ("/api/auth/", "/api/ask", "/api/speech/", "/api/feedback", "/api/explain", "/api/entries/draft", "/api/import/preview", "/api/scan",
                "/api/data/export", "/api/support", "/api/records/design", "/api/records/from-file")
_TOPICS = (("/api/entries", "entries"), ("/api/approvals", "entries"), ("/api/import/commit", "entries"), ("/api/stock", "stock"),
           ("/api/customers", "customers"), ("/api/settings", "settings"), ("/api/pin", "settings"), ("/api/team", "team"),
           ("/api/reminders", "reminders"), ("/api/pos-discovery", "settings"), ("/api/data/delete", "everything"), ("/api/records", "records"))

EVENTS = web.AppKey("events", object)
IDEMPOTENCY = web.AppKey("idempotency", object)


def topic_for(path: str) -> str | None:
    if path.startswith(_NOT_CHANGES) or path.endswith("/rows/query"):
        return None
    return next((topic for prefix, topic in _TOPICS if path.startswith(prefix)), None)


class EventBus:
    """In-process fan-out of change hints per business (tenant). Also tells the shop server which devices hold a live connection."""

    def __init__(self):
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._by_device: dict[str, set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, tenant_id: str, device_id: str | None = None) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._subscribers[tenant_id].add(queue)
        if device_id:
            self._by_device[device_id].add(queue)
        return queue

    def unsubscribe(self, tenant_id: str, queue: asyncio.Queue, device_id: str | None = None) -> None:
        self._subscribers[tenant_id].discard(queue)
        if device_id:
            self._by_device[device_id].discard(queue)
            if not self._by_device[device_id]:
                self._by_device.pop(device_id, None)

    def connected_devices(self) -> set[str]:
        return {d for d, queues in self._by_device.items() if queues}

    def disconnect_device(self, device_id: str) -> None:
        """End the live streams of a device that was just paused or removed."""
        for queue in list(self._by_device.get(device_id, ())):
            try:
                queue.put_nowait(None)
            except asyncio.QueueFull:
                pass

    def publish(self, tenant_id: str, event: dict) -> None:
        for queue in list(self._subscribers.get(tenant_id, ())):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:       # a stalled client: drop the hint, it re-reads everything when it reconnects
                pass

    async def close(self) -> None:
        for queues in self._subscribers.values():
            for queue in queues:
                queue.put_nowait(None)


class Idempotency:
    def __init__(self, store):
        self.store = store
        store.extend(SCHEMA)
        self._locks: dict[str, asyncio.Lock] = {}
        self._last_purge = 0.0

    def _purge(self) -> None:
        now = time.time()
        if now - self._last_purge > 600:
            self._last_purge = now
            with self.store._tx() as c:
                c.execute("DELETE FROM idempotency_keys WHERE created_at < ?", (now - KEEP_S,))

    async def run(self, request: web.Request, handler, key: str, token: str):
        key_hash = hashlib.sha256(f"{hashlib.sha256(token.encode()).hexdigest()}|{request.path}|{key}".encode()).hexdigest()
        lock = self._locks.setdefault(key_hash, asyncio.Lock())
        try:
            async with lock:
                self._purge()
                row = self.store._one("SELECT * FROM idempotency_keys WHERE key_hash = ?", (key_hash,))
                if row and row["done"]:
                    return web.json_response(json.loads(row["body"]), status=row["status"], headers={"Idempotent-Replay": "true"})
                if row:     # claimed by another process and not finished yet
                    return web.json_response({"error": "This request is still being saved. Try again in a moment."}, status=409)
                try:
                    with self.store._tx() as c:
                        c.execute("INSERT INTO idempotency_keys (key_hash, path, created_at, done) VALUES (?,?,?,0)", (key_hash, request.path, time.time()))
                except Exception:  # noqa: BLE001 - another process claimed it between our read and insert
                    return web.json_response({"error": "This request is still being saved. Try again in a moment."}, status=409)
                try:
                    response = await handler(request)
                except BaseException:
                    self._forget(key_hash)
                    raise
                body = getattr(response, "body", None)
                if response.status < 500 and isinstance(body, (bytes, bytearray)) and "json" in (response.content_type or ""):
                    with self.store._tx() as c:
                        c.execute("UPDATE idempotency_keys SET status = ?, body = ?, done = 1 WHERE key_hash = ?", (response.status, bytes(body).decode(), key_hash))
                else:       # a server error or a non-JSON answer is not remembered: the retry runs again
                    self._forget(key_hash)
                return response
        finally:
            if not lock.locked():
                self._locks.pop(key_hash, None)

    def _forget(self, key_hash: str) -> None:
        with self.store._tx() as c:
            c.execute("DELETE FROM idempotency_keys WHERE key_hash = ?", (key_hash,))


@web.middleware
async def consistency(request: web.Request, handler):
    """Idempotent writes, then a change hint to the business's other devices."""
    if request.method != "POST" or not request.path.startswith("/api/"):
        return await handler(request)
    topic = topic_for(request.path)
    key = request.headers.get("Idempotency-Key", "")
    bearer = request.headers.get("Authorization", "")
    token = bearer[7:] if bearer.startswith("Bearer ") else ""
    if topic and key and token and KEY_RE.match(key) and IDEMPOTENCY in request.app:
        response = await request.app[IDEMPOTENCY].run(request, handler, key, token)
    else:
        response = await handler(request)
    user = request.get(USER)
    if topic and user and user.get("tenant_id") and 200 <= response.status < 300 and response.headers.get("Idempotent-Replay") != "true" and EVENTS in request.app:
        request.app[EVENTS].publish(user["tenant_id"], {"type": "changed", "topic": topic, "at": time.time(),
                                                        "by": request.headers.get("X-Munshi-Client", "")[:40]})
    return response


@requires(*TENANT_ROLES)
async def events(request: web.Request) -> web.StreamResponse:
    """Server-Sent Events: `changed` hints for this business, and a comment every 20 seconds so dead connections are noticed."""
    from .devices.auth import DEVICE      # set by the shop server's guard when the request came from a paired phone

    bus: EventBus = request.app[EVENTS]
    tenant_id = request[USER]["tenant_id"]
    device = request.get(DEVICE)
    response = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    await response.prepare(request)
    queue = bus.subscribe(tenant_id, device["id"] if device else None)
    try:
        await response.write(b"event: hello\ndata: {}\n\n")
        quiet_since = time.monotonic()
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=1)
            except asyncio.TimeoutError:
                # Notice a phone that left the Wi-Fi within a second (the device list shows it), and keep idle links alive.
                if request.transport is None or request.transport.is_closing():
                    break
                if time.monotonic() - quiet_since > 20:
                    await response.write(b": still here\n\n")
                    quiet_since = time.monotonic()
                continue
            if event is None:
                break
            await response.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
    except (ConnectionResetError, asyncio.CancelledError):
        pass
    finally:
        bus.unsubscribe(tenant_id, queue, device["id"] if device else None)
    return response


def install(app: web.Application, store) -> None:
    app[EVENTS] = bus = EventBus()
    app[IDEMPOTENCY] = Idempotency(store)
    app.router.add_get("/api/events", events)
    app.on_shutdown.append(lambda _app: bus.close())
