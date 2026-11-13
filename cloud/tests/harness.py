"""Shared harness for the API-level tests: a real app with a scripted model and a scripted shop agent, no network."""

import json

import aiohttp
import pytest
from aiohttp.test_utils import TestServer
from conftest import FakeLLM
from munshi_cloud.api import HUB, STORE
from munshi_cloud.app import Settings, create_app
from munshi_cloud.security import hash_password

PASSWORD = "owner-password-123"
SALES = {"columns": ["total_sales", "number_of_sales", "on_credit"], "rows": [[24000.0, 7, 9000.0]], "truncated": False, "elapsed_ms": 4}


class Env:
    def __init__(self, server, http, llm, queries):
        self.server, self.http, self.llm, self.queries = server, http, llm, queries
        self.app = server.app
        self.url = str(server.make_url("")).rstrip("/")
        self.token = None

    async def call(self, method, path, body=None, token=None):
        bearer = self.token if token is None else token
        headers = {"Authorization": f"Bearer {bearer}"} if bearer else {}
        async with self.http.request(method, self.url + path, json=body, headers=headers) as r:
            return r.status, await r.json()

    async def ask(self, question, **extra):
        return await self.call("POST", "/api/ask", {"question": question, **extra})

    async def login(self, username, password=PASSWORD):
        status, data = await self.call("POST", "/api/auth/login", {"username": username, "password": password}, token="")
        assert status == 200, data
        return data["token"]

    async def other_tenant(self, name="Other Shop"):
        """A second, unrelated tenant with an owner. Returns (tenant, owner token)."""
        store = self.app[STORE]
        tenant = store.create_tenant(name, "pilot", 1000)
        store.create_shop(tenant["id"], f"{name} Main")
        store.create_user(tenant["id"], f"owner-{name.split()[0].lower()}", self.hashed, "owner")
        return tenant, await self.login(f"owner-{name.split()[0].lower()}")

    def add_user(self, username, role, tenant_id=None):
        return self.app[STORE].create_user(tenant_id or self.tenant["id"], username, self.hashed, role)

    def row(self, request_id):
        return self.app[STORE]._one("SELECT * FROM ai_requests WHERE id = ?", (request_id,))


@pytest.fixture
async def make_env(tmp_path):
    started = []

    async def build(llm: FakeLLM, results=None, quota=1000, speech=None, role="owner", messaging=None):
        queries = []
        app = create_app(Settings(db_path=str(tmp_path / f"c{len(started)}.sqlite")), llm=llm, speech=speech, messaging=messaging)
        store = app[STORE]
        tenant = store.create_tenant("Bilal Medical", "pilot", quota)
        shop = store.create_shop(tenant["id"], "Main")
        hashed = hash_password(PASSWORD)
        store.create_user(tenant["id"], "owner1", hashed, "owner")
        if role != "owner":
            store.create_user(tenant["id"], f"{role}1", hashed, role)
        script = list(results or [SALES]) if not callable(results) else None

        async def fake_query(shop_id, spec, timeout_s=20.0):
            queries.append(spec)
            if script is None:   # a callable answers each spec itself
                item = results(spec)
            else:
                item = script.pop(0) if len(script) > 1 else script[0]
            if isinstance(item, Exception):
                raise item
            return json.loads(json.dumps(item))

        app[HUB].query = fake_query
        server = TestServer(app)
        await server.start_server()
        http = aiohttp.ClientSession()
        started.append((server, http))
        env = Env(server, http, llm, queries)
        env.tenant, env.shop, env.hashed = tenant, shop, hashed
        env.token = await env.login("owner1" if role == "owner" else f"{role}1")
        return env

    yield build
    for server, http in started:
        await http.close()
        await server.close()




class FakeHttp:
    """Replaces aiohttp.ClientSession for provider tests: records every request, replays scripted (status, payload) responses."""

    def __init__(self, *responses):
        self.requests, self.responses = [], list(responses)

    def __call__(self, **kwargs):
        outer = self

        class Session:
            def __init__(self):
                self.auth = kwargs.get("auth")

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            def _call(self, method, url, **kw):
                outer.requests.append({"method": method, "url": url, "auth": self.auth, **kw})
                status, payload = outer.responses.pop(0) if outer.responses else (200, {})

                class Response:
                    pass

                response = Response()
                response.status = status

                async def json(content_type=None):
                    return payload

                async def read():
                    return payload

                response.json, response.read = json, read

                class Ctx:
                    async def __aenter__(self_inner):
                        return response

                    async def __aexit__(self_inner, *exc):
                        return False

                return Ctx()

            def post(self, url, **kw):
                return self._call("POST", url, **kw)

            def get(self, url, **kw):
                return self._call("GET", url, **kw)

        return Session()
