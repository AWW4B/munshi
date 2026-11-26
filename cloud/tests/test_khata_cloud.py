"""The optional AI reading of a khata page on the Munshi server (POST /api/agent/khata/read): agent-token sign-in, the same AI approval and
allowance as the chat proxy, a strict table shape back, and nothing kept. Also the whole way through: shop computer -> cloud -> table."""

from __future__ import annotations

import asyncio
import io
import json

import aiohttp
from conftest import FakeLLM
from harness import make_env  # noqa: F401
from PIL import Image
from test_agentproxy import cloud_env  # noqa: F401  (fixture)

from munshi_cloud import entitlements, khataapi
from munshi_cloud.agentproxy import AGENT_LLM
from munshi_cloud.api import STORE

PAGE = {"columns": [{"name": "نام", "type": "text"}, {"name": "رقم", "type": "amount"}],
        "rows": [{"cells": ["احمد", "1500"], "struck": False}, {"cells": ["رحمان", "2500"], "struck": True}], "notes": ["ادھار کھاتہ"]}


def jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("L", (800, 600), 230).save(out, "JPEG")
    return out.getvalue()


def form(data: bytes, name="image") -> aiohttp.FormData:
    f = aiohttp.FormData()
    f.add_field(name, data, filename="page.jpg", content_type="image/jpeg")
    return f


async def read(env, data=None, headers=None, **kw):
    async with env._client.post(env._base + "/api/agent/khata/read", data=form(jpeg() if data is None else data), headers=env.agent_headers() if headers is None else headers, **kw) as r:
        return r.status, await r.json()


async def test_needs_the_agent_token(cloud_env):
    assert (await read(cloud_env, headers={}))[0] == 401
    assert (await read(cloud_env, headers=cloud_env.agent_headers(token="wrong")))[0] == 401


async def test_reads_a_page_with_a_strict_schema_and_keeps_nothing(cloud_env):
    cloud_env.app[AGENT_LLM] = llm = FakeLLM(khata_page=PAGE)
    status, data = await read(cloud_env)
    assert status == 200 and data["table"]["rows"][1]["struck"] is True and data["allowance"]["used"] >= 1
    call = llm.calls[-1]
    assert call["schema"] == "khata_page"
    part = call["messages"][0]["content"][1]
    assert part["type"] == "image_url" and part["image_url"]["url"].startswith("data:image/jpeg;base64,")
    # Numbers only in the usage log: not the picture, not the names.
    store = cloud_env.app[STORE]
    rows = store._all("SELECT * FROM ai_requests WHERE tenant_id = ?", (cloud_env.tenant["id"],))
    assert rows and "احمد" not in json.dumps(rows, default=str)


async def test_refuses_a_shop_without_ai_approval(cloud_env):
    cloud_env.app[AGENT_LLM] = FakeLLM(khata_page=PAGE)
    entitlements.revoke_ai(cloud_env.store, cloud_env.tenant["id"], "admin")
    status, data = await read(cloud_env)
    assert status == 403 and data["error"]


async def test_refuses_what_is_not_a_jpeg_or_png(cloud_env):
    cloud_env.app[AGENT_LLM] = FakeLLM(khata_page=PAGE)
    assert (await read(cloud_env, data=b"%PDF-1.4 not a picture"))[0] == 400
    async with cloud_env._client.post(cloud_env._base + "/api/agent/khata/read", data=form(jpeg(), name="other"), headers=cloud_env.agent_headers()) as r:
        assert r.status == 400


async def test_a_bad_model_reply_is_a_clean_502(cloud_env):
    cloud_env.app[AGENT_LLM] = FakeLLM(khata_page="this is not json")
    assert (await read(cloud_env))[0] == 502


async def test_shop_computer_to_cloud_to_table(cloud_env, tmp_path, monkeypatch):
    """The hub forwards a page's picture, shows the model's table, and keeps its own first reading when the model finds nothing."""
    from munshi_cloud.app import create_app
    from munshi_cloud.hub.run import start
    from munshi_cloud.ocr.engine import FakeEngine, Word
    from test_hub import Desktop, set_up

    cloud_env.app[AGENT_LLM] = FakeLLM(khata_page=PAGE)
    words = [Word(100 + (i * 37) % 700, 100 + i * 70, 300, 30, 90, "w%d" % i) for i in range(8)]       # words that do not make a table
    monkeypatch.setattr(khataapi, "make_engine", lambda: FakeEngine(words))
    hub = await start(tmp_path / "hub", lan_host="127.0.0.1", lan_port=0, discovery=False, app_factory=lambda s: create_app(s, llm=FakeLLM(enabled=False)))
    desktop = Desktop(hub)
    monkeypatch.setenv("MUNSHI_CLOUD_URL", cloud_env._base)
    monkeypatch.setenv("MUNSHI_CLOUD_AGENT_ID", cloud_env.agent_id)
    monkeypatch.setenv("MUNSHI_CLOUD_AGENT_TOKEN", cloud_env.agent_token)
    try:
        await set_up(desktop)
        await desktop.login()
        img = Image.new("L", (1200, 900), 255)
        out = io.BytesIO()
        img.save(out, "PNG")
        f = aiohttp.FormData()
        f.add_field("file", out.getvalue(), filename="p.png", content_type="image/png")
        async with desktop.http.post(desktop.url + "/api/khata/pages", data=f, headers={"Authorization": f"Bearer {desktop.token}"}) as r:
            page_id = (await r.json())["page"]["id"]
        for _ in range(100):
            status, detail = await desktop.api("GET", f"/api/khata/pages/{page_id}")
            if detail["status"] == "done":
                break
            await asyncio.sleep(0.1)
        assert detail["result"]["status"] == "lines"
        status, after = await desktop.api("POST", f"/api/khata/pages/{page_id}/cloud", {})
        assert status == 200, after
        assert after["source"] == "munshi-ai" and after["result"]["status"] == "table"
        assert after["result"]["rows"][1]["excluded"] and after["result"]["rows"][0]["cells"][0]["text"] == "احمد"
        # The server turns the shop's AI off: a friendly refusal, and the page keeps what it had.
        entitlements.revoke_ai(cloud_env.store, cloud_env.tenant["id"], "admin")
        status, refused = await desktop.api("POST", f"/api/khata/pages/{page_id}/cloud", {})
        assert status == 403 and "AI" in refused["error"]
        assert (await desktop.api("GET", f"/api/khata/pages/{page_id}"))[1]["result"]["status"] == "table"
    finally:
        await desktop.http.close()
        await hub.stop()
