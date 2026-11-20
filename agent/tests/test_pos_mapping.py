"""Phase 2: canonical concepts, suggested mappings, and fixed screens that give the same numbers on any schema.

The proof that nothing is special-cased is the middle section: one shop's data, written into three schemas that share
no table names, must give identical sales, balances, stock and expense figures through the same compiler.
"""

from __future__ import annotations

import sqlite3

import pytest

from munshi_agent.pos import derive
from munshi_agent.pos import mapping as M
from munshi_agent.pos import profile as P
from munshi_agent.pos.executor import Executor, Unavailable
from pos_fixtures import BUILDERS, TODAY

# What a person who knows the invented POS would map. The suggestion is scored against it.
CUSTOM_TRUTH = {
    "customer": ("tbl_client", {"id": "client_no", "name": "client_title", "phone": "mobile_no", "credit_limit": "max_credit"}),
    "product": ("tbl_item", {"id": "item_code", "name": "item_desc", "sku": "barcode", "category": "item_group", "unit": "uom",
                             "sale_price": "rate", "low_level": "min_qty"}),
    "stock_level": ("tbl_item", {"product_ref": "item_code", "quantity": "qty_in_hand"}),
    "sale": ("tbl_invoice", {"id": "inv_no", "date": "inv_dt", "total": "grand_total", "customer_ref": "client_no"}),
    "sale_line": ("tbl_invoice_line", {"sale_ref": "inv_no", "quantity": "qty", "unit_price": "rate", "line_total": "amount",
                                       "product_ref": "item_code"}),
    "payment": ("tbl_receipt", {"sale_ref": "inv_no", "amount": "received"}),
    "expense": ("tbl_expense", {"date": "exp_dt", "amount": "amt", "category": "head", "note": "remarks"}),
}
# The draft invoice is something only the owner knows: names cannot say that state='posted' means completed.
CUSTOM_REVIEW = {"sale": {"filters": [{"column": "state", "op": "eq", "values": ["posted"]}]}}


def connect_to(path):
    return lambda: P.readonly(path)


def prepared(kind, tmp_path):
    """A shop database of `kind`, its profile, and the mapping a confirmed shop would have."""
    path = BUILDERS[kind](tmp_path / f"{kind}.db")
    prof = P.introspect_path(path)
    mapping = M.suggest(prof)
    if kind == "custom":
        mapping = M.confirm(mapping, prof, CUSTOM_REVIEW)
    return path, prof, mapping


def run(path, mapping, spec):
    return Executor(connect_to(path), mapping).run(spec, TODAY)


def value(path, mapping, dataset, agg, column, filters=None):
    spec = {"dataset": dataset, "select": [{"column": column, "agg": agg, "as": "v"}], "filters": filters or [], "limit": 1}
    return run(path, mapping, spec).rows[0][0]


def by(path, mapping, dataset, key, column, agg="sum"):
    spec = {"dataset": dataset, "select": [{"column": key}, {"column": column, "agg": agg, "as": "v"}], "group_by": [key],
            "order_by": [{"field": key, "dir": "asc"}], "limit": 100}
    return {r[0]: r[1] for r in run(path, mapping, spec).rows}


# ---------------------------------------------------------------------------- suggestions
def test_munshis_own_database_is_recognised_by_its_template(tmp_path):
    _, prof, mapping = prepared("default", tmp_path)
    assert mapping["template"] == "munshi_default"
    for concept in ("customer", "product", "stock_level", "sale", "sale_line", "purchase", "expense"):
        assert M.ready(mapping, concept), (concept, M.concept_status(mapping, concept))


def test_a_nexopos_database_is_recognised_by_its_template(tmp_path):
    _, prof, mapping = prepared("nexopos", tmp_path)
    assert mapping["template"] == "nexopos"
    for concept in ("customer", "product", "stock_level", "sale", "sale_line", "payment", "expense"):
        assert M.ready(mapping, concept), (concept, M.concept_status(mapping, concept))


def test_an_unknown_pos_gets_a_heuristic_suggestion_that_is_mostly_right(tmp_path):
    prof = P.introspect_path(BUILDERS["custom"](tmp_path / "c.db"))
    mapping = M.suggest(prof)
    assert mapping["template"] is None
    right_tables = right_fields = total_fields = 0
    wrong = []
    for concept, (table, fields) in CUSTOM_TRUTH.items():
        entry = mapping["concepts"].get(concept)
        if entry and entry["table"] == table:
            right_tables += 1
        else:
            wrong.append(f"{concept}: table {entry and entry['table']} (want {table})")
        for field_name, column in fields.items():
            total_fields += 1
            got = (entry or {}).get("fields", {}).get(field_name, {}).get("source", {}).get("column")
            if got == column:
                right_fields += 1
            else:
                wrong.append(f"{concept}.{field_name}: {got} (want {column})")
    assert right_tables == len(CUSTOM_TRUTH), wrong
    assert right_fields / total_fields >= 0.85, f"{right_fields}/{total_fields} fields right; wrong: {wrong}"


def test_heuristic_suggestions_are_never_certain_on_their_own(tmp_path):
    prof = P.introspect_path(BUILDERS["custom"](tmp_path / "c.db"))
    mapping = M.suggest(prof)
    for entry in mapping["concepts"].values():
        for spec in entry["fields"].values():
            assert spec["confidence"] <= M.HEURISTIC_CEILING and not spec["confirmed"]


def test_every_suggested_name_exists_in_the_schema(database_kind, tmp_path):
    prof = P.introspect_path(BUILDERS[database_kind](tmp_path / "x.db"))
    mapping = M.suggest(prof)
    assert mapping["problems"] == []
    for entry in mapping["concepts"].values():
        assert P.table(prof, entry["table"])


@pytest.fixture(params=sorted(BUILDERS))
def database_kind(request):
    return request.param


# ---------------------------------------------------------------------------- the same numbers from any schema
EXPECTED = {
    "sales_count": 5, "sales_total": 3695.0, "sales_due": 1720.0,
    "balances": {"Al-Shifa Pharmacy": 1000.0, "Rehman Medicos": 180.0, "Madina Clinic": 540.0},
    "over_60": {"Al-Shifa Pharmacy": 0.0, "Rehman Medicos": 0.0, "Madina Clinic": 540.0},
    "stock": {"Panadol 500mg": 40, "Brufen 400mg": 6, "Cough Syrup": 12, "Bandage Roll": 0},
    "low": {"Panadol 500mg": 0, "Brufen 400mg": 1, "Cough Syrup": 0, "Bandage Roll": 1},
    "units_sold": {"Panadol 500mg": 16, "Brufen 400mg": 5, "Cough Syrup": 5, "Bandage Roll": 10},
    "expenses": 29200.0,
}


def figures(kind, tmp_path):
    path, _, mapping = prepared(kind, tmp_path)
    return {
        "sales_count": value(path, mapping, "sales", "count", "order_code"),
        "sales_total": value(path, mapping, "sales", "sum", "total"),
        "sales_due": value(path, mapping, "sales", "sum", "due"),
        "balances": by(path, mapping, "customer_balances", "customer_name", "balance_due"),
        "over_60": by(path, mapping, "customer_balances", "customer_name", "due_over_60"),
        "stock": {k: int(v) for k, v in by(path, mapping, "stock", "product_name", "quantity").items()},
        "low": {k: int(v) for k, v in by(path, mapping, "stock", "product_name", "is_low_stock", "max").items()},
        "units_sold": {k: int(v) for k, v in by(path, mapping, "sale_items", "product_name", "quantity").items()},
        "expenses": value(path, mapping, "expenses", "sum", "amount"),
    }


@pytest.mark.parametrize("kind", sorted(BUILDERS))
def test_each_schema_gives_the_shops_true_figures(kind, tmp_path):
    assert figures(kind, tmp_path) == EXPECTED


def test_all_three_schemas_agree_with_each_other(tmp_path):
    results = {}
    for kind in BUILDERS:
        (tmp_path / kind).mkdir()
        results[kind] = figures(kind, tmp_path / kind)
    first, *rest = results.values()
    for other in rest:
        assert other == first


def test_a_draft_the_pos_never_completed_does_not_count(tmp_path):
    """The custom POS has a 99,999 draft; NexoPOS a held order. Neither may reach a total."""
    for kind in ("custom", "nexopos"):
        (tmp_path / kind).mkdir()
        path, _, mapping = prepared(kind, tmp_path / kind)
        assert value(path, mapping, "sales", "sum", "total") == EXPECTED["sales_total"], kind


def test_before_the_owner_reviews_it_the_draft_is_not_hidden_and_the_suggestion_says_so(tmp_path):
    """Without the owner's filter the custom POS's draft would count. The suggestion must not claim certainty there."""
    prof = P.introspect_path(BUILDERS["custom"](tmp_path / "c.db"))
    mapping = M.suggest(prof)
    status = M.concept_status(mapping, "sale")
    assert status["status"] == "needs_review", status


# ---------------------------------------------------------------------------- unsure fields keep screens off
def test_an_unconfirmed_unsure_mapping_disables_the_screens_with_a_reason(tmp_path):
    path = BUILDERS["custom"](tmp_path / "c.db")
    mapping = M.suggest(P.introspect_path(path))
    built = derive.build(mapping, TODAY)
    assert "sales" not in built.sql
    assert "review" in built.unavailable["sales"]
    with pytest.raises(Unavailable, match="review"):
        Executor(connect_to(path), mapping).run({"dataset": "sales", "select": [{"column": "total"}], "limit": 5}, TODAY)


def test_a_concept_with_no_table_is_reported_as_unlinked(tmp_path):
    _, _, mapping = prepared("custom", tmp_path)
    built = derive.build(mapping, TODAY)
    assert "expiring_stock" in built.unavailable
    assert "not linked" in built.unavailable["expiring_stock"]


# ---------------------------------------------------------------------------- schema changes
def test_a_schema_change_marks_the_mapping_for_review_and_disables_screens(tmp_path):
    path, prof, mapping = prepared("custom", tmp_path)
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE tbl_invoice RENAME COLUMN grand_total TO invoice_total")
    changed = P.introspect_path(path)
    refreshed = M.refresh(mapping, changed)
    assert refreshed["stale"] is True
    assert refreshed["fingerprint"] == changed["fingerprint"] != prof["fingerprint"]
    assert "total" not in refreshed["concepts"]["sale"]["fields"], "a field whose column vanished must be dropped"
    assert "sales" not in derive.build(refreshed, TODAY).sql


def test_reconfirming_after_a_schema_change_brings_the_screens_back(tmp_path):
    path, prof, mapping = prepared("custom", tmp_path)
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE tbl_invoice RENAME COLUMN grand_total TO invoice_total")
    changed = P.introspect_path(path)
    refreshed = M.refresh(mapping, changed)
    fixed = M.confirm(refreshed, changed, {"sale": {"fields": {"total": {"source": {"column": "invoice_total"}}}}})
    assert fixed["stale"] is False and fixed["revision"] == mapping["revision"] + 1
    assert value(path, fixed, "sales", "sum", "total") == EXPECTED["sales_total"]


def test_an_unchanged_schema_leaves_the_mapping_alone(tmp_path):
    _, prof, mapping = prepared("custom", tmp_path)
    assert M.refresh(mapping, prof) is mapping


# ---------------------------------------------------------------------------- safety
def test_a_mapping_naming_a_column_the_schema_lacks_is_refused(tmp_path):
    _, prof, mapping = prepared("custom", tmp_path)
    with pytest.raises(M.MappingError, match="no column"):
        M.confirm(mapping, prof, {"sale": {"fields": {"total": {"source": {"column": "total; DROP TABLE tbl_invoice"}}}}})


@pytest.mark.parametrize("bad", ["posted'; --", "x\" OR 1=1", "a" * 200, "multi\nline"])
def test_a_filter_value_that_could_escape_its_quotes_is_refused(bad, tmp_path):
    _, prof, mapping = prepared("custom", tmp_path)
    with pytest.raises(M.MappingError):
        M.confirm(mapping, prof, {"sale": {"filters": [{"column": "state", "op": "eq", "values": [bad]}]}})


def test_every_identifier_in_the_derived_sql_is_quoted(tmp_path):
    _, _, mapping = prepared("custom", tmp_path)
    sql = derive.build(mapping, TODAY).sql["sales"]
    assert '"tbl_invoice"' in sql and '"grand_total"' in sql


def test_the_executor_cannot_read_a_column_the_mapping_does_not_name(tmp_path):
    """Even a hand-written statement, run through the executor's authorizer, is refused a column outside the mapping."""
    from munshi_agent.pos.executor import authorizer

    path, _, mapping = prepared("custom", tmp_path)
    built = derive.build(mapping, TODAY)
    with P.readonly(path) as conn:
        conn.set_authorizer(authorizer(built.reads))
        conn.execute('SELECT "grand_total" FROM "tbl_invoice"').fetchall()               # named by the mapping
        assert ("tbl_invoice_line", "line_id") not in built.reads                       # a column no mapping names
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute('SELECT "line_id" FROM "tbl_invoice_line"').fetchall()
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute('SELECT "grand_total", (SELECT "line_id" FROM "tbl_invoice_line" LIMIT 1) FROM "tbl_invoice"').fetchall()


def test_the_executor_cannot_write(tmp_path):
    from munshi_agent.pos.executor import authorizer

    path, _, mapping = prepared("custom", tmp_path)
    with P.readonly(path) as conn:
        conn.set_authorizer(authorizer(derive.build(mapping, TODAY).reads))
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute("DELETE FROM tbl_invoice")


def test_the_fixed_screens_never_call_a_model(tmp_path, monkeypatch):
    """No network, no model, no quota: break anything that could reach one and the figures still come out."""
    import socket

    def no_network(*args, **kwargs):
        raise AssertionError("a fixed screen tried to use the network")

    monkeypatch.setattr(socket, "create_connection", no_network)
    assert figures("nexopos", tmp_path)["sales_total"] == EXPECTED["sales_total"]


def test_a_new_custom_table_does_not_hold_munshis_own_mapping_for_review(tmp_path):
    """Making a table under Records changes the schema's fingerprint. That held every screen and every answer for review, so Ask only ever
    printed its help sentence. Munshi's own tables are still all there: nothing to review."""
    path, prof, mapping = prepared("default", tmp_path)
    assert mapping["template"] == "munshi_default"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE ct_a77f9285 (_id INTEGER PRIMARY KEY, c_5a3134b4 TEXT)")
    changed = P.introspect_path(path)
    refreshed = M.refresh(mapping, changed)
    assert refreshed["stale"] is False and refreshed["fingerprint"] == changed["fingerprint"]
    assert "sales" in derive.build(refreshed, TODAY).sql


def test_a_renamed_column_still_holds_munshis_own_mapping_for_review(tmp_path):
    path, prof, mapping = prepared("default", tmp_path)
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE entries RENAME COLUMN amount TO amount_pkr")
    refreshed = M.refresh(mapping, P.introspect_path(path))
    assert refreshed["stale"] is True and "sales" not in derive.build(refreshed, TODAY).sql
