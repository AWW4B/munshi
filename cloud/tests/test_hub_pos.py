"""Tests for the shop-side POS set-up routes and the CloudLink (hub/pos.py).

Each /api/pos/* route is owner-only and must be absent on the LAN listener.
CloudLink.enroll, unlink and report are tested against a fake aiohttp session.
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock

import pytest
from conftest import FakeLLM
from harness import make_env  # noqa: F401
from munshi_cloud.hub.pos import CloudLink


# ---------------------------------------------------------------------------
# CloudLink: file-based identity store
# ---------------------------------------------------------------------------

def test_cloud_link_starts_unlinked(tmp_path):
    link = CloudLink(tmp_path)
    assert not link.linked
    assert link.status() == {"linked": False, "cloud_url": None, "shop_name": None, "linked_at": None}


def test_cloud_link_save_and_reload(tmp_path):
    link = CloudLink(tmp_path)
    # Manually write data as enroll would
    link.data = {"cloud_url": "https://example.com", "agent_id": "ag1", "token": "tok1",
                 "shop_name": "Test Shop", "linked_at": 1_000_000.0}
    link._save()
    # Reload
    link2 = CloudLink(tmp_path)
    assert link2.linked
    assert link2.data["agent_id"] == "ag1"
    assert link2.data["cloud_url"] == "https://example.com"


def test_cloud_link_file_mode_600(tmp_path):
    link = CloudLink(tmp_path)
    link.data = {"cloud_url": "https://example.com", "agent_id": "ag1", "token": "tok1",
                 "shop_name": "Shop", "linked_at": 1_000_000.0}
    link._save()
    p = tmp_path / "cloud_link.json"
    if os.name != "nt":   # chmod 600 is a no-op on Windows but the call must not error
        mode = p.stat().st_mode & 0o777
        assert mode == 0o600, f"expected 600, got {oct(mode)}"


def test_cloud_link_export_sets_env_vars(tmp_path, monkeypatch):
    for k in ("MUNSHI_CLOUD_URL", "MUNSHI_CLOUD_AGENT_ID", "MUNSHI_CLOUD_AGENT_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    link = CloudLink(tmp_path)
    link.data = {"cloud_url": "https://c.example", "agent_id": "ag-x", "token": "tok-x",
                 "shop_name": "S", "linked_at": 1.0}
    link._export()
    assert os.environ.get("MUNSHI_CLOUD_URL") == "https://c.example"
    assert os.environ.get("MUNSHI_CLOUD_AGENT_ID") == "ag-x"
    assert os.environ.get("MUNSHI_CLOUD_AGENT_TOKEN") == "tok-x"


def test_cloud_link_unlink_clears_env_and_file(tmp_path, monkeypatch):
    link = CloudLink(tmp_path)
    link.data = {"cloud_url": "https://c.example", "agent_id": "ag", "token": "tok",
                 "shop_name": "S", "linked_at": 1.0}
    link._save()
    link.unlink()
    assert not link.linked
    assert not (tmp_path / "cloud_link.json").exists()
    assert not os.environ.get("MUNSHI_CLOUD_AGENT_TOKEN")


async def test_cloud_link_enroll_saves_credentials(tmp_path):
    """enroll() should POST to /api/agent/enroll, save the result, and export env vars."""
    response_body = {"agent_id": "ag-new", "token": "tok-new", "shop_name": "My Shop"}

    class FakeResp:
        status = 200
        async def json(self, content_type=None):
            return response_body

    class FakeSession:
        def __init__(self, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def post(self, url, **kw):
            class Ctx:
                async def __aenter__(self_inner): return FakeResp()
                async def __aexit__(self_inner, *a): return False
            return Ctx()

    link = CloudLink(tmp_path)
    result = await link.enroll("TESTCODE", "https://munshi-example.test", session_factory=FakeSession)
    assert result["linked"] is True
    assert link.data["agent_id"] == "ag-new"
    assert link.data["token"] == "tok-new"
    assert link.data["shop_name"] == "My Shop"


async def test_cloud_link_enroll_rejects_non_https(tmp_path):
    from munshi_agent.pos.agent import AgentError
    link = CloudLink(tmp_path)
    with pytest.raises(AgentError) as exc_info:
        await link.enroll("CODE", "http://evil.example.com")
    assert exc_info.value.code == "bad_link"


async def test_cloud_link_report_posts_to_cloud(tmp_path):
    """report() sends a POST to /api/agent/logs; network errors are silently swallowed."""
    posted = []

    class FakeResp:
        status = 200

    class FakeSession:
        def __init__(self, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def post(self, url, **kw):
            posted.append(url)
            class Ctx:
                async def __aenter__(self_inner): return FakeResp()
                async def __aexit__(self_inner, *a): return False
            return Ctx()

    link = CloudLink(tmp_path)
    link.data = {"cloud_url": "https://c.example", "agent_id": "ag", "token": "tok",
                 "shop_name": "S", "linked_at": 1.0}
    await link.report("info", "Connected.", "source", session_factory=FakeSession)
    assert any("/api/agent/logs" in u for u in posted)


async def test_cloud_link_report_silent_on_network_error(tmp_path):
    """A network error must not propagate."""
    import aiohttp

    class ErrorSession:
        def __init__(self, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def post(self, url, **kw):
            class Ctx:
                async def __aenter__(self_inner): raise aiohttp.ClientError("offline")
                async def __aexit__(self_inner, *a): return False
            return Ctx()

    link = CloudLink(tmp_path)
    link.data = {"cloud_url": "https://c.example", "agent_id": "ag", "token": "tok",
                 "shop_name": "S", "linked_at": 1.0}
    # Must not raise
    await link.report("error", "Failed.", session_factory=ErrorSession)


# ---------------------------------------------------------------------------
# /api/pos/* routes — auth and role checks
# ---------------------------------------------------------------------------

POS_OWNER_ROUTES = [
    ("GET", "/api/pos/candidates"),
    ("POST", "/api/pos/source"),
    ("GET", "/api/pos/mapping"),
    ("POST", "/api/pos/mapping"),
    ("POST", "/api/pos/tables"),
    ("POST", "/api/pos/glossary"),
    ("GET", "/api/pos/link"),
    ("POST", "/api/pos/link"),
    ("DELETE", "/api/pos/link"),
]

POS_READER_ROUTES = [
    ("GET", "/api/pos/status"),
    ("POST", "/api/pos/feedback"),
]


@pytest.fixture
async def hub(tmp_path):
    """A self-contained hub-role app with POS routes registered before startup."""
    import aiohttp
    from aiohttp.test_utils import TestServer
    from munshi_cloud.api import POS, STORE
    from munshi_cloud.app import Settings, create_app
    from munshi_cloud.hub.pos import LINK, CloudLink
    from munshi_cloud.security import hash_password

    llm = FakeLLM()
    app = create_app(Settings(db_path=str(tmp_path / "hub.sqlite"), role="hub"), llm=llm)

    # Attach a stub PosAgent before startup (routes registered inside install())
    agent_stub = MagicMock()
    agent_stub.status.return_value = {
        "connected": False, "source": None, "online": False, "datasets": [],
        "unavailable": {}, "needs_review": False, "tables_allowed": 0,
        "questions": False, "glossary": "",
    }
    agent_stub.candidates.return_value = {"candidates": []}
    agent_stub.mapping_view.return_value = {"connected": False}

    # install() sets app[LINK], app[POS].agent and registers routes
    directory = tmp_path / "agent"
    directory.mkdir()
    link = CloudLink(directory)
    app[LINK] = link
    app[POS].agent = agent_stub

    # Register routes manually (install() needs a shop_reader callback and starts up callbacks)
    from munshi_cloud.hub.pos import add_routes
    add_routes(app)

    store = app[STORE]
    tenant = store.create_tenant("Test", "pilot", 1000)
    shop = store.create_shop(tenant["id"], "Main")
    hashed = hash_password("pass123")
    store.create_user(tenant["id"], "owner1", hashed, "owner")

    server = TestServer(app)
    await server.start_server()
    http = aiohttp.ClientSession()
    base = str(server.make_url("")).rstrip("/")

    async with http.post(base + "/api/auth/login", json={"username": "owner1", "password": "pass123"}) as r:
        owner_token = (await r.json())["token"]

    class Ctx:
        def __init__(self):
            self.app = app
            self.store = store
            self.tenant = tenant
            self.shop = shop
            self.hashed = hashed
            self._base = base
            self._http = http
            self._owner_token = owner_token
            self.agent = agent_stub

        async def call(self, method, path, body=None, token=None):
            tok = self._owner_token if token is None else token
            headers = {"Authorization": f"Bearer {tok}"} if tok else {}
            async with self._http.request(method, self._base + path, json=body, headers=headers) as r:
                return r.status, await r.json()

        def add_user(self, username, role):
            return self.store.create_user(self.tenant["id"], username, self.hashed, role)

        async def login(self, username):
            async with self._http.post(self._base + "/api/auth/login",
                                       json={"username": username, "password": "pass123"}) as r:
                return (await r.json())["token"]

    ctx = Ctx()
    yield ctx
    await http.close()
    await server.close()


async def test_pos_status_requires_login(hub):
    status, body = await hub.call("GET", "/api/pos/status", token="")
    assert status == 401


async def test_pos_status_accessible_by_viewer(hub):
    hub.add_user("viewer1", "viewer")
    viewer_tok = await hub.login("viewer1")
    status, _ = await hub.call("GET", "/api/pos/status", token=viewer_tok)
    assert status == 200


async def test_pos_candidates_requires_owner(hub):
    hub.add_user("viewer1", "viewer")
    viewer_tok = await hub.login("viewer1")
    status, _ = await hub.call("GET", "/api/pos/candidates", token=viewer_tok)
    assert status == 403


async def test_pos_candidates_accessible_by_owner(hub):
    status, body = await hub.call("GET", "/api/pos/candidates")
    assert status == 200


async def test_pos_link_get_returns_link_status(hub):
    status, body = await hub.call("GET", "/api/pos/link")
    assert status == 200
    assert "linked" in body


async def test_pos_link_post_no_code_returns_400(hub):
    status, body = await hub.call("POST", "/api/pos/link", {"code": ""})
    assert status == 400


async def test_pos_link_delete_unlinks(hub, tmp_path):
    from munshi_cloud.hub.pos import LINK
    # Pre-link the CloudLink
    link = hub.app[LINK]
    link.data = {"cloud_url": "https://c.example", "agent_id": "ag", "token": "tok",
                 "shop_name": "S", "linked_at": 1.0}
    link.path = tmp_path / "cloud_link.json"
    link._save()
    status, body = await hub.call("DELETE", "/api/pos/link")
    assert status == 200
    assert body["linked"] is False


# ---------------------------------------------------------------------------
# LAN listener blocks /api/pos/* routes
# ---------------------------------------------------------------------------

async def test_lan_listener_blocks_pos_routes(make_env):
    """The Wi-Fi (LAN) listener must return 404 for /api/pos/* routes."""
    # We verify this by checking the _LAN_BLOCKED constant in server.py includes /api/pos/
    from munshi_cloud.hub.server import _LAN_BLOCKED
    assert any("pos" in prefix for prefix in _LAN_BLOCKED), \
        f"/api/pos/ must be in _LAN_BLOCKED; got {_LAN_BLOCKED}"


# ---------------------------------------------------------------------------
# aiconfig.for_shop_computer
# ---------------------------------------------------------------------------

def test_for_shop_computer_switches_all_model_configs_to_munshi_cloud():
    from munshi_cloud.aiconfig import AIConfig, for_shop_computer
    cfg = AIConfig()
    shop_cfg = for_shop_computer(cfg)
    for attr in ("primary", "memory_manager", "compaction"):
        mc = getattr(shop_cfg, attr)
        assert mc.provider == "munshi-cloud", f"{attr}.provider should be munshi-cloud"
        assert mc.model == "munshi-cloud", f"{attr}.model should be munshi-cloud"


def test_for_shop_computer_no_provider_key_needed(monkeypatch):
    from munshi_cloud.aiconfig import AIConfig, for_shop_computer
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("MUNSHI_CLOUD_AGENT_TOKEN", raising=False)
    cfg = for_shop_computer(AIConfig())
    # The token check uses MUNSHI_CLOUD_AGENT_TOKEN; without it configured=False is correct
    assert not cfg.primary.configured  # expected: not linked yet


# ---------------------------------------------------------------------------
# The "connected to the real server" light
# ---------------------------------------------------------------------------

class _Resp:
    def __init__(self, status=200, body=None):
        self.status, self._body = status, {"status": "ok"} if body is None else body

    async def json(self, content_type=None):
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _session(resp=None, error=None):
    class Session:
        def __init__(self, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *exc): return False
        def get(self, url):
            if error:
                raise error
            return resp or _Resp()
    return Session


@pytest.mark.asyncio
async def test_server_check_green_only_for_the_official_server_answering():
    from munshi_cloud.hub.pos import DEFAULT_CLOUD_URL, check_server
    out = await check_server(DEFAULT_CLOUD_URL, DEFAULT_CLOUD_URL, session_factory=_session())
    assert out["connected"] is True and out["reason"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("base,linked", [("http://127.0.0.1:8080", None), ("https://example.com", None), ("http://munshi-api-fast.duckdns.org", None),
                                         ("https://munshi-api-fast.duckdns.org", "https://example.com")])
async def test_server_check_red_for_any_other_server(base, linked):
    from munshi_cloud.hub.pos import check_server
    out = await check_server(base, linked, session_factory=_session())
    assert out["connected"] is False and out["reason"] == "not_official"


@pytest.mark.asyncio
async def test_server_check_red_when_unreachable_or_not_healthy():
    import aiohttp
    from munshi_cloud.hub.pos import DEFAULT_CLOUD_URL, check_server
    down = await check_server(DEFAULT_CLOUD_URL, session_factory=_session(error=aiohttp.ClientConnectionError()))
    assert down == {"connected": False, "host": "munshi-api-fast.duckdns.org", "reason": "unreachable"}
    odd = await check_server(DEFAULT_CLOUD_URL, session_factory=_session(_Resp(200, {"hello": "x"})))
    assert odd["connected"] is False and odd["reason"] == "bad_answer"


# ---------------------------------------------------------------------------
# The local incident log
# ---------------------------------------------------------------------------

def test_incident_log_records_and_takes_in_what_the_desktop_app_wrote(tmp_path):
    import json
    from munshi_cloud.incidents import IncidentLog
    hub = tmp_path / "hub"
    hub.mkdir()
    log = IncidentLog(hub / "incidents.sqlite")
    log.record("shop-server", "http_500", "Something went wrong", detail="GET /api/stock")
    (tmp_path / "incidents.jsonl").write_text(json.dumps({"at": 5.0, "source": "desktop", "code": "hub_start_failed", "message": "did not start", "detail": "No module"}) + "\nnot json\n")
    assert log.take_in(tmp_path / "incidents.jsonl") == 1 and not (tmp_path / "incidents.jsonl").exists()
    codes = [i["code"] for i in log.recent()]
    assert codes == ["http_500", "hub_start_failed"] or set(codes) == {"http_500", "hub_start_failed"}


async def test_a_server_error_response_is_recorded_and_a_good_one_is_not(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import make_mocked_request
    from munshi_cloud.incidents import INCIDENTS, IncidentLog, record_server_errors
    app = web.Application()
    app[INCIDENTS] = IncidentLog(tmp_path / "i.sqlite")

    async def failing(request):
        return web.json_response({"error": "The assistant is busy."}, status=503)

    async def fine(request):
        return web.json_response({"ok": True})

    await record_server_errors(make_mocked_request("GET", "/api/stock", app=app), failing)
    await record_server_errors(make_mocked_request("GET", "/api/stock", app=app), fine)
    rows = app[INCIDENTS].recent()
    assert [(r["code"], r["message"], r["detail"]) for r in rows] == [("http_503", "The assistant is busy.", "GET /api/stock")]
