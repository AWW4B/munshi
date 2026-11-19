import os
import sqlite3

import pytest
from munshi_cloud import store as store_module
from munshi_cloud.db import IntegrityError
from munshi_cloud.store import Store

OLD_USERS = """
CREATE TABLE tenants (id TEXT PRIMARY KEY, name TEXT NOT NULL, plan TEXT NOT NULL DEFAULT 'pilot',
    monthly_query_quota INTEGER NOT NULL DEFAULT 1000, status TEXT NOT NULL DEFAULT 'active', created_at REAL NOT NULL);
CREATE TABLE users (id TEXT PRIMARY KEY, tenant_id TEXT REFERENCES tenants(id), username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('staff','owner','accountant','viewer')),
    active INTEGER NOT NULL DEFAULT 1, failed_logins INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), created_at REAL NOT NULL,
    expires_at REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
INSERT INTO tenants VALUES ('t1', 'Old Shop', 'pilot', 1000, 'active', 1);
INSERT INTO users VALUES ('u1', 't1', 'bilal', 'hash', 'owner', 1, 0, 0, 1);
INSERT INTO users VALUES ('u2', NULL, 'ops', 'hash2', 'staff', 1, 2, 0, 2);
INSERT INTO sessions VALUES ('tok', 'u1', 1, 9999999999, 0);
"""


def test_migrations_apply_once_and_are_idempotent(tmp_path):
    path = str(tmp_path / "a.sqlite")
    first = Store(path)
    versions = [r["version"] for r in first._all("SELECT version FROM schema_migrations ORDER BY version")]
    assert versions == [1, 2, 3]
    assert first.migrate(store_module.MIGRATIONS) == []  # nothing left to apply
    second = Store(path)  # reopening does not reapply
    assert [r["version"] for r in second._all("SELECT version FROM schema_migrations ORDER BY version")] == [1, 2, 3]


def test_failing_migration_rolls_back_and_leaves_no_version_row(tmp_path):
    store = Store(str(tmp_path / "b.sqlite"))

    def broken(conn):
        conn.execute("CREATE TABLE half_done (x INTEGER)")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        store.migrate([(99, broken)])
    assert store._one("SELECT 1 AS x FROM schema_migrations WHERE version = 99") is None
    catalog = ("SELECT name FROM sqlite_master WHERE name = 'half_done'" if store.dialect == "sqlite"
               else "SELECT table_name AS name FROM information_schema.tables WHERE table_name = 'half_done' AND table_schema = current_schema()")
    assert store._one(catalog) is None
    assert store.migrate([(99, ["CREATE TABLE now_fine (x INTEGER)"])]) == [99]  # retried successfully next time


@pytest.mark.skipif(bool(os.environ.get("MUNSHI_TEST_DATABASE_URL")), reason="upgrades a legacy SQLite file; the PostgreSQL path is tested below")
def test_old_database_keeps_every_user_and_session_through_the_role_rebuild(tmp_path):
    path = str(tmp_path / "old.sqlite")
    raw = sqlite3.connect(path)
    raw.executescript(OLD_USERS)
    raw.commit()
    raw.close()

    store = Store(path)
    users = {u["username"]: u for u in store._all("SELECT * FROM users")}
    assert set(users) == {"bilal", "ops"}
    assert users["ops"]["failed_logins"] == 2 and users["bilal"]["tenant_id"] == "t1"
    assert store._one("SELECT user_id FROM sessions WHERE token_hash = 'tok'")["user_id"] == "u1"
    assert store._all("PRAGMA foreign_key_check") == []
    assert "phone" in users["bilal"] and "display_name" in users["bilal"]
    # the new role is now allowed, an unknown one still is not
    store.create_user("t1", "imran", "hash", "salesman")
    with pytest.raises(IntegrityError):
        store.create_user("t1", "bad", "hash", "wizard")
    assert store.user_by_username("IMRAN")["role"] == "salesman"  # case-insensitive lookup survives the rebuild


def test_extend_is_idempotent(tmp_path):
    store = Store(str(tmp_path / "c.sqlite"))
    schema = "CREATE TABLE IF NOT EXISTS extra (id INTEGER PRIMARY KEY, v TEXT);"
    store.extend(schema)
    store.extend(schema)
    assert store._one("SELECT COUNT(*) AS n FROM extra")["n"] == 0


def test_roles_and_case_insensitive_usernames_on_a_fresh_database(tmp_path):
    """Runs on whichever engine the suite uses: the salesman role exists, unknown roles are refused, usernames ignore case."""
    store = Store(str(tmp_path / "d.sqlite"))
    tenant = store.create_tenant("Shop")
    for role in ("owner", "accountant", "salesman", "viewer"):
        store.create_user(tenant["id"], f"user-{role}", "hash", role)
    store.create_user(None, "ops", "hash", "staff")
    with pytest.raises(IntegrityError):
        store.create_user(tenant["id"], "wizard", "hash", "wizard")
    assert store.user_by_username("USER-SALESMAN")["role"] == "salesman"
    with pytest.raises(IntegrityError):
        store.create_user(tenant["id"], "User-Owner", "hash", "owner")      # same name, different case: refused
