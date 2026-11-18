"""Tests for the _munshi_cloud LLM adapter in llm.py.

The adapter sends model calls to the cloud AI proxy instead of a provider directly.
Tests run against a fake aiohttp session (FakeHttp from harness.py) with no network.
"""

from __future__ import annotations

import json

import pytest
from harness import FakeHttp  # noqa: F401

from munshi_cloud.aiconfig import ModelConfig
from munshi_cloud.llm import LLMClient, LLMNotConfigured, LLMRejected, LLMUnavailable


def _make_client(session_factory):
    cfg = ModelConfig(provider="munshi-cloud", model="munshi-cloud", max_output_tokens=1500, timeout_s=30.0)
    client = LLMClient(cfg, "agent")
    client._session_factory = session_factory
    return client


MESSAGES = [{"role": "user", "content": "How much did I sell?"}]
GOOD_REPLY = {"content": "You sold 100 items.", "model": "gpt-4o-mini",
               "usage": {"input_tokens": 20, "output_tokens": 10}}


@pytest.fixture(autouse=True)
def with_env(monkeypatch):
    monkeypatch.setenv("MUNSHI_CLOUD_URL", "https://munshi-example.test")
    monkeypatch.setenv("MUNSHI_CLOUD_AGENT_ID", "agent-id-123")
    monkeypatch.setenv("MUNSHI_CLOUD_AGENT_TOKEN", "tok-abc")


async def test_happy_path_returns_llmresult():
    http = FakeHttp((200, GOOD_REPLY))
    # FakeHttp needs text() — patch the response to have a text() that returns JSON
    # Actually FakeHttp uses json(); _munshi_cloud calls resp.text() then json.loads.
    # We need to add text() support. Use a custom session instead.
    class TextSession:
        def __call__(self, **kw):
            outer = self

            class Sess:
                async def __aenter__(self):
                    return self

                async def __aexit__(self, *a):
                    return False

                def post(self, url, **kw):
                    class Ctx:
                        async def __aenter__(self_inner):
                            class R:
                                status = 200

                                async def text(self):
                                    return json.dumps(GOOD_REPLY)

                                headers = {}
                            return R()

                        async def __aexit__(self_inner, *a):
                            return False
                    return Ctx()
            return Sess()

    client = _make_client(TextSession())
    result = await client.complete(MESSAGES)
    assert result.text == "You sold 100 items."
    assert result.provider == "munshi-cloud"
    assert result.input_tokens == 20
    assert result.output_tokens == 10


async def test_not_linked_raises_llm_not_configured(monkeypatch):
    monkeypatch.delenv("MUNSHI_CLOUD_URL", raising=False)
    client = _make_client(None)
    with pytest.raises(LLMNotConfigured):
        await client.complete(MESSAGES)


async def test_missing_token_raises_llm_not_configured(monkeypatch):
    monkeypatch.delenv("MUNSHI_CLOUD_AGENT_TOKEN", raising=False)
    client = _make_client(None)
    with pytest.raises(LLMNotConfigured):
        await client.complete(MESSAGES)


def _session_for_status(status_code, body=None):
    body = body or {"error": "test"}

    class Sess:
        def __call__(self, **kw):
            class S:
                async def __aenter__(self):
                    return self

                async def __aexit__(self, *a):
                    return False

                def post(self, url, **kw):
                    class Ctx:
                        async def __aenter__(self_inner):
                            class R:
                                status = status_code

                                async def text(self):
                                    return json.dumps(body)

                                headers = {}
                            return R()

                        async def __aexit__(self_inner, *a):
                            return False
                    return Ctx()
            return S()
    return Sess()


async def test_401_raises_llm_rejected():
    client = _make_client(_session_for_status(401))
    with pytest.raises(LLMRejected):
        await client.complete(MESSAGES)


async def test_403_raises_llm_rejected():
    client = _make_client(_session_for_status(403))
    with pytest.raises(LLMRejected):
        await client.complete(MESSAGES)


async def test_402_raises_llm_rejected():
    client = _make_client(_session_for_status(402))
    with pytest.raises(LLMRejected):
        await client.complete(MESSAGES)


async def test_429_raises_llm_unavailable():
    """429 triggers retry → ultimately raises LLMUnavailable after exhausting retries."""
    client = _make_client(_session_for_status(429, {}))
    # max_retries=2 by default; after retries it should raise LLMUnavailable
    with pytest.raises(LLMUnavailable):
        await client.complete(MESSAGES)


async def test_500_raises_llm_unavailable():
    client = _make_client(_session_for_status(500))
    with pytest.raises(LLMUnavailable):
        await client.complete(MESSAGES)


async def test_400_raises_llm_rejected():
    client = _make_client(_session_for_status(400))
    with pytest.raises(LLMRejected):
        await client.complete(MESSAGES)
