"""Does every stand-in for a store or a database implement what the application actually calls on it?

This file exists because of one crash on the real VM:

    AttributeError: 'LogStore' object has no attribute 'add_columns_if_missing'

Everything else said the deployment was healthy. The databases answered, the schema was current, the grants were
right -- and the server still would not start, because `LogStore` is handed to Telemetry and the observability
classes in place of a `Store`, and one of the five methods they call was simply not there. No test noticed, because
nothing built the application with a LogStore in it.

So the protocols below are not written out by hand. They are read out of the source at test time -- every attribute
the modules that may receive a LogStore actually touch on it -- which means a sixth method added to that code
breaks this test rather than the VM.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from munshi_cloud.db.oracle import OracleDatabase
from munshi_cloud.db.sqlite import SqliteDatabase
from munshi_cloud.logstore import LogStore
from munshi_cloud.store import Store

PACKAGE = pathlib.Path(__file__).resolve().parents[1] / "munshi_cloud"

# The modules that are given `logs or store`, so their store may be a LogStore. See app.create_app.
LOGS_CONSUMERS = ("telemetry.py", "observability.py", "logretention.py")


def _is_the_variable(node, variable: str) -> bool:
    """True for `store` and for `self.store`."""
    if isinstance(node, ast.Name) and node.id == variable:
        return True
    return (isinstance(node, ast.Attribute) and node.attr == variable
            and isinstance(node.value, ast.Name) and node.value.id == "self")


def attributes_read_on(variable: str, *files: str) -> set[str]:
    """Every attribute name the given files read off `<variable>` or `self.<variable>`.

    Plain attribute access and `getattr(store, "name", default)` both count. The second form matters: a method
    looked up defensively is still a method the object is expected to have, and leaving it out is how a protocol
    quietly loses a member.
    """
    found: set[str] = set()
    for name in files:
        tree = ast.parse((PACKAGE / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and _is_the_variable(node.value, variable):
                found.add(node.attr)
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr"
                  and node.args and _is_the_variable(node.args[0], variable)
                  and len(node.args) > 1 and isinstance(node.args[1], ast.Constant)
                  and isinstance(node.args[1].value, str)):
                found.add(node.args[1].value)
    return found


def test_the_protocol_is_discovered_and_not_empty():
    """If this ever finds nothing, the discovery is broken and every test below is vacuous."""
    protocol = attributes_read_on("store", *LOGS_CONSUMERS)
    assert len(protocol) >= 5, protocol
    assert "add_columns_if_missing" in protocol, "the method that crashed the VM should be discovered"


@pytest.mark.parametrize("name", sorted(attributes_read_on("store", *LOGS_CONSUMERS)))
def test_logstore_implements_everything_the_logs_path_calls_on_a_store(name):
    assert hasattr(LogStore, name), (
        f"LogStore is handed to {', '.join(LOGS_CONSUMERS)} in place of a Store, and one of them calls "
        f"store.{name}. Add it to LogStore -- on Oracle it should check and warn, never run DDL."
    )


@pytest.mark.parametrize("name", sorted(attributes_read_on("store", *LOGS_CONSUMERS)))
def test_store_implements_them_too_so_the_two_are_interchangeable(name):
    assert hasattr(Store, name), f"Store is missing {name}, so the development path and the Oracle path differ"


# ---------------------------------------------------------------------------- the engine interface
# What Store and the memory store call on the database object underneath them.
ENGINE_INTERFACE = ("dialect", "extend", "migrate", "tx", "one", "all", "close")


@pytest.mark.parametrize("name", ENGINE_INTERFACE)
def test_the_oracle_backend_implements_the_whole_engine_interface(name):
    assert hasattr(OracleDatabase, name), f"OracleDatabase is missing {name}"


@pytest.mark.parametrize("name", ENGINE_INTERFACE)
def test_the_sqlite_backend_implements_the_whole_engine_interface(name):
    assert hasattr(SqliteDatabase, name), f"SqliteDatabase is missing {name}"


def test_the_oracle_backend_can_list_a_tables_columns():
    """What LogStore.add_columns_if_missing needs in order to check a schema instead of altering it."""
    assert hasattr(OracleDatabase, "columns")


def test_the_oracle_backend_has_what_doctor_needs():
    for name in ("ping", "connected_user"):
        assert hasattr(OracleDatabase, name), name


def test_logstore_exposes_a_dialect_like_a_store_does():
    """setup.py and Store both read `.dialect`; a store-shaped object without one is the same bug again."""
    assert hasattr(LogStore, "dialect")


def test_logstore_has_the_lifecycle_app_py_relies_on():
    for name in ("close", "flush", "health", "sync_tx"):
        assert hasattr(LogStore, name), name


# ---------------------------------------------------------------------------- the methods that must not run DDL
class FakeOracle:
    """A Logs database shaped like the Oracle one: it can list columns and it refuses to run DDL."""

    dialect = "oracle"

    def __init__(self, columns=("id", "created_at")):
        self._columns = list(columns)
        self.extended: list[str] = []

    def columns(self, table):
        return list(self._columns)

    def extend(self, schema):
        self.extended.append(schema)

    def tx(self):
        raise AssertionError("checking a schema must not open a transaction")

    def close(self):
        pass


def test_logstore_warns_about_a_missing_column_and_issues_no_ddl(caplog):
    """The application user has no DDL rights. A missing column is a warning that names the fix, not an ALTER."""
    database = FakeOracle()
    store = LogStore(database)
    try:
        with caplog.at_level("WARNING", logger="munshi.logstore"):
            store.add_columns_if_missing("ai_requests", {"key_month": "TEXT", "query_ct": "BLOB"})
    finally:
        store.close()
    assert database.extended == [], "a column check must not call extend()"
    message = " ".join(record.getMessage() for record in caplog.records)
    assert "ai_requests" in message
    assert "key_month" in message and "query_ct" in message
    assert "db-migrate" in message, "the warning should name the command that fixes it"


def test_a_logstore_with_every_column_present_says_nothing(caplog):
    store = LogStore(FakeOracle(columns=["KEY_MONTH", "QUERY_CT"]))      # Oracle reports names upper case
    try:
        with caplog.at_level("WARNING", logger="munshi.logstore"):
            store.add_columns_if_missing("ai_requests", {"key_month": "TEXT", "query_ct": "BLOB"})
    finally:
        store.close()
    assert [r.getMessage() for r in caplog.records] == []


def test_a_logs_database_that_cannot_be_reached_does_not_stop_the_check():
    class Down(FakeOracle):
        def columns(self, table):
            raise RuntimeError("the logs database is unreachable")

    store = LogStore(Down())
    try:
        store.add_columns_if_missing("ai_requests", {"key_month": "TEXT"})      # must not raise
    finally:
        store.close()


def test_a_database_that_cannot_list_columns_is_skipped_quietly():
    """A Logs store on SQLite in development has no columns(); that is not a warning, it is just not applicable."""
    class Plain:
        dialect = "sqlite"

        def close(self):
            pass

    store = LogStore(Plain())
    try:
        store.add_columns_if_missing("ai_requests", {"key_month": "TEXT"})
    finally:
        store.close()


def test_every_late_added_column_is_in_the_oracle_ddl():
    """The other half of the same bug: the generator read only the SCHEMA constants, so a fresh Oracle database was
    missing all nine columns that reached SQLite through ALTER TABLE, and the first insert naming one would have
    failed with ORA-00904."""
    import re

    from munshi_cloud.observability import NEW_COLUMNS

    from munshi_cloud.db.oracle_setup import sql_files

    # Per table, not a word search over the whole file: key_month is an original column of several Logs tables, so
    # finding the word anywhere proved nothing about ai_requests -- which is how this check stayed green while the
    # VM's ai_requests had no key_month at all.
    for table, columns in NEW_COLUMNS.items():
        ddl = "\n".join(path.read_text(encoding="utf-8") for target in ("core", "logs") for _, path in sql_files(target))
        create = re.search(rf"CREATE TABLE {table} \((.*?)\);", ddl, re.DOTALL)
        added = set(re.findall(rf"ALTER TABLE {table} ADD \((\w+) ", ddl))
        for column in columns:
            in_create = bool(create and re.search(rf"\b{column}\b", create.group(1)))
            assert in_create or column in added, f"{table}.{column} is in NEW_COLUMNS but no migration creates it"
