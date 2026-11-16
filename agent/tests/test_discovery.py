import asyncio
import hashlib
import json
import sqlite3
import time
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer
from munshi_agent.adapters import MappedExecutor, load_adapter, validate_mapping
from munshi_agent.client import AgentClient
from munshi_agent.config import AgentConfig, ConfigStore
from munshi_agent.discovery import connect_database, inspect_schema, inspect_source, sample_table, scan_folder, schema_hash
from munshi_agent.local_setup import STATE, SetupSession, create_setup_app
from munshi_agent.mapping_llm import MappingLLM
from munshi_protocol import SpecError


@pytest.fixture
def pos(tmp_path):
    root = tmp_path / "pos"
    root.mkdir()
    database = root / "shop data?#.sqlite"
    with sqlite3.connect(database) as conn:
        conn.executescript('''
          CREATE TABLE clients(id INTEGER PRIMARY KEY, full_name TEXT, mobile TEXT, balance REAL, password TEXT);
          INSERT INTO clients VALUES (1, 'Demo Ayesha', '03001234567', 1250, 'never-read-this');
          INSERT INTO clients VALUES (2, 'Demo Bilal', '03007654321', 800, 'also-secret');
          CREATE TABLE inventory(sku TEXT, title TEXT, current_qty REAL, retail_price REAL);
          INSERT INTO inventory VALUES ('R-01', 'Demo Rice', 12, 420);
          CREATE TABLE invoices(id INTEGER PRIMARY KEY, client_id INTEGER REFERENCES clients(id), total REAL);
          CREATE INDEX ix_invoice_client ON invoices(client_id);
          CREATE VIEW secret_view AS SELECT password FROM clients;
        ''')
    (root / "models.py").write_text("class Client:\n    password = 'never-display-this'\n    def balance(self):\n        return 42\n", encoding="utf-8")
    (root / ".env").write_text("DB_PASSWORD=never-display-this", encoding="utf-8")
    vendor = root / "vendor"
    vendor.mkdir()
    (vendor / "ignored.py").write_text("hidden", encoding="utf-8")
    return root, database


async def allow(session, action, payload=None):
    proposal = session.propose(action, payload or {})
    return await session.decide(proposal["id"], True)


async def ready(tmp_path, pos):
    root, database = pos
    session = SetupSession(ConfigStore(tmp_path / "agent"))
    await allow(session, "scan", {"folder": str(root)})
    await allow(session, "connect", {"path": str(database)})
    await allow(session, "schema")
    await allow(session, "suggest")
    await allow(session, "save", {"mapping": {"customer_balances": session.mapping["customer_balances"], "stock": session.mapping["stock"]}})
    return session


SPEC = {"dataset": "customer_balances", "select": [{"column": "customer_name"}, {"column": "balance_due"}],
        "order_by": [{"field": "balance_due", "dir": "desc"}], "limit": 10}


def test_scan_is_names_only_bounded_and_skips_secrets_and_links(pos, tmp_path):
    root, database = pos
    outside = tmp_path / "outside.sqlite"
    outside.write_bytes(b"not read")
    (root / "linked.sqlite").symlink_to(outside)
    result = scan_folder(str(root))
    assert [d["path"] for d in result["databases"]] == [str(database)]
    assert [s["relative"] for s in result["sources"]] == ["models.py"]
    assert scan_folder(str(root), max_entries=1)["truncated"]
    assert "never-display" not in json.dumps(result)
    with pytest.raises(ValueError):
        connect_database(root, str(root / "linked.sqlite"))
    with pytest.raises(ValueError):
        connect_database(root, str(outside))


def test_source_inspection_returns_structure_not_code_or_secrets(pos):
    root, _ = pos
    result = inspect_source(root, [str(root / "models.py")])
    assert result["files"][0]["classes"] == ["Client"]
    assert result["files"][0]["functions"] == ["balance"]
    assert "password" not in json.dumps(result) and "never-display" not in json.dumps(result)
    with pytest.raises(ValueError):
        inspect_source(root, [str(root / ".env")])


def test_schema_and_samples_are_separate_and_masked(pos):
    root, database = pos
    connected = connect_database(root, str(database))
    schema = inspect_schema(connected)
    assert "Demo Ayesha" not in json.dumps(schema)
    assert "secret_view" not in [t["name"] for t in schema["tables"]]
    invoices = next(t for t in schema["tables"] if t["name"] == "invoices")
    assert invoices["foreign_keys"] == [{"table": "clients", "from": "client_id", "to": "id"}]
    assert invoices["indexes"][0]["columns"] == ["client_id"]
    sample = sample_table(connected, schema, "clients")
    assert "password" not in sample["columns"]
    assert "Demo Ayesha" not in json.dumps(sample) and "03001234567" not in json.dumps(sample)
    assert "[redacted]" in json.dumps(sample)
    assert sample_table(connected, schema, "clients", count=True)["row_count"] == 2


async def test_consent_denial_expiry_replay_and_scope_binding(tmp_path, pos):
    root, _ = pos
    session = SetupSession(ConfigStore(tmp_path / "agent"))
    payload = {"folder": str(root)}
    request = session.propose("scan", payload)
    payload["folder"] = "/"
    assert session.pending[request["id"]]["payload"]["folder"] == str(root)
    assert session.scan is None and not session.store.home.exists()
    assert (await session.decide(request["id"], False)) == {"approved": False}
    assert session.scan is None
    with pytest.raises(ValueError):
        await session.decide(request["id"], True)
    expired = session.propose("scan", {"folder": str(root)})
    session.pending[expired["id"]]["expires"] = time.monotonic() - 1
    assert not (await session.decide(expired["id"], True))["approved"]
    with pytest.raises(ValueError):
        session.propose("schema", {})


async def test_complete_workflow_persists_mapping_and_reads_unchanged_database(tmp_path, pos):
    before = hashlib.sha256(pos[1].read_bytes()).hexdigest()
    session = await ready(tmp_path, pos)
    adapter = load_adapter(str(session.store.home / "adapter.json"))
    assert adapter["mapping"]["customer_balances"]["columns"]["balance_due"] == "balance"
    query = session.propose("query", {"spec": SPEC})
    assert not any(e["action"] == "query" for e in session.events)
    result = (await session.decide(query["id"], True))["result"]
    assert result["rows"] == [["Demo Ayesha", 1250.0], ["Demo Bilal", 800.0]]
    total = await allow(session, "query", {"spec": {"dataset": "customer_balances", "select": [{"column": "balance_due", "agg": "sum"}]}})
    assert total["result"]["rows"] == [[2050.0]]
    assert hashlib.sha256(pos[1].read_bytes()).hexdigest() == before
    audit = (session.store.home / "discovery-audit.jsonl").read_text()
    assert "Demo Ayesha" not in audit and "03001234567" not in audit and "never-read" not in audit
    # Fresh query consent is required after loading a saved adapter, too.
    await session.revoke()
    assert session.adapter is None and not session.pending
    with pytest.raises(ValueError):
        session.propose("query", {"spec": SPEC})
    await allow(session, "resume")
    assert session.adapter and not session.pending


async def test_changed_scope_invalidates_pending_queries(tmp_path, pos):
    session = await ready(tmp_path, pos)
    old = session.propose("query", {"spec": SPEC})
    await allow(session, "schema")
    assert not session.pending and session.adapter is None
    with pytest.raises(ValueError):
        await session.decide(old["id"], True)


async def test_mapping_rejects_raw_sql_unmapped_fields_injection_and_schema_drift(tmp_path, pos):
    session = await ready(tmp_path, pos)
    executor = MappedExecutor(session.adapter)
    with pytest.raises(SpecError):
        executor.run({"dataset": "customer_balances", "select": [{"column": "due_over_60"}]})
    with pytest.raises(ValueError):
        validate_mapping({"stock": {"table": "inventory", "columns": {"quantity": "current_qty"}, "sql": "DROP TABLE clients"}}, session.schema)
    with pytest.raises(ValueError):
        validate_mapping({"customer_balances": {"table": "clients", "columns": {"customer_name": "password"}}}, session.schema)
    injected = {**SPEC, "filters": [{"column": "customer_name", "op": "contains", "value": "' OR 1=1 --"}]}
    assert executor.run(injected).rows == []
    with sqlite3.connect(pos[1]) as conn:
        conn.execute("ALTER TABLE clients ADD COLUMN new_field TEXT")
    with pytest.raises(SpecError, match="schema changed"):
        executor.run(SPEC)


async def test_replaced_database_is_rejected(tmp_path, pos):
    session = await ready(tmp_path, pos)
    replacement = pos[0] / "replacement.sqlite"
    replacement.write_bytes(pos[1].read_bytes())
    replacement.replace(pos[1])
    with pytest.raises(ValueError, match="file changed"):
        MappedExecutor(session.adapter).run(SPEC)


async def test_cloud_queries_fail_closed_without_local_approval(tmp_path, pos):
    session = await ready(tmp_path, pos)
    config = AgentConfig("https://example.test", "agent-demo", str(pos[1]), adapter_path=str(session.store.home / "adapter.json"))
    client = AgentClient(session.store, config)
    result = await client._answer({"request_id": "a", "spec": SPEC})
    assert result["type"] == "error" and "not approved" in result["message"]
    session.client = AgentClient(session.store, config, approval_callback=session.approve_remote_query)
    task = asyncio.create_task(session.client._answer({"request_id": "b", "spec": SPEC}))
    await asyncio.sleep(0)
    assert not task.done()
    pending = session.state()["pending"]
    assert pending[0]["action"] == "cloud_query"
    await session.decide(pending[0]["id"], True)
    result = await task
    assert result["type"] == "result" and len(result["rows"]) == 2
    denied = asyncio.create_task(session.client._answer({"request_id": "c", "spec": SPEC}))
    await asyncio.sleep(0)
    await session.decide(session.state()["pending"][0]["id"], False)
    assert (await denied)["type"] == "error"


async def test_http_boundary_and_boolean_consent(tmp_path, pos):
    app = create_setup_app(ConfigStore(tmp_path / "agent"))
    async with TestClient(TestServer(app)) as client:
        assert (await client.get("/api/state")).status == 401
        headers = {"Authorization": "Bearer " + app[STATE].token}
        assert (await client.get("/api/state", headers={**headers, "Host": "attacker.test"})).status == 403
        assert (await client.post("/api/propose", headers={**headers, "Origin": "https://attacker.test"}, json={})).status == 403
        response = await client.post("/api/propose", headers=headers, json={"action": "scan", "payload": {"folder": str(pos[0])}})
        request = await response.json()
        assert app[STATE].scan is None
        assert (await client.post("/api/decision", headers=headers, json={"id": request["id"], "allow": "false"})).status == 400
        assert app[STATE].scan is None
        assert (await client.post("/api/decision", headers=headers, json={"id": request["id"], "allow": True})).status == 200
        assert app[STATE].scan
        assert (await client.get("/")).headers["Content-Security-Policy"].find("frame-ancestors 'none'") >= 0


async def test_ai_receives_only_schema_after_consent_and_records_usage(tmp_path, pos):
    class FakeMappingLLM:
        calls = []
        def status(self):
            return {"available": True, "model": "fake", "destination": "https://example.test"}
        async def suggest(self, schema):
            self.calls.append(json.loads(json.dumps(schema)))
            return {"mapping": {"stock": {"table": "inventory", "columns": {"quantity": "current_qty"}}}, "model": "fake",
                    "usage": {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}}
    session = await ready(tmp_path, pos)
    fake = FakeMappingLLM()
    session.llm = fake
    request = session.propose("ai", {})
    assert not fake.calls
    await session.decide(request["id"], False)
    assert not fake.calls
    await allow(session, "ai")
    sent = json.dumps(fake.calls)
    assert "Demo Ayesha" not in sent and str(pos[1]) not in sent and "never-read" not in sent
    assert session.usage[0]["total_tokens"] == 120


async def test_real_mapping_http_shape_and_rejects_model_sql(tmp_path, pos, monkeypatch):
    from aiohttp import web
    received = []
    answer = {"mapping": {"stock": {"table": "inventory", "columns": {"quantity": "current_qty"}}}}
    async def completion(request):
        received.append(await request.json())
        return web.json_response({"choices": [{"message": {"content": json.dumps(answer)}}], "usage": {"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60}})
    app = web.Application()
    app.router.add_post("/v1/chat/completions", completion)
    async with TestServer(app) as server:
        monkeypatch.setenv("MUNSHI_DISCOVERY_BASE_URL", str(server.make_url("/v1")))
        monkeypatch.setenv("MUNSHI_DISCOVERY_MODEL", "fake-compatible-model")
        monkeypatch.setenv("MUNSHI_DISCOVERY_API_KEY", "dummy-key")
        llm = MappingLLM()
        schema = inspect_schema(connect_database(pos[0], str(pos[1])))
        assert (await llm.suggest(schema))["usage"]["total_tokens"] == 60
        assert received[0]["model"] == "fake-compatible-model"
        assert "Demo Ayesha" not in json.dumps(received)
        answer["mapping"]["stock"]["sql"] = "DELETE FROM clients"
        with pytest.raises(ValueError, match="invalid or unsafe"):
            await llm.suggest(schema)


async def test_cloud_ask_uses_only_mapped_fields_and_waits_for_local_approval(tmp_path, pos):
    import aiohttp
    from conftest import FakeLLM, interp
    from munshi_agent.__main__ import enroll
    from munshi_agent.client import FatalAuthError
    from munshi_cloud.api import HUB, STORE
    from munshi_cloud.app import Settings, create_app
    from munshi_cloud.gateway import AgentUnavailable
    from munshi_cloud.security import hash_password

    session = await ready(tmp_path, pos)
    llm = FakeLLM(interpretation=interp(language="en", intent="query", action="spec", spec_json=json.dumps(SPEC),
                                      interpretation_english="List the customers by their balance", language_confidence=1.0,
                                      interpretation_confidence=1.0, translation_confidence=1.0))
    app = create_app(Settings(db_path=str(tmp_path / "cloud.sqlite")), llm=llm)
    store = app[STORE]
    tenant = store.create_tenant("Discovery demo")
    shop = store.create_shop(tenant["id"], "Demo POS")
    owner = store.create_user(tenant["id"], "discovery-owner", hash_password("demo-password-123"), "owner")
    code = store.create_enrollment_code(shop["id"])
    async with TestServer(app) as server, aiohttp.ClientSession() as http:
        cloud_url = str(server.make_url("")).rstrip("/")
        await asyncio.to_thread(enroll, session.store, cloud_url, code, str(pos[1]), str(session.store.home / "adapter.json"))
        refused = AgentClient(session.store, approval_callback=session.approve_remote_query)
        with pytest.raises(FatalAuthError, match="discovery_permission_required"):
            await asyncio.wait_for(refused.run_forever(), 5)
        store.grant_pos_discovery(tenant["id"], owner["id"])
        session.client = AgentClient(session.store, approval_callback=session.approve_remote_query)
        session.client_task = asyncio.create_task(session.client.run_forever())
        try:
            await asyncio.wait_for(session.client.connected.wait(), 5)
            async with http.post(cloud_url + "/api/auth/login", json={"username": "discovery-owner", "password": "demo-password-123"}) as response:
                bearer = (await response.json())["token"]
            headers = {"Authorization": "Bearer " + bearer}

            async def ask():
                async with http.post(cloud_url + "/api/ask", headers=headers, json={"question": "Who owes me the most money?"}) as response:
                    return response.status, await response.json()

            task = asyncio.create_task(ask())
            async def wait_pending():
                while not session.pending:
                    await asyncio.sleep(0.01)
            await asyncio.wait_for(wait_pending(), 5)
            assert not task.done()
            pending = session.state()["pending"][0]
            assert pending["action"] == "cloud_query"
            await session.decide(pending["id"], True)
            status, answer = await asyncio.wait_for(task, 5)
            assert status == 200 and answer["route"] == "llm", answer
            assert answer["rows"] == [["Demo Ayesha", 1250.0], ["Demo Bilal", 800.0]]
            prompt = next(c["system"] for c in llm.calls if c["schema"] == "interpretation")
            assert "balance_due (number)" in prompt
            assert "due_over_60 (number)" not in prompt and "top_debtors:" not in prompt
            assert "inventory" not in prompt and "full_name" not in prompt  # logical fields only

            # Revoking owner consent disconnects and cancels an already waiting query.
            pending_query = asyncio.create_task(app[HUB].query(shop["id"], SPEC))
            await asyncio.wait_for(wait_pending(), 5)
            async with http.post(cloud_url + "/api/pos-discovery/permission", headers=headers, json={"allow": False}) as response:
                assert response.status == 200
            with pytest.raises(AgentUnavailable):
                await asyncio.wait_for(pending_query, 5)
            assert not app[HUB].is_connected(shop["id"])
        finally:
            await session.stop_cloud()
            session.clear_pending()


@pytest.mark.parametrize("sql", ["UPDATE clients SET balance=0", "DELETE FROM clients", "DROP TABLE clients",
                                   "SELECT password FROM clients", "SELECT total FROM invoices", "SELECT load_extension('bad')"])
async def test_mapped_executor_independent_sql_authorizer(tmp_path, pos, monkeypatch, sql):
    from munshi_agent.compiler import CompiledQuery
    session = await ready(tmp_path, pos)
    executor = MappedExecutor(session.adapter)
    entry = executor.mapping["customer_balances"]
    monkeypatch.setattr(executor, "compile", lambda raw, today=None: (CompiledQuery(sql, [], ["x"], ["number"], 10), entry))
    with pytest.raises(sqlite3.DatabaseError):
        executor.run(SPEC)
    with sqlite3.connect(pos[1]) as conn:
        assert conn.execute("SELECT SUM(balance) FROM clients").fetchone() == (2050.0,)
