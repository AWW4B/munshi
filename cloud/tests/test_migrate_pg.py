import os
import sqlite3
import uuid

import pytest
from conftest import FakeLLM
from harness import make_env  # noqa: F401  (fixture)
from munshi_cloud.api import ASSISTANT, STORE

PG = os.environ.get("MUNSHI_TEST_DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(not PG, reason="MUNSHI_TEST_DATABASE_URL is not set")

if PG:
    import psycopg
    from munshi_cloud.tools.migrate_pg import migrate
    from psycopg.conninfo import make_conninfo


@pytest.fixture
def empty_database():
    name = f"munshi_mig_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(make_conninfo(PG, dbname="postgres"), autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    yield make_conninfo(PG, dbname=name)
    with psycopg.connect(make_conninfo(PG, dbname="postgres"), autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


async def populated_sqlite(make_env, monkeypatch):
    """A SQLite deployment with accounts, an assistant request, memory, an entry and a device, as a real shop would have."""
    monkeypatch.delenv("MUNSHI_DATABASE_URL", raising=False)
    monkeypatch.delenv("MUNSHI_DATABASE_SCHEMA_PREFIX", raising=False)
    env = await make_env(FakeLLM())
    assert (await env.ask("sales today"))[0] == 200
    await env.app[ASSISTANT].drain()
    memory = env.app[ASSISTANT].memory
    item = memory.add_item(tenant_id=env.tenant["id"], user_id="u1", layer="semantic", key="hours", content="Opens 9 to 9 اردو متن")
    memory.update_item(item["id"], content="Opens 10 to 10")
    status, draft = await env.call("POST", "/api/entries/draft", {"fields": {"type": "sale", "party": "Bilal", "amount": 1250.5, "note": "x"}})
    assert status == 200
    await env.call("POST", f"/api/entries/{draft['id']}/confirm", {})
    return env, env.app[STORE]


async def test_a_sqlite_deployment_moves_to_postgres_with_every_table_verified(make_env, monkeypatch, empty_database):
    env, store = await populated_sqlite(make_env, monkeypatch)
    source = store.path
    store._conn.execute("PRAGMA wal_checkpoint(FULL)")
    report = migrate(source, empty_database)
    assert report.ok, [(t.table, t.source_rows, t.copied, t.note) for t in report.tables if not t.verified] + report.problems
    by_name = {t.table: t for t in report.tables}
    assert by_name["users"].copied >= 1 and by_name["entries"].copied == 1 and by_name["memory_items"].copied == 1 and by_name["memory_versions"].copied == 2
    assert by_name["ai_requests"].copied >= 1 and by_name["tenants"].verified
    names = [t.table for t in report.tables]
    assert names.index("tenants") < names.index("shops") < names.index("users") and names.index("users") < names.index("sessions")        # parents first
    with psycopg.connect(empty_database) as conn:
        assert conn.execute("SELECT content FROM memory_items").fetchone()[0] == "Opens 10 to 10"
        assert conn.execute("SELECT total FROM entries").fetchone()[0] == 1250.5
        assert conn.execute("SELECT COUNT(*) FROM memory_fts").fetchone()[0] == 1                          # the search index came across too
        conn.execute("INSERT INTO audit_log (actor_id, tenant_id, action, detail, created_at) VALUES ('a', 't', 'after.migration', '{}', 1)")      # ids continue past the copied ones
        assert conn.execute("SELECT MAX(id) FROM audit_log").fetchone()[0] > by_name["audit_log"].copied or by_name["audit_log"].copied == 0


async def test_the_target_must_be_empty_and_the_source_is_never_changed(make_env, monkeypatch, empty_database):
    env, store = await populated_sqlite(make_env, monkeypatch)
    store._conn.execute("PRAGMA wal_checkpoint(FULL)")
    before = sqlite3.connect(store.path).execute("SELECT COUNT(*) FROM users").fetchone()[0]
    assert migrate(store.path, empty_database).ok
    second = migrate(store.path, empty_database)
    assert not second.ok and "already holds data" in second.problems[0]                                    # never mixes two histories
    assert sqlite3.connect(store.path).execute("SELECT COUNT(*) FROM users").fetchone()[0] == before


async def test_dry_run_copies_nothing_and_a_missing_source_is_reported(make_env, monkeypatch, empty_database, tmp_path):
    env, store = await populated_sqlite(make_env, monkeypatch)
    report = migrate(store.path, empty_database, dry_run=True)
    assert report.ok and all(t.copied == 0 for t in report.tables) and any(t.source_rows for t in report.tables)
    with psycopg.connect(empty_database) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    assert "does not exist" in migrate(str(tmp_path / "nope.sqlite"), empty_database).problems[0]


async def test_skipped_tables_are_left_out(make_env, monkeypatch, empty_database):
    env, store = await populated_sqlite(make_env, monkeypatch)
    store._conn.execute("PRAGMA wal_checkpoint(FULL)")
    report = migrate(store.path, empty_database, skip={"entries", "ai_requests", "ai_calls"})
    assert report.ok and "entries" not in {t.table for t in report.tables}
    with psycopg.connect(empty_database) as conn:
        assert conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0] == 0
