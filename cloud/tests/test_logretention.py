"""Retention for the Logs database: the plan, the periods, and that it really deletes.

The plan is pure text, so most of this needs no database at all. The one test that does uses a SQLite store, which
is what development runs on anyway.
"""

from __future__ import annotations

import re
import time

import pytest

from munshi_cloud import logretention
from munshi_cloud.logretention import RULES, periods, plan, purge


def tables_in(statements):
    return [rule.table for rule, _, _ in statements]


# ---------------------------------------------------------------------------- periods
def test_the_four_default_periods():
    assert periods({}) == {"content": 7, "usage": 30, "evals": 365, "keys": 400}


def test_content_is_kept_the_shortest_time_of_anything():
    days = periods({})
    assert days["content"] < days["usage"] < days["evals"] < days["keys"]


def test_each_period_is_configurable():
    days = periods({"MUNSHI_RETENTION_CONTENT_DAYS": "3", "MUNSHI_RETENTION_USAGE_DAYS": "90", "MUNSHI_RETENTION_EVAL_DAYS": "30"})
    assert (days["content"], days["usage"], days["evals"]) == (3, 90, 30)


def test_the_privacy_setting_sets_the_usage_period_when_no_override_is_given():
    assert periods({}, privacy_retention_days=14)["usage"] == 14
    assert periods({"MUNSHI_RETENTION_USAGE_DAYS": "60"}, privacy_retention_days=14)["usage"] == 60


def test_zero_disables_a_group_rather_than_purging_everything():
    days = periods({"MUNSHI_RETENTION_CONTENT_DAYS": "0"})
    assert days["content"] == 0
    assert "ai_prompt_snapshots" not in tables_in(plan({"MUNSHI_RETENTION_CONTENT_DAYS": "0"}))


def test_a_key_period_shorter_than_the_content_it_protects_is_extended_not_obeyed():
    # Deleting a wrapping key does not delete the rows it protects; it makes them unreadable forever.
    days = periods({"MUNSHI_RETENTION_KEY_DAYS": "5", "MUNSHI_RETENTION_EVAL_DAYS": "365"})
    assert days["keys"] > days["evals"]


def test_a_nonsense_period_is_ignored_in_favour_of_the_default():
    assert periods({"MUNSHI_RETENTION_USAGE_DAYS": "soon"})["usage"] == 30


# ---------------------------------------------------------------------------- the plan
def test_every_logs_table_has_a_rule():
    from munshi_cloud.db.oracle_setup import table_names

    covered = {rule.table for rule in RULES}
    assert set(table_names("logs")) == covered


def test_no_core_table_is_ever_touched():
    from munshi_cloud.db.oracle_setup import table_names

    assert not {rule.table for rule in RULES} & set(table_names("core"))


def test_a_child_is_deleted_before_its_parent():
    order = tables_in(plan({}))
    for rule in RULES:
        if rule.by_parent:
            assert order.index(rule.table) < order.index(rule.parent[0]), f"{rule.table} must go before {rule.parent[0]}"


def test_the_keys_are_deleted_last_of_all():
    assert tables_in(plan({}))[-1] == "ai_content_keys"


def test_a_table_with_no_timestamp_is_deleted_by_its_parents_age():
    statements = {rule.table: sql for rule, sql, params in plan({}) if params}
    assert statements["ai_stage_timings"] == (
        "DELETE FROM ai_stage_timings WHERE request_id IN (SELECT id FROM ai_requests WHERE created_at < ?)")
    assert statements["eval_results"] == (
        "DELETE FROM eval_results WHERE run_id IN (SELECT id FROM eval_runs WHERE created_at < ?)")


def test_each_child_also_gets_an_orphan_sweep_for_an_interrupted_earlier_run():
    sweeps = [sql for _, sql, params in plan({}) if not params]
    assert len(sweeps) == sum(1 for rule in RULES if rule.by_parent)
    assert all("NOT EXISTS" in sql for sql in sweeps)


def test_every_statement_is_a_delete_and_nothing_else():
    for _, sql, _ in plan({}):
        assert sql.startswith("DELETE FROM "), sql
        assert not re.search(r"\b(DROP|TRUNCATE|ALTER|UPDATE|INSERT)\b", sql, re.IGNORECASE), sql


def test_the_cutoff_is_the_period_before_now():
    now = 1_700_000_000.0
    cutoffs = {rule.group: params[0] for rule, _, params in plan({}, now=now) if params}
    assert cutoffs["content"] == pytest.approx(now - 7 * 86400)
    assert cutoffs["usage"] == pytest.approx(now - 30 * 86400)
    assert cutoffs["evals"] == pytest.approx(now - 365 * 86400)


def test_a_dry_run_issues_nothing():
    class Exploding:
        def sync_tx(self):
            raise AssertionError("a dry run must not open a transaction")

    assert purge(Exploding(), {}, dry_run=True)


# ---------------------------------------------------------------------------- it really deletes
def logs_store(path):
    """A store carrying the Logs tables, which Telemetry and the observability recorder declare, not Store."""
    from munshi_cloud import observability, telemetry
    from munshi_cloud.store import Store

    store = Store(str(path))
    store.extend(telemetry.SCHEMA)
    store.extend(observability.SCHEMA)
    return store


def test_the_setting_names_this_module_documents_are_the_ones_it_reads():
    """A documented variable that is never read is worse than an undocumented one."""
    from pathlib import Path

    text = Path(logretention.__file__).read_text(encoding="utf-8")
    for name in logretention.DAYS_ENV.values():
        assert name in text.split('"""')[1], f"{name} is read but not documented"
    template = (Path(__file__).resolve().parents[2] / "deploy" / "munshi.env.template").read_text(encoding="utf-8")
    for name in logretention.DAYS_ENV.values():
        assert f"{name}=" in template, f"{name} is read but missing from the deployment template"


def test_old_rows_go_and_recent_rows_stay(tmp_path):
    store = logs_store(tmp_path / "logs.sqlite")
    try:
        now = time.time()
        old, recent = now - 400 * 86400, now - 1 * 86400
        with store._tx() as c:
            for when, request in ((old, "old"), (recent, "new")):
                c.execute("INSERT INTO ai_requests (id, created_at, channel, status) VALUES (?, ?, 'text', 'ok')", (request, when))
                c.execute("INSERT INTO ai_stage_timings (request_id, stage, duration_ms) VALUES (?, 'plan', 5)", (request,))
                c.execute("INSERT INTO ai_prompt_snapshots (request_id, position, created_at) VALUES (?, 0, ?)", (request, when))
                c.execute("INSERT INTO query_log (tenant_id, shop_id, user_id, question, route, status, created_at) "
                          "VALUES ('t', 's', 'u', 'q', 'r', 'ok', ?)", (when,))
        removed = purge(store, {}, now=now)
        assert removed["ai_requests"] == 1
        assert removed["query_log"] == 1
        assert removed["ai_prompt_snapshots"] == 1
        assert [r["id"] for r in store._all("SELECT id FROM ai_requests")] == ["new"]
        # The child went with its parent, and the recent one is untouched.
        assert [r["request_id"] for r in store._all("SELECT request_id FROM ai_stage_timings")] == ["new"]
    finally:
        store.close()


def test_an_orphan_left_by_an_earlier_run_is_swept(tmp_path):
    store = logs_store(tmp_path / "logs.sqlite")
    try:
        with store._tx() as c:
            c.execute("INSERT INTO ai_stage_timings (request_id, stage, duration_ms) VALUES ('gone', 'plan', 5)")
        purge(store, {})
        assert store._all("SELECT request_id FROM ai_stage_timings") == []
    finally:
        store.close()


def test_a_failing_table_is_reported_and_the_others_still_run():
    class HalfBroken:
        """Refuses one table, accepts the rest -- what a missing grant looks like."""

        def __init__(self):
            self.ran = []

        def sync_tx(self):
            from contextlib import contextmanager

            @contextmanager
            def transaction():
                def execute(sql, params=()):
                    if "query_log" in sql:
                        raise RuntimeError("ORA-01031: insufficient privileges")
                    self.ran.append(sql)
                    return type("C", (), {"rowcount": 0})()

                yield type("C", (), {"rowcount": 0, "execute": staticmethod(execute)})()

            return transaction()

        def close(self):
            pass

    store = HalfBroken()
    removed = purge(store, {})
    assert removed["query_log"] == -1
    assert removed["ai_requests"] == 0
    assert any("ai_content_keys" in sql for sql in store.ran)       # it carried on to the end


def test_purge_never_raises_even_when_the_database_is_entirely_gone():
    class Down:
        def sync_tx(self):
            raise RuntimeError("the logs database is unreachable")

    removed = purge(Down(), {})
    assert set(removed.values()) == {-1}


# ---------------------------------------------------------------------------- privacy defaults
def test_the_content_logging_default_is_redacted_not_full():
    from munshi_cloud.aiconfig import PrivacyConfig

    assert PrivacyConfig().log_content == "redacted"


def test_the_deployment_template_sets_a_value_the_code_accepts():
    """"off" is not one of full | redacted | none, and would have silently logged content."""
    from pathlib import Path

    template = (Path(__file__).resolve().parents[2] / "deploy" / "munshi.env.template").read_text(encoding="utf-8")
    value = re.search(r"^MUNSHI_PRIVACY_LOG_CONTENT=(\S*)$", template, re.M).group(1)
    assert value in {"full", "redacted", "none"}
