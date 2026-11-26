"""AI is a paid feature approved by an admin (accessapi.py, entitlements.py) and the admin portal's full AI log (agentproxy.requests_report,
adminapi ai_* endpoints, hub/reporter.py).

A real cloud-role app and a real hub-role app run side by side on test servers; the hub reaches the cloud over HTTP with an enrolled agent
token, exactly as a shop computer does. No model is called: the proxy is given a scripted FakeLLM.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime

import aiohttp
import pytest
from aiohttp.test_utils import TestServer
from conftest import FakeLLM
from munshi_cloud import entitlements
from munshi_cloud.agentproxy import AGENT_LLM
from munshi_cloud.api import STORE, TELEMETRY
from munshi_cloud.app import Settings, create_app
from munshi_cloud.hub.reporter import install_reporter
from munshi_cloud.llm import CallRecord, Trace
from munshi_cloud.reminders import shop_tz
from munshi_cloud.security import hash_password

PASSWORD = "pass12345"
CHAT = {"messages": [{"role": "user", "content": "How much did I sell today?"}]}


class World:
    """One Munshi server, one enrolled shop computer's agent token, and (when asked for) a shop computer's own app."""

    def __init__(self):
        self.stopped = []

    async def call(self, method, path, body=None, token=None, headers=None, base=None):
        head = dict(headers or {})
        if token:
            head["Authorization"] = f"Bearer {token}"
        async with self.http.request(method, (base or self.url) + path, json=body, headers=head) as r:
            try:
                return r.status, await r.json()
            except aiohttp.ContentTypeError:
                return r.status, None

    def agent(self, method, path, body=None):
        return self.call(method, path, body, headers={"X-Munshi-Agent": self.agent_id, "Authorization": f"Bearer {self.agent_token}"})

    async def login(self, username, base=None):
        status, body = await self.call("POST", "/api/auth/login", {"username": username, "password": PASSWORD}, base=base)
        assert status == 200, body
        return body["token"]

    def report(self, **over):
        row = {"id": "req_" + over.pop("rid", "a1"), "created_at": time.time(), "channel": "text", "route": "agent", "status": "ok", "language": "ur", "query": "aaj ki sale kitni hai",
               "output": "Aaj ki sale 24,000 rupay hai.", "model": "gpt-test", "input_tokens": 120, "output_tokens": 30, "cost_usd": 0.0012, "ttft_ms": 400, "total_ms": 1500,
               "user_label": "owner1", **over}
        return {"request": row, "calls": [{"component": "interpreter", "model": "gpt-test", "status": "ok", "input_tokens": 100, "output_tokens": 20, "ttft_ms": 400, "total_ms": 900},
                                           {"component": "composer", "model": "gpt-test", "status": "ok", "input_tokens": 20, "output_tokens": 10, "ttft_ms": 200, "total_ms": 500}]}


@pytest.fixture
async def world(tmp_path, monkeypatch):
    for name in ("MUNSHI_CLOUD_URL", "MUNSHI_CLOUD_AGENT_ID", "MUNSHI_CLOUD_AGENT_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    w = World()
    llm = FakeLLM()
    llm.script["reply"] = "an answer"
    app = create_app(Settings(db_path=str(tmp_path / "cloud.sqlite"), role="cloud"), llm=llm)
    app[AGENT_LLM] = llm
    w.app, w.store = app, app[STORE]
    w.tenant = w.store.create_tenant("Bilal Medical", "pilot", quota=100)
    w.shop = w.store.create_shop(w.tenant["id"], "Main Branch")
    w.store.create_user(w.tenant["id"], "owner1", hash_password(PASSWORD), "owner")
    w.store.create_user(None, "admin1", hash_password(PASSWORD), "admin")
    w.store.create_user(None, "staff1", hash_password(PASSWORD), "staff")
    agent, w.agent_token = w.store.enroll_agent(w.store.create_enrollment_code(w.shop["id"]), "2.0.0")
    w.agent_id = agent["id"]
    server = TestServer(app)
    await server.start_server()
    w.server, w.url = server, str(server.make_url("")).rstrip("/")
    w.http = aiohttp.ClientSession()
    w.admin, w.staff, w.owner = await w.login("admin1"), await w.login("staff1"), await w.login("owner1")
    yield w
    await w.http.close()
    for stop in w.stopped:
        await stop()
    await server.close()


# ---------------------------------------------------------------------------- goal 3: AI is off until an admin approves it
async def test_a_new_shop_has_ai_off_and_the_proxy_says_why(world):
    status, body = await world.agent("POST", "/api/agent/chat", CHAT)
    assert status == 403 and body["code"] == "ai_not_approved" and "approval" in body["error"]
    assert entitlements.allowed(world.store, "ask", world.tenant["id"]) is False and entitlements.allowed(world.store, "voice", world.tenant["id"]) is False
    assert entitlements.allowed(world.store, "reports", world.tenant["id"]) is True            # only the assistant is a paid feature


async def test_the_whole_approval_flow_from_request_to_revoke(world):
    assert (await world.agent("GET", "/api/agent/access"))[1]["status"] == "none"
    status, body = await world.agent("POST", "/api/agent/access/request", {"note": "We want to try it", "username": "owner1"})
    assert status == 200 and body["status"] == "pending" and body["note"] == "We want to try it" and body["requested_at"]
    assert (await world.agent("POST", "/api/agent/access/request", {"note": "again"}))[1]["note"] == "We want to try it"          # asking twice does not stack requests
    assert len(world.store._all("SELECT 1 AS x FROM ai_access_requests")) == 1

    status, listing = await world.call("GET", "/api/admin/access-requests", token=world.staff)         # staff can look
    assert status == 200 and [r["tenant"] for r in listing["pending"]] == ["Bilal Medical"]
    pending = listing["pending"][0]
    assert pending["owner"] == "owner1" and pending["shop"] == "Main Branch" and pending["note"] == "We want to try it"
    assert (await world.call("POST", f"/api/admin/access-requests/{pending['id']}/approve", {}, token=world.staff))[0] == 403         # only an admin decides
    assert (await world.call("POST", f"/api/admin/access-requests/{pending['id']}/approve", {}, token=world.owner))[0] == 403

    status, done = await world.call("POST", f"/api/admin/access-requests/{pending['id']}/approve", {}, token=world.admin)
    assert status == 200 and done["status"] == "approved"
    state = (await world.agent("GET", "/api/agent/access"))[1]
    assert state["status"] == "approved" and state["decided_at"]
    assert entitlements.allowed(world.store, "ask", world.tenant["id"]) and entitlements.allowed(world.store, "voice", world.tenant["id"])
    assert {o["reason"] for o in entitlements.active_ai_overrides(world.store, world.tenant["id"])} == {"Approved AI access"}
    assert (await world.agent("POST", "/api/agent/chat", CHAT))[0] == 200                                    # asking works with no reinstall
    assert (await world.call("POST", f"/api/admin/access-requests/{pending['id']}/approve", {}, token=world.admin))[0] == 404          # already decided

    listing = (await world.call("GET", "/api/admin/access-requests", token=world.admin))[1]
    assert listing["pending"] == [] and [a["tenant"] for a in listing["approved"]] == ["Bilal Medical"]

    assert (await world.call("POST", f"/api/admin/access/{world.tenant['id']}/revoke", {}, token=world.staff))[0] == 403
    assert (await world.call("POST", f"/api/admin/access/{world.tenant['id']}/revoke", {}, token=world.admin))[0] == 200
    assert (await world.agent("POST", "/api/agent/chat", CHAT))[1]["code"] == "ai_not_approved"
    assert (await world.agent("GET", "/api/agent/access"))[1]["status"] == "none"
    assert (await world.call("POST", f"/api/admin/access/{world.tenant['id']}/revoke", {}, token=world.admin))[0] == 404          # nothing left to revoke
    assert (await world.agent("POST", "/api/agent/access/request", {}))[1]["status"] == "pending"            # and the owner can ask again

    actions = [a["action"] for a in world.store.audit_entries(50)]
    for expected in ("ai_access.request", "ai_access.approve", "ai_access.revoke", "entitlement.set", "entitlement.clear"):
        assert expected in actions, (expected, actions)


async def test_a_denied_request_is_shown_with_the_reply_and_can_be_asked_again(world):
    await world.agent("POST", "/api/agent/access/request", {"note": "please"})
    request_id = (await world.call("GET", "/api/admin/access-requests", token=world.admin))[1]["pending"][0]["id"]
    assert (await world.call("POST", f"/api/admin/access-requests/{request_id}/deny", {"note": "Not in the pilot yet"}, token=world.admin))[0] == 200
    state = (await world.agent("GET", "/api/agent/access"))[1]
    assert state["status"] == "denied" and state["decision_note"] == "Not in the pilot yet" and state["decided_at"]
    assert (await world.agent("POST", "/api/agent/chat", CHAT))[1]["code"] == "ai_not_approved"
    assert "ai_access.deny" in [a["action"] for a in world.store.audit_entries(20)]
    assert (await world.agent("POST", "/api/agent/access/request", {"note": "second try"}))[1]["status"] == "pending"
    assert (await world.call("GET", "/api/admin/access-requests", token=world.admin))[1]["decided"][0]["status"] == "denied"


async def test_the_access_routes_refuse_strangers(world):
    for method, path in (("GET", "/api/agent/access"), ("POST", "/api/agent/access/request"), ("POST", "/api/agent/requests")):
        status, _ = await world.call(method, path, {}, headers={"X-Munshi-Agent": world.agent_id, "Authorization": "Bearer wrong"})
        assert status == 401, path
    assert (await world.call("GET", "/api/admin/access-requests"))[0] == 401
    assert (await world.call("GET", "/api/admin/access-requests", token=world.owner))[0] == 403


async def test_a_signed_in_owner_on_the_server_can_ask_and_see_the_status(world):
    assert (await world.call("GET", "/api/ai-access", token=world.owner))[1]["status"] == "none"
    status, body = await world.call("POST", "/api/ai-access/request", {"note": "hi"}, token=world.owner)
    assert status == 200 and body["status"] == "pending"
    assert (await world.call("GET", "/api/ai-access", token=world.staff))[0] == 403


# ---------------------------------------------------------------------------- goal 4: requests reported by the shop computer
async def test_a_reported_request_is_stored_with_the_agents_shop_and_replaced_by_a_second_report(world):
    status, _ = await world.agent("POST", "/api/agent/requests", world.report())
    assert status == 200
    row = world.store._one("SELECT * FROM ai_requests WHERE id = 'req_a1'")
    assert row["tenant_id"] == world.tenant["id"] and row["shop_id"] == world.shop["id"] and row["query"] == "aaj ki sale kitni hai" and row["output"].startswith("Aaj ki sale")
    assert row["channel"] == "text" and row["input_tokens"] == 120 and row["ttft_ms"] == 400 and row["user_label"] == "owner1"
    assert len(world.store._all("SELECT 1 AS x FROM ai_calls WHERE request_id = 'req_a1'")) == 2
    # feedback arrives later: the same id is sent again and the row is replaced, not duplicated
    await world.agent("POST", "/api/agent/requests", world.report(user_corrected=1, feedback="corrected"))
    assert len(world.store._all("SELECT 1 AS x FROM ai_requests WHERE id = 'req_a1'")) == 1
    assert len(world.store._all("SELECT 1 AS x FROM ai_calls WHERE request_id = 'req_a1'")) == 2
    again = world.store._one("SELECT * FROM ai_requests WHERE id = 'req_a1'")
    assert again["user_corrected"] == 1 and again["feedback"] == "corrected"


async def test_a_report_cannot_claim_another_shops_tenant_the_proxy_channel_or_a_stolen_id(world):
    forged = world.report(rid="b1", tenant_id="someone-else", shop_id="other-shop", channel="agent")
    assert (await world.agent("POST", "/api/agent/requests", forged))[0] == 200
    row = world.store._one("SELECT * FROM ai_requests WHERE id = 'req_b1'")
    assert row["tenant_id"] == world.tenant["id"] and row["shop_id"] == world.shop["id"] and row["channel"] == "text"
    other = world.store.create_tenant("Other Shop", "pilot", 10)
    other_shop = world.store.create_shop(other["id"], "Other Main")
    agent2, token2 = world.store.enroll_agent(world.store.create_enrollment_code(other_shop["id"]), "2.0.0")
    status, body = await world.call("POST", "/api/agent/requests", world.report(rid="b1", query="overwritten"), headers={"X-Munshi-Agent": agent2["id"], "Authorization": f"Bearer {token2}"})
    assert status == 409
    assert world.store._one("SELECT query FROM ai_requests WHERE id = 'req_b1'")["query"] == "aaj ki sale kitni hai"
    assert (await world.agent("POST", "/api/agent/requests", {"request": {"id": "bad id!"}}))[0] == 400
    assert (await world.agent("POST", "/api/agent/requests", {"request": {"id": "x" * 70}}))[0] == 400


async def test_keys_in_a_reported_reply_never_reach_the_database(world):
    await world.agent("POST", "/api/agent/requests", world.report(rid="s1", output="the key is sk-abcdefghijklmnopqrstuvwxyz123456 ok"))
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in world.store._one("SELECT output FROM ai_requests WHERE id = 'req_s1'")["output"]


async def test_the_admin_list_shows_reported_requests_and_not_the_proxys_own_rows(world):
    entitlements.approve_ai(world.store, world.tenant["id"], "admin")
    await world.agent("POST", "/api/agent/chat", CHAT)                                       # the proxy writes its own per-call row (channel 'agent')
    assert world.store._all("SELECT 1 AS x FROM ai_requests WHERE channel = 'agent'")
    await world.agent("POST", "/api/agent/requests", world.report(rid="l1"))
    await world.agent("POST", "/api/agent/requests", world.report(rid="l2", channel="voice", status="error", query="sugar kitni hai", output=None, error="timeout", total_ms=9000, created_at=time.time() - 86400 * 3))
    status, data = await world.call("GET", "/api/admin/ai/requests", token=world.staff)
    assert status == 200 and data["total"] == 2 and [i["id"] for i in data["items"]] == ["req_l1", "req_l2"]
    first = data["items"][0]
    assert first["shop"] == "Main Branch" and first["tenant"] == "Bilal Medical" and first["user"] == "owner1" and first["question"] == "aaj ki sale kitni hai"
    assert first["input_tokens"] == 120 and first["ttft_ms"] == 400 and first["total_ms"] == 1500 and first["cost_usd"] == pytest.approx(0.0012)
    assert data["shops"][0]["id"] == world.shop["id"] and "ok" in data["statuses"] and "error" in data["statuses"]

    async def ids(query):
        return [i["id"] for i in (await world.call("GET", "/api/admin/ai/requests?" + query, token=world.admin))[1]["items"]]

    assert await ids("status=problems") == ["req_l2"] and await ids("status=ok") == ["req_l1"]
    assert await ids("channel=voice") == ["req_l2"] and await ids(f"shop={world.shop['id']}") == ["req_l1", "req_l2"] and await ids("shop=nope") == []
    assert await ids("q=SUGAR") == ["req_l2"] and await ids("q=24,000") == ["req_l1"]
    today = datetime.now(shop_tz()).strftime("%Y-%m-%d")
    assert await ids(f"from={today}&to={today}") == ["req_l1"]
    assert await ids("limit=1") == ["req_l1"] and await ids("limit=1&page=2") == ["req_l2"] and await ids("limit=1&page=3") == []
    assert (await world.call("GET", "/api/admin/ai/requests?limit=abc", token=world.admin))[0] == 400
    assert (await world.call("GET", "/api/admin/ai/requests", token=world.owner))[0] == 403


async def test_a_requests_detail_has_everything_and_the_proxy_rows_as_raw_calls(world):
    entitlements.approve_ai(world.store, world.tenant["id"], "admin")
    await world.agent("POST", "/api/agent/chat", CHAT)
    await world.agent("POST", "/api/agent/requests", world.report(rid="d1", stt_ms=350, tts_ms=700, needed_confirmation=1, confirmation_reason="amount is large",
                                                                  interpretation="sale of 500", feedback="down", transcript="aaj ki sale"))
    status, d = await world.call("GET", "/api/admin/ai/requests/req_d1", token=world.staff)
    r = d["request"]
    assert status == 200 and r["query"] == "aaj ki sale kitni hai" and r["output"].startswith("Aaj ki sale") and r["interpretation"] == "sale of 500" and r["transcript"] == "aaj ki sale"
    assert (r["stt_ms"], r["tts_ms"], r["ttft_ms"], r["total_ms"]) == (350, 700, 400, 1500) and r["needed_confirmation"] == 1 and r["confirmation_reason"] == "amount is large" and r["feedback"] == "down"
    assert [c["component"] for c in d["calls"]] == ["interpreter", "composer"] and d["calls"][0]["input_tokens"] == 100
    assert d["tenant"] == "Bilal Medical" and d["shop"] == "Main Branch"
    assert len(d["raw_calls"]) == 1 and d["raw_calls"][0]["status"] == "ok"          # the proxy's own row for the same customer, only in here
    proxy_id = world.store._one("SELECT id FROM ai_requests WHERE channel = 'agent'")["id"]
    assert (await world.call("GET", f"/api/admin/ai/requests/{proxy_id}", token=world.admin))[0] == 404
    assert (await world.call("GET", "/api/admin/ai/requests/nope", token=world.admin))[0] == 404


async def test_metrics_per_day_and_per_shop(world):
    now = time.time()
    for rid, over in (("m1", {"total_ms": 1000, "ttft_ms": 100}), ("m2", {"total_ms": 2000, "ttft_ms": 200, "user_corrected": 1}),
                      ("m3", {"total_ms": 3000, "ttft_ms": 300, "status": "error", "needed_confirmation": 1}),
                      ("m4", {"total_ms": 4000, "ttft_ms": 400, "created_at": now - 2 * 86400, "input_tokens": 10, "output_tokens": 5, "cost_usd": 0.5})):
        await world.agent("POST", "/api/agent/requests", world.report(rid=rid, **over))
    status, m = await world.call("GET", "/api/admin/ai/metrics", token=world.staff)
    assert status == 200 and len(m["days"]) == 30 and m["days"][-1]["questions"] == 3
    today = m["days"][-1]
    assert today["failures"] == 1 and today["corrected"] == 1 and today["accuracy"] == pytest.approx(2 / 3, abs=1e-3) and today["confirmations"] == 1
    assert today["p50_ms"] == 2000 and today["p95_ms"] == 3000 and today["ttft_p50_ms"] == 200 and today["ttft_p95_ms"] == 300
    assert today["input_tokens"] == 360 and today["output_tokens"] == 90
    assert m["days"][-3]["questions"] == 1 and m["days"][-3]["cost_usd"] == pytest.approx(0.5) and m["days"][-2]["questions"] == 0 and m["days"][-2]["accuracy"] is None
    assert m["month"][0]["shop"] == "Main Branch" and m["month"][0]["questions"] >= 3
    assert (await world.call("GET", "/api/admin/ai/metrics", token=world.owner))[0] == 403


async def test_the_overview_and_quality_do_not_count_the_proxys_rows_twice(world):
    entitlements.approve_ai(world.store, world.tenant["id"], "admin")
    await world.agent("POST", "/api/agent/chat", CHAT)
    assert (await world.call("GET", "/api/admin/overview", token=world.staff))[1]["questionsToday"] == 0
    await world.agent("POST", "/api/agent/requests", world.report(rid="o1"))
    assert (await world.call("GET", "/api/admin/overview", token=world.staff))[1]["questionsToday"] == 1
    assert (await world.call("GET", "/api/admin/quality", token=world.staff))[0] == 200
    assert (await world.call("GET", "/api/admin/requests", token=world.staff))[1]["count"] == 1


async def test_billing_counts_what_the_server_paid_not_the_shop_computers_estimate(world):
    entitlements.approve_ai(world.store, world.tenant["id"], "admin")
    await world.agent("POST", "/api/agent/chat", CHAT)
    paid = sum(r["cost_usd"] for r in world.app[TELEMETRY].cost_by_tenant(0) if r["tenant_id"] == world.tenant["id"])
    await world.agent("POST", "/api/agent/requests", world.report(rid="c1", cost_usd=5.0))
    after = sum(r["cost_usd"] for r in world.app[TELEMETRY].cost_by_tenant(0) if r["tenant_id"] == world.tenant["id"])
    assert after == pytest.approx(paid)


# ---------------------------------------------------------------------------- the shop computer's side
@pytest.fixture
async def hub(world, tmp_path, monkeypatch):
    app = create_app(Settings(db_path=str(tmp_path / "hub.sqlite"), role="hub"), llm=FakeLLM())
    store = app[STORE]
    tenant = store.create_tenant("Bilal Medical", "pilot", 100)
    store.create_shop(tenant["id"], "Main Branch")
    owner = store.create_user(tenant["id"], "owner1", hash_password(PASSWORD), "owner")
    store.create_user(tenant["id"], "clerk1", hash_password(PASSWORD), "salesman")
    server = TestServer(app)
    await server.start_server()
    world.stopped.append(server.close)

    class Hub:
        pass

    h = Hub()
    h.app, h.store, h.tenant, h.owner_row = app, store, tenant, owner
    h.url = str(server.make_url("")).rstrip("/")
    h.owner, h.clerk = await world.login("owner1", base=h.url), await world.login("clerk1", base=h.url)
    h.link = lambda: (monkeypatch.setenv("MUNSHI_CLOUD_URL", world.url), monkeypatch.setenv("MUNSHI_CLOUD_AGENT_ID", world.agent_id), monkeypatch.setenv("MUNSHI_CLOUD_AGENT_TOKEN", world.agent_token))
    return h


async def test_a_shop_computer_that_is_not_linked_says_so_instead_of_failing(world, hub):
    status, body = await world.call("GET", "/api/ai-access", token=hub.owner, base=hub.url)
    assert status == 200 and body["status"] == "none" and body["linked"] is False
    status, body = await world.call("POST", "/api/ai-access/request", {"note": "x"}, token=hub.owner, base=hub.url)
    assert status == 409 and body["code"] == "not_linked"


async def test_the_shop_computer_asks_the_server_and_sees_each_status_change(world, hub):
    hub.link()
    status, body = await world.call("GET", "/api/ai-access", token=hub.clerk, base=hub.url)             # anyone in the shop can see the state
    assert status == 200 and body["status"] == "none" and body["linked"] is True
    assert (await world.call("POST", "/api/ai-access/request", {"note": "x"}, token=hub.clerk, base=hub.url))[0] == 403          # only the owner asks
    status, body = await world.call("POST", "/api/ai-access/request", {"note": "Please switch it on"}, token=hub.owner, base=hub.url)
    assert status == 200 and body["status"] == "pending" and body["note"] == "Please switch it on"
    assert world.store._one("SELECT username, note FROM ai_access_requests") == {"username": "owner1", "note": "Please switch it on"}
    assert (await world.call("GET", "/api/ai-access", token=hub.owner, base=hub.url))[1]["status"] == "pending"
    request_id = (await world.call("GET", "/api/admin/access-requests", token=world.admin))[1]["pending"][0]["id"]
    await world.call("POST", f"/api/admin/access-requests/{request_id}/approve", {}, token=world.admin)
    assert (await world.call("GET", "/api/ai-access", token=hub.owner, base=hub.url))[1]["status"] == "approved"


async def test_the_shop_computer_survives_a_server_that_cannot_be_reached(world, hub, monkeypatch):
    hub.link()
    monkeypatch.setenv("MUNSHI_CLOUD_URL", "http://127.0.0.1:9")
    status, body = await world.call("GET", "/api/ai-access", token=hub.owner, base=hub.url)
    assert status == 502 and "Could not reach Munshi" in body["error"]


async def test_the_hub_does_not_apply_the_plans_ai_off_default_to_its_own_screens(world, hub):
    """Approval lives on the server, which enforces it on every model call; the shop computer's own /api/ask must not refuse a shop
    that is simply not approved here (the server's refusal reaches the assistant instead), but an operator's explicit deny still stops it."""
    assert entitlements.allowed(hub.store, "ask", hub.tenant["id"]) is False
    assert entitlements.allowed(hub.store, "ask", hub.tenant["id"], hub=True) is True
    entitlements.set_override(hub.store, tenant_id=hub.tenant["id"], feature="ask", effect="deny", reason="invoice unpaid", set_by="ops")
    assert entitlements.allowed(hub.store, "ask", hub.tenant["id"], hub=True) is False


async def test_a_finished_request_on_the_shop_computer_appears_in_the_admin_portal(world, hub):
    hub.link()
    reporter = install_reporter(hub.app)
    telemetry = hub.app[TELEMETRY]
    trace = Trace()
    trace.add(CallRecord("interpreter", "munshi-cloud", "gpt-test", "ok", 100, 20, 380, 900, 0, 0.001))
    telemetry.record("req_hub1", trace, tenant_id=hub.tenant["id"], user_id=hub.owner_row["id"], channel="text", query="aaj ki sale", output="Aaj 24,000 hai", status="ok",
                     language="ur", route="agent", total_ms=1200)
    assert await asyncio.to_thread(reporter.flush)
    assert reporter.sent == 1
    status, data = await world.call("GET", "/api/admin/ai/requests", token=world.admin)
    item = data["items"][0]
    assert status == 200 and item["id"] == "req_hub1" and item["question"] == "aaj ki sale" and item["reply"] == "Aaj 24,000 hai" and item["user"] == "owner1"
    assert item["shop"] == "Main Branch" and item["total_ms"] == 1200 and item["input_tokens"] == 100 and item["model"] == "gpt-test"
    detail = (await world.call("GET", "/api/admin/ai/requests/req_hub1", token=world.admin))[1]
    assert [c["component"] for c in detail["calls"]] == ["interpreter"] and detail["calls"][0]["ttft_ms"] == 380

    # a thumbs-down on the shop computer is sent as an update of the same row
    assert telemetry.mark_feedback("req_hub1", hub.owner_row["id"], "corrected", corrected=True)
    assert await asyncio.to_thread(reporter.flush)
    detail = (await world.call("GET", "/api/admin/ai/requests/req_hub1", token=world.admin))[1]["request"]
    assert detail["user_corrected"] == 1 and detail["feedback"] == "corrected"
    assert len(world.store._all("SELECT 1 AS x FROM ai_requests WHERE id = 'req_hub1'")) == 1
    metrics = (await world.call("GET", "/api/admin/ai/metrics", token=world.admin))[1]["days"][-1]
    assert metrics["questions"] == 1 and metrics["accuracy"] == 0.0


async def test_reporting_never_blocks_or_breaks_a_request(world, hub, monkeypatch):
    reporter = install_reporter(hub.app)
    telemetry = hub.app[TELEMETRY]
    telemetry.record("req_unlinked", Trace(), tenant_id=hub.tenant["id"], user_id=hub.owner_row["id"], channel="text", query="q", output="a", status="ok")
    assert reporter.queued.qsize() == 0 and reporter.sent == 0                       # not linked: nothing is built or queued
    monkeypatch.setenv("MUNSHI_CLOUD_URL", "http://127.0.0.1:9")                      # linked, but the server is down: dropped, request unaffected
    monkeypatch.setenv("MUNSHI_CLOUD_AGENT_ID", "a")
    monkeypatch.setenv("MUNSHI_CLOUD_AGENT_TOKEN", "t")
    telemetry.record("req_down", Trace(), tenant_id=hub.tenant["id"], user_id=hub.owner_row["id"], channel="text", query="q", output="a", status="ok")
    assert await asyncio.to_thread(reporter.flush)
    assert reporter.sent == 0 and reporter.dropped == 1
    assert hub.app[TELEMETRY].store._one("SELECT status FROM ai_requests WHERE id = 'req_down'")["status"] == "ok"
    reporter.dropped = 0
    reporter.queued.maxsize = 1
    reporter.queued.put_nowait({})                                                    # a full queue drops instead of waiting
    start = time.perf_counter()
    for i in range(5):
        telemetry.record(f"req_full{i}", Trace(), tenant_id=hub.tenant["id"], user_id=hub.owner_row["id"], channel="text", query="q", output="a", status="ok")
    assert time.perf_counter() - start < 2


async def test_the_server_itself_does_not_install_the_reporter(world):
    assert install_reporter(world.app) is None and world.app[TELEMETRY].on_change is None
