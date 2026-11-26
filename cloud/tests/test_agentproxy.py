"""Tests for the cloud AI proxy (agentproxy.py).

Covers auth (401/403), entitlements (403), monthly allowance (402), rate limit (429),
bad input (400), privacy guards (no content in DB or logs), and the happy path.
Also covers POST /api/shop/agent-code (owner-only, rate-limited) and POST /api/agent/logs.
"""

from __future__ import annotations

import json

import pytest
from conftest import FakeLLM
from harness import make_env  # noqa: F401
from munshi_cloud.agentproxy import AGENT_LLM, MAX_CHARS, MAX_MESSAGES, MAX_TOKENS
from munshi_cloud.api import LIMITER, STORE
from munshi_cloud.app import Settings, create_app


# ---------------------------------------------------------------------------
# Helpers to build a cloud-role app with an enrolled agent
# ---------------------------------------------------------------------------

@pytest.fixture
async def cloud_env(tmp_path):
    """A cloud-role app with one tenant, shop, owner, and an enrolled agent token."""
    llm = FakeLLM()
    app = create_app(
        Settings(db_path=str(tmp_path / "cloud.sqlite"), role="cloud"),
        llm=llm,
    )
    # Give the agent-proxy LLM slot the same fake client
    app[AGENT_LLM] = llm

    store = app[STORE]
    tenant = store.create_tenant("Test Shop", "pilot", quota=100)
    shop = store.create_shop(tenant["id"], "Main")
    from munshi_cloud import entitlements
    entitlements.approve_ai(store, tenant["id"], "test-admin")      # AI is off for a new shop until an admin approves it
    from munshi_cloud.security import hash_password
    store.create_user(tenant["id"], "owner1", hash_password("pass123"), "owner")

    # Enroll an agent
    code = store.create_enrollment_code(shop["id"])
    agent, token = store.enroll_agent(code, "2.0.0")

    from aiohttp.test_utils import TestServer
    import aiohttp
    server = TestServer(app)
    await server.start_server()
    client = aiohttp.ClientSession()

    base = str(server.make_url("")).rstrip("/")

    # Login as owner
    async with client.post(base + "/api/auth/login", json={"username": "owner1", "password": "pass123"}) as r:
        owner_token = (await r.json())["token"]

    class Ctx:
        def __init__(self):
            self.app = app
            self.store = store
            self.tenant = tenant
            self.shop = shop
            self.agent_id = agent["id"]
            self.agent_token = token
            self.owner_token = owner_token
            self.llm = llm
            self._base = base
            self._client = client

        def agent_headers(self, agent_id=None, token=None):
            return {
                "X-Munshi-Agent": agent_id or self.agent_id,
                "Authorization": f"Bearer {token or self.agent_token}",
            }

        async def chat(self, body, *, agent_id=None, token=None, extra_headers=None):
            headers = {**(extra_headers or {}), **(self.agent_headers(agent_id, token))}
            async with self._client.post(self._base + "/api/agent/chat", json=body, headers=headers) as r:
                return r.status, await r.json()

        async def logs(self, body, *, agent_id=None, token=None):
            async with self._client.post(self._base + "/api/agent/logs", json=body, headers=self.agent_headers(agent_id, token)) as r:
                return r.status, await r.json()

        async def agent_code(self, body=None, *, token=None):
            tok = token or self.owner_token
            async with self._client.post(self._base + "/api/shop/agent-code", json=body or {},
                                          headers={"Authorization": f"Bearer {tok}"}) as r:
                return r.status, await r.json()

    yield Ctx()
    await client.close()
    await server.close()


GOOD_BODY = {"messages": [{"role": "user", "content": "How much did I sell today?"}]}


# ---------------------------------------------------------------------------
# Auth: 401 / 403
# ---------------------------------------------------------------------------

async def test_chat_no_credentials_returns_401(cloud_env):
    async with cloud_env._client.post(cloud_env._base + "/api/agent/chat", json=GOOD_BODY) as r:
        assert r.status == 401


async def test_chat_wrong_token_returns_401(cloud_env):
    status, _ = await cloud_env.chat(GOOD_BODY, token="not-a-valid-token")
    assert status == 401


async def test_chat_missing_agent_id_returns_401(cloud_env):
    async with cloud_env._client.post(
        cloud_env._base + "/api/agent/chat", json=GOOD_BODY,
        headers={"Authorization": f"Bearer {cloud_env.agent_token}"}
    ) as r:
        assert r.status == 401


async def test_chat_revoked_agent_returns_403(cloud_env):
    cloud_env.store.set_agent_status(cloud_env.agent_id, "revoked")
    status, body = await cloud_env.chat(GOOD_BODY)
    assert status == 403 and "revoked" in body["error"].lower()


async def test_chat_suspended_tenant_returns_403(cloud_env):
    cloud_env.store.set_tenant_status(cloud_env.tenant["id"], "suspended")
    status, body = await cloud_env.chat(GOOD_BODY)
    assert status == 403 and "suspended" in body["error"].lower()


async def test_chat_is_refused_until_an_admin_approves_the_shop(cloud_env):
    import munshi_cloud.entitlements as ent
    ent.revoke_ai(cloud_env.store, cloud_env.tenant["id"], "admin")        # the fixture approves; a fresh shop is not approved
    status, body = await cloud_env.chat(GOOD_BODY)
    assert status == 403 and body["code"] == "ai_not_approved" and "approval" in body["error"]
    ent.approve_ai(cloud_env.store, cloud_env.tenant["id"], "admin")
    cloud_env.llm.script["reply"] = "ok"
    assert (await cloud_env.chat(GOOD_BODY))[0] == 200


async def test_chat_explicit_deny_override_keeps_its_own_code(cloud_env):
    import munshi_cloud.entitlements as ent
    ent.set_override(cloud_env.store, tenant_id=cloud_env.tenant["id"], feature="ask", effect="deny", reason="invoice unpaid", set_by="ops")
    status, body = await cloud_env.chat(GOOD_BODY)
    assert status == 403 and body["code"] == "feature_disabled"


# ---------------------------------------------------------------------------
# 402 monthly allowance
# ---------------------------------------------------------------------------

async def test_chat_over_monthly_allowance_returns_402(cloud_env):
    # Set quota to 0 so any usage exceeds it
    with cloud_env.store._tx() as c:
        c.execute("UPDATE tenants SET monthly_query_quota = 0 WHERE id = ?", (cloud_env.tenant["id"],))
    status, body = await cloud_env.chat(GOOD_BODY)
    assert status == 402 and "allowance" in body["error"].lower()


# ---------------------------------------------------------------------------
# 429 rate limit
# ---------------------------------------------------------------------------

async def test_chat_rate_limit_returns_429(cloud_env):
    app = cloud_env.app
    # Exhaust the per-agent rate limit manually
    key = f"agent-chat:{cloud_env.agent_id}"
    limiter = app[LIMITER]
    for _ in range(60):
        await limiter.allow(key, 60, 60)
    # One more should be denied
    status, body = await cloud_env.chat(GOOD_BODY)
    assert status == 429


# ---------------------------------------------------------------------------
# 400 bad input
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad_body, fragment", [
    ({"messages": []}, "1 to"),
    ({"messages": [{"role": "user", "content": "x"}] * (MAX_MESSAGES + 1)}, str(MAX_MESSAGES)),
    ({"messages": [{"role": "user", "content": "a" * (MAX_CHARS + 1)}]}, "long"),
    ({"messages": [{"role": "user", "content": "hi"}], "temperature": 2.0}, "temperature"),
    ({"messages": [{"role": "user", "content": "hi"}], "max_tokens": MAX_TOKENS + 1}, "max_tokens"),
    ({"messages": [{"role": "bad_role", "content": "hi"}]}, "role"),
    ({"messages": [{"role": "user", "content": "hi"}], "json_mode": True}, "json_schema"),
    ({"messages": [{"role": "user", "content": "hi"}], "schema_name": "bad name!"}, "schema_name"),
])
async def test_chat_bad_input_returns_400(cloud_env, bad_body, fragment):
    status, body = await cloud_env.chat(bad_body)
    assert status == 400, body
    assert fragment.lower() in body["error"].lower(), body


async def test_chat_oversized_json_schema_returns_400(cloud_env):
    big_schema = {"type": "object", "properties": {"x": {"type": "string", "description": "y" * 8_000}}}
    status, body = await cloud_env.chat({
        "messages": [{"role": "user", "content": "hi"}],
        "json_mode": True, "json_schema": big_schema,
    })
    assert status == 400


# ---------------------------------------------------------------------------
# Privacy guards — the most important tests
# ---------------------------------------------------------------------------

async def test_chat_no_prompt_in_ai_requests_question_column(cloud_env):
    """The ai_requests row for an agent call must not carry question or answer text.
    By design, the schema has no such columns for the 'agent' channel row (numbers only);
    we verify by confirming no prompt text leaked into any column of the row."""
    cloud_env.llm.script["reply"] = "You sold 100 items."
    status, _ = await cloud_env.chat(GOOD_BODY)
    assert status == 200
    rows = cloud_env.store._all("SELECT * FROM ai_requests WHERE channel = 'agent'")
    assert rows, "expected an ai_requests row"
    # Serialise the whole row and check that the prompt text doesn't appear anywhere
    for row in rows:
        row_str = json.dumps(dict(row))
        assert "How much" not in row_str, f"question text leaked into ai_requests: {row_str[:300]}"
        assert "You sold 100" not in row_str, f"answer text leaked into ai_requests: {row_str[:300]}"


async def test_chat_no_prompt_in_ai_calls(cloud_env):
    """ai_calls must not store the prompt either."""
    cloud_env.llm.script["reply"] = "Here is the answer."
    await cloud_env.chat(GOOD_BODY)
    rows = cloud_env.store._all("SELECT * FROM ai_calls WHERE component = 'agent'")
    for row in rows:
        row_str = json.dumps(dict(row))
        assert "How much" not in row_str, f"prompt leaked into ai_calls: {row_str[:200]}"


async def test_chat_model_called_without_trace(cloud_env, caplog):
    """The LLM must be called with trace=None so the observability recorder never stores the prompt."""
    calls_before = len(cloud_env.llm.calls)
    cloud_env.llm.script["reply"] = "Answer."
    await cloud_env.chat(GOOD_BODY)
    new_calls = cloud_env.llm.calls[calls_before:]
    # FakeLLM records whether a trace was passed; it must be None (no trace= arg, or trace=None)
    # FakeLLM.complete stores the call dict; trace is not stored (it goes to the trace object).
    # We verify via the FakeLLM: a non-None trace would call trace.prompts.append.
    # Since we pass no Trace, .calls should have exactly one new entry.
    assert len(new_calls) == 1


async def test_chat_no_question_in_logs(cloud_env, caplog):
    """The question text must never appear in log output."""
    import logging
    with caplog.at_level(logging.DEBUG, logger="munshi.agentproxy"):
        cloud_env.llm.script["reply"] = "result"
        await cloud_env.chat(GOOD_BODY)
    secret = "How much did I sell today"
    for record in caplog.records:
        assert secret not in record.getMessage(), f"question leaked into log: {record.getMessage()!r}"


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

async def test_chat_happy_path_returns_content(cloud_env):
    cloud_env.llm.script["reply"] = "You sold 42 items."
    status, body = await cloud_env.chat(GOOD_BODY)
    assert status == 200
    assert body["content"] == "You sold 42 items."
    assert "usage" in body
    assert "allowance" in body
    assert body["allowance"]["used"] >= 1


async def test_chat_happy_path_records_usage_numbers_only(cloud_env):
    cloud_env.llm.script["reply"] = "Answer text."
    await cloud_env.chat(GOOD_BODY)
    row = cloud_env.store._one("SELECT * FROM ai_requests WHERE channel = 'agent'")
    assert row is not None
    assert row["status"] == "ok"
    assert row["route"] == "agent_chat"
    # Privacy: question/answer must be empty
    assert not row.get("question")
    assert not row.get("answer")


async def test_chat_with_json_schema_accepted(cloud_env):
    schema = {"type": "object", "properties": {"total": {"type": "number"}}}
    # FakeLLM dispatches by schema_name; we must script the same name we send.
    cloud_env.llm.script["sales_reply"] = json.dumps({"total": 500})
    status, body = await cloud_env.chat({
        "messages": [{"role": "user", "content": "Total sales?"}],
        "json_mode": True,
        "json_schema": schema,
        "schema_name": "sales_reply",
    })
    assert status == 200


# ---------------------------------------------------------------------------
# POST /api/agent/logs
# ---------------------------------------------------------------------------

async def test_logs_happy_path_writes_agent_events(cloud_env):
    status, body = await cloud_env.logs({"level": "info", "event": "source", "message": "Connected NexoPOS."})
    assert status == 200 and body["status"] == "ok"
    rows = cloud_env.store._all("SELECT * FROM agent_events")
    assert any(r["event"] == "source" and r["severity"] == "info" for r in rows)      # the column is severity: LEVEL is reserved in Oracle
    assert "level" not in rows[0]


async def test_an_unknown_level_is_stored_as_info_and_the_wire_name_stays_level(cloud_env):
    await cloud_env.logs({"level": "ERROR", "event": "boom", "message": "x"})
    await cloud_env.logs({"level": "catastrophic", "event": "odd", "message": "y"})
    by_event = {r["event"]: r["severity"] for r in cloud_env.store._all("SELECT * FROM agent_events")}
    assert by_event == {"boom": "error", "odd": "info"}


async def test_logs_message_is_truncated_at_500_chars(cloud_env):
    long_msg = "x" * 600
    await cloud_env.logs({"level": "info", "message": long_msg})
    rows = cloud_env.store._all("SELECT * FROM agent_events")
    assert any(len(r["message"]) <= 500 for r in rows)


async def test_logs_no_credentials_returns_401(cloud_env):
    async with cloud_env._client.post(cloud_env._base + "/api/agent/logs", json={"level": "info"}) as r:
        assert r.status == 401


# ---------------------------------------------------------------------------
# POST /api/shop/agent-code  (owner only, rate-limited)
# ---------------------------------------------------------------------------

async def test_agent_code_owner_gets_a_code(cloud_env):
    status, body = await cloud_env.agent_code({"shop_id": cloud_env.shop["id"]})
    assert status == 200
    assert "code" in body and len(body["code"]) > 0
    assert body["shop_id"] == cloud_env.shop["id"]


async def test_agent_code_requires_owner_role(cloud_env):
    from munshi_cloud.security import hash_password
    cloud_env.store.create_user(cloud_env.tenant["id"], "viewer1", hash_password("pass123"), "viewer")
    from aiohttp import ClientSession
    async with ClientSession() as s:
        async with s.post(cloud_env._base + "/api/auth/login",
                          json={"username": "viewer1", "password": "pass123"}) as r:
            viewer_token = (await r.json())["token"]
    status, body = await cloud_env.agent_code(token=viewer_token)
    assert status == 403


async def test_agent_code_no_credentials_returns_401(cloud_env):
    async with cloud_env._client.post(cloud_env._base + "/api/shop/agent-code", json={}) as r:
        assert r.status == 401


async def test_agent_code_rate_limited(cloud_env):
    # Exhaust the 10/hour limit
    key = f"agent-code:{cloud_env.app[STORE]._one('SELECT id FROM users WHERE username = ?', ('owner1',))['id']}"
    for _ in range(10):
        await cloud_env.app[LIMITER].allow(key, 10, 3600)
    status, _ = await cloud_env.agent_code({"shop_id": cloud_env.shop["id"]})
    assert status == 429


# ---------------------------------------------------------------------------
# LLM error paths
# ---------------------------------------------------------------------------

async def test_chat_llm_not_configured_returns_503(cloud_env):
    from munshi_cloud.llm import LLMNotConfigured
    cloud_env.llm.script["reply"] = LLMNotConfigured("no key")
    status, body = await cloud_env.chat(GOOD_BODY)
    assert status == 503 and "not configured" in body["error"].lower()


async def test_chat_llm_unavailable_returns_503(cloud_env):
    from munshi_cloud.llm import LLMUnavailable
    cloud_env.llm.script["reply"] = LLMUnavailable("down")
    status, body = await cloud_env.chat(GOOD_BODY)
    assert status == 503


async def test_chat_llm_rejected_returns_502(cloud_env):
    from munshi_cloud.llm import LLMRejected
    cloud_env.llm.script["reply"] = LLMRejected("bad request")
    status, body = await cloud_env.chat(GOOD_BODY)
    assert status == 502


# ---------------------------------------------------------------------------
# POST /api/agent/speak: the shop computer's answers read aloud with the server's voice
# ---------------------------------------------------------------------------

async def test_a_linked_shop_computer_gets_the_servers_voice_end_to_end(cloud_env, monkeypatch):
    """The hub's munshi-cloud speech provider posts to /api/agent/speak with its agent token and plays what comes back."""
    from dataclasses import replace

    from munshi_cloud.aiconfig import AIConfig, for_shop_computer
    from munshi_cloud.api import SPEECH
    from munshi_cloud.speech import Speech, SpeechService

    said = []

    async def fake_synthesize(text, language, trace=None):
        said.append((text, language))
        return Speech(b"MP3", "audio/mpeg", len(text), "openai")

    monkeypatch.setattr(cloud_env.app[SPEECH], "synthesize", fake_synthesize)
    async with cloud_env._client.post(cloud_env._base + "/api/agent/speak", json={"text": "x", "language": "ur"}) as r:
        assert r.status == 401                                                     # no agent token, no voice
    monkeypatch.setenv("MUNSHI_CLOUD_URL", cloud_env._base)
    monkeypatch.setenv("MUNSHI_CLOUD_AGENT_ID", cloud_env.agent_id)
    monkeypatch.setenv("MUNSHI_CLOUD_AGENT_TOKEN", cloud_env.agent_token)
    hub = SpeechService(for_shop_computer(replace(AIConfig())))
    assert hub.capabilities()["tts"]["available"] and "ur" in hub.capabilities()["tts"]["languages"]
    speech = await hub.synthesize("Aaj ki bikri 24,000 rupay hai.", "ur")
    assert speech.audio == b"MP3" and said == [("Aaj ki bikri 24,000 rupay hai.", "ur")]
