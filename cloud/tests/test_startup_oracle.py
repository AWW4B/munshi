"""Build the whole application the way the VM does, with an Oracle-shaped Logs database. No database needed.

The crash this guards against got all the way to a production VM because nothing ever called create_app() with a
LogStore in it. Every other test either passed a store in, or ran in development where open_logs_database() returns
None and the Logs path is never built at all. So the one line that mattered -- `Telemetry(logs or store, ...)` --
was never executed with `logs` set.

These tests build the real application object, with the real LogStore, around a Logs database that behaves like
Oracle: it answers queries, it can list its columns, and it has no DDL rights. Nothing binds a port and nothing
connects to Oracle.
"""

from __future__ import annotations

import logging

import pytest

from munshi_cloud import app as app_module
from munshi_cloud.api import LOGS, STORE, TELEMETRY
from munshi_cloud.app import Settings, create_app
from munshi_cloud.logstore import LogStore
from munshi_cloud.observability import NEW_COLUMNS


class OracleShapedLogs:
    """What OracleDatabase looks like from the outside, without Oracle.

    The two things that matter: `columns()` answers from a catalogue, and `extend()` runs no DDL -- because the
    application user on the real database is not allowed to.
    """

    dialect = "oracle"

    def __init__(self, columns: dict[str, list[str]] | None = None):
        self.columns_by_table = columns if columns is not None else {
            table: [name.upper() for name in names] for table, names in NEW_COLUMNS.items()
        }
        self.statements: list[tuple[str, tuple]] = []
        self.ddl: list[str] = []
        self.closed = False

    # ---- the engine interface
    def columns(self, table):
        return list(self.columns_by_table.get(table, []))

    def extend(self, schema):
        self.ddl.append(schema)        # recorded, not run: the real one has no rights to run it

    def migrate(self, migrations):
        return []

    def tx(self):
        from contextlib import contextmanager

        @contextmanager
        def transaction():
            def execute(sql, params=()):
                self.statements.append((sql, tuple(params or ())))
                return type("Cursor", (), {"rowcount": 1})()

            yield type("Cursor", (), {"rowcount": 1, "execute": staticmethod(execute)})()

        return transaction()

    def one(self, sql, params=()):
        return None

    def all(self, sql, params=()):
        return []

    def close(self):
        self.closed = True


@pytest.fixture
def oracle_logs(monkeypatch):
    """create_app opens the Logs database itself, so this is what it finds when it looks."""
    database = OracleShapedLogs()
    monkeypatch.setattr(app_module, "open_logs_database", lambda: database)
    return database


@pytest.fixture
def settings(tmp_path):
    return Settings(db_path=str(tmp_path / "core.sqlite"), role="cloud")


async def build(settings):
    """create_app plus the start-up and cleanup hooks aiohttp would run, so the test covers the real lifecycle."""
    application = create_app(settings)
    for handler in application.on_startup:
        await handler(application)
    return application


async def tear_down(application):
    for handler in application.on_cleanup:
        await handler(application)


# ---------------------------------------------------------------------------- the crash, as a test
@pytest.mark.asyncio
async def test_the_application_starts_with_an_oracle_shaped_logs_database(oracle_logs, settings):
    """This is the exact failure from the VM: AttributeError on LogStore during Telemetry's construction."""
    application = await build(settings)
    try:
        assert isinstance(application[LOGS], LogStore)
        assert application[TELEMETRY].store is application[LOGS], "telemetry must write to the Logs database"
        assert len(list(application.router.routes())) > 100
    finally:
        await tear_down(application)


@pytest.mark.asyncio
async def test_no_ddl_is_ever_executed_against_the_logs_database(oracle_logs, settings):
    """The schema belongs to a user nothing can log in as, so the running server must never execute DDL on it.

    `extend()` is still called with the schema text -- that is how the store and the engine talk -- but the Oracle
    backend deliberately runs none of it, which is what this stand-in reproduces. What matters is the statements
    that reach the database: writes and reads, never CREATE, ALTER, DROP or TRUNCATE.
    """
    application = await build(settings)
    try:
        for sql, _ in oracle_logs.statements:
            first = sql.strip().split()[0].upper()
            assert first not in {"CREATE", "ALTER", "DROP", "TRUNCATE", "RENAME"}, sql
    finally:
        await tear_down(application)


@pytest.mark.asyncio
async def test_retention_runs_against_the_logs_database_at_start_up(oracle_logs, settings):
    """A side effect worth pinning down: the purge reaches the Logs database, not the Core one."""
    application = await build(settings)
    try:
        deletes = [sql for sql, _ in oracle_logs.statements if sql.strip().upper().startswith("DELETE")]
        assert any("ai_requests" in sql for sql in deletes), deletes
    finally:
        await tear_down(application)


@pytest.mark.asyncio
async def test_a_logs_database_missing_a_column_warns_and_still_starts(settings, monkeypatch, caplog):
    """A database behind the code is a deployment problem, not a reason to leave the shop without a till."""
    behind = OracleShapedLogs(columns={"ai_requests": ["ID"], "ai_calls": ["ID"]})
    monkeypatch.setattr(app_module, "open_logs_database", lambda: behind)
    with caplog.at_level(logging.WARNING, logger="munshi.logstore"):
        application = await build(settings)
    try:
        message = " ".join(record.getMessage() for record in caplog.records)
        assert "db-migrate" in message
        assert "key_month" in message or "cached_tokens" in message
        assert application[TELEMETRY] is not None, "the server still came up"
    finally:
        await tear_down(application)


@pytest.mark.asyncio
async def test_a_logs_database_that_is_down_does_not_stop_start_up(settings, monkeypatch):
    class Down(OracleShapedLogs):
        def columns(self, table):
            raise RuntimeError("ORA-12170: TNS:Connect timeout occurred")

        def extend(self, schema):
            raise RuntimeError("ORA-12170: TNS:Connect timeout occurred")

        def tx(self):
            raise RuntimeError("ORA-12170: TNS:Connect timeout occurred")

    monkeypatch.setattr(app_module, "open_logs_database", lambda: Down())
    application = await build(settings)
    try:
        assert application[STORE] is not None
    finally:
        await tear_down(application)


@pytest.mark.asyncio
async def test_cloud_mode_serves_no_shop_data_routes(oracle_logs, settings):
    application = await build(settings)
    try:
        paths = {getattr(route.resource, "canonical", "") for route in application.router.routes()}
        for forbidden in ("/api/customers", "/api/entries", "/api/daybook"):
            assert forbidden not in paths, f"{forbidden} must not exist on the shared cloud server"
    finally:
        await tear_down(application)


@pytest.mark.asyncio
async def test_hub_mode_still_serves_them(oracle_logs, tmp_path):
    application = await build(Settings(db_path=str(tmp_path / "hub.sqlite"), role="hub"))
    try:
        paths = {getattr(route.resource, "canonical", "") for route in application.router.routes()}
        assert any(path.startswith("/api/") for path in paths)
        assert len(paths) > 50
    finally:
        await tear_down(application)


@pytest.mark.asyncio
async def test_shutting_down_closes_the_logs_database(oracle_logs, settings):
    application = await build(settings)
    await tear_down(application)
    assert oracle_logs.closed, "the Logs pool must be closed on shutdown"


# ---------------------------------------------------------------------------- doctor runs the same path
def test_doctor_builds_the_application(tmp_path, monkeypatch):
    """The check that would have caught this on the VM before systemd did."""
    from munshi_cloud.setup import _startup_step

    monkeypatch.setenv("MUNSHI_DB_PATH", str(tmp_path / "doctor.sqlite"))
    monkeypatch.setattr(app_module, "open_logs_database", lambda: OracleShapedLogs())
    step = _startup_step()
    assert step.ok, step.detail
    assert "routes" in step.detail


def test_doctor_reports_a_startup_crash_instead_of_raising(monkeypatch):
    def explode():
        raise RuntimeError("ORA-00904: \"KEY_MONTH\": invalid identifier")

    monkeypatch.setattr(app_module, "open_logs_database", explode)
    from munshi_cloud.setup import _startup_step

    step = _startup_step()
    assert not step.ok
    assert "ORA-00904" in step.detail
