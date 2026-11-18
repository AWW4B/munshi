import sqlite3
from datetime import date

import pytest
from munshi_agent import executor as executor_module
from munshi_agent.compiler import CompiledQuery, compile_spec
from munshi_agent.datasets import DATASET_SQL
from munshi_agent.executor import Executor, QueryTimeout
from munshi_protocol import DATASETS, SpecError, resolve_relative_date
from munshi_protocol.spec import RELATIVE_DATES


# The hand-written NexoPOS SQL covered catalog v1. expenses and daybook_entries (v2) exist only in the generic,
# mapping-driven path (munshi_agent/pos/derive.py), which replaces this module in the next commit.
V1_DATASETS = sorted(set(DATASETS) - {"expenses", "daybook_entries"})


def test_every_catalog_column_has_sql():
    assert set(DATASET_SQL) == set(V1_DATASETS)


@pytest.mark.parametrize("name", V1_DATASETS)
def test_every_dataset_runs_on_nexopos(shop_db, name):
    columns = [c.name for c in DATASETS[name].columns]
    result = Executor(str(shop_db)).run({"dataset": name, "select": [{"column": c} for c in columns], "limit": 5})
    assert result.columns == columns
    assert all(len(row) == len(columns) for row in result.rows)


def test_receivables_match_nexopos_owed_amounts(shop_db):
    result = Executor(str(shop_db)).run(
        {"dataset": "customer_balances", "select": [{"column": "balance_due", "agg": "sum", "as": "owed"}], "limit": 1}
    )
    expected = sqlite3.connect(shop_db).execute("SELECT ROUND(SUM(owed_amount), 2) FROM nexopos_users").fetchone()[0]
    assert result.rows[0][0] == pytest.approx(expected, abs=0.05)
    assert expected > 0


def test_values_are_bound_not_spliced(shop_db):
    query = compile_spec(
        {"dataset": "sales", "select": [{"column": "order_code"}], "filters": [{"column": "customer_name", "op": "contains", "value": "x' OR '1'='1"}], "limit": 5},
        date(2026, 11, 12),
    )
    assert "OR '1'='1" not in query.sql
    assert query.params[0] == "%x' OR '1'='1%"
    assert Executor(str(shop_db)).run({"dataset": "sales", "select": [{"column": "order_code"}], "filters": [{"column": "customer_name", "op": "contains", "value": "x' OR '1'='1"}], "limit": 5}).rows == []


def test_limit_marks_truncation(shop_db):
    result = Executor(str(shop_db)).run({"dataset": "sales", "select": [{"column": "order_code"}], "limit": 2})
    assert len(result.rows) == 2 and result.truncated


def test_spec_is_revalidated_locally(shop_db):
    with pytest.raises(SpecError):
        Executor(str(shop_db)).run({"dataset": "sales", "select": [{"column": "password"}], "limit": 1})


def _force_sql(monkeypatch, sql, params=(1,)):
    monkeypatch.setattr(executor_module, "compile_spec", lambda spec, today: CompiledQuery(sql, list(params), ["x"], ["number"], 1))


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE nexopos_orders SET total = 0 WHERE id > ?",
        "DELETE FROM nexopos_orders WHERE id > ?",
        "SELECT password FROM nexopos_users LIMIT ?",
        "SELECT name FROM sqlite_master LIMIT ?",
        "SELECT name FROM nexopos_options LIMIT ?",
        "ATTACH DATABASE ? AS x",
        "SELECT load_extension('evil') LIMIT ?",
    ],
)
def test_local_boundary_blocks_anything_but_allowlisted_reads(shop_db, monkeypatch, sql):
    before = sqlite3.connect(shop_db).execute("SELECT SUM(total), COUNT(*) FROM nexopos_orders").fetchone()
    _force_sql(monkeypatch, sql)
    with pytest.raises(sqlite3.DatabaseError):
        Executor(str(shop_db)).run({})
    assert sqlite3.connect(shop_db).execute("SELECT SUM(total), COUNT(*) FROM nexopos_orders").fetchone() == before


def test_runaway_query_times_out(shop_db, monkeypatch):
    _force_sql(monkeypatch, "SELECT COUNT(*) FROM nexopos_users a, nexopos_users b, nexopos_users c, nexopos_users d, nexopos_users e LIMIT ?", (2,))
    with pytest.raises(QueryTimeout):
        Executor(str(shop_db), timeout_s=0.3).run({})


def test_relative_dates():
    today = date(2026, 3, 4)  # Wednesday
    assert resolve_relative_date("start_of_last_month", 0, today) == date(2026, 2, 1)
    assert resolve_relative_date("start_of_week", 0, today) == date(2026, 3, 2)
    assert resolve_relative_date("today", -30, today) == date(2026, 2, 2)
    assert resolve_relative_date("start_of_last_month", 0, date(2026, 1, 15)) == date(2025, 12, 1)


@pytest.mark.parametrize("bad", [{"dataset": ["sales"]}, {"dataset": "sales", "select": [{"column": {"x": 1}}]}, {"dataset": "sales", "select": [{"column": "total", "agg": ["sum"]}]}])
def test_unhashable_values_raise_spec_error_only(shop_db, bad):
    with pytest.raises(SpecError):
        Executor(str(shop_db)).run(bad)


def test_every_relative_date_resolves():
    assert {name: resolve_relative_date(name, 0, date(2026, 3, 4)) for name in RELATIVE_DATES}
