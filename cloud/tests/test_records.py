"""The shop's own tables inside the app (docs/RECORDS.md): designed with Munshi or from a file, used from the desktop and phones."""

from __future__ import annotations

import json

import pytest
from conftest import FakeLLM
from test_hub import PASSWORD, Desktop, pair, set_up, wait_for

from munshi_cloud.api import STORE
from munshi_cloud.app import create_app
from munshi_cloud.hub.run import start
from munshi_cloud.security import hash_password


@pytest.fixture
async def shop(tmp_path):
    llm = FakeLLM(enabled=False)
    hub = await start(tmp_path / "hub", lan_host="127.0.0.1", lan_port=0, discovery=False, app_factory=lambda s: create_app(s, llm=llm))
    desktop = Desktop(hub)
    phones = []
    yield hub, desktop, phones, tmp_path, llm
    for phone in phones:
        await phone.close()
    await desktop.http.close()
    await hub.stop()


async def converse(desktop, answers, table_id=None):
    """Answer Munshi's questions in order; returns the last reply (a proposal or changes)."""
    conversation, reply = [], None
    for answer in [None, *answers]:
        if answer is not None:
            conversation.append({"role": "owner", "text": answer})
        status, reply = await desktop.api("POST", "/api/records/design", {"conversation": conversation, **({"table_id": table_id} if table_id else {})})
        assert status == 200, reply
        if reply.get("question"):
            conversation.append({"role": "munshi", "text": reply["question"]})
    return reply


async def test_design_with_munshi_create_use_and_improve(shop):
    hub, desktop, phones, tmp, _ = shop
    await set_up(desktop)
    await desktop.login()
    status, empty = await desktop.api("GET", "/api/records")
    assert status == 200 and empty["tables"] == [] and empty["encryption"] in ("sqlcipher", "none")
    # Munshi asks what to keep, offers ready-made tables, then asks what else is written each time.
    first = await converse(desktop, [])
    assert first["question"] and "Udhaar book" in first["suggestions"]
    reply = await converse(desktop, ["Udhaar book", "guarantor name"])
    proposal = reply["proposal"]
    assert reply["advice"] and "few weeks" in reply["advice"]
    labels = [c["label"] for c in proposal["columns"]]
    assert "Customer" in labels and "Guarantor name" in labels
    assert next(c for c in proposal["columns"] if c["label"] == "Amount")["type"] == "money"
    # The owner edits the proposal (renames a column) and creates it.
    proposal["columns"][0]["label"] = "Customer name"
    status, table = await desktop.api("POST", "/api/records/tables", proposal)
    assert status == 201 and table["label"] == "Udhaar book" and table["columns"][0]["label"] == "Customer name"
    cols = {c["label"]: c["id"] for c in table["columns"]}

    # A phone sees the table, is told when the desktop adds a row, and adds one itself.
    phone = await pair(hub, desktop, phones, tmp, "Counter")
    await phone.listen()
    status, row = await desktop.api("POST", f"/api/records/tables/{table['id']}/rows", {"values": {cols["Customer name"]: "Rehman", cols["Date"]: "2026-11-17", cols["Amount"]: 1500}})
    assert status == 201
    assert await wait_for(lambda: any(e["topic"] == "records" for e in phone.events))
    status, rows = await phone.api("POST", f"/api/records/tables/{table['id']}/rows/query", {})
    assert status == 200 and rows["total"] == 1
    status, _ = await phone.api("POST", f"/api/records/tables/{table['id']}/rows", {"values": {cols["Customer name"]: "Aslam", cols["Date"]: "2026-11-17", cols["Amount"]: "2,000"}})
    assert status == 201
    status, missing = await phone.api("POST", f"/api/records/tables/{table['id']}/rows", {"values": {cols["Date"]: "2026-11-17", cols["Amount"]: 5}})
    assert status == 400                                       # a required column was left empty

    # Weeks later: "Improve with Munshi" adds what was missing. Nothing already entered is lost.
    improve = await converse(desktop, ["cnic number, due date"], table_id=table["id"])
    adds = improve["changes"]["add_columns"]
    assert [a["label"] for a in adds] == ["Cnic number", "Due date"] and adds[1]["type"] == "date"
    for column in adds:
        status, table = await desktop.api("POST", f"/api/records/tables/{table['id']}/change", {"action": "add_column", "column": column})
        assert status == 200
    status, table = await desktop.api("POST", f"/api/records/tables/{table['id']}/change", {"action": "hide_column", "column_id": cols["Note"]})
    assert "Note" not in [c["label"] for c in table["columns"]]
    status, rows = await desktop.api("POST", f"/api/records/tables/{table['id']}/rows/query", {})
    assert rows["total"] == 2


async def test_start_from_a_file(shop):
    hub, desktop, phones, tmp, _ = shop
    await set_up(desktop)
    await desktop.login()
    csv_text = "Item,Qty,Price Rs,Expiry\nPanadol,20,35,2027-01-31\nBrufen,12,60,2026-12-15\n"
    status, plan = await desktop.api("POST", "/api/records/from-file", {"csv": csv_text, "filename": "medicine_stock.csv"})
    assert status == 200 and plan["proposal"]["label"] == "Medicine stock"
    types = {c["label"]: c["type"] for c in plan["proposal"]["columns"]}
    assert types == {"Item": "text", "Qty": "integer", "Price Rs": "money", "Expiry": "date"}
    status, table = await desktop.api("POST", "/api/records/tables", plan["proposal"])
    assert status == 201
    status, check = await desktop.api("POST", f"/api/records/tables/{table['id']}/import", {"csv": csv_text, "dry_run": True})
    assert check["would_create"] == 2 and not check["errors"]
    status, done = await desktop.api("POST", f"/api/records/tables/{table['id']}/import", {"csv": csv_text})
    assert done["created"] == 2
    async with desktop.http.get(desktop.url + f"/api/records/tables/{table['id']}/export", headers={"Authorization": f"Bearer {desktop.token}"}) as r:
        assert r.status == 200 and "Panadol" in await r.text()


async def test_roles(shop):
    hub, desktop, phones, tmp, _ = shop
    await set_up(desktop)
    await desktop.login()
    status, table = await desktop.api("POST", "/api/records/tables", {"label": "Expenses", "columns": [{"label": "What", "type": "text"}, {"label": "Amount", "type": "money"}]})
    store = hub.app[STORE]
    tenant = store._one("SELECT id FROM tenants")["id"]
    for name, role in (("sal", "salesman"), ("view", "viewer")):
        store.create_user(tenant, name, hash_password(PASSWORD), role)
    salesman, viewer = Desktop(hub), Desktop(hub)
    try:
        await salesman.login("sal")
        await viewer.login("view")
        col = table["columns"][0]["id"]
        assert (await salesman.api("POST", f"/api/records/tables/{table['id']}/rows", {"values": {col: "Tea"}}))[0] == 201
        assert (await salesman.api("POST", "/api/records/tables", {"label": "X", "columns": [{"label": "a"}]}))[0] == 403
        assert (await salesman.api("POST", "/api/records/design", {"conversation": []}))[0] == 403
        assert (await viewer.api("POST", f"/api/records/tables/{table['id']}/rows", {"values": {col: "Tea"}}))[0] == 403
        assert (await viewer.api("POST", f"/api/records/tables/{table['id']}/rows/query", {}))[0] == 200
        assert (await salesman.api("POST", f"/api/records/tables/{table['id']}/archive", {}))[0] == 403
    finally:
        await salesman.http.close()
        await viewer.http.close()


async def test_with_an_ai_model_the_proposal_is_checked_before_it_is_shown(tmp_path):
    proposal = {"label": "Gas cylinders", "description": "Cylinders lent out",
                "columns": [{"label": "Customer", "type": "text", "required": True}, {"label": "Size", "type": "choice", "choices": ["11.8 kg", "45 kg"]},
                            {"label": "Deposit", "type": "currency"}, {"label": "id", "type": "integer"}, {"label": "Status", "type": "choice", "choices": ["only one"]}]}
    llm = FakeLLM(table_design=[{"say": "", "question": "What do you lend?", "suggestions": ["Cylinders"], "proposal_json": "", "changes_json": ""},
                                {"say": "Here it is. Adjust it over the next weeks.", "question": "", "suggestions": [], "proposal_json": json.dumps(proposal), "changes_json": ""}])
    hub = await start(tmp_path / "hub", lan_host="127.0.0.1", lan_port=0, discovery=False, app_factory=lambda s: create_app(s, llm=llm))
    desktop = Desktop(hub)
    try:
        await set_up(desktop)
        await desktop.login()
        reply = await converse(desktop, ["cylinders"])
        assert reply["source"] == "ai"
        cols = {c["label"]: c for c in reply["proposal"]["columns"]}
        assert set(cols) == {"Customer", "Size", "Deposit", "Status"}           # the made-up "id" column is dropped
        assert cols["Deposit"]["type"] == "text" and cols["Status"]["type"] == "text" and cols["Size"]["choices"] == ["11.8 kg", "45 kg"]
    finally:
        await desktop.http.close()
        await hub.stop()


async def test_the_recovery_key_is_shown_once(shop):
    hub, desktop, phones, tmp, _ = shop
    status, data, _ = await desktop.local("GET", "/local/status")
    records = data["records"]
    assert records["available"]
    if records["encryption"] == "sqlcipher":
        assert records["recovery_key"]
        await desktop.local("POST", "/local/recovery/seen", {})
        status, data, _ = await desktop.local("GET", "/local/status")
        assert data["records"]["recovery_key"] is None


async def test_deleting_a_table_needs_it_archived_the_pin_and_its_name(shop):
    hub, desktop, phones, tmp, _ = shop
    await set_up(desktop)
    await desktop.login()
    _, table = await desktop.api("POST", "/api/records/tables", {"label": "Old orders", "columns": [{"label": "What", "type": "text"}]})
    path = f"/api/records/tables/{table['id']}"
    assert (await desktop.api("POST", f"{path}/delete", {"typed": "Old orders", "pin": "1234"}))[0] == 409          # no PIN set yet
    assert (await desktop.api("POST", "/api/pin", {"pin": "1234"}))[0] == 200
    status, out = await desktop.api("POST", f"{path}/delete", {"typed": "Old orders", "pin": "1234"})
    assert status == 400 and "Archive" in out["error"]                                                              # still live
    assert (await desktop.api("POST", f"{path}/archive", {}))[0] == 200
    listed = (await desktop.api("GET", "/api/records?archived=1"))[1]["tables"]
    assert [t["archived"] for t in listed if t["id"] == table["id"]] == [True]
    assert (await desktop.api("POST", f"{path}/delete", {"typed": "Old orders", "pin": "0000"}))[0] == 403
    assert (await desktop.api("POST", f"{path}/delete", {"typed": "old order", "pin": "1234"}))[0] == 400
    assert (await desktop.api("POST", f"{path}/restore", {}))[0] == 200 and (await desktop.api("POST", f"{path}/archive", {}))[0] == 200
    status, out = await desktop.api("POST", f"{path}/delete", {"typed": "Old orders", "pin": "1234"})
    assert status == 200 and out["ok"] is True
    assert table["id"] not in {t["id"] for t in (await desktop.api("GET", "/api/records?archived=1"))[1]["tables"]}
