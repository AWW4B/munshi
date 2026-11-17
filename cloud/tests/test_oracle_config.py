"""Settings, refusals, grants and the logs queue. No database, no driver, no credentials.

These are the checks that decide whether the production server starts at all, and whether a logs outage is a
nuisance or an outage. They have to hold before anyone copies a wallet onto a VM.
"""

from __future__ import annotations

import os

import pytest

from munshi_cloud.db import oracle_configured
from munshi_cloud.db.oracle import OracleConfigError, OracleDatabase, check_not_admin, check_wallet, oracle_settings
from munshi_cloud.db.oracle_setup import grant_statements, statements, table_names
from munshi_cloud.logstore import LogStore
from munshi_cloud.production import StartupRefused, enforce


def env_for(wallet, **extra):
    base = {
        "MUNSHI_DB_ENGINE": "oracle",
        "MUNSHI_ENV": "production",
        "MUNSHI_ROLE": "cloud",
        "MUNSHI_ORACLE_CORE_USER": "MUNSHI_APP",
        "MUNSHI_ORACLE_CORE_PASSWORD": "not-a-real-password",
        "MUNSHI_ORACLE_CORE_DSN": "munshicore_tp",
        "MUNSHI_ORACLE_CORE_WALLET_DIR": str(wallet / "core"),
        "MUNSHI_ORACLE_LOGS_USER": "MUNSHI_APP",
        "MUNSHI_ORACLE_LOGS_PASSWORD": "not-a-real-password",
        "MUNSHI_ORACLE_LOGS_DSN": "munshilogs_tp",
        "MUNSHI_ORACLE_LOGS_WALLET_DIR": str(wallet / "logs"),
    }
    base.update(extra)
    return base


@pytest.fixture
def wallets(tmp_path):
    """Two wallet folders with the files thin mode needs. The contents are never read, so they stay empty."""
    for target in ("core", "logs"):
        directory = tmp_path / target
        directory.mkdir()
        (directory / "tnsnames.ora").write_text("", encoding="utf-8")
        (directory / "ewallet.pem").write_text("", encoding="utf-8")
    return tmp_path


# ---------------------------------------------------------------------------- settings
def test_settings_are_read_per_target(wallets):
    core = oracle_settings("core", env_for(wallets))
    logs = oracle_settings("logs", env_for(wallets))
    assert (core["dsn"], logs["dsn"]) == ("munshicore_tp", "munshilogs_tp")
    assert (core["schema"], logs["schema"]) == ("MUNSHI_CORE", "MUNSHI_LOGS")


def test_the_pools_are_small_because_the_vm_has_about_a_gigabyte(wallets):
    assert oracle_settings("core", env_for(wallets))["pool_max"] == 4
    assert oracle_settings("logs", env_for(wallets))["pool_max"] == 2


def test_the_pool_size_can_be_overridden(wallets):
    settings = oracle_settings("core", env_for(wallets, MUNSHI_ORACLE_CORE_POOL_MAX="8"))
    assert settings["pool_max"] == 8


def test_a_missing_setting_names_itself(wallets):
    env = env_for(wallets)
    del env["MUNSHI_ORACLE_CORE_DSN"]
    with pytest.raises(OracleConfigError, match="MUNSHI_ORACLE_CORE_DSN"):
        oracle_settings("core", env)


def test_an_unset_wallet_password_is_none_not_an_empty_string(wallets):
    # An auto-login wallet has no password, and oracledb wants None rather than "".
    assert oracle_settings("core", env_for(wallets))["wallet_password"] is None


def test_oracle_is_only_considered_configured_when_the_engine_says_so(wallets):
    assert oracle_configured(env_for(wallets)) is True
    assert oracle_configured(env_for(wallets, MUNSHI_DB_ENGINE="sqlite")) is False
    assert oracle_configured({}) is False


# ---------------------------------------------------------------------------- refusals
@pytest.mark.parametrize("user", ["ADMIN", "admin", "SYS", "system"])
def test_an_administrator_account_is_refused_for_the_application(user):
    with pytest.raises(OracleConfigError, match="must not connect as ADMIN"):
        check_not_admin(user)


def test_the_database_object_refuses_an_administrator_before_it_opens_anything(wallets):
    with pytest.raises(OracleConfigError, match="must not connect as ADMIN"):
        OracleDatabase("core", env_for(wallets, MUNSHI_ORACLE_CORE_USER="ADMIN"))


def test_an_incomplete_wallet_names_the_missing_file(tmp_path):
    (tmp_path / "tnsnames.ora").write_text("", encoding="utf-8")
    assert check_wallet(tmp_path) == ["ewallet.pem"]


def test_a_wallet_folder_that_does_not_exist_says_so(tmp_path):
    missing = check_wallet(tmp_path / "nowhere")
    assert missing and "does not exist" in missing[0]


def test_a_complete_wallet_reports_nothing_missing_and_opens_no_file(wallets):
    assert check_wallet(wallets / "core") == []


# ---------------------------------------------------------------------------- start-up
def test_development_skips_every_production_check(tmp_path):
    assert enforce({"MUNSHI_ENV": "development"}, cwd=tmp_path) == ["development mode: production checks skipped"]


def test_production_needs_a_role(wallets, tmp_path):
    env = env_for(wallets)
    del env["MUNSHI_ROLE"]
    with pytest.raises(StartupRefused, match="MUNSHI_ROLE"):
        enforce(env, cwd=tmp_path)


def test_the_shared_server_refuses_to_run_on_a_local_sqlite_file(tmp_path):
    with pytest.raises(StartupRefused, match="will not run on a local SQLite file"):
        enforce({"MUNSHI_ENV": "production", "MUNSHI_ROLE": "cloud"}, cwd=tmp_path)


def test_a_dotenv_file_beside_the_application_is_refused_in_production(wallets, tmp_path):
    (tmp_path / ".env").write_text("MUNSHI_ORACLE_CORE_PASSWORD=leaked\n", encoding="utf-8")
    with pytest.raises(Exception):  # noqa: B017 - SecretsError or StartupRefused; either one stops the server
        enforce(env_for(wallets), cwd=tmp_path)


def test_a_complete_production_configuration_passes_every_check(wallets, tmp_path):
    passed = enforce(env_for(wallets), cwd=tmp_path)
    assert "role is cloud" in passed
    assert any("core: application user is not ADMIN" in line for line in passed)
    assert any("logs: application user is not ADMIN" in line for line in passed)


def test_no_check_result_contains_a_password(wallets, tmp_path):
    assert all("not-a-real-password" not in line for line in enforce(env_for(wallets), cwd=tmp_path))


@pytest.mark.skipif(os.name != "posix", reason="Windows has no world-readable bit to check")
def test_a_world_readable_wallet_is_refused(wallets, tmp_path):
    os.chmod(wallets / "core", 0o755)
    with pytest.raises(StartupRefused, match="readable by other users"):
        enforce(env_for(wallets), cwd=tmp_path)


# ---------------------------------------------------------------------------- grants
def test_the_application_user_gets_a_session_and_nothing_resembling_ddl():
    grants = grant_statements("core", "MUNSHI_CORE", "MUNSHI_APP")
    assert grants[0] == "GRANT CREATE SESSION TO MUNSHI_APP"
    # Compare the privilege clause only: a table called memory_feedback contains "dba" and would match otherwise.
    privileges = " ".join(line.split(" ON ")[0].upper() for line in grants)
    assert not any(word in privileges for word in ("CREATE TABLE", "CREATE ANY", "DBA", "RESOURCE", "UNLIMITED TABLESPACE", "DROP", "ALTER", "EXECUTE"))


def test_the_audit_log_can_be_written_and_read_but_never_changed():
    grants = {line.split(" ON ")[1].split(" TO ")[0]: line for line in grant_statements("core", "MUNSHI_CORE", "MUNSHI_APP") if " ON " in line}
    audit = grants["MUNSHI_CORE.audit_log"]
    assert "SELECT, INSERT ON" in audit
    assert "UPDATE" not in audit and "DELETE" not in audit


def test_the_logs_database_may_delete_for_retention_but_update_only_the_one_table_that_needs_it():
    grants = {line.split(" ON ")[1].split(" TO ")[0]: line for line in grant_statements("logs", "MUNSHI_LOGS", "MUNSHI_APP") if " ON " in line}
    assert "DELETE" in grants["MUNSHI_LOGS.query_log"]
    assert "UPDATE" not in grants["MUNSHI_LOGS.query_log"]
    assert "UPDATE" in grants["MUNSHI_LOGS.ai_requests"]      # feedback is set after the answer was given


def test_every_table_the_ddl_creates_is_granted():
    for target, owner in (("core", "MUNSHI_CORE"), ("logs", "MUNSHI_LOGS")):
        granted = {line.split(" ON ")[1].split(" TO ")[0] for line in grant_statements(target, owner, "MUNSHI_APP") if " ON " in line}
        assert {f"{owner}.{table}" for table in table_names(target)} <= granted


def test_shop_data_tables_are_in_neither_database():
    everywhere = set(table_names("core")) | set(table_names("logs"))
    assert not everywhere & {"entries", "customers", "reminders", "imports", "stock_adjustments", "owner_pins", "credit_limits", "messages_log"}


def test_the_core_database_holds_the_accounts_and_the_logs_database_holds_the_evidence():
    assert {"users", "sessions", "tenants", "audit_log", "devices"} <= set(table_names("core"))
    assert {"ai_requests", "ai_calls", "query_log"} <= set(table_names("logs"))
    assert "query_log" not in table_names("core")


def test_a_pl_sql_block_is_one_statement_not_three():
    text = ("CREATE TABLE t (id NUMBER(19));\n"
            "CREATE OR REPLACE TRIGGER t_no_update BEFORE UPDATE ON t BEGIN raise_application_error(-20001, 'no'); END;\n"
            "CREATE INDEX t_id ON t(id);\n")
    parsed = statements(text)
    assert len(parsed) == 3
    assert parsed[1].endswith("END;")


def test_comments_and_blank_lines_are_not_statements():
    assert statements("-- a comment\n\nSELECT 1 FROM dual;\n") == ["SELECT 1 FROM dual"]


# ---------------------------------------------------------------------------- the logs queue
class _Broken:
    """A logs database that is down, which is the case that must not matter."""

    def tx(self):
        raise RuntimeError("the logs database is unreachable")

    def one(self, *_args):
        raise RuntimeError("the logs database is unreachable")

    def all(self, *_args):
        raise RuntimeError("the logs database is unreachable")

    def extend(self, _schema):
        raise RuntimeError("the logs database is unreachable")

    def close(self):
        pass


class _Recording:
    def __init__(self):
        self.applied = []

    def tx(self):
        from contextlib import contextmanager

        @contextmanager
        def transaction():
            cursor = type("C", (), {"rowcount": 1, "execute": lambda s, sql, params=(): self.applied.append((sql, tuple(params)))})()
            yield cursor

        return transaction()

    def close(self):
        pass


def test_a_write_reaches_the_database_through_the_background_thread():
    store = LogStore(_Recording())
    try:
        with store._tx() as cursor:
            cursor.execute("INSERT INTO ai_requests (id) VALUES (?)", ["r1"])
        assert store.flush() is True
        assert store.db.applied == [("INSERT INTO ai_requests (id) VALUES (?)", ("r1",))]
    finally:
        store.close()


def test_a_logs_outage_does_not_raise_into_the_request():
    store = LogStore(_Broken())
    try:
        with store._tx() as cursor:               # a login writing its audit trail
            cursor.execute("INSERT INTO query_log (question) VALUES (?)", ["x"])
        store.flush()
        assert store._one("SELECT 1") is None      # a dashboard read returns nothing rather than failing
        assert store._all("SELECT 1") == []
        store.extend("CREATE TABLE whatever (id TEXT)")
        assert store.health()["failed"] >= 1
    finally:
        store.close()


def test_a_full_queue_drops_rows_and_counts_them_instead_of_blocking():
    store = LogStore(_Broken(), queue_size=1)
    try:
        store.queued.put_nowait([("INSERT INTO t VALUES (1)", ())])   # occupy the only slot
        for _ in range(5):
            with store._tx() as cursor:
                cursor.execute("INSERT INTO t VALUES (?)", [1])
        assert store.dropped >= 1
    finally:
        store.close()


def test_an_empty_transaction_queues_nothing():
    store = LogStore(_Recording())
    try:
        with store._tx():
            pass
        assert store.queued.qsize() == 0
    finally:
        store.close()


def test_sync_tx_gives_a_real_row_count_for_the_two_callers_that_need_one():
    store = LogStore(_Recording())
    try:
        with store.sync_tx() as cursor:
            cursor.execute("UPDATE ai_requests SET feedback = ? WHERE id = ?", ["up", "r1"])
            assert cursor.rowcount == 1
    finally:
        store.close()


def test_sync_tx_swallows_an_outage_too():
    store = LogStore(_Broken())
    try:
        with store.sync_tx():
            pass                                   # the block simply does not run; nothing is raised
        assert store.health()["failed"] >= 1
    finally:
        store.close()
