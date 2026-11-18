"""End-to-end against a real Munshi server: login, lockout, validation, and the onboarding helpers.

The tests that drove the old connector agent over /agent/ws -- enrollment, the owner flow, reconnection, token
rotation, revocation and staged agent updates -- went with that agent. The POS agent that replaced it runs inside the
shop server (agent/munshi_agent/pos), so there is no connection to test; tests/test_shop_live.py runs every screen
through it against the real NexoPOS database, and agent/tests/test_pos_agent.py covers the agent itself. The
fixtures here are shared with test_shop_live.py.
"""

import json

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from munshi_cloud.api import STORE
from munshi_cloud.app import Settings, create_app
from munshi_cloud.security import hash_password

from conftest import FakeLLM, interp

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
