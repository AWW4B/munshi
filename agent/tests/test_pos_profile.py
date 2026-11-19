"""Phase 1: reading any shop database's structure into a schema profile, without reading what is in it."""

from __future__ import annotations

import sqlite3

import pytest

from munshi_agent.pos import profile as P
from pos_fixtures import BUILDERS, CUSTOMERS, EXPENSES, PAYMENTS, PRODUCTS, SALES


@pytest.fixture(params=sorted(BUILDERS))
def database(request, tmp_path):
    return request.param, BUILDERS[request.param](tmp_path / f"{request.param}.db")


# ---------------------------------------------------------------------------- the three schemas
def test_every_fixture_schema_is_introspected(database):
    name, path = database
    profile = P.introspect_path(path)
    assert profile["version"] == P.PROFILE_VERSION
    assert profile["tables"], name
    assert len(profile["fingerprint"]) == 64


def test_the_default_munshi_schema_is_read_as_it_is_created(tmp_path):
    profile = P.introspect_path(BUILDERS["default"](tmp_path / "d.db"))
    names = {t["name"] for t in profile["tables"]}
    assert {"customers", "products", "entries", "entry_items", "stock_moves"} <= names
    entries = P.table(profile, "entries")
    assert entries["primary_key"] == ["id"]
    payments_with_an_amount = sum(1 for _, amount, _ in PAYMENTS if amount)
    assert entries["row_count"] == len(SALES) + payments_with_an_amount + len(EXPENSES)
    items = P.table(profile, "entry_items")
    assert {"table": "entries", "columns": ["entry_id"], "to": ["id"]} in items["foreign_keys"]


def test_a_custom_schema_with_unfamiliar_names_is_read_the_same_way(tmp_path):
    profile = P.introspect_path(BUILDERS["custom"](tmp_path / "c.db"))
    invoice = P.table(profile, "tbl_invoice")
    assert invoice["primary_key"] == ["inv_no"]
    assert {"table": "tbl_client", "columns": ["client_no"], "to": ["client_no"]} in invoice["foreign_keys"]
    assert any(i["columns"] == ["inv_dt"] for i in invoice["indexes"])
    assert invoice["row_count"] == len(SALES) + 1                # five sales and one draft
    assert P.table(profile, "tbl_client")["row_count"] == len(CUSTOMERS)


def test_a_nexopos_shaped_schema_is_read_like_any_other(tmp_path):
    profile = P.introspect_path(BUILDERS["nexopos"](tmp_path / "n.db"))
    lines = P.table(profile, "nexopos_orders_products")
    assert {"table": "nexopos_orders", "columns": ["order_id"], "to": ["id"]} in lines["foreign_keys"]
    assert P.table(profile, "nexopos_products")["row_count"] == len(PRODUCTS)


# ---------------------------------------------------------------------------- what a column is
@pytest.mark.parametrize("name,declared,kind", [
    ("amount", "NUMERIC", "number"),
    ("qty", "INTEGER", "number"),
    ("rate", "REAL", "number"),
    ("inv_dt", "TEXT", "date"),
    ("created_at", "REAL", "date"),
    ("sale_date", "TEXT", "date"),
    ("is_active", "INTEGER", "bool"),
    ("track_stock", "INTEGER", "bool"),
    ("stock_alert_enabled", "INTEGER", "bool"),
    ("client_title", "TEXT", "text"),
    ("barcode", "", "text"),
])
def test_column_kinds_come_from_type_and_name(name, declared, kind):
    assert P.kind_of(name, declared) == kind


@pytest.mark.parametrize("declared,aff", [("VARCHAR(40)", "TEXT"), ("BIGINT", "INTEGER"), ("DOUBLE", "REAL"),
                                          ("DECIMAL(10,2)", "NUMERIC"), ("", "BLOB"), ("CLOB", "TEXT")])
def test_affinity_follows_sqlites_own_rules(declared, aff):
    assert P.affinity(declared) == aff


# ---------------------------------------------------------------------------- metadata only
class Recording:
    """A connection that records every statement, so the test can see that nothing read a row's contents."""

    def __init__(self, conn):
        self.conn, self.sql = conn, []

    def execute(self, sql, *args):
        self.sql.append(sql)
        return self.conn.execute(sql, *args)


def test_introspection_reads_structure_and_counts_never_row_contents(database):
    _, path = database
    with P.readonly(path) as conn:
        recorder = Recording(conn)
        P.introspect(recorder)
    selects = [s for s in recorder.sql if s.lstrip().upper().startswith("SELECT")]
    assert selects, "row counts should have been read"
    assert all(s.upper().startswith("SELECT COUNT(*) FROM") for s in selects), selects


def test_row_counts_can_be_left_out_entirely(database):
    _, path = database
    with P.readonly(path) as conn:
        recorder = Recording(conn)
        profile = P.introspect(recorder, row_counts=False)
    assert not any(s.lstrip().upper().startswith("SELECT") and "sqlite_master" not in s for s in recorder.sql)
    assert all(t["row_count"] is None for t in profile["tables"])


def test_the_summary_for_a_model_carries_names_and_kinds_not_values(tmp_path):
    profile = P.introspect_path(BUILDERS["custom"](tmp_path / "c.db"))
    text = P.summary(profile)
    assert "tbl_invoice" in text and "inv_dt date" in text
    for _, name, phone, _ in CUSTOMERS:
        assert name not in text and phone not in text


# ---------------------------------------------------------------------------- the fingerprint
def test_adding_rows_does_not_change_the_fingerprint(tmp_path):
    path = BUILDERS["custom"](tmp_path / "c.db")
    before = P.introspect_path(path)["fingerprint"]
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO tbl_client (client_title) VALUES ('New Customer')")
    assert P.introspect_path(path)["fingerprint"] == before


def test_a_schema_change_changes_the_fingerprint(tmp_path):
    path = BUILDERS["custom"](tmp_path / "c.db")
    before = P.introspect_path(path)["fingerprint"]
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE tbl_invoice ADD COLUMN discount NUMERIC")
    assert P.introspect_path(path)["fingerprint"] != before


def test_the_fingerprint_is_the_same_for_the_same_schema_in_two_files(tmp_path):
    a = P.introspect_path(BUILDERS["nexopos"](tmp_path / "a.db"))
    b = P.introspect_path(BUILDERS["nexopos"](tmp_path / "b.db"))
    assert a["fingerprint"] == b["fingerprint"]


# ---------------------------------------------------------------------------- read-only, and what is skipped
def test_the_read_only_connection_cannot_write(tmp_path):
    path = BUILDERS["custom"](tmp_path / "c.db")
    with P.readonly(path) as conn:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO tbl_client (client_title) VALUES ('x')")


def test_views_and_sqlite_internals_are_not_tables(tmp_path):
    path = tmp_path / "v.db"
    with sqlite3.connect(path) as conn:
        conn.executescript("CREATE TABLE t (id INTEGER PRIMARY KEY AUTOINCREMENT, x TEXT);"
                           "INSERT INTO t (x) VALUES ('a');"           # creates sqlite_sequence
                           "CREATE VIEW v AS SELECT x FROM t;")
    names = [t["name"] for t in P.introspect_path(path)["tables"]]
    assert names == ["t"]


def test_a_symlinked_database_is_refused(tmp_path):
    target = BUILDERS["custom"](tmp_path / "c.db")
    link = tmp_path / "link.db"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("this platform will not create a symbolic link here")
    with pytest.raises(ValueError, match="link"):
        P.introspect_path(link)


def test_identifiers_are_always_quoted():
    assert P.quote('weird "name"') == '"weird ""name"""'
    with pytest.raises(ValueError):
        P.quote("")
