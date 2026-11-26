"""The phone reaches the shop computer through the Munshi cloud: real sockets, nothing mocked.

A cloud app (role "cloud") and a real shop server run on their own ports; the shop server's relay client is linked to the cloud with a
really enrolled agent. The "phone" listens on a local TCP port and copies bytes to ws://cloud/v1/relay/phone/<hub> (what RelayTunnel.java
does), and speaks HTTPS to that port with its own client certificate and the pinned server certificate."""

from __future__ import annotations

import asyncio
import json

import aiohttp
import pytest
from aiohttp.test_utils import TestServer
from conftest import FakeLLM
from munshi_cloud.api import STORE
from munshi_cloud.app import Settings, create_app
from munshi_cloud.hub import relay_client
from munshi_cloud.hub.run import start
from munshi_cloud.relay import RELAY
from munshi_cloud.security import hash_password
from test_hub import Desktop, Phone, pair, set_up, wait_for


class Tunnel:
    """A local TCP port whose every connection becomes one relay WebSocket, like the app's RelayTunnel."""

    def __init__(self, cloud_base: str, hub_id: str):
        self.url = cloud_base.replace("http", "ws", 1) + f"/v1/relay/phone/{hub_id}"
        self.http = aiohttp.ClientSession()
        self.tasks: set[asyncio.Task] = set()

    async def start(self):
        self.server = await asyncio.start_server(self._accept, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    def _accept(self, reader, writer):
        task = asyncio.create_task(self._pipe(reader, writer))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _pipe(self, reader, writer):
        try:
            async with self.http.ws_connect(self.url) as ws:
                async def up():
                    while chunk := await reader.read(65536):
                        await ws.send_bytes(chunk)

                async def down():
                    async for msg in ws:
                        if msg.type != aiohttp.WSMsgType.BINARY:
                            break
                        writer.write(msg.data)
                        await writer.drain()

                tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for t in tasks:
                    t.cancel()
        except (aiohttp.ClientError, OSError):
            pass
        finally:
            writer.close()

    async def close(self):
        self.server.close()
        for t in list(self.tasks):
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        await self.http.close()


@pytest.fixture
async def world(tmp_path, monkeypatch):
    monkeypatch.setattr(relay_client, "RECHECK_S", 0.1)
    cloud = create_app(Settings(db_path=str(tmp_path / "cloud.sqlite"), role="cloud"), llm=FakeLLM())
    store = cloud[STORE]
    tenant = store.create_tenant("Test Shop", "pilot", quota=100)
    shop = store.create_shop(tenant["id"], "Main")
    store.create_user(tenant["id"], "owner1", hash_password("pass123"), "owner")
    server = TestServer(cloud)
    await server.start_server()
    base = str(server.make_url("")).rstrip("/")
    hub = await start(tmp_path / "hub", lan_host="127.0.0.1", lan_port=0, discovery=False)
    desktop, phones = Desktop(hub), []
    await set_up(desktop)
    await desktop.login()
    phone = await pair(hub, desktop, phones, tmp_path, "Counter phone")       # pairing happens on the Wi-Fi, before any link
    agent, token = store.enroll_agent(store.create_enrollment_code(shop["id"]), "2.0.0")
    (tmp_path / "hub" / "cloud_link.json").write_text(json.dumps({"cloud_url": base, "agent_id": agent["id"], "token": token}))
    assert await wait_for(lambda: hub.state.hub_id in cloud[RELAY], 5)
    tunnel = Tunnel(base, hub.state.hub_id)
    await tunnel.start()
    phone.base = f"https://127.0.0.1:{tunnel.port}"
    yield type("W", (), dict(cloud=cloud, store=store, shop=shop, base=base, hub=hub, desktop=desktop, phone=phone, tunnel=tunnel))
    await tunnel.close()
    await phone.close()
    await desktop.http.close()
    await hub.stop()
    await server.close()


async def test_phone_reaches_the_shop_through_the_cloud(world):
    phone = world.phone
    assert (await phone.login())[0] == 200
    status, me = await phone.api("GET", "/api/me")
    assert status == 200, me
    assert (await phone.api("GET", "/api/me"))[0] == 200            # a second connection through the pipe


async def test_revoked_phone_is_refused_through_the_relay(world):
    phone = world.phone
    assert (await phone.login())[0] == 200
    status, _, _ = await world.desktop.local("POST", f"/local/devices/{phone.device_id}/revoke", {"reason": "lost"})
    assert status == 200
    status, body = await phone.api("GET", "/api/me")
    assert status == 401 and body["code"] == "device_revoked"


async def test_pairing_is_refused_through_the_relay(world):
    status, body = await world.phone.signed("POST", "/v1/pairing/claim", {"pairing_id": "x", "code": "y"}, embed=True)
    assert status == 403 and body["code"] == "pair_on_wifi"
    status, body = await world.phone.signed("POST", "/v1/hub/certificate", {})
    assert status == 403 and body["code"] == "pair_on_wifi"


async def test_offline_hub_closes_with_4404(world):
    async with aiohttp.ClientSession() as http, http.ws_connect(world.base.replace("http", "ws", 1) + "/v1/relay/phone/hub_nobody") as ws:
        await ws.receive()
        assert ws.close_code == 4404


async def test_a_second_agent_cannot_take_the_hub_id(world):
    agent, token = world.store.enroll_agent(world.store.create_enrollment_code(world.shop["id"]), "2.0.0")
    headers = {"X-Munshi-Agent": agent["id"], "Authorization": f"Bearer {token}"}
    async with aiohttp.ClientSession() as http:
        with pytest.raises(aiohttp.WSServerHandshakeError) as err:
            await http.ws_connect(world.base.replace("http", "ws", 1) + "/v1/relay/hub", params={"hub_id": world.hub.state.hub_id}, headers=headers)
        assert err.value.status == 409
        with pytest.raises(aiohttp.WSServerHandshakeError) as err:      # and no link at all is refused
            await http.ws_connect(world.base.replace("http", "ws", 1) + "/v1/relay/hub", params={"hub_id": "h"})
        assert err.value.status == 401
