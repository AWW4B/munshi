"""PostgreSQL-specific behaviour. Needs MUNSHI_TEST_DATABASE_URL (a throwaway database); skipped otherwise."""

import os
import uuid

import pytest

URL = os.environ.get("MUNSHI_TEST_DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(not URL, reason="MUNSHI_TEST_DATABASE_URL is not set")

if URL:
    import psycopg
    from munshi_cloud.db import DatabaseError, IntegrityError, database_url, open_database
    from munshi_cloud.store import Store


@pytest.fixture
def database(tmp_path, monkeypatch):
    schema = f"t_{uuid.uuid4().hex[:10]}"
    monkeypatch.setenv("MUNSHI_DATABASE_URL", URL)
    monkeypatch.setenv("MUNSHI_DATABASE_SCHEMA", schema)
    db = open_database(str(tmp_path / "ignored.sqlite"))
    yield db
    db.close()
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def test_the_url_wins_over_the_path_and_force_sqlite_wins_over_the_url(tmp_path, monkeypatch):
    monkeypatch.setenv("MUNSHI_DATABASE_URL", URL)
    assert database_url(str(tmp_path / "x.sqlite")) == URL
    sqlite = open_database(str(tmp_path / "forced.sqlite"), engine="sqlite")
    assert sqlite.dialect == "sqlite" and (tmp_path / "forced.sqlite").exists()
    sqlite.close()


def test_numbers_come_back_as_python_numbers_not_decimals(database):
    database.extend("CREATE TABLE IF NOT EXISTS n (v INTEGER, r REAL);")
    with database.tx() as c:
        c.execute("INSERT INTO n VALUES (?, ?)", (3, 1.25))
        c.execute("INSERT INTO n VALUES (?, ?)", (4, 2.5))
    row = database.one("SELECT SUM(v) AS s, AVG(v) AS a, SUM(r) AS fr, ROUND(CAST(SUM(r) AS NUMERIC), 1) AS rr, COUNT(*) AS n FROM n")
    assert row == {"s": 7, "a": 3.5, "fr": 3.75, "rr": 3.8, "n": 2} and type(row["s"]) is int


def test_booleans_are_stored_as_integers_and_rows_support_both_access_styles(database):
    database.extend("CREATE TABLE IF NOT EXISTS b (flag INTEGER NOT NULL, label TEXT);")
    with database.tx() as c:
        c.execute("INSERT INTO b VALUES (?, ?)", (True, "yes"))
        row = c.execute("SELECT flag, label FROM b").fetchone()
        assert row[0] == 1 and row["label"] == "yes"
    assert database.one("SELECT flag FROM b") == {"flag": 1}


def test_nul_bytes_are_dropped_and_the_row_is_stored(database):
    database.extend("CREATE TABLE IF NOT EXISTS t (v TEXT);")
    with database.tx() as c:
        c.execute("INSERT INTO t VALUES (?)", ("a" + chr(0) + "b",))
    assert database.one("SELECT v FROM t") == {"v": "ab"}


def test_a_failed_transaction_rolls_back_completely(database):
    database.extend("CREATE TABLE IF NOT EXISTS t (v TEXT PRIMARY KEY);")
    with pytest.raises(IntegrityError):
        with database.tx() as c:
            c.execute("INSERT INTO t VALUES ('a')")
            c.execute("INSERT INTO t VALUES ('a')")
    assert database.all("SELECT * FROM t") == []


def test_upsert_replaces_by_primary_key_and_ignore_keeps_the_first(database):
    database.extend("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0);")
    with database.tx() as c:
        c.execute("INSERT OR REPLACE INTO kv VALUES (?, ?, ?)", ("a", "one", 1))
        c.execute("INSERT OR REPLACE INTO kv VALUES (?, ?, ?)", ("a", "two", 2))
        c.execute("INSERT OR IGNORE INTO kv VALUES (?, ?, ?)", ("a", "three", 3))
        c.execute("INSERT OR IGNORE INTO kv VALUES (?, ?, ?)", ("b", "x", 4))
    assert database.all("SELECT * FROM kv ORDER BY k") == [{"k": "a", "v": "two", "n": 2}, {"k": "b", "v": "x", "n": 4}]


def test_append_only_triggers_reject_edits_with_a_database_error(tmp_path, monkeypatch):
    schema = f"t_{uuid.uuid4().hex[:10]}"
    monkeypatch.setenv("MUNSHI_DATABASE_URL", URL)
    monkeypatch.setenv("MUNSHI_DATABASE_SCHEMA", schema)
    store = Store(str(tmp_path / "s.sqlite"))
    try:
        store.audit("test.action", {"x": 1})
        with pytest.raises(DatabaseError, match="append-only"):
            store._conn.execute("UPDATE audit_log SET action = 'x'")
        with pytest.raises(DatabaseError, match="append-only"):
            store._conn.execute("DELETE FROM audit_log")
    finally:
        store.close()
        with psycopg.connect(URL, autocommit=True) as conn:
            conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def test_migrations_apply_once_and_two_stores_can_share_one_database(tmp_path, monkeypatch):
    schema = f"t_{uuid.uuid4().hex[:10]}"
    monkeypatch.setenv("MUNSHI_DATABASE_URL", URL)
    monkeypatch.setenv("MUNSHI_DATABASE_SCHEMA", schema)
    monkeypatch.delenv("MUNSHI_DATABASE_SCHEMA_PREFIX", raising=False)   # the suite's per-path isolation would give each path its own schema
    first, second = Store("a"), Store("b")             # the path is ignored on PostgreSQL: both open the same database, the way two API processes do
    try:
        assert [r["version"] for r in first._all("SELECT version FROM schema_migrations ORDER BY version")] == [1, 2]
        tenant = first.create_tenant("Shared")
        assert second.get_tenant(tenant["id"])["name"] == "Shared"
    finally:
        first.close()
        second.close()
        with psycopg.connect(URL, autocommit=True) as conn:
            conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
