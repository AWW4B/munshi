"""A migration that has been applied is history. These tests make editing one fail here instead of silently on a VM.

What happened: nine observability columns were appended to sql/logs/001_initial.sql after the VM had already applied
version 1. db-migrate decides what to run by version number alone, so it looked at the VM's schema_migrations, saw 1,
and said "version 1, nothing to do". The Logs database stayed without the columns while every check on the file
itself passed -- the file was correct, it just could never reach a database that had already run it.

The rule these enforce:
  * every migration file is listed in sql/released.json with a hash, and its bytes may never change;
  * a change to the schema goes in the next numbered file;
  * every column the code declares is created by some migration, so the next file cannot be forgotten either.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from munshi_cloud.db import oracle_setup as setup

ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = ROOT / "cloud" / "munshi_cloud" / "sql"
LOCK = SQL_DIR / "released.json"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def released() -> dict[str, str]:
    return json.loads(LOCK.read_text(encoding="utf-8"))["released"]


def on_disk() -> list[str]:
    return sorted(p.relative_to(SQL_DIR).as_posix() for p in SQL_DIR.glob("*/*.sql"))


# ---------------------------------------------------------------------------- the lock
def test_every_migration_file_is_released():
    """A migration in the repository can be applied by anyone who pulls it, so it is released the moment it is
    committed. An unlisted file is one whose edits nothing would catch."""
    unlisted = sorted(set(on_disk()) - set(released()))
    assert not unlisted, (f"{unlisted} not in sql/released.json. Run: python scripts/generate_oracle_sql.py --release")


def test_no_released_file_has_gone_missing():
    missing = sorted(set(released()) - set(on_disk()))
    assert not missing, f"{missing} were released and applied somewhere; restore them from git"


@pytest.mark.parametrize("relative", sorted(json.loads(LOCK.read_text(encoding="utf-8"))["released"]))
def test_a_released_migration_is_byte_for_byte_unchanged(relative):
    assert digest(SQL_DIR / relative) == released()[relative], (
        f"sql/{relative} was released and has been edited. A database that already applied it will never run it "
        f"again, so the edit would reach fresh databases only. Restore the file from git and put the change in the "
        f"next numbered migration."
    )


def test_the_hash_ignores_line_endings_so_a_windows_checkout_is_not_an_edit(tmp_path):
    lf, crlf = tmp_path / "lf.sql", tmp_path / "crlf.sql"
    lf.write_bytes(b"CREATE TABLE t (id NUMBER(19));\n")
    crlf.write_bytes(b"CREATE TABLE t (id NUMBER(19));\r\n")
    assert digest(lf) == digest(crlf)


# ---------------------------------------------------------------------------- versions
def test_the_expected_files_and_versions():
    """The state the VM is in, written out. Update this list when a migration is added -- deliberately."""
    assert on_disk() == [
        "core/001_initial.sql",
        "core/002_users_roles_and_profile.sql",
        "core/003_login_links.sql",
        "core/004_ai_access_requests.sql",
        "logs/001_initial.sql",
        "logs/002_observability_columns.sql",
        "logs/003_agent_events.sql",
        "logs/004_ai_request_shop.sql",
    ]
    assert [v for v, _ in setup.sql_files("core")] == [1, 2, 3, 4]
    assert [v for v, _ in setup.sql_files("logs")] == [1, 2, 3, 4]


@pytest.mark.parametrize("target", ["core", "logs"])
def test_versions_start_at_one_and_have_no_gaps_or_repeats(target):
    versions = [v for v, _ in setup.sql_files(target)]
    assert versions == list(range(1, len(versions) + 1)), versions


@pytest.mark.parametrize("target", ["core", "logs"])
def test_every_file_is_named_by_its_version(target):
    for _, path in setup.sql_files(target):
        assert re.fullmatch(r"\d{3}_[a-z0-9_]+\.sql", path.name), path.name


def test_the_logs_001_file_is_exactly_what_the_vm_applied():
    """Pinned separately from the lock: this is the specific content a live database is known to hold."""
    assert digest(SQL_DIR / "logs" / "001_initial.sql") == \
        "2209886c38c1018cb1518f2d466f5d5e69390b992568cb12163375f422ae41da"


def test_logs_001_creates_ai_requests_and_ai_calls_without_the_late_columns():
    """Scoped to the two tables the columns were added to: key_month, for one, is legitimately an original column
    of the context and snapshot tables."""
    text = (SQL_DIR / "logs" / "001_initial.sql").read_text(encoding="utf-8")
    assert "ALTER TABLE" not in text
    late = {
        "ai_calls": ("cached_tokens", "reasoning_tokens"),
        "ai_requests": ("cached_tokens", "reasoning_tokens", "key_month", "query_ct", "transcript_ct",
                        "interpretation_ct", "output_ct"),
    }
    for table, columns in late.items():
        body = re.search(rf"CREATE TABLE {table} \((.*?)\);", text, re.DOTALL).group(1)
        for column in columns:
            assert not re.search(rf"\b{column}\b", body), f"{table}.{column} belongs in 002, not in the released 001"


def test_002_adds_exactly_the_nine_columns_one_statement_each():
    text = (SQL_DIR / "logs" / "002_observability_columns.sql").read_text(encoding="utf-8")
    adds = re.findall(r"^ALTER TABLE (\w+) ADD \((\w+) ", text, re.M)
    assert sorted(adds) == sorted([
        ("ai_calls", "cached_tokens"), ("ai_calls", "reasoning_tokens"),
        ("ai_requests", "cached_tokens"), ("ai_requests", "reasoning_tokens"), ("ai_requests", "key_month"),
        ("ai_requests", "query_ct"), ("ai_requests", "transcript_ct"), ("ai_requests", "interpretation_ct"),
        ("ai_requests", "output_ct"),
    ])
    assert "CREATE" not in "\n".join(line for line in text.splitlines() if not line.startswith("--"))


# ---------------------------------------------------------------------------- what each database actually gets
class OracleError(Exception):
    def __init__(self, code: int):
        super().__init__(type("Error", (), {"code": code, "message": "oracle said no"})())


class FakeCursor:
    """Records statements; raises the given ORA- number on any statement containing a fragment."""

    def __init__(self, recorded=(), fail=None):
        self.rows = [(v,) for v in recorded]
        self.fail = fail or {}
        self.statements: list[str] = []

    def execute(self, sql, params=None):
        self.statements.append(" ".join(sql.split()))
        for fragment, code in self.fail.items():
            if fragment in sql:
                raise OracleError(code)
        return self

    def fetchall(self):
        return self.rows


def ran(cursor: FakeCursor, prefix: str) -> list[str]:
    return [s for s in cursor.statements if s.startswith(prefix)]


def test_a_fresh_logs_database_gets_versions_1_to_4_in_order():
    cursor, steps = FakeCursor(), []
    highest, applied = setup._apply(cursor, "logs", steps)
    assert (highest, applied) == (4, [1, 2, 3, 4])
    assert all(step.ok for step in steps), [s.detail for s in steps if not s.ok]
    assert len(ran(cursor, "ALTER TABLE")) == 11
    assert len(ran(cursor, "CREATE TABLE agent_events")) == 1


def test_the_vm_logs_database_at_version_1_gets_2_3_and_4_and_never_1_again():
    """The actual fix: db-migrate on the VM must find work to do, and only that work."""
    cursor, steps = FakeCursor(recorded=[1]), []
    highest, applied = setup._apply(cursor, "logs", steps)
    assert (highest, applied) == (4, [2, 3, 4])
    assert ran(cursor, "CREATE TABLE ai_") == [], "version 1 must not be re-run"
    assert len(ran(cursor, "ALTER TABLE")) == 11
    assert ran(cursor, "INSERT INTO schema_migrations")


def test_running_002_again_over_columns_that_exist_is_clean():
    """Every ALTER coming back ORA-01430 'column being added already exists' is what a re-run looks like."""
    cursor, steps = FakeCursor(recorded=[1], fail={"ALTER TABLE": 1430}), []
    highest, applied = setup._apply(cursor, "logs", steps)
    assert applied == [2, 3, 4]
    assert all(step.ok for step in steps)


def test_a_logs_database_already_at_version_2_gets_versions_3_and_4():
    """The VM once db-migrate has run the observability columns: the agent log table is all that is left."""
    cursor, steps = FakeCursor(recorded=[1, 2]), []
    assert setup._apply(cursor, "logs", steps) == (4, [3, 4])
    assert len(ran(cursor, "ALTER TABLE")) == 2          # only 004's two ai_requests columns
    assert len(ran(cursor, "CREATE TABLE agent_events")) == 1


def test_a_logs_database_already_at_version_4_has_nothing_to_do():
    cursor, steps = FakeCursor(recorded=[1, 2, 3, 4]), []
    assert setup._apply(cursor, "logs", steps) == (4, [])
    assert ran(cursor, "ALTER TABLE") == []
    assert [c for c in ran(cursor, "CREATE TABLE") if "schema_migrations" not in c] == [], "no migration file should run"


def test_the_vm_core_database_at_version_1_gets_the_users_migration_and_the_login_links_table():
    """The VM's Core database is at version 1. It needs 002 (the users profile columns and the full role list) and 003 (quick-login codes)."""
    cursor, steps = FakeCursor(recorded=[1]), []
    assert setup._apply(cursor, "core", steps) == (4, [2, 3, 4])
    assert len(ran(cursor, "CREATE TABLE login_links")) == 1
    assert len(ran(cursor, "CREATE TABLE ai_access_requests")) == 1
    assert ran(cursor, "CREATE TABLE tenants") == []
    assert len(ran(cursor, "ALTER TABLE users ADD (phone")) == 1 and len(ran(cursor, "ALTER TABLE users ADD (display_name")) == 1
    assert len(ran(cursor, "BEGIN FOR c IN")) == 1 and len(ran(cursor, "ALTER TABLE users ADD CONSTRAINT users_role_check")) == 1
    assert all(step.ok for step in steps)


def test_the_core_database_at_version_2_needs_the_login_links_and_access_tables():
    cursor, steps = FakeCursor(recorded=[1, 2]), []
    assert setup._apply(cursor, "core", steps) == (4, [3, 4])
    assert ran(cursor, "ALTER TABLE") == [] and len(ran(cursor, "CREATE TABLE login_links")) == 1


def test_the_core_database_at_version_3_only_needs_the_access_table():
    cursor, steps = FakeCursor(recorded=[1, 2, 3]), []
    assert setup._apply(cursor, "core", steps) == (4, [4])
    assert ran(cursor, "ALTER TABLE") == [] and ran(cursor, "CREATE TABLE login_links") == []
    assert len(ran(cursor, "CREATE TABLE ai_access_requests")) == 1


def test_a_rejected_002_is_not_recorded_so_the_next_migrate_retries_it():
    cursor, steps = FakeCursor(recorded=[1], fail={"ADD (key_month": 1031}), []
    highest, applied = setup._apply(cursor, "logs", steps)
    assert 2 not in applied, "a rejected file must not be recorded"
    assert applied == [3, 4], "003 and 004 are independent of 002 and still apply"
    assert len(ran(cursor, "INSERT INTO schema_migrations")) == 2
    # The next db-migrate sees versions {1, 3, 4} recorded and retries exactly the file that was rejected.
    again, steps = FakeCursor(recorded=[1, 3, 4]), []
    assert setup._apply(again, "logs", steps) == (4, [2])


# ---------------------------------------------------------------------------- nothing declared goes missing
_CREATE = re.compile(r"CREATE TABLE (\w+)\s*\((.*?)\);", re.DOTALL)
_ADD = re.compile(r"ALTER TABLE (\w+) ADD \((\w+) ")
_COLUMN = re.compile(r"^\s*(\w+)\s+(?:TEXT|INTEGER|REAL|BLOB)\b", re.IGNORECASE)


def migrated_columns(target: str) -> dict[str, set[str]]:
    """table -> every column that applying all of this target's migrations, in order, would leave it with."""
    from munshi_cloud.db.oracle_sql import _split_values

    columns: dict[str, set[str]] = {}
    for _, path in setup.sql_files(target):
        text = path.read_text(encoding="utf-8")
        for table, body in _CREATE.findall(text):
            for part in _split_values(body):
                word = part.strip().split()[0].strip('"').lower() if part.strip() else ""
                if word and word.upper() not in {"PRIMARY", "UNIQUE", "CHECK", "FOREIGN", "CONSTRAINT"}:
                    columns.setdefault(table.lower(), set()).add(word)
        for table, column in _ADD.findall(text):
            columns.setdefault(table.lower(), set()).add(column.lower())
    return columns


def declared_columns() -> dict[str, set[str]]:
    """table -> every column the application's code declares, from the schema constants and NEW_COLUMNS."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("gen_oracle_sql", ROOT / "scripts" / "generate_oracle_sql.py")
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    from munshi_cloud.db.oracle_sql import _split_values

    out: dict[str, set[str]] = {}
    for label, schema in generator.schemas():
        if label == "schema_migrations":
            continue
        for table, body in re.findall(r"CREATE TABLE(?: IF NOT EXISTS)? (\w+)\s*\((.*?)\);", schema, re.DOTALL | re.I):
            for part in _split_values(body):
                match = _COLUMN.match(part)
                if match:
                    out.setdefault(table.lower(), set()).add(match.group(1).lower())
    for table, column, _ in generator.late_columns():
        out.setdefault(table.lower(), set()).add(column.lower())
    return out


def test_every_declared_column_is_created_by_some_migration():
    """The other half of the rule. Freezing 001 means a new column has to arrive in a new file -- this is what
    notices when nobody wrote that file. It compares columns, not whole statements, so it keeps passing once the
    column is added by an ALTER in 003 rather than by the original CREATE."""
    have = {**migrated_columns("core"), **migrated_columns("logs")}
    missing = sorted(f"{table}.{column}" for table, columns in declared_columns().items()
                     for column in columns if column not in have.get(table, set()))
    assert not missing, (f"declared in code but created by no migration: {missing}. Add them in the next numbered "
                         f"file under cloud/munshi_cloud/sql/<target>/.")
