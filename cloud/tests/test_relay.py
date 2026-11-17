"""Two API processes sharing Redis: a question handled by process B reaches an agent connected to process A (plan M1.7).
The Redis here is an in-memory stand-in that implements only the commands the relay uses; the real-Redis run is listed in the task report."""

import asyncio
import json

import pytest
from munshi_cloud.gateway import AgentConnection, AgentError, AgentHub, AgentUnavailable
from munshi_cloud.store import Store


class FakeBus:
    """get/set(ex)/delete/publish/pubsub shared by every FakeRedis client of one test."""

    def __init__(self):
        self.values, self.subscribers = {}, {}


class FakeRedis:
    def __init__(self, bus):
        self.bus, self.down = bus, False

    def _check(self):
        if self.down:
            raise ConnectionError("redis down")

    async def set(self, key, value, ex=None):
        self._check()
        self.bus.values[key] = value

    async def get(self, key):
        self._check()
        return self.bus.values.get(key)

    async def delete(self, key):
        self._check()
        self.bus.values.pop(key, None)

    async def publish(self, channel, message):
        self._check()
        for queue in self.bus.subscribers.get(channel, []):
            queue.put_nowait({"type": "message", "channel": channel, "data": message})

    def pubsub(self):
        return FakePubSub(self.bus)


class FakePubSub:
    def __init__(self, bus):
        self.bus, self.queue = bus, asyncio.Queue()

    async def subscribe(self, *channels):
        for channel in channels:
            self.bus.subscribers.setdefault(channel, []).append(self.queue)

    async def listen(self):
        while True:
            yield await self.queue.get()

    async def aclose(self):
        pass


class FakeSocket:
    """An agent connection: answers each query with scripted rows, like a real agent would."""

    def __init__(self, hub, rows):
        self.hub, self.rows, self.conn, self.closed, self.seen = hub, rows, None, False, []

    async def send_json(self, message):
        self.seen.append(message)
        if message["type"] == "query":
            asyncio.get_running_loop().call_soon(self.hub._dispatch, self.conn, {"type": "result", "request_id": message["request_id"], "columns": ["total"], "rows": self.rows, "truncated": False, "elapsed_ms": 3})

    async def close(self, message=b""):
        self.closed = True


@pytest.fixture
async def pair(tmp_path):
    bus = FakeBus()
    hubs = []
    for name in ("a", "b"):
        hub = AgentHub(Store(str(tmp_path / f"{name}.sqlite")))
        hub.enable_relay(FakeRedis(bus), instance_id=name, ttl_s=60)
        await hub.relay.start()
        hubs.append(hub)
    yield hubs[0], hubs[1], bus
    for hub in hubs:
        await hub.relay.stop()


async def connect(hub, shop_id="shop1", agent_id="agent1", rows=None):
    socket = FakeSocket(hub, rows or [[24000]])
    conn = AgentConnection(agent_id, shop_id, "1.0.0", socket)
    socket.conn = conn
    hub._by_shop[shop_id] = conn
    await hub.relay.announce(conn)
    return conn, socket


async def test_a_query_reaches_an_agent_connected_to_the_other_process(pair):
    a, b, _ = pair
    _, socket = await connect(a)
    assert not b.is_connected("shop1") and await b.is_online("shop1")
    reply = await b.query("shop1", {"dataset": "sales"}, timeout_s=3)
    assert reply["rows"] == [[24000]] and socket.seen[0]["spec"] == {"dataset": "sales"}


async def test_unknown_shop_is_unavailable_from_either_process(pair):
    a, b, _ = pair
    for hub in (a, b):
        assert not await hub.is_online("nope")
        with pytest.raises(AgentUnavailable):
            await hub.query("nope", {}, timeout_s=1)


async def test_agent_errors_and_disconnects_cross_the_relay(pair):
    a, b, _ = pair
    conn, socket = await connect(a)

    async def failing(message):
        socket.seen.append(message)
        asyncio.get_running_loop().call_soon(a._dispatch, conn, {"type": "error", "request_id": message["request_id"], "code": "bad_spec", "message": "Not allowed."})

    socket.send_json = failing
    with pytest.raises(AgentError) as caught:
        await b.query("shop1", {}, timeout_s=3)
    assert caught.value.code == "bad_spec" and "Not allowed" in str(caught.value)
    await b.disconnect("agent1")
    assert socket.closed


async def test_routing_entry_is_removed_on_disconnect_but_never_another_processs_claim(pair):
    a, b, bus = pair
    conn_a, _ = await connect(a)
    assert bus.values["route:shop:shop1"] == "a"
    conn_b, _ = await connect(b)                        # the shop reconnected through process B
    assert bus.values["route:shop:shop1"] == "b"
    await a.relay.withdraw(conn_a)                      # A's stale connection finishes closing
    assert bus.values["route:shop:shop1"] == "b"
    await b.relay.withdraw(conn_b)
    assert "route:shop:shop1" not in bus.values


async def test_redis_outage_means_offline_not_an_error_page(pair):
    a, b, _ = pair
    await connect(a)
    b.relay.client.down = True
    assert not await b.is_online("shop1")
    with pytest.raises(AgentUnavailable):
        await b.query("shop1", {}, timeout_s=1)


async def test_the_owning_process_never_forwards_to_itself(pair):
    a, _, bus = pair
    bus.values["route:shop:ghost"] = "a"                # a stale entry pointing at ourselves, with no local connection
    with pytest.raises(AgentUnavailable):
        await a.query("ghost", {}, timeout_s=1)


async def test_relay_ignores_malformed_and_foreign_messages(pair):
    a, b, bus = pair
    await connect(a)
    await FakeRedis(bus).publish("relay:a", "not json")
    await FakeRedis(bus).publish("relay:a", json.dumps({"id": "x", "action": "query", "kind": "shop", "ident": "shop1", "reply_to": "other-channel"}))
    await FakeRedis(bus).publish("relay:a", json.dumps({"id": "y", "action": "drop_tables", "kind": "shop", "ident": "shop1", "reply_to": "relay-reply:b"}))
    await asyncio.sleep(0.05)
    reply = await b.query("shop1", {"dataset": "sales"}, timeout_s=3)        # still healthy afterwards
    assert reply["rows"] == [[24000]]
