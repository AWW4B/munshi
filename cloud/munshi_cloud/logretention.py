"""Retention for the Logs database: per table, configurable, and run both in-process and on demand.

Every table in the Logs database is kept. What changes is how long a row lives, and that is not one number, because
the rows are not one kind of thing:

  content    7 days    What a user actually asked and what the model answered: the prompt and context snapshots,
                       the tool calls, the redacted or encrypted text. The most sensitive rows in the system and
                       the ones with the least long-term value, so they go first.
  usage     30 days    Who asked how much, how fast, at what cost: ai_requests, ai_calls, the query log, timings,
                       memory events. Long enough for a month's billing and a month's debugging.
  evals    365 days    Evaluation runs and results. Development records about the model, not about a user; they are
                       worth comparing across a year.
  keys     400 days    The monthly keys that the encrypted content columns were wrapped with. These MUST outlive
                       the longest-retained encrypted row, or that row becomes unreadable rather than deleted.
                       400 days is the evals period plus a month's slack.

All four are configurable:

    MUNSHI_RETENTION_CONTENT_DAYS   default 7      (0 disables purging that group)
    MUNSHI_RETENTION_USAGE_DAYS     default 30, or MUNSHI_PRIVACY_RETENTION_DAYS if that is set
    MUNSHI_RETENTION_EVAL_DAYS      default 365
    MUNSHI_RETENTION_KEY_DAYS       default 400

Three tables carry no timestamp of their own -- ai_context_items, ai_stage_timings and eval_results are rows of a
parent. They are deleted by their parent's age, before the parent goes, and a second pass removes any left orphaned
by an earlier interrupted run.

Why a command and the in-process job, and not a DBMS_SCHEDULER job in the DDL: the schema owner is created with NO
AUTHENTICATION and the application user has no CREATE JOB privilege, so a database-side job would have to be owned
and run by a privileged account -- the opposite of how the rest of this is arranged. A job inside the database also
cannot see these settings, which are editable from the developer portal, and cannot be watched with journalctl.

    python -m munshi_cloud logs-purge --dry-run      what would go, and from where
    python -m munshi_cloud logs-purge                do it

It also runs daily inside the server, from jobs.run_retention.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass

log = logging.getLogger("munshi.logretention")

DEFAULT_DAYS = {"content": 7, "usage": 30, "evals": 365, "keys": 400}
# The group name and the setting name are not the same word, so they are written down once, here, rather than
# derived -- which is how a documented variable ends up quietly doing nothing.
DAYS_ENV = {"content": "MUNSHI_RETENTION_CONTENT_DAYS", "usage": "MUNSHI_RETENTION_USAGE_DAYS",
            "evals": "MUNSHI_RETENTION_EVAL_DAYS", "keys": "MUNSHI_RETENTION_KEY_DAYS"}


@dataclass(frozen=True)
class Rule:
    """One table's retention. Either it has its own timestamp column, or it is deleted by a parent's."""

    table: str
    group: str
    column: str | None = None
    parent: tuple[str, str, str] | None = None     # (parent table, parent key column, parent timestamp column)
    child_key: str | None = None                   # this table's column that points at the parent's key

    @property
    def by_parent(self) -> bool:
        return self.parent is not None


# Children first, then their parents: a child deleted after its parent can no longer be found by age.
RULES: tuple[Rule, ...] = (
    # ---- content: prompts, context, tool calls, and the text columns inside them
    Rule("ai_context_items", "content", parent=("ai_context_snapshots", "request_id", "created_at"), child_key="request_id"),
    Rule("ai_context_snapshots", "content", column="created_at"),
    Rule("ai_prompt_snapshots", "content", column="created_at"),
    Rule("ai_tool_calls", "content", column="created_at"),
    # ---- usage: who asked what, how fast, at what cost
    Rule("ai_stage_timings", "usage", parent=("ai_requests", "id", "created_at"), child_key="request_id"),
    Rule("ai_memory_events", "usage", column="created_at"),
    Rule("ai_calls", "usage", column="created_at"),
    Rule("ai_requests", "usage", column="created_at"),
    Rule("query_log", "usage", column="created_at"),
    Rule("agent_events", "usage", column="created_at"),
    # ---- evaluations: development records about the model
    Rule("eval_results", "evals", parent=("eval_runs", "id", "created_at"), child_key="run_id"),
    Rule("eval_runs", "evals", column="created_at"),
    # ---- the keys the encrypted columns above were wrapped with. Last, and kept longest on purpose.
    Rule("ai_content_keys", "keys", column="created_at"),
)


def periods(env=None, privacy_retention_days: int | None = None) -> dict[str, int]:
    """How many days each group keeps. 0 means "never purge this group"."""
    env = os.environ if env is None else env
    out = dict(DEFAULT_DAYS)
    if privacy_retention_days:
        out["usage"] = privacy_retention_days
    for group, name in DAYS_ENV.items():
        raw = (env.get(name) or "").strip()
        if raw.isdigit():
            out[group] = int(raw)
    if out["keys"] and out["keys"] < max(out["content"], out["usage"], out["evals"]):
        # Deleting a key does not delete the rows it protects; it makes them permanently unreadable. Refuse to do
        # that by accident, and keep the keys instead.
        log.warning("MUNSHI_RETENTION_KEY_DAYS is shorter than the longest content period; keeping the keys longer")
        out["keys"] = max(out["content"], out["usage"], out["evals"]) + 30
    return out


def plan(env=None, privacy_retention_days: int | None = None, now: float | None = None) -> list[tuple[Rule, str, tuple]]:
    """Every (rule, statement, parameters) this run would issue, in order. Pure: it touches no database."""
    now = now or time.time()
    days = periods(env, privacy_retention_days)
    out: list[tuple[Rule, str, tuple]] = []
    for rule in RULES:
        keep = days.get(rule.group, 0)
        if not keep:
            continue
        cutoff = now - keep * 86400
        if rule.by_parent:
            parent, key, column = rule.parent
            out.append((rule, f"DELETE FROM {rule.table} WHERE {rule.child_key} IN "
                              f"(SELECT {key} FROM {parent} WHERE {column} < ?)", (cutoff,)))
            # Rows whose parent went in an earlier, interrupted run. Cheap at these volumes; it keeps the table honest.
            out.append((rule, f"DELETE FROM {rule.table} WHERE NOT EXISTS "
                              f"(SELECT 1 FROM {parent} p WHERE p.{key} = {rule.table}.{rule.child_key})", ()))
        else:
            out.append((rule, f"DELETE FROM {rule.table} WHERE {rule.column} < ?", (cutoff,)))
    return out


def purge(store, env=None, privacy_retention_days: int | None = None, now: float | None = None, dry_run: bool = False) -> dict[str, int]:
    """Apply the plan to the Logs store. Rows removed per table; -1 where the database did not say.

    Each table is its own transaction, so a failure part-way leaves the tables before it purged and the rest alone.
    Nothing here raises: retention failing is a problem to report, not a reason to stop the server."""
    removed: dict[str, int] = {}
    if dry_run:
        return {rule.table: 0 for rule, _, _ in plan(env, privacy_retention_days, now)}
    write = store.sync_tx
    for rule, statement, params in plan(env, privacy_retention_days, now):
        try:
            with write() as cursor:
                # The row count comes from what execute() returns, not from the cursor: that is the contract the
                # rest of the application uses (see telemetry.purge).
                count = getattr(cursor.execute(statement, params), "rowcount", -1)
            removed[rule.table] = removed.get(rule.table, 0) + (count if count and count > 0 else 0)
        except Exception as exc:  # noqa: BLE001 - reported, never raised at the caller
            if "no such table" in str(exc):       # a shop computer has no agent_events: that table belongs to the server
                log.debug("nothing to purge: %s does not exist here", rule.table)
                continue
            log.warning("could not purge %s", rule.table, exc_info=True)
            removed[rule.table] = -1
    return removed
