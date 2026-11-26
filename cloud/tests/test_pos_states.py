"""A shop server with no POS chosen works on Munshi's own records, and every POS failure is an honest `pos` state, never a 503."""

from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest
from conftest import FakeLLM
from test_hub import Desktop, set_up

from munshi_cloud.app import create_app
from munshi_cloud.hub.run import start

PAGES = ("/api/today", "/api/entries?kind=sales", "/api/stock", "/api/reports?period=this", "/api/status")


@pytest.fixture
async def shop(tmp_path):
    hub = await start(tmp_path / "hub", lan_host="127.0.0.1", lan_port=0, discovery=False, app_factory=lambda s: create_app(s, llm=FakeLLM(enabled=False)))
    desktop = Desktop(hub)
    await set_up(desktop)
    await desktop.login()
    yield desktop, tmp_path
    await desktop.http.close()
    await hub.stop()


async def record(desktop, **fields):
    status, draft = await desktop.api("POST", "/api/entries/draft", {"fields": {"type": "sale", **fields}})
    assert status == 200, draft
    assert (await desktop.api("POST", f"/api/entries/{draft['id']}/confirm", {}))[0] == 200


async def test_fresh_shop_without_a_pos_uses_munshis_own_records(shop):
    desktop, _ = shop
    for path in PAGES:
        status, out = await desktop.api("GET", path)
        assert status == 200 and "offline" not in str(out).lower(), (path, out)
    status, out = await desktop.api("GET", "/api/status")
    assert out["shopComputer"]["online"] is True
    assert (await desktop.api("GET", "/api/today"))[1]["pos"] == {"state": "ok", "message": None}

    await record(desktop, party="Ali", item="rice", quantity=5, unit="kg", price=200)
    await record(desktop, party="Bilal", item="sugar", quantity=2, unit="kg", price=250, on_credit=True)
    status, today = await desktop.api("GET", "/api/today")
    assert today["pos"]["state"] == "ok" and today["sales"]["total"] == 1500 and today["receivable"]["total"] == 500
    status, listed = await desktop.api("GET", "/api/entries?kind=sales")
    assert len(listed["items"]) == 2

    # Ask answers what the catalogue knows from the data, with no model; anything else is a polite 200
    status, ans = await desktop.api("POST", "/api/ask", {"question": "sales today"})
    assert status == 200 and ans["route"] == "catalogue" and "1,500" in ans["answer"]
    status, ans = await desktop.api("POST", "/api/ask", {"question": "who owes me"})
    assert status == 200 and "Bilal" in ans["answer"] and "500" in ans["answer"]
    status, ans = await desktop.api("POST", "/api/ask", {"question": "weather on mars"})
    assert status == 200 and ans["kind"] == "message"


async def test_a_payment_received_lowers_what_the_customer_owes_everywhere(shop):
    desktop, _ = shop
    await record(desktop, party="Bilal", amount=5750, on_credit=True)
    await record(desktop, party="Saima", amount=900, on_credit=True)
    await record(desktop, type="payment", party="Bilal", amount=2000)
    owed = {c["name"]: c["owed"] for c in (await desktop.api("GET", "/api/customers"))[1]["list"]}
    assert owed == {"Bilal": 3750, "Saima": 900}
    assert (await desktop.api("GET", "/api/today"))[1]["receivable"]["total"] == 4650
    sales = {i["party"]: i for i in (await desktop.api("GET", "/api/entries?kind=sales"))[1]["items"]}
    assert sales["Bilal"]["paid"] == 2000 and sales["Bilal"]["status"] == "Part paid" and sales["Saima"]["paid"] == 0
    status, ledger = await desktop.api("GET", "/api/customers/Bilal%7C")
    assert [(row["debit"], row["credit"]) for row in ledger["ledger"]] in ([(0, 2000), (5750, 0)], [(5750, 0), (0, 2000)])  # each entry once
    status, ans = await desktop.api("POST", "/api/ask", {"question": "who owes me"})
    assert "3,750" in ans["answer"] or "3750" in ans["answer"] or "Saima" in ans["answer"]


async def test_a_broken_pos_file_is_an_error_state_and_munshi_entries_still_list(shop):
    desktop, tmp = shop
    await record(desktop, party="Ali", item="rice", quantity=1, unit="kg", price=200)
    pos = tmp / "pos.db"
    with closing(sqlite3.connect(pos)) as db:
        db.execute("CREATE TABLE products (id INTEGER, name TEXT)"), db.execute("CREATE TABLE orders (id INTEGER, total REAL)")
    assert (await desktop.api("POST", "/api/pos/source", {"kind": "file", "path": str(pos)}))[0] == 200
    pos.unlink()
    for path in PAGES[:4]:
        status, out = await desktop.api("GET", path)
        assert status == 200 and out["pos"]["state"] == "error" and out["pos"]["message"] and "offline" not in out["pos"]["message"].lower(), (path, out)
    status, out = await desktop.api("GET", "/api/entries?kind=sales")
    assert [i["party"] for i in out["items"]] == ["Ali"]
    # switching back to Munshi's own records heals every page
    assert (await desktop.api("POST", "/api/pos/source", {"kind": "shop"}))[0] == 200
    assert (await desktop.api("GET", "/api/today"))[1]["pos"]["state"] == "ok"
