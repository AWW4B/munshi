"""Request log for the AI pipeline: one row per user request, one row per model or speech call inside it.

Privacy:
  - MUNSHI_PRIVACY_LOG_CONTENT = full | redacted (default) | none decides how much question and answer text is kept.
  - Redaction removes phone numbers, CNICs, emails, card-like numbers and anything shaped like an API key,
    before the text reaches the database. Secrets never reach the log at all.
  - Rows older than MUNSHI_PRIVACY_RETENTION_DAYS are purged by `purge()`, which runs daily.
  - The session identifier is stored as a hash prefix, never the bearer token.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import uuid

from .aiconfig import PrivacyConfig
from . import observability
from .llm import CallRecord, Trace
from .logsafe import scrub_secrets

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_requests (
    id TEXT PRIMARY KEY, created_at REAL NOT NULL, tenant_id TEXT, user_id TEXT, session_ref TEXT, thread_id TEXT,
    channel TEXT NOT NULL, query TEXT, transcript TEXT, language TEXT, language_confidence REAL, stt_confidence REAL,
    interpretation TEXT, interpretation_confidence REAL, translation_confidence REAL, needed_confirmation INTEGER DEFAULT 0,
    confirmation_reason TEXT, user_corrected INTEGER DEFAULT 0, output TEXT, route TEXT, status TEXT NOT NULL, error TEXT,
    provider TEXT, model TEXT, input_tokens INTEGER DEFAULT 0, output_tokens INTEGER DEFAULT 0, memory_tokens INTEGER DEFAULT 0,
    compaction_tokens INTEGER DEFAULT 0, ttft_ms INTEGER, total_ms INTEGER, stt_ms INTEGER, tts_ms INTEGER, memory_ms INTEGER,
    compaction_ms INTEGER, retries INTEGER DEFAULT 0, memory_used TEXT, context_tokens INTEGER, cost_usd REAL DEFAULT 0,
    feedback TEXT, temperature REAL, prompt_version TEXT, written_by TEXT, tts_chars INTEGER);
CREATE INDEX IF NOT EXISTS ai_requests_time ON ai_requests(created_at);
CREATE INDEX IF NOT EXISTS ai_requests_user ON ai_requests(user_id, created_at);
CREATE INDEX IF NOT EXISTS ai_requests_status ON ai_requests(status, created_at);
CREATE TABLE IF NOT EXISTS ai_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT, created_at REAL NOT NULL, component TEXT NOT NULL,
    provider TEXT, model TEXT, status TEXT NOT NULL, input_tokens INTEGER DEFAULT 0, output_tokens INTEGER DEFAULT 0,
    ttft_ms INTEGER, total_ms INTEGER, retries INTEGER DEFAULT 0, cost_usd REAL DEFAULT 0, units REAL DEFAULT 0, error TEXT);
CREATE INDEX IF NOT EXISTS ai_calls_time ON ai_calls(created_at, component);
CREATE INDEX IF NOT EXISTS ai_calls_request ON ai_calls(request_id);
CREATE TABLE IF NOT EXISTS eval_runs (
    id TEXT PRIMARY KEY, created_at REAL NOT NULL, finished_at REAL, mode TEXT NOT NULL, model TEXT, cases INTEGER DEFAULT 0,
    passed INTEGER DEFAULT 0, summary TEXT);
CREATE TABLE IF NOT EXISTS eval_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES eval_runs(id), case_id TEXT NOT NULL,
    category TEXT, passed INTEGER NOT NULL, expected TEXT, actual TEXT, latency_ms INTEGER, input_tokens INTEGER, output_tokens INTEGER,
    detail TEXT);
"""

_REDACTIONS = [
    (re.compile(r"(?<!\d)\d{5}-\d{7}-\d(?!\d)"), "[cnic]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[email]"),
    (re.compile(r"(?<![\w])(?:(?:\+|00)?92[\s-]?|0)3\d{2}[\s-]?\d{7}(?!\d)"), "[phone]"),
    (re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)"), "[number]"),
]


def redact(text: str | None) -> str | None:
    if not text:
        return text
    text = scrub_secrets(text)
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def session_ref(token: str | None) -> str | None:
    return hashlib.sha256(token.encode()).hexdigest()[:16] if token else None


def new_request_id() -> str:
    return "req_" + uuid.uuid4().hex[:20]


class Telemetry:
    def __init__(self, store, privacy: PrivacyConfig, vault: observability.ContentVault | None = None):
        self.store, self.privacy, self.vault = store, privacy, vault
        store.extend(SCHEMA)
        store.extend(observability.SCHEMA)
        observability.ensure_columns(store)
        self._last_purge = 0.0
        self.on_change = None       # callable(request_id): a shop computer sets it to report each finished request to Munshi (hub/reporter.py)

    def _changed(self, request_id: str) -> None:
        if self.on_change is not None:
            try:
                self.on_change(request_id)
            except Exception:  # noqa: BLE001 - reporting must never break an answer
                logging.getLogger("munshi.telemetry").debug("could not queue the request report", exc_info=True)

    @property
    def recorder(self) -> observability.Recorder:
        # Built per use: the portal can change `privacy` while the server runs.
        return observability.Recorder(self.store, self.privacy.log_content, self.vault, redact)

    def record(self, request_id: str, trace: Trace, **fields) -> None:
        """Write the request row and its call rows. Content fields pass through the privacy policy."""
        month = observability.month_of()
        for key in ("query", "transcript", "interpretation", "output"):
            if key in fields:
                red, ct = self.recorder.text(fields[key], f"{request_id}|{key}", month)
                fields[key] = red
                if ct is not None:
                    fields[f"{key}_ct"], fields["key_month"] = ct, month
        if fields.get("error"):
            fields["error"] = scrub_secrets(str(fields["error"]))[:500]
        if isinstance(fields.get("memory_used"), (list, tuple)):
            fields["memory_used"] = json.dumps(list(fields["memory_used"]))
        primary = [c for c in trace.calls if c.component in {"interpreter", "composer", "vision", "explain"}]
        first = next((c for c in primary if c.ttft_ms is not None), None)
        row = {
            "id": request_id, "created_at": fields.pop("created_at", time.time()),
            "input_tokens": sum(c.input_tokens for c in primary), "output_tokens": sum(c.output_tokens for c in primary),
            "cached_tokens": sum(c.cached_tokens for c in primary), "reasoning_tokens": sum(c.reasoning_tokens for c in primary),
            "memory_tokens": sum(c.input_tokens + c.output_tokens for c in trace.calls if c.component == "memory_manager"),
            "compaction_tokens": sum(c.input_tokens + c.output_tokens for c in trace.calls if c.component == "compaction"),
            "ttft_ms": first.ttft_ms if first else None,
            "retries": sum(c.retries for c in trace.calls),
            "cost_usd": round(sum(c.cost_usd for c in trace.calls), 6),
            "provider": primary[0].provider if primary else None, "model": primary[0].model if primary else None,
            "stt_ms": trace.timings.get("stt_ms"), "tts_ms": trace.timings.get("tts_ms"),
            "memory_ms": trace.timings.get("memory_ms"), "compaction_ms": trace.timings.get("compaction_ms"),
            **fields,
        }
        cols = list(row)
        with self.store._tx() as c:
            c.execute(f"INSERT OR REPLACE INTO ai_requests ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [row[k] for k in cols])
            for call in trace.calls:
                c.execute(
                    "INSERT INTO ai_calls (request_id, created_at, component, provider, model, status, input_tokens, output_tokens, ttft_ms,"
                    " total_ms, retries, cost_usd, units, error, cached_tokens, reasoning_tokens) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (request_id, row["created_at"], call.component, call.provider, call.model, call.status, call.input_tokens, call.output_tokens,
                     call.ttft_ms, call.total_ms, call.retries, call.cost_usd, call.units, scrub_secrets(call.error), call.cached_tokens, call.reasoning_tokens),
                )
        try:    # the observability rows are a second transaction: a failure there must never lose the request row or break the answer
            self.recorder.persist(request_id, trace, tenant_id=fields.get("tenant_id"), user_id=fields.get("user_id"))
        except Exception:  # noqa: BLE001
            logging.getLogger("munshi.telemetry").exception("could not write the request's observability record")
        self._changed(request_id)

    def record_background(self, trace: Trace, request_id: str | None = None) -> None:
        """Calls made outside a user request (memory manager, compaction) are logged against their trigger request."""
        if not (trace.calls or trace.memory_events):
            return
        with self.store._tx() as c:
            for call in trace.calls:
                c.execute(
                    "INSERT INTO ai_calls (request_id, created_at, component, provider, model, status, input_tokens, output_tokens, ttft_ms,"
                    " total_ms, retries, cost_usd, units, error, cached_tokens, reasoning_tokens) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (request_id, time.time(), call.component, call.provider, call.model, call.status, call.input_tokens, call.output_tokens,
                     call.ttft_ms, call.total_ms, call.retries, call.cost_usd, call.units, scrub_secrets(call.error), call.cached_tokens, call.reasoning_tokens),
                )
        owner = self.store._one("SELECT tenant_id, user_id FROM ai_requests WHERE id = ?", (request_id,)) or {}
        try:
            self.recorder.persist(request_id, trace, tenant_id=owner.get("tenant_id"), user_id=owner.get("user_id"), background=True)
        except Exception:  # noqa: BLE001
            logging.getLogger("munshi.telemetry").exception("could not write the background observability record")

    def _write_tx(self):
        """A transaction whose row count is real. On the Logs store that means a direct write, not the queue."""
        return self.store.sync_tx()

    def mark_feedback(self, request_id: str, user_id: str, feedback: str, corrected: bool = False) -> bool:
        with self._write_tx() as c:
            cur = c.execute("UPDATE ai_requests SET feedback = ?, user_corrected = CASE WHEN ? > user_corrected THEN ? ELSE user_corrected END WHERE id = ? AND user_id = ?",
                            (feedback[:40], int(corrected), int(corrected), request_id, user_id))
            done = cur.rowcount > 0
        if done:
            self._changed(request_id)
        return done

    def add_call(self, request_id: str, call: CallRecord, timing_column: str | None = None) -> None:
        """Attach a later call (for example text-to-speech, requested after the answer) to its request."""
        with self.store._tx() as c:
            c.execute(
                "INSERT INTO ai_calls (request_id, created_at, component, provider, model, status, input_tokens, output_tokens, ttft_ms,"
                " total_ms, retries, cost_usd, units, error) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (request_id, time.time(), call.component, call.provider, call.model, call.status, call.input_tokens, call.output_tokens,
                 call.ttft_ms, call.total_ms, call.retries, call.cost_usd, call.units, scrub_secrets(call.error)),
            )
            if timing_column in {"tts_ms", "stt_ms"}:
                c.execute(f"UPDATE ai_requests SET {timing_column} = ?, cost_usd = cost_usd + ? WHERE id = ?", (call.total_ms, call.cost_usd, request_id))
                if call.component == "tts":
                    c.execute("UPDATE ai_requests SET tts_chars = COALESCE(tts_chars, 0) + ? WHERE id = ?", (int(call.units), request_id))
        if timing_column in {"tts_ms", "stt_ms"}:
            self._changed(request_id)

    def request_owner(self, request_id: str) -> str | None:
        row = self.store._one("SELECT user_id FROM ai_requests WHERE id = ?", (request_id,))
        return row["user_id"] if row else None

    def purge(self, now: float | None = None) -> int:
        now = now or time.time()
        cutoff = now - self.privacy.retention_days * 86400
        n = 0
        with self._write_tx() as c:
            n = c.execute("DELETE FROM ai_requests WHERE created_at < ?", (cutoff,)).rowcount
            c.execute("DELETE FROM ai_calls WHERE created_at < ?", (cutoff,))
        self._last_purge = now
        return n

    # ---------- Aggregates used by the staff console and the developer portal ----------
    def quality_summary(self, since: float) -> dict:
        row = self.store._one(
            """SELECT COUNT(*) AS requests, SUM(CASE WHEN status='ok' THEN 1 ELSE 0 END) AS ok, SUM(CASE WHEN status IN ('error','offline') THEN 1 ELSE 0 END) AS failed,
                      SUM(needed_confirmation) AS confirmations, SUM(user_corrected) AS corrections,
                      AVG(stt_confidence) AS stt_confidence, AVG(language_confidence) AS language_confidence,
                      AVG(interpretation_confidence) AS interpretation_confidence, AVG(total_ms) AS avg_ms,
                      SUM(CASE WHEN feedback='up' THEN 1 ELSE 0 END) AS thumbs_up, SUM(CASE WHEN feedback='down' THEN 1 ELSE 0 END) AS thumbs_down
               FROM ai_requests WHERE created_at >= ? AND channel <> 'agent'""", (since,))      # the proxy's per-call rows are the same questions counted again
        return {k: (round(v, 3) if isinstance(v, float) else (v or 0)) for k, v in row.items()}

    def cost_by_tenant(self, since: float) -> list[dict]:
        return self.store._all(
            """SELECT r.tenant_id, ROUND(CAST(SUM(c.cost_usd) AS NUMERIC), 4) AS cost_usd, SUM(c.input_tokens) AS input_tokens, SUM(c.output_tokens) AS output_tokens
               FROM ai_calls c JOIN ai_requests r ON r.id = c.request_id
               WHERE c.created_at >= ? AND (r.channel = 'agent' OR r.shop_id IS NULL) GROUP BY r.tenant_id""", (since,))      # what the server paid for; a shop computer's own report of the same calls is left out

    def usage_for_plan(self, tenant_id: str, user_id: str, since: float) -> dict:
        """Usage visible to a shop user: their model usage, the shop total, and recent AI activity."""

        def summary(where: str, params: tuple) -> dict:
            row = self.store._one(
                f"""SELECT COUNT(*) AS requests,
                          SUM(CASE WHEN route = 'catalogue' THEN 1 ELSE 0 END) AS catalogue_requests,
                          SUM(CASE WHEN route IN ('llm', 'model') OR provider IS NOT NULL OR model IS NOT NULL
                                    OR COALESCE(input_tokens, 0) + COALESCE(output_tokens, 0) > 0
                                    OR COALESCE(cost_usd, 0) > 0 THEN 1 ELSE 0 END) AS model_requests,
                          COALESCE(SUM(input_tokens), 0) AS input_tokens,
                          COALESCE(SUM(output_tokens), 0) AS output_tokens,
                          COALESCE(SUM(cost_usd), 0) AS cost_usd,
                          CAST(AVG(CASE WHEN total_ms > 0 THEN total_ms END) AS INTEGER) AS avg_ms,
                          MAX(CASE WHEN route IN ('llm', 'model') OR provider IS NOT NULL OR model IS NOT NULL THEN created_at END) AS last_model_at
                   FROM ai_requests WHERE created_at >= ? AND channel <> 'agent' AND {where}""",
                (since, *params),
            ) or {}
            return {
                "requests": int(row.get("requests") or 0),
                "catalogue_requests": int(row.get("catalogue_requests") or 0),
                "model_requests": int(row.get("model_requests") or 0),
                "input_tokens": int(row.get("input_tokens") or 0),
                "output_tokens": int(row.get("output_tokens") or 0),
                "cost_usd": round(float(row.get("cost_usd") or 0), 6),
                "avg_ms": int(row["avg_ms"]) if row.get("avg_ms") is not None else None,
                "last_model_at": row.get("last_model_at"),
            }

        recent = self.store._all(
            """SELECT id, created_at, query, route, status, provider, model, input_tokens, output_tokens, cost_usd, total_ms
               FROM ai_requests
               WHERE created_at >= ? AND tenant_id = ? AND user_id = ? AND channel <> 'agent'
               ORDER BY created_at DESC LIMIT 8""",
            (since, tenant_id, user_id),
        )
        return {
            "mine": summary("tenant_id = ? AND user_id = ?", (tenant_id, user_id)),
            "shop": summary("tenant_id = ?", (tenant_id,)),
            "recent": [
                {
                    "id": r["id"],
                    "at": r["created_at"],
                    "question": r["query"],
                    "route": r["route"] or "-",
                    "status": r["status"],
                    "provider": r["provider"],
                    "model": r["model"],
                    "input_tokens": int(r["input_tokens"] or 0),
                    "output_tokens": int(r["output_tokens"] or 0),
                    "cost_usd": round(float(r["cost_usd"] or 0), 6),
                    "total_ms": r["total_ms"],
                }
                for r in recent
            ],
        }
