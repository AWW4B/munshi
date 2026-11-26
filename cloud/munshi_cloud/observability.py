"""Per-request AI observability as a database (product plan M3.2-M3.4, docs/product-plan/07).

For every request the developer portal can show: the context the model was given, layer by layer (procedural, thread, semantic,
episodic, session) with the memory item id and VERSION of each line; the exact prompts sent and what came back; the tool calls
(question to the shop computer, rows returned); every memory change the request caused (create/update/supersede/delete, with
before and after); and per-stage timings. Token counts are split into input, cached input, output and reasoning.

Privacy (MUNSHI_PRIVACY_LOG_CONTENT):
  none      numbers, ids and structure only. No text of any kind.
  redacted  text is stored with phone numbers, ID numbers, emails, card numbers and secrets masked. Raw text is never kept.
  full      the same redacted text, PLUS the raw text encrypted (AES-256-GCM, per-month data key wrapped by the key service, bound to
            the row it belongs to). The raw text is readable only through ContentVault.open, which the portal calls for an admin who
            gave a reason (audited). If no key service is available, full silently becomes redacted: raw text is never stored in clear.

Memory items themselves (the working memory the assistant retrieves from) stay readable in their own tables because retrieval needs
them; they are protected by database access control and disk encryption, not by this module.
"""

from __future__ import annotations

import json
import logging
import time

from .kms import DataKey, KmsError, decrypt_field, encrypt_field
from .logsafe import scrub_secrets

log = logging.getLogger("munshi.observability")

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_content_keys (month TEXT PRIMARY KEY, wrapped BLOB NOT NULL, kms_key_id TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS ai_context_snapshots (
    request_id TEXT PRIMARY KEY, created_at REAL NOT NULL, budget_tokens INTEGER, used_tokens INTEGER, build_ms INTEGER, sections TEXT,
    text_red TEXT, text_ct BLOB, key_month TEXT);
CREATE TABLE IF NOT EXISTS ai_context_items (
    request_id TEXT NOT NULL, position INTEGER NOT NULL, layer TEXT NOT NULL, item_id TEXT, item_version INTEGER, tokens INTEGER,
    text_red TEXT, text_ct BLOB, key_month TEXT, PRIMARY KEY (request_id, position));
CREATE TABLE IF NOT EXISTS ai_prompt_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL, position INTEGER NOT NULL, created_at REAL NOT NULL, component TEXT, provider TEXT, model TEXT,
    params TEXT, schema_name TEXT, messages_red TEXT, messages_ct BLOB, response_red TEXT, response_ct BLOB, key_month TEXT);
CREATE INDEX IF NOT EXISTS ai_prompt_snapshots_request ON ai_prompt_snapshots(request_id);
CREATE TABLE IF NOT EXISTS ai_tool_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL, position INTEGER NOT NULL, created_at REAL NOT NULL, kind TEXT, dataset TEXT, spec_red TEXT,
    row_count INTEGER, truncated INTEGER, elapsed_ms INTEGER, status TEXT, error TEXT, result_red TEXT, result_ct BLOB, key_month TEXT);
CREATE INDEX IF NOT EXISTS ai_tool_calls_request ON ai_tool_calls(request_id);
CREATE TABLE IF NOT EXISTS ai_memory_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT, position INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, tenant_id TEXT, user_id TEXT, layer TEXT, op TEXT,
    item_id TEXT, key TEXT, version_before INTEGER, version_after INTEGER, before_red TEXT, after_red TEXT, before_ct BLOB, after_ct BLOB, actor TEXT, reason TEXT,
    confidence REAL, key_month TEXT);
CREATE INDEX IF NOT EXISTS ai_memory_events_request ON ai_memory_events(request_id);
CREATE INDEX IF NOT EXISTS ai_memory_events_item ON ai_memory_events(item_id);
CREATE TABLE IF NOT EXISTS ai_stage_timings (request_id TEXT NOT NULL, stage TEXT NOT NULL, duration_ms INTEGER, PRIMARY KEY (request_id, stage));
"""

NEW_COLUMNS = {
    "ai_calls": {"cached_tokens": "INTEGER DEFAULT 0", "reasoning_tokens": "INTEGER DEFAULT 0"},
    "ai_requests": {"cached_tokens": "INTEGER DEFAULT 0", "reasoning_tokens": "INTEGER DEFAULT 0", "key_month": "TEXT", "query_ct": "BLOB",
                    "transcript_ct": "BLOB", "interpretation_ct": "BLOB", "output_ct": "BLOB",
                    "shop_id": "TEXT", "user_label": "TEXT"},     # set on requests a shop computer reported (agentproxy.requests_report)
}
MAX_STORED_TEXT = 20_000          # one prompt or result; bigger is cut so a runaway prompt cannot fill the database
MAX_RESULT_ROWS = 50              # tool results keep at most this many rows


def month_of(when: float | None = None) -> str:
    return time.strftime("%Y-%m", time.gmtime(time.time() if when is None else when))


class ContentVault:
    """Encrypts raw content for the observability tables. Holds data keys in memory for the month they serve."""

    def __init__(self, store, kms, key_id: str = "munshi/ai-content"):
        self.store, self.kms, self.key_id = store, kms, key_id
        self._keys: dict[str, bytes] = {}
        store.extend(SCHEMA)

    def _key(self, month: str, create: bool) -> bytes | None:
        if month in self._keys:
            return self._keys[month]
        row = self.store._one("SELECT wrapped, kms_key_id FROM ai_content_keys WHERE month = ?", (month,))
        if row:
            self._keys[month] = self.kms.decrypt_data_key(bytes(row["wrapped"]), row["kms_key_id"])
        elif create:
            data_key: DataKey = self.kms.generate_data_key(self.key_id)
            with self.store._tx() as c:
                c.execute("INSERT OR IGNORE INTO ai_content_keys (month, wrapped, kms_key_id, created_at) VALUES (?,?,?,?)", (month, data_key.wrapped, data_key.key_id, time.time()))
            row = self.store._one("SELECT wrapped, kms_key_id FROM ai_content_keys WHERE month = ?", (month,))
            self._keys[month] = data_key.plaintext if bytes(row["wrapped"]) == data_key.wrapped else self.kms.decrypt_data_key(bytes(row["wrapped"]), row["kms_key_id"])
        else:
            return None
        return self._keys[month]

    def seal(self, text: str, aad: str, month: str) -> bytes | None:
        """Ciphertext, or None when encryption is not possible right now (the caller then stores nothing raw)."""
        try:
            return encrypt_field(self._key(month, True), text.encode("utf-8"), aad.encode())
        except (KmsError, Exception) as exc:  # noqa: BLE001 - never let logging break a request, never fall back to clear text
            log.warning("could not encrypt request content (%s); storing the redacted form only", type(exc).__name__)
            return None

    def open(self, blob, aad: str, month: str) -> str | None:
        if blob is None or month is None:
            return None
        key = self._key(month, False)
        if key is None:
            return None
        return decrypt_field(key, bytes(blob), aad.encode()).decode("utf-8")


def _cut(text: str) -> str:
    return text if len(text) <= MAX_STORED_TEXT else text[:MAX_STORED_TEXT] + "…[cut]"


class Recorder:
    """Writes one request's observability rows. Created by Telemetry, which owns the privacy mode and the vault."""

    def __init__(self, store, mode: str, vault: ContentVault | None, redact):
        self.store, self.mode, self.vault, self.redact = store, mode, vault, redact

    def text(self, value, aad: str, month: str) -> tuple[str | None, bytes | None]:
        """(redacted text for the clear column, ciphertext of the raw text or None) under the current privacy mode."""
        if self.mode == "none" or value is None:
            return None, None
        raw = _cut(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str))
        redacted = self.redact(raw)
        if self.mode == "full" and self.vault is not None:
            return redacted, self.vault.seal(scrub_secrets(raw), aad, month)
        return redacted, None

    def persist(self, request_id: str, trace, *, tenant_id: str | None, user_id: str | None, background: bool = False) -> None:
        month, now = month_of(), time.time()
        with self.store._tx() as c:
            base = lambda table: (c.execute(f"SELECT COALESCE(MAX(position) + 1, 0) AS n FROM {table} WHERE request_id = ?", (request_id,)).fetchone()["n"])
            if trace.context and not background:
                ctx = trace.context
                text_red, text_ct = self.text(ctx.get("text"), f"{request_id}|context", month)
                c.execute("INSERT OR REPLACE INTO ai_context_snapshots (request_id, created_at, budget_tokens, used_tokens, build_ms, sections, text_red, text_ct, key_month) VALUES (?,?,?,?,?,?,?,?,?)",
                          (request_id, now, ctx.get("budget"), ctx.get("tokens"), ctx.get("elapsed_ms"), json.dumps(ctx.get("sections") or {}), text_red, text_ct, month))
                for i, entry in enumerate(ctx.get("entries") or []):
                    red, ct = self.text(entry.get("text"), f"{request_id}|context-item|{i}", month)
                    c.execute("INSERT OR REPLACE INTO ai_context_items (request_id, position, layer, item_id, item_version, tokens, text_red, text_ct, key_month) VALUES (?,?,?,?,?,?,?,?,?)",
                              (request_id, i, entry.get("layer"), entry.get("item_id"), entry.get("item_version"), entry.get("tokens"), red, ct, month))
            start = base("ai_prompt_snapshots")
            for i, p in enumerate(trace.prompts):
                position = start + i
                payload = {"system": p.get("system"), "messages": p.get("messages")}
                messages_red, messages_ct = self.text(payload, f"{request_id}|prompt|{position}|messages", month)
                response_red, response_ct = self.text(p.get("response"), f"{request_id}|prompt|{position}|response", month)
                c.execute("INSERT INTO ai_prompt_snapshots (request_id, position, created_at, component, provider, model, params, schema_name, messages_red, messages_ct, response_red, response_ct, key_month) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (request_id, position, now, p.get("component"), p.get("provider"), p.get("model"), json.dumps(p.get("params") or {}), p.get("schema"), messages_red, messages_ct, response_red, response_ct, month))
            start = base("ai_tool_calls")
            for i, t in enumerate(trace.tool_calls):
                position = start + i
                spec_red = self.redact(json.dumps(t.get("spec"), ensure_ascii=False)) if t.get("spec") and self.mode != "none" else None
                result = t.get("result")
                if isinstance(result, dict) and isinstance(result.get("rows"), list):
                    result = {**result, "rows": result["rows"][:MAX_RESULT_ROWS]}
                result_red, result_ct = self.text(result, f"{request_id}|tool|{position}|result", month)
                c.execute("INSERT INTO ai_tool_calls (request_id, position, created_at, kind, dataset, spec_red, row_count, truncated, elapsed_ms, status, error, result_red, result_ct, key_month) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (request_id, position, now, t.get("kind"), t.get("dataset"), spec_red, t.get("row_count"), int(bool(t.get("truncated"))), t.get("elapsed_ms"), t.get("status"),
                           scrub_secrets(str(t.get("error") or ""))[:300] or None, result_red, result_ct, month))
            start = base("ai_memory_events")
            for i, e in enumerate(trace.memory_events):
                position = start + i
                before_red, before_ct = self.text(e.get("before"), f"{request_id}|memory|{position}|before", month)
                after_red, after_ct = self.text(e.get("after"), f"{request_id}|memory|{position}|after", month)
                c.execute("INSERT INTO ai_memory_events (request_id, position, created_at, tenant_id, user_id, layer, op, item_id, key, version_before, version_after, before_red, after_red, before_ct, after_ct, actor, reason, confidence, key_month) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (request_id, position, e.get("at", now), tenant_id, user_id, e.get("layer"), e.get("op"), e.get("item_id"), e.get("key"), e.get("version_before"), e.get("version_after"),
                           before_red, after_red, before_ct, after_ct, e.get("actor"), self.redact(e.get("reason") or "")[:200] if self.mode != "none" else None, e.get("confidence"), month))
            if not background:
                for stage, ms in trace.timings.items():
                    c.execute("INSERT OR REPLACE INTO ai_stage_timings (request_id, stage, duration_ms) VALUES (?,?,?)", (request_id, stage, ms))

    # ------------------------------------------------------------------ reading
    def load(self, request_id: str, *, reveal: bool = False) -> dict:
        """The whole record of one request. With reveal=True raw text is decrypted where it was kept (callers must be authorised and
        must write the audit entry BEFORE calling this); otherwise only the redacted text is returned."""
        def pick(row: dict, column: str, aad: str) -> str | None:
            if reveal and row.get(f"{column}_ct") is not None and self.vault is not None:
                try:
                    return self.vault.open(row[f"{column}_ct"], aad, row["key_month"])
                except Exception:  # noqa: BLE001 - a key that is gone or damaged leaves the redacted text
                    log.warning("could not decrypt content of %s", request_id)
            return row.get(f"{column}_red")

        s = self.store
        context = s._one("SELECT * FROM ai_context_snapshots WHERE request_id = ?", (request_id,))
        items = s._all("SELECT * FROM ai_context_items WHERE request_id = ? ORDER BY position", (request_id,))
        prompts = s._all("SELECT * FROM ai_prompt_snapshots WHERE request_id = ? ORDER BY position", (request_id,))
        tools = s._all("SELECT * FROM ai_tool_calls WHERE request_id = ? ORDER BY position", (request_id,))
        events = s._all("SELECT * FROM ai_memory_events WHERE request_id = ? ORDER BY position", (request_id,))
        timings = s._all("SELECT stage, duration_ms FROM ai_stage_timings WHERE request_id = ? ORDER BY duration_ms DESC", (request_id,))
        return {
            "context": None if context is None else {
                "budget_tokens": context["budget_tokens"], "used_tokens": context["used_tokens"], "build_ms": context["build_ms"], "sections": json.loads(context["sections"] or "{}"),
                "text": pick(context, "text", f"{request_id}|context"),
                "by_layer": _by_layer([{"layer": i["layer"], "item_id": i["item_id"], "item_version": i["item_version"], "tokens": i["tokens"],
                                         "text": pick(i, "text", f"{request_id}|context-item|{i['position']}")} for i in items])},
            "prompts": [{"position": p["position"], "component": p["component"], "provider": p["provider"], "model": p["model"], "params": json.loads(p["params"] or "{}"), "schema": p["schema_name"],
                         "messages": pick(p, "messages", f"{request_id}|prompt|{p['position']}|messages"), "response": pick(p, "response", f"{request_id}|prompt|{p['position']}|response")} for p in prompts],
            "tool_calls": [{"position": t["position"], "kind": t["kind"], "dataset": t["dataset"], "spec": t["spec_red"], "row_count": t["row_count"], "truncated": bool(t["truncated"]),
                            "elapsed_ms": t["elapsed_ms"], "status": t["status"], "error": t["error"], "result": pick(t, "result", f"{request_id}|tool|{t['position']}|result")} for t in tools],
            "memory_events": [{"position": e["position"], "at": e["created_at"], "layer": e["layer"], "op": e["op"], "item_id": e["item_id"], "key": e["key"], "version_before": e["version_before"],
                               "version_after": e["version_after"], "before": pick(e, "before", f"{request_id}|memory|{e['position']}|before"), "after": pick(e, "after", f"{request_id}|memory|{e['position']}|after"),
                               "actor": e["actor"], "reason": e["reason"], "confidence": e["confidence"]} for e in events],
            "timings": timings,
        }


def _by_layer(entries: list[dict]) -> dict:
    out: dict[str, list] = {}
    for e in entries:
        out.setdefault(e["layer"], []).append({k: e[k] for k in ("item_id", "item_version", "tokens", "text")})
    return out


def ensure_columns(store) -> None:
    """Make sure the columns added after a database was first created are there.

    On SQLite and PostgreSQL the store adds them, because CREATE TABLE IF NOT EXISTS cannot. On Oracle the
    application user has no DDL rights, so the store checks instead and warns (see LogStore). Either way this must
    never be the reason a server refuses to start: a store that cannot do either says so and the server goes on."""
    checker = getattr(store, "add_columns_if_missing", None)
    if checker is None:
        log.warning("%s cannot check for late-added columns; the observability tables are assumed to be current",
                    type(store).__name__)
        return
    for table, columns in NEW_COLUMNS.items():
        try:
            checker(table, columns)
        except Exception:  # noqa: BLE001 - reported, never raised: this runs during start-up
            log.warning("could not check the columns of %s", table, exc_info=True)
