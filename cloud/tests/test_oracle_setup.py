"""db-setup's behaviour when things are already done, or several things are wrong at once.

Both are real-database lessons. Re-running setup hit ORA-28007 because the password policy will not let a password
be set to the one already in use, and the DDL stopped at the first rejected statement, which meant one trip to the
VM per syntax mistake. Neither needs a database to test: the cursor is a stand-in that raises the ORA- numbers.
"""

from __future__ import annotations

import pytest

from munshi_cloud.db import oracle_setup as setup
from munshi_cloud.db.oracle_setup import PASSWORD_ALREADY_SET, SetupError, Step, error_code


class OracleError(Exception):
    """What oracledb raises: an exception whose first argument carries .code and .message."""

    def __init__(self, code: int, message: str = "oracle said no"):
        super().__init__(type("Error", (), {"code": code, "message": message})())


class FakeCursor:
    """Accepts statements, and raises the ORA- number the test asked for on the ones it names."""

    def __init__(self, fail: dict[str, int] | None = None, rows=()):
        self.statements: list[str] = []
        self.fail = fail or {}
        self.rows = list(rows)

    def execute(self, sql, params=None):
        self.statements.append(" ".join(sql.split()))
        for fragment, code in self.fail.items():
            if fragment.lower() in sql.lower():
                raise OracleError(code)
        return self

    def fetchall(self):
        return self.rows


# ---------------------------------------------------------------------------- error codes
def test_the_ora_number_is_read_off_an_oracledb_exception():
    assert error_code(OracleError(28007)) == PASSWORD_ALREADY_SET


def test_a_plain_python_exception_has_no_ora_number():
    assert error_code(ValueError("not oracle")) is None


@pytest.mark.parametrize("code", setup.ALREADY_THERE)
def test_every_tolerated_code_is_treated_as_already_done(code):
    assert setup._is_already_there(OracleError(code))


def test_a_real_syntax_error_is_not_tolerated():
    assert not setup._is_already_there(OracleError(3076, "unexpected item DEFAULT"))


# ---------------------------------------------------------------------------- the application user
def test_a_new_application_user_is_created():
    cursor = FakeCursor()
    assert setup._create_app_user(cursor, "MUNSHI_APP", "a-password") == "created"
    assert any(statement.startswith("CREATE USER MUNSHI_APP IDENTIFIED BY") for statement in cursor.statements)


def test_an_existing_user_has_its_password_set_to_match_the_settings_file():
    cursor = FakeCursor(fail={"CREATE USER": 1920})
    assert "password set" in setup._create_app_user(cursor, "MUNSHI_APP", "a-password")
    assert any(statement.startswith("ALTER USER MUNSHI_APP IDENTIFIED BY") for statement in cursor.statements)


def test_a_password_the_policy_refuses_to_reuse_is_a_success_not_a_failure():
    """ORA-28007 means the password is already the one in the settings file. That is the goal, not an error."""
    cursor = FakeCursor(fail={"CREATE USER": 1920, "ALTER USER": PASSWORD_ALREADY_SET})
    assert setup._create_app_user(cursor, "MUNSHI_APP", "a-password") == \
        "already there, password already matches the settings file"


def test_a_genuinely_wrong_password_still_fails_loudly():
    cursor = FakeCursor(fail={"CREATE USER": 1920, "ALTER USER": 28003})      # password verification failed
    with pytest.raises(SetupError, match="Could not set the password"):
        setup._create_app_user(cursor, "MUNSHI_APP", "a-password")


def test_no_failure_message_repeats_the_password():
    cursor = FakeCursor(fail={"CREATE USER": 1017})
    with pytest.raises(SetupError) as raised:
        setup._create_app_user(cursor, "MUNSHI_APP", "the-secret-value")
    assert "the-secret-value" not in str(raised.value)


def test_a_password_with_a_double_quote_is_refused_rather_than_breaking_the_statement():
    with pytest.raises(SetupError, match="double quote"):
        setup._create_app_user(FakeCursor(), "MUNSHI_APP", 'has"quote')


# ---------------------------------------------------------------------------- applying the DDL
def test_every_rejected_statement_is_reported_in_one_run():
    """Not one trip to the VM per mistake: name them all, with their ORA- numbers."""
    cursor = FakeCursor(fail={"CREATE TABLE tenants": 3076, "CREATE TABLE shops": 3076})
    steps: list[Step] = []
    setup._apply(cursor, "core", steps)
    failures = [step for step in steps if not step.ok]
    assert len([s for s in failures if "ORA-03076" in s.detail]) == 2
    assert any("tenants" in step.name for step in failures)
    assert any("shops" in step.name for step in failures)


def test_a_file_with_a_rejected_statement_is_not_recorded_as_applied():
    cursor = FakeCursor(fail={"CREATE TABLE tenants": 3076})
    steps: list[Step] = []
    version, applied = setup._apply(cursor, "core", steps)
    assert applied == [2, 3, 4]                  # 001 is NOT recorded, so a re-run retries it; 002, 003 and 004 are independent of it
    assert sum(1 for statement in cursor.statements if statement.startswith("INSERT INTO schema_migrations")) == 3
    assert any("NOT recorded" in step.detail for step in steps)


def test_a_file_that_went_in_completely_is_recorded():
    cursor = FakeCursor()
    steps: list[Step] = []
    version, applied = setup._apply(cursor, "core", steps)
    assert applied == [1, 2, 3, 4] and version == 4
    assert any(statement.startswith("INSERT INTO schema_migrations") for statement in cursor.statements)
    assert all(step.ok for step in steps)


def test_statements_that_already_exist_do_not_count_as_failures():
    """Every statement comes back ORA-00955: that is what a second run looks like, and it must be clean."""
    cursor = FakeCursor(fail={"CREATE ": 955})
    steps: list[Step] = []
    version, applied = setup._apply(cursor, "core", steps)
    assert applied == [1, 2, 3, 4]
    assert all(step.ok for step in steps)


def test_a_version_already_recorded_is_skipped_entirely():
    cursor = FakeCursor(rows=[(1,), (2,), (3,), (4,)])
    steps: list[Step] = []
    version, applied = setup._apply(cursor, "core", steps)
    assert (version, applied) == (4, [])
    assert not any("CREATE TABLE tenants" in statement for statement in cursor.statements)


def test_a_reported_statement_carries_no_values_from_the_schema():
    name = setup._first_words("CREATE TABLE tenants (  id VARCHAR2(400 CHAR) DEFAULT 'pilot' NOT NULL)")
    assert name == "CREATE TABLE tenants..."
    assert "pilot" not in name


def test_both_databases_ddl_can_be_applied_against_the_stand_in():
    """A fresh database runs every migration in order: four each."""
    for target, expected in (("core", [1, 2, 3, 4]), ("logs", [1, 2, 3, 4])):
        steps: list[Step] = []
        _, applied = setup._apply(FakeCursor(), target, steps)
        assert applied == expected, target
        assert all(step.ok for step in steps), [s.detail for s in steps if not s.ok]


# ---------------------------------------------------------------------------- db-migrate must grant what it creates
class FakeConnection:
    def __init__(self, cursor):
        self._cursor, self.committed, self.closed = cursor, False, False

    def cursor(self):
        return self._cursor

    def commit(self):
        self.committed = True

    def close(self):
        self.closed = True


def _migrate(monkeypatch, cursor, target="logs", env=None):
    env = env or {f"MUNSHI_ORACLE_{target.upper()}_{k}": v for k, v in (("USER", "MUNSHI_APP"), ("PASSWORD", "pw"), ("DSN", "alias"), ("WALLET_DIR", "/w"))}
    connection = FakeConnection(cursor)
    monkeypatch.setattr(setup, "_connect_admin", lambda settings, password: connection)
    return setup.run_migrate(target, env, ask=lambda prompt: "admin-secret"), connection


def test_a_migration_that_adds_a_table_also_grants_it_to_the_application_user(monkeypatch):
    """db-migrate used to create tables and grant nothing, so agent_events would have existed and the first insert into it
    would have failed with ORA-00942 for the application user."""
    cursor = FakeCursor(rows=[(1,), (2,)])                       # the database is at version 2; 003 is pending
    steps, connection = _migrate(monkeypatch, cursor)
    assert all(step.ok for step in steps), [s.detail for s in steps if not s.ok]
    assert any(s.startswith("CREATE TABLE agent_events") for s in cursor.statements)
    assert "GRANT SELECT, INSERT, DELETE ON MUNSHI_LOGS.agent_events TO MUNSHI_APP" in cursor.statements
    assert [s.name for s in steps][-2:] == ["Schema", "Privileges"] and connection.committed and connection.closed


def test_migrate_with_nothing_pending_still_re_grants_and_is_clean(monkeypatch):
    steps, _ = _migrate(monkeypatch, FakeCursor(rows=[(1,), (2,), (3,), (4,)]))
    assert all(step.ok for step in steps) and any("nothing to do" in step.detail for step in steps)


def test_a_rejected_grant_fails_the_migration_so_the_deploy_rolls_back(monkeypatch):
    steps, _ = _migrate(monkeypatch, FakeCursor(rows=[(1,), (2,), (3,)], fail={"ON MUNSHI_LOGS.agent_events": 942}))
    assert any(not step.ok and step.name == "Privileges" and "agent_events" in step.detail for step in steps)


def test_migrate_refuses_to_grant_to_admin_or_the_schema_owner(monkeypatch):
    env = {f"MUNSHI_ORACLE_LOGS_{k}": v for k, v in (("USER", "ADMIN"), ("PASSWORD", "pw"), ("DSN", "alias"), ("WALLET_DIR", "/w"))}
    with pytest.raises(SetupError):
        _migrate(monkeypatch, FakeCursor(), env=env)


def test_no_step_repeats_the_admin_password(monkeypatch):
    steps, _ = _migrate(monkeypatch, FakeCursor(rows=[(1,), (2,)], fail={"CREATE TABLE agent_events": 3076}))
    assert "admin-secret" not in " ".join(f"{s.name} {s.detail}" for s in steps)


# ---------------------------------------------------------------------------- core/002: what the Oracle users table has to accept
def _users_migration_text() -> str:
    return (setup.SQL_DIR / "core" / "002_users_roles_and_profile.sql").read_text(encoding="utf-8")


def test_the_users_migration_allows_every_role_the_application_can_create():
    """Oracle never sees store.MIGRATIONS, so its CHECK on users.role must list every role the code creates. Otherwise creating
    that kind of user is ORA-02290 on Oracle and nowhere else."""
    import re

    from munshi_cloud.api import TENANT_ROLES

    listed = set(re.findall(r"'(\w+)'", re.search(r"users_role_check CHECK \(role IN \(([^)]*)\)", _users_migration_text()).group(1)))
    assert listed == set(TENANT_ROLES) | {"staff", "admin"}


def test_the_users_migration_adds_the_profile_columns_the_application_reads_and_writes():
    text = _users_migration_text()
    assert "ALTER TABLE users ADD (phone VARCHAR2(400 CHAR))" in text and "ALTER TABLE users ADD (display_name VARCHAR2(400 CHAR))" in text


def test_the_plsql_block_in_the_users_migration_is_one_statement_and_looks_in_the_right_schema():
    block = [s for s in setup.statements(_users_migration_text()) if s.startswith("BEGIN")]
    assert len(block) == 1 and block[0].rstrip().endswith("END;")
    assert "all_constraints" in block[0] and "SYS_CONTEXT('USERENV','CURRENT_SCHEMA')" in block[0]
    assert "user_constraints" not in block[0]            # the USER_ views follow the logon user (ADMIN), not CURRENT_SCHEMA
