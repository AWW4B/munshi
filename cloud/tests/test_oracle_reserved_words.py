"""No table, column or index in the Oracle DDL files may be an Oracle reserved word, and nothing may use a type Oracle lacks.

`CREATE TABLE agent_events (..., level TEXT ...)` reached a real database as ORA-03050 ("LEVEL" is a reserved word) because nothing
checked the names before the VM did. SQLite accepts every word, so the application's own tests could never see it. This reads the
generated files in sql/ (the only thing Oracle is ever given) and checks every name in them against Oracle's reserved-word list.

A reserved word is legal only when it is double-quoted, and the application has to quote it everywhere it is used: that is what
oracle_sql.RESERVED_COLUMNS ("mode") exists for. So a quoted reserved name passes only if it is on that list.
"""

import re
from pathlib import Path

import pytest

from munshi_cloud.db.oracle_sql import RESERVED_COLUMNS

SQL_DIR = Path(__file__).resolve().parents[1] / "munshi_cloud" / "sql"

# Oracle Database SQL Language Reference, "Oracle SQL Reserved Words" (19c / Autonomous Database). A name on this list cannot be an
# unquoted identifier.
ORACLE_RESERVED = frozenset("""
ACCESS ADD ALL ALTER AND ANY AS ASC AUDIT BETWEEN BY CHAR CHECK CLUSTER COLUMN COLUMN_VALUE COMMENT COMPRESS CONNECT CREATE CURRENT
DATE DECIMAL DEFAULT DELETE DESC DISTINCT DROP ELSE EXCLUSIVE EXISTS FILE FLOAT FOR FROM GRANT GROUP HAVING IDENTIFIED IMMEDIATE IN
INCREMENT INDEX INITIAL INSERT INTEGER INTERSECT INTO IS LEVEL LIKE LOCK LONG MAXEXTENTS MINUS MLSLABEL MODE MODIFY NESTED_TABLE_ID
NOAUDIT NOCOMPRESS NOT NOWAIT NULL NUMBER OF OFFLINE ON ONLINE OPTION OR ORDER PCTFREE PRIOR PUBLIC RAW RENAME RESOURCE REVOKE ROW
ROWID ROWNUM ROWS SELECT SESSION SET SHARE SIZE SMALLINT START SUCCESSFUL SYNONYM SYSDATE TABLE THEN TO TRIGGER UID UNION UNIQUE
UPDATE USER VALIDATE VALUES VARCHAR VARCHAR2 VIEW WHENEVER WHERE WITH
""".split())

ALLOWED_TYPES = {"NUMBER", "VARCHAR2", "CLOB", "BLOB", "BINARY_DOUBLE", "TIMESTAMP", "RAW"}
NOT_ORACLE = ("TEXT", "BOOLEAN", "AUTOINCREMENT", "IF NOT EXISTS", "WITHOUT ROWID", "PRAGMA", "INSERT OR", "DATETIME")
MAX_IDENTIFIER = 30            # Autonomous Database allows 128 bytes; 30 keeps every file valid on older releases too
CONSTRAINT_WORDS = {"PRIMARY", "CONSTRAINT", "UNIQUE", "FOREIGN", "CHECK"}


def _clean(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", "", sql)
    return re.sub(r"'(?:[^']|'')*'", "''", sql)           # string literals can hold any word; they are not identifiers


def _split_top_level(body: str) -> list[str]:
    parts, depth, current = [], 0, []
    for ch in body:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
    parts.append("".join(current))
    return [p.strip() for p in parts if p.strip()]


def _name(token: str) -> tuple[str, bool]:
    token = token.strip()
    return (token[1:-1], True) if token.startswith('"') and token.endswith('"') else (token, False)


def identifiers(sql: str) -> list[tuple[str, str, str, bool]]:
    """(kind, where, name, quoted) for every table, column and index name in a DDL script."""
    found = []
    for statement in _clean(sql).split(";"):
        statement = " ".join(statement.split())
        if match := re.match(r"CREATE TABLE (\S+) \((.*)\)$", statement, re.IGNORECASE):
            table = _name(match.group(1))
            found.append(("table", table[0], *table))
            for part in _split_top_level(match.group(2)):
                first = part.split()[0]
                if first.upper() in CONSTRAINT_WORDS:
                    if first.upper() in {"PRIMARY", "UNIQUE"}:         # a CHECK holds an expression, not a column list
                        for cols in re.findall(r"\(([^)]*)\)", part)[:1]:
                            found += [("column", table[0], *_name(c)) for c in cols.split(",") if c.strip()]
                else:
                    found.append(("column", table[0], *_name(first)))
        elif match := re.match(r"CREATE (?:UNIQUE )?INDEX (\S+) ON (\S+?)\s*\((.*)\)", statement, re.IGNORECASE):
            found.append(("index", match.group(2), *_name(match.group(1))))
            # A function-based index (devices_one_desktop) holds an expression; only plain column names are identifiers to check.
            plain = [c for c in _split_top_level(match.group(3)) if re.fullmatch(r'"?\w+"?(\s+(ASC|DESC))?', c.strip(), re.IGNORECASE)]
            found += [("column", match.group(2), *_name(c.split()[0])) for c in plain]
        elif match := re.match(r"ALTER TABLE (\S+) ADD \((.*)\)$", statement, re.IGNORECASE):
            found += [("column", match.group(1), *_name(part.split()[0])) for part in _split_top_level(match.group(2))]
    return found


def problems(sql: str) -> list[str]:
    out = []
    for kind, where, name, quoted in identifiers(sql):
        if name.upper() in ORACLE_RESERVED and not (quoted and name.lower() in RESERVED_COLUMNS):
            out.append(f"{kind} {where}.{name}: '{name.upper()}' is an Oracle reserved word" + (" (quoted, but not on oracle_sql.RESERVED_COLUMNS)" if quoted else " (ORA-03050 / ORA-00904)"))
        if len(name) > MAX_IDENTIFIER:
            out.append(f"{kind} {where}.{name}: {len(name)} characters (limit {MAX_IDENTIFIER})")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_$#]*", name):
            out.append(f"{kind} {where}.{name}: not a plain identifier")
    return out


SQL_FILES = sorted(SQL_DIR.glob("*/*.sql"))


def test_the_sql_files_are_found_and_parse_to_a_plausible_number_of_names():
    names = [i for f in SQL_FILES for i in identifiers(f.read_text(encoding="utf-8"))]
    assert len(SQL_FILES) >= 4
    assert sum(1 for n in names if n[0] == "table") >= 30 and sum(1 for n in names if n[0] == "column") >= 200 and sum(1 for n in names if n[0] == "index") >= 20


@pytest.mark.parametrize("path", SQL_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_no_name_in_the_ddl_is_an_oracle_reserved_word(path):
    assert problems(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("path", SQL_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_the_ddl_uses_only_oracle_types_and_syntax(path):
    code = _clean(path.read_text(encoding="utf-8")).upper()
    for word in NOT_ORACLE:
        assert not re.search(rf"\b{re.escape(word)}\b", code), f"{path.name} contains {word}, which Oracle does not have"
    types = set(re.findall(r"\b(NUMBER|VARCHAR2|CLOB|BLOB|BINARY_DOUBLE|TIMESTAMP|RAW|INTEGER|REAL|FLOAT|DATE)\b", code))
    assert types <= ALLOWED_TYPES, f"{path.name} uses {sorted(types - ALLOWED_TYPES)}"


def test_an_empty_string_default_is_not_used():
    """Oracle stores '' as NULL, so `NOT NULL DEFAULT ''` can never be satisfied. Nothing in the DDL may rely on an empty string."""
    for path in SQL_FILES:
        assert "DEFAULT ''" not in re.sub(r"--[^\n]*", "", path.read_text(encoding="utf-8")), path.name


# ---------------------------------------------------------------------------- the checker itself must be able to fail
def test_the_checker_catches_level():
    assert any("LEVEL" in p for p in problems("CREATE TABLE agent_events (id NUMBER(19) PRIMARY KEY, level VARCHAR2(400 CHAR) NOT NULL);"))


def test_the_checker_catches_a_reserved_table_a_reserved_index_column_and_an_alter():
    assert problems('CREATE TABLE "SESSION" (id NUMBER(19));')                                  # quoted, but not an accepted exception
    assert problems("CREATE TABLE t (id NUMBER(19)); CREATE INDEX t_i ON t(comment);")
    assert problems("ALTER TABLE t ADD (size NUMBER(19));")
    assert problems("CREATE TABLE t (a NUMBER(19), PRIMARY KEY (a, user));")


def test_a_quoted_reserved_word_passes_only_when_the_application_quotes_it_everywhere():
    assert problems('CREATE TABLE t (id NUMBER(19), "MODE" VARCHAR2(400 CHAR));') == []
    assert RESERVED_COLUMNS == ("mode",)


def test_a_long_identifier_is_caught():
    assert problems("CREATE TABLE t (" + "a" * 31 + " NUMBER(19));")
