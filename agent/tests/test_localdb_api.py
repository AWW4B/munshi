import pytest
from aiohttp.test_utils import TestClient, TestServer
from munshi_agent.localdb.api import create_local_app
from munshi_agent.localdb.db import ShopDatabase, sqlcipher3

pytestmark = pytest.mark.skipif(sqlcipher3 is None, reason="sqlcipher3 is not installed")
SECRET = "test-secret-value"


@pytest.fixture
async def client(tmp_path):
    db, _ = ShopDatabase.open_with_keyfile(tmp_path / "shop")
    server = TestServer(create_local_app(db, tmp_path / "shop", SECRET), host="127.0.0.1")
    http = TestClient(server)
    await http.start_server()
    http.auth = {"Authorization": f"Bearer {SECRET}"}
    yield http
    await http.close()
    db.close()


async def test_every_request_needs_the_secret_and_a_local_host(client):
    assert (await client.get("/api/status")).status == 401
    assert (await client.get("/api/status", headers={"Authorization": "Bearer wrong"})).status == 401
    assert (await client.get("/api/status", headers={**client.auth, "Host": "evil.example"})).status == 403
    assert (await client.get("/api/status?secret=" + SECRET)).status == 401               # a secret in the URL is never accepted
    ok = await client.get("/api/status", headers=client.auth)
    assert ok.status == 200 and (await ok.json())["encryption"] == "sqlcipher"


async def test_an_owner_builds_and_uses_a_table_through_the_api(client):
    h = client.auth
    r = await client.post("/api/tables", json={"label": "Cold storage log", "columns": [{"label": "Date", "type": "date", "required": True}, {"label": "Temp", "type": "number", "unit": "C"}]}, headers=h)
    table = await r.json()
    assert r.status == 201 and table["columns"][1]["unit"] == "C"
    tid = table["id"]
    for day, temp in (("2026-11-14", 4.2), ("2026-11-15", 5.1), ("2026-11-16", 9.0)):
        assert (await client.post(f"/api/tables/{tid}/rows", json={"values": {"Date": day, "Temp": temp}}, headers=h)).status == 201
    bad = await client.post(f"/api/tables/{tid}/rows", json={"values": {"Date": "yesterday"}}, headers=h)
    assert bad.status == 400 and "date like" in (await bad.json())["error"]
    page = await (await client.post(f"/api/tables/{tid}/rows/query", json={"filters": [{"column": "Temp", "op": "gt", "value": 5}], "order_by": "Temp", "descending": True}, headers=h)).json()
    assert page["total"] == 2 and [row[table["columns"][1]["id"]] for row in page["rows"]] == [9.0, 5.1]
    row_id = page["rows"][0]["_id"]
    assert (await client.post(f"/api/tables/{tid}/rows/{row_id}", json={"values": {"Temp": 6}}, headers=h)).status == 200
    assert (await client.post(f"/api/tables/{tid}/rows/{row_id}/delete", headers=h)).status == 200
    exported = await (await client.get(f"/api/tables/{tid}/export", headers=h)).text()
    assert exported.splitlines()[0] == "Date,Temp" and len(exported.splitlines()) == 3
    imported = await (await client.post(f"/api/tables/{tid}/import", json={"csv": "Date,Temp\n2026-11-17,3.5\n"}, headers=h)).json()
    assert imported["created"] == 1


async def test_archive_restore_and_permanent_delete_flow(client):
    h = client.auth
    tid = (await (await client.post("/api/tables", json={"label": "Temp", "columns": [{"label": "n", "type": "text"}]}, headers=h)).json())["id"]
    assert (await client.post(f"/api/tables/{tid}/delete", json={"typed_label": "Temp"}, headers=h)).status == 400            # not archived yet
    assert (await client.post(f"/api/tables/{tid}/archive", headers=h)).status == 200
    assert (await (await client.get("/api/tables", headers=h)).json())["tables"] == []
    assert len((await (await client.get("/api/tables?archived=1", headers=h)).json())["tables"]) == 1
    assert (await client.post(f"/api/tables/{tid}/restore", headers=h)).status == 200
    assert (await client.post(f"/api/tables/{tid}/archive", headers=h)).status == 200
    deleted = await client.post(f"/api/tables/{tid}/delete", json={"typed_label": "Temp"}, headers=h)
    assert deleted.status == 200 and (await deleted.json())["rows_deleted"] == 0


async def test_errors_are_plain_and_leak_nothing(client):
    h = client.auth
    assert (await client.post("/api/tables", data=b"{not json", headers=h)).status == 400
    assert (await client.post("/api/tables", json=[1, 2], headers=h)).status == 400
    missing = await client.get("/api/tables/does-not-exist", headers=h)
    assert missing.status == 400 and "does not exist" in (await missing.json())["error"]
    r = await client.post("/api/tables/x/rows/abc", json={"values": {}}, headers=h)
    assert r.status in (400, 500) and "Traceback" not in await r.text()


async def test_backup_endpoint_writes_a_verifiable_file(client, tmp_path):
    from munshi_agent.localdb.backup import verify_backup

    r = await client.post("/api/backup", json={"destination": str(tmp_path / "usb")}, headers=client.auth)
    body = await r.json()
    assert r.status == 201 and verify_backup(body["file"])["encryption"] == "sqlcipher"
