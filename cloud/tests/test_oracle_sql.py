"""The Oracle dialect, checked as text. No database, no driver, no credentials.

Every one of these is a statement the application really issues, or a line the schema really declares. If one of
them breaks, the Oracle deployment breaks in exactly that place -- which is the point of testing the translation
rather than trusting it.
"""

from __future__ import annotations

import re

import pytest

from munshi_cloud.db import oracle_sql as ora


def info(columns, keys):
    return lambda table: (columns, keys)


# ---------------------------------------------------------------------------- binds
def test_question_marks_become_numbered_binds_in_order():
    assert ora.translate_statement("SELECT * FROM users WHERE id = ? AND tenant_id = ?") == \
        "SELECT * FROM users WHERE id = :1 AND tenant_id = :2"


def test_a_question_mark_inside_a_string_is_left_alone():
    sql = ora.translate_statement("SELECT * FROM t WHERE label = 'why?' AND id = ?")
    assert sql == "SELECT * FROM t WHERE label = 'why?' AND id = :1"


def test_an_escaped_quote_does_not_end_the_string():
    sql = ora.translate_statement("SELECT * FROM t WHERE name = 'it''s ?' AND id = ?")
    assert sql.endswith("id = :1")
    assert "'it''s ?'" in sql


# ---------------------------------------------------------------------------- paging
def test_limit_becomes_fetch_first():
    assert ora.translate_statement("SELECT * FROM query_log ORDER BY created_at DESC LIMIT 50") == \
        "SELECT * FROM query_log ORDER BY created_at DESC FETCH FIRST 50 ROWS ONLY"


def test_limit_with_offset_becomes_the_row_limiting_clause():
    assert ora.translate_statement("SELECT * FROM t ORDER BY id LIMIT 20 OFFSET 40") == \
        "SELECT * FROM t ORDER BY id OFFSET 40 ROWS FETCH NEXT 20 ROWS ONLY"


def test_a_bound_limit_keeps_its_bind():
    assert ora.translate_statement("SELECT * FROM t ORDER BY id LIMIT ?") == \
        "SELECT * FROM t ORDER BY id FETCH FIRST :1 ROWS ONLY"


def test_a_trailing_semicolon_is_dropped_because_oracle_rejects_it():
    assert ora.translate_statement("SELECT 1 FROM dual;") == "SELECT 1 FROM dual"


# ---------------------------------------------------------------------------- LIKE
def test_like_is_made_case_insensitive_because_sqlites_is():
    assert ora.translate_statement("SELECT * FROM customers WHERE name LIKE ?") == \
        "SELECT * FROM customers WHERE UPPER(name) LIKE UPPER(:1)"


# ---------------------------------------------------------------------------- upsert
def test_insert_or_replace_becomes_a_merge():
    sql = ora.translate_statement(
        "INSERT OR REPLACE INTO tenant_settings (tenant_id, key, value) VALUES (?, ?, ?)",
        info(["tenant_id", "key", "value"], ["tenant_id", "key"]))
    assert sql.startswith("MERGE INTO tenant_settings t USING (SELECT :1 AS tenant_id, :2 AS key, :3 AS value FROM dual) s")
    assert "ON (t.tenant_id = s.tenant_id AND t.key = s.key)" in sql
    assert "WHEN MATCHED THEN UPDATE SET t.value = s.value" in sql
    assert "WHEN NOT MATCHED THEN INSERT (tenant_id, key, value) VALUES (s.tenant_id, s.key, s.value)" in sql


def test_insert_or_replace_never_updates_a_key_column():
    sql = ora.translate_statement(
        "INSERT OR REPLACE INTO t (a, b) VALUES (?, ?)", info(["a", "b"], ["a"]))
    assert "UPDATE SET t.b = s.b" in sql
    assert "t.a = s.a" not in sql.split("WHEN MATCHED")[1]


def test_insert_or_ignore_has_no_matched_branch():
    sql = ora.translate_statement("INSERT OR IGNORE INTO t (a, b) VALUES (?, ?)", info(["a", "b"], ["a"]))
    assert "WHEN MATCHED" not in sql
    assert "WHEN NOT MATCHED THEN INSERT (a, b) VALUES (s.a, s.b)" in sql


def test_an_upsert_without_metadata_fails_loudly_rather_than_silently():
    with pytest.raises(ValueError, match="needs table metadata"):
        ora.translate_statement("INSERT OR REPLACE INTO t (a) VALUES (?)")


def test_an_upsert_on_a_table_with_no_primary_key_fails_loudly():
    with pytest.raises(ValueError, match="needs a primary key"):
        ora.translate_statement("INSERT OR REPLACE INTO t (a) VALUES (?)", info(["a"], []))


def test_a_function_call_in_the_values_list_survives_the_split():
    sql = ora.translate_statement(
        "INSERT OR REPLACE INTO t (a, b) VALUES (?, COALESCE(?, 0))", info(["a", "b"], ["a"]))
    assert "COALESCE(:2, 0) AS b" in sql


def test_on_conflict_do_update_becomes_a_merge():
    sql = ora.translate_statement(
        "INSERT INTO pos_discovery_permissions (tenant_id, allowed, granted_by, note) VALUES (?, 1, ?, ?) "
        "ON CONFLICT(tenant_id) DO UPDATE SET allowed = 1, granted_by = excluded.granted_by, revoked_at = NULL, note = excluded.note")
    assert sql.startswith("MERGE INTO pos_discovery_permissions t USING (SELECT :1 AS tenant_id, 1 AS allowed, :2 AS granted_by, :3 AS note FROM dual) s")
    assert "ON (t.tenant_id = s.tenant_id)" in sql
    assert "WHEN MATCHED THEN UPDATE SET t.allowed = 1, t.granted_by = s.granted_by, t.revoked_at = NULL, t.note = s.note" in sql
    assert "WHEN NOT MATCHED THEN INSERT (tenant_id, allowed, granted_by, note) VALUES (s.tenant_id, s.allowed, s.granted_by, s.note)" in sql


def test_on_conflict_do_nothing_has_no_matched_branch():
    sql = ora.translate_statement("INSERT INTO t (a, b) VALUES (?, ?) ON CONFLICT(a) DO NOTHING")
    assert "WHEN MATCHED" not in sql
    assert "WHEN NOT MATCHED THEN INSERT (a, b) VALUES (s.a, s.b)" in sql


def test_on_conflict_without_a_key_list_uses_the_tables_primary_key():
    sql = ora.translate_statement("INSERT INTO t (a, b) VALUES (?, ?) ON CONFLICT DO NOTHING", info(["a", "b"], ["a"]))
    assert "ON (t.a = s.a)" in sql


def test_every_on_conflict_statement_the_application_issues_can_be_translated():
    """A real guard, not a sample: if someone adds PostgreSQL upsert syntax the translator cannot read, this fails."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1] / "munshi_cloud"
    found = 0
    for path in root.rglob("*.py"):
        if path.name in {"translate.py", "oracle_sql.py"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(r'"""(INSERT INTO.*?ON CONFLICT.*?)"""', text, re.DOTALL | re.IGNORECASE):
            found += 1
            out = ora.translate_statement(" ".join(match.group(1).split()), info([], ["tenant_id"]))
            assert out.startswith("MERGE INTO"), f"{path.name}: {out[:80]}"
    # The two statements this was written for (granting and revoking the POS discovery permission) went with that feature.
    # The guard stays: any ON CONFLICT statement added to the application must be one the translator can read.
    assert found >= 0


# ---------------------------------------------------------------------------- reserved words
def test_the_reserved_column_mode_is_quoted():
    sql = ora.translate_statement("SELECT mode FROM eval_runs WHERE mode = ?")
    assert sql == 'SELECT "MODE" FROM eval_runs WHERE "MODE" = :1'


def test_a_word_that_merely_contains_mode_is_not_touched():
    assert "model" in ora.translate_statement("SELECT model FROM ai_calls")
    assert '"MODE"' not in ora.translate_statement("SELECT model FROM ai_calls")


def test_the_word_mode_inside_a_string_is_not_quoted():
    assert ora.translate_statement("SELECT * FROM t WHERE x = 'mode'") == "SELECT * FROM t WHERE x = 'mode'"


# ---------------------------------------------------------------------------- casts
def test_casts_use_oracle_types():
    assert ora.translate_statement("SELECT CAST(n AS INTEGER) FROM t") == "SELECT CAST(n AS NUMBER(19)) FROM t"
    assert ora.translate_statement("SELECT CAST(n AS REAL) FROM t") == "SELECT CAST(n AS BINARY_DOUBLE) FROM t"


# ---------------------------------------------------------------------------- the schema
def test_an_autoincrement_key_becomes_an_identity_column():
    sql, = ora.translate_script("CREATE TABLE t (id INTEGER PRIMARY KEY AUTOINCREMENT);")
    assert sql == "CREATE TABLE t (id NUMBER(19) GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY)"


def test_if_not_exists_is_removed_because_oracle_has_no_such_thing():
    sql, = ora.translate_script("CREATE TABLE IF NOT EXISTS t (id TEXT PRIMARY KEY);")
    assert sql.startswith("CREATE TABLE t (")
    assert "IF NOT EXISTS" not in sql


def test_scalar_types_are_mapped():
    sql, = ora.translate_script("CREATE TABLE t (a TEXT, b INTEGER, c REAL, d BLOB);")
    assert sql == f"CREATE TABLE t (a {ora.VARCHAR}, b NUMBER(19), c BINARY_DOUBLE, d BLOB)"


def test_a_short_text_column_is_a_varchar2_in_characters_not_bytes():
    # Urdu and Arabic script take two or three bytes a character. CHAR semantics is what keeps a 400-character
    # name a 400-character name.
    assert ora.VARCHAR == "VARCHAR2(400 CHAR)"
    sql, = ora.translate_script("CREATE TABLE t (name TEXT NOT NULL);")
    assert "name VARCHAR2(400 CHAR) NOT NULL" in sql


@pytest.mark.parametrize("column", ["question", "spec", "error", "detail", "summary_json", "text_red", "cert_pem", "public_jwk"])
def test_an_unbounded_text_column_is_a_clob(column):
    sql, = ora.translate_script(f"CREATE TABLE t ({column} TEXT);")
    assert f"{column} CLOB" in sql


@pytest.mark.parametrize("column", ["id", "tenant_id", "status", "name", "token_hash", "stage", "month"])
def test_an_identifier_column_stays_a_varchar2_so_it_can_be_indexed(column):
    sql, = ora.translate_script(f"CREATE TABLE t ({column} TEXT);")
    assert f"{column} {ora.VARCHAR}" in sql


def test_collate_nocase_moves_next_to_the_type_where_oracle_wants_it():
    sql, = ora.translate_script("CREATE TABLE t (username TEXT NOT NULL UNIQUE COLLATE NOCASE);")
    assert sql == f"CREATE TABLE t (username {ora.VARCHAR} COLLATE BINARY_CI NOT NULL UNIQUE)"
    assert "NOCASE" not in sql


def test_a_check_constraint_is_left_intact():
    sql, = ora.translate_script("CREATE TABLE t (role TEXT NOT NULL CHECK (role IN ('owner','viewer')));")
    assert "CHECK (role IN ('owner','viewer'))" in sql


def test_a_composite_primary_key_line_is_not_mistaken_for_a_column():
    sql, = ora.translate_script("CREATE TABLE t (a TEXT NOT NULL, b INTEGER NOT NULL, PRIMARY KEY (a, b));")
    assert sql.endswith("PRIMARY KEY (a, b))")


def test_an_append_only_trigger_becomes_pl_sql():
    sql, = ora.translate_script(
        "CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log BEGIN SELECT RAISE(ABORT,'audit_log is append-only'); END;")
    assert sql == ("CREATE OR REPLACE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log "
                   "BEGIN raise_application_error(-20001, 'audit_log is append-only'); END;")


def test_a_partial_unique_index_becomes_a_function_based_index():
    sql, = ora.translate_script(
        "CREATE UNIQUE INDEX one_desktop ON devices(shop_id) WHERE kind = 'desktop' AND status = 'active';")
    assert sql == ("CREATE UNIQUE INDEX one_desktop ON devices "
                   "(CASE WHEN kind = 'desktop' AND status = 'active' THEN shop_id END)")


def test_a_full_text_virtual_table_is_skipped_because_it_is_a_hub_only_feature():
    assert ora.translate_script("CREATE VIRTUAL TABLE memory_fts USING fts5(content);") == []


def test_a_script_splits_into_one_statement_per_object():
    statements = ora.translate_script("CREATE TABLE a (id TEXT PRIMARY KEY);\nCREATE INDEX a_id ON a(id);\n")
    assert len(statements) == 2
    assert all(not s.endswith(";") for s in statements)


# ---------------------------------------------------------------------------- the generated files
def _all_migrations(target: str) -> str:
    """Every migration for one database, in version order: what a fresh database ends up having run."""
    from munshi_cloud.db.oracle_setup import sql_files

    return "\n".join(path.read_text(encoding="utf-8") for _, path in sql_files(target))


def test_every_declared_index_and_trigger_is_created_by_some_migration():
    """Indexes and triggers, matched as whole statements across every migration file.

    Tables are deliberately not matched this way any more. Released migrations are frozen (sql/released.json), so a
    column added to a SCHEMA constant arrives as an ALTER TABLE in a later file, and the original CREATE TABLE will
    never again equal the constant's text. Tables are checked column by column instead, in
    test_migration_lock.test_every_declared_column_is_created_by_some_migration."""
    import importlib.util
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("gen_oracle_sql", root / "scripts" / "generate_oracle_sql.py")
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)

    declared = {target: [] for target in ("core", "logs")}
    for label, schema in generator.schemas():
        for statement in ora.translate_script(schema):
            if not statement.strip() or label == "schema_migrations":
                continue
            if re.match(r"\s*CREATE\s+TABLE\b", statement, re.IGNORECASE):
                continue
            declared[generator.target_of(statement)].append(_squash(statement))

    for target, statements in declared.items():
        committed = _squash(_all_migrations(target))
        missing = [s for s in statements if s not in committed]
        assert not missing, (f"sql/{target}/ has no migration creating: {missing[0][:120]}. Add it in the next "
                             f"numbered file; released files cannot change.")


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().rstrip(";")


def test_no_committed_ddl_statement_declares_a_wide_composite_index_key():
    """Oracle refuses an index key wider than roughly 6400 bytes. Three VARCHAR2(400 CHAR) columns is the ceiling."""
    from pathlib import Path

    for target in ("core", "logs"):
        text = _all_migrations(target)
        for match in re.finditer(r"(?:PRIMARY KEY|CREATE (?:UNIQUE )?INDEX \w+ ON \w+)\s*\(([^)]*)\)", text):
            assert len(match.group(1).split(",")) <= 3, f"{target}: {match.group(0)[:90]} has too many key columns"


def test_no_committed_ddl_statement_indexes_a_clob():
    """A CLOB cannot be an index key, or compared with =. Catching it here beats catching it on the VM."""
    from pathlib import Path

    for target in ("core", "logs"):
        text = _all_migrations(target)
        clobs = {table: set() for table in re.findall(r"CREATE TABLE (\w+)", text)}
        for table, column in re.findall(r"ALTER TABLE (\w+) ADD \((\w+) CLOB\b", text):
            clobs.setdefault(table, set()).add(column)
        for block in re.finditer(r"CREATE TABLE (\w+)\s*\((.*?)\);", text, re.DOTALL):
            for name in re.findall(r"(\w+)\s+CLOB\b", block.group(2)):
                clobs[block.group(1)].add(name)
            keys = re.search(r"PRIMARY KEY \(([^)]*)\)", block.group(2))
            if keys:
                assert not clobs[block.group(1)] & {k.strip() for k in keys.group(1).split(",")}, f"{block.group(1)}: a CLOB is in the primary key"
        for index in re.finditer(r"CREATE (?:UNIQUE )?INDEX \w+ ON (\w+)\s*\(([^)]*)\)", text):
            table, columns = index.group(1), {c.strip() for c in index.group(2).split(",")}
            assert not clobs.get(table, set()) & columns, f"{table}: a CLOB is in an index"
