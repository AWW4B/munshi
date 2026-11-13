"""End-to-end: real cloud server + real shop agent over WebSocket + real NexoPOS database.

Covers: enrollment, authenticated outbound connection, phone login, catalogue and
LLM-planned questions, local and cloud validation, tenant isolation, offline
handling, reconnection, token rotation, revocation, and staged agent updates.
"""

import asyncio
import hashlib
import json
import sqlite3

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from munshi_agent import __version__ as AGENT_VERSION
from munshi_agent import updater
from munshi_agent.__main__ import enroll
from munshi_agent.client import AgentClient, RestartRequested
from munshi_agent.config import ConfigStore
from munshi_cloud.api import HUB, STORE
from munshi_cloud.app import Settings, create_app
from munshi_cloud.gateway import AgentError, UpdateOffer
from munshi_cloud.security import hash_password

from conftest import FakeLLM, interp, make_package

STAFF_PASSWORD = "staff-password-123"
OWNER_PASSWORD = "owner-password-123"


class Cloud:
    def __init__(self, server: TestServer, http: aiohttp.ClientSession):
        self.server, self.http = server, http
        self.url = str(server.make_url("")).rstrip("/")

    @property
    def app(self):
        return self.server.app

    async def call(self, method, path, token=None, body=None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with self.http.request(method, self.url + path, json=body, headers=headers) as response:
            return response.status, await response.json()

    async def login(self, username, password):
        status, data = await self.call("POST", "/api/auth/login", body={"username": username, "password": password})
        assert status == 200, data
        return data["token"]


@pytest.fixture
async def cloud(tmp_path):
    spec = {"dataset": "sale_items", "select": [{"column": "product_name"}, {"column": "quantity", "agg": "sum", "as": "qty"}],
            "group_by": ["product_name"], "order_by": [{"field": "qty", "dir": "desc"}], "limit": 3}
    llm = FakeLLM(interpretation=interp(language="en", intent="query", action="spec", spec_json=json.dumps(spec), interpretation_english="Which items sold the most pieces"),
                  answer_template=RuntimeError("answers are written by code in these tests"))
    app = create_app(Settings(db_path=str(tmp_path / "cloud.sqlite")), llm=llm)
    app[STORE].create_user(None, "ops", hash_password(STAFF_PASSWORD), "staff")
    server = TestServer(app)
    await server.start_server()
    async with aiohttp.ClientSession() as http:
        yield Cloud(server, http)
    await server.close()


async def onboard(cloud: Cloud, staff: str, name: str) -> dict:
    _, tenant = await cloud.call("POST", "/api/admin/tenants", staff, {"name": name, "monthly_query_quota": 100})
    _, shop = await cloud.call("POST", f"/api/admin/tenants/{tenant['id']}/shops", staff, {"name": f"{name} Main"})
    status, _ = await cloud.call("POST", f"/api/admin/tenants/{tenant['id']}/users", staff, {"username": f"{name.lower()}-owner", "password": OWNER_PASSWORD, "role": "owner"})
    assert status == 201
    _, code = await cloud.call("POST", f"/api/admin/shops/{shop['id']}/enrollment-code", staff, {})
    return {"tenant": tenant, "shop": shop, "code": code["code"], "owner": f"{name.lower()}-owner"}


async def start_agent(cloud: Cloud, home, db, code):
    store = ConfigStore(home)
    await asyncio.to_thread(enroll, store, cloud.url, code, str(db))
    client = AgentClient(store)
    task = asyncio.create_task(client.run_forever())
    await asyncio.wait_for(client.connected.wait(), 10)
    return client, task, store


async def stop(client, task):
    client.stop()
    await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 10)


async def test_full_owner_flow(cloud, shop_db, tmp_path):
    staff = await cloud.login("ops", STAFF_PASSWORD)
    a = await onboard(cloud, staff, "Bilal")
    b = await onboard(cloud, staff, "Karachi")
    client, task, _ = await start_agent(cloud, tmp_path / "agent-a", shop_db, a["code"])
    try:
        owner = await cloud.login(a["owner"], OWNER_PASSWORD)
        status, me = await cloud.call("GET", "/api/me", owner)
        assert status == 200 and me["shops"][0]["online"] is True

        # Catalogue question, answered from the shop database through the agent.
        status, answer = await cloud.call("POST", "/api/ask", owner, {"question": "kis ne mujhe 1 hazaar se zyada dene hain?"})
        assert status == 200 and answer["route"] == "catalogue", answer
        direct = sqlite3.connect(shop_db).execute("SELECT COUNT(*) FROM nexopos_users WHERE owed_amount > 1000").fetchone()[0]
        assert len(answer["rows"]) == direct > 0
        assert answer["rows"] == sorted(answer["rows"], key=lambda r: -r[1])
        assert answer["answer"].startswith(f"Found {direct} records")

        # Question the catalogue cannot match: planned by the (stubbed) LLM, validated, run by the agent.
        status, answer = await cloud.call("POST", "/api/ask", owner, {"question": "which items sold the most pieces?"})
        assert status == 200 and answer["route"] == "llm" and answer["columns"] == ["product_name", "qty"], answer
        assert 1 <= len(answer["rows"]) <= 3

        # The agent rejects a disallowed spec even if the cloud were to forward one.
        with pytest.raises(AgentError) as rejected:
            await cloud.app[HUB].query(a["shop"]["id"], {"dataset": "sales", "select": [{"column": "password"}], "limit": 1})
        assert rejected.value.code == "rejected"

        # Tenant isolation: B's owner cannot reach A's shop, and B's own shop has no agent.
        owner_b = await cloud.login(b["owner"], OWNER_PASSWORD)
        status, data = await cloud.call("POST", "/api/ask", owner_b, {"question": "aaj ki bikri", "shop_id": a["shop"]["id"]})
        assert status == 404
        status, data = await cloud.call("POST", "/api/ask", owner_b, {"question": "aaj ki bikri"})
        assert status == 503 and "offline" in data["error"]

        # Owners cannot use admin endpoints; staff cannot ask shop questions.
        assert (await cloud.call("GET", "/api/admin/tenants", owner))[0] == 403
        assert (await cloud.call("POST", "/api/ask", staff, {"question": "aaj ki bikri"}))[0] == 403

        status, history = await cloud.call("GET", "/api/history", owner)
        assert [h["question"] for h in history][:2] == ["which items sold the most pieces?", "kis ne mujhe 1 hazaar se zyada dene hain?"]
        status, usage = await cloud.call("GET", "/api/admin/usage", staff)
        assert next(u for u in usage if u["tenant_id"] == a["tenant"]["id"])["ok"] == 2
    finally:
        await stop(client, task)


async def test_reconnect_rotate_and_revoke(cloud, shop_db, tmp_path):
    staff = await cloud.login("ops", STAFF_PASSWORD)
    a = await onboard(cloud, staff, "Lahore")
    client, task, store = await start_agent(cloud, tmp_path / "agent", shop_db, a["code"])
    try:
        hub = cloud.app[HUB]
        agent_id = store.load().agent_id

        # Internet drop: the cloud side closes the socket; the agent reconnects on its own.
        client.connected.clear()
        await hub.disconnect(agent_id)
        await asyncio.wait_for(client.connected.wait(), 10)
        assert hub.is_connected(a["shop"]["id"])

        # Token rotation: the agent stores the new token; the old one stops working.
        old_token = store.load_token()
        status, _ = await cloud.call("POST", f"/api/admin/agents/{agent_id}/rotate", staff, {})
        assert status == 200
        new_token = store.load_token()
        assert new_token != old_token
        assert cloud.app[STORE].authenticate_agent(agent_id, old_token) is None
        client.connected.clear()
        await hub.disconnect(agent_id)
        await asyncio.wait_for(client.connected.wait(), 10)

        # Revocation: the connection is closed and the agent is refused from then on.
        status, _ = await cloud.call("POST", f"/api/admin/agents/{agent_id}/revoke", staff, {})
        assert status == 200
        result = await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 15)
        assert type(result[0]).__name__ == "FatalAuthError"
        assert not hub.is_connected(a["shop"]["id"])

        # The enrollment code was single use.
        with pytest.raises(SystemExit):
            await asyncio.to_thread(enroll, ConfigStore(tmp_path / "again"), cloud.url, a["code"], str(shop_db))
    finally:
        client.stop()


async def test_staged_update_and_version_gate(cloud, shop_db, tmp_path):
    staff = await cloud.login("ops", STAFF_PASSWORD)
    a = await onboard(cloud, staff, "Multan")

    package = make_package({"munshi_agent/__init__.py": '__version__ = "9.0.0"\n'})

    async def serve_package(_):
        return web.Response(body=package)

    # Update packages come from a separate download host, as in production.
    downloads_app = web.Application()
    downloads_app.router.add_get("/agent-9.0.0.zip", serve_package)
    downloads = TestServer(downloads_app)
    await downloads.start_server()
    cloud.app[HUB].update = UpdateOffer("9.0.0", str(downloads.make_url("/agent-9.0.0.zip")), hashlib.sha256(package).hexdigest())

    store = ConfigStore(tmp_path / "agent")
    await asyncio.to_thread(enroll, store, cloud.url, a["code"], str(shop_db))
    client = AgentClient(store)
    with pytest.raises(RestartRequested):
        await asyncio.wait_for(client.run_forever(), 20)
    assert updater.select_code_path(store.home).name == "9.0.0"
    assert AGENT_VERSION == "1.0.0"
    await downloads.close()

    # Without an update on offer, agents below the minimum version are refused.
    cloud.app[HUB].update = None
    cloud.app[HUB].min_agent_version = "2.0.0"
    client = AgentClient(store)
    task = asyncio.create_task(client.run_forever())
    await asyncio.sleep(1.5)
    assert not client.connected.is_set()
    await stop(client, task)


async def test_login_lockout_and_validation(cloud):
    for _ in range(5):
        status, _ = await cloud.call("POST", "/api/auth/login", body={"username": "ops", "password": "wrong"})
        assert status == 401
    status, data = await cloud.call("POST", "/api/auth/login", body={"username": "ops", "password": STAFF_PASSWORD})
    assert status == 423
    status, _ = await cloud.call("POST", "/api/auth/login", body={"username": "nobody", "password": "x"})
    assert status == 401
    async with cloud.http.post(cloud.url + "/api/auth/login", data="not json", headers={"Content-Type": "application/json"}) as response:
        assert response.status == 400
    async with cloud.http.get(cloud.url + "/app/") as response:
        assert response.status == 200 and "default-src 'self'" in response.headers["Content-Security-Policy"]
