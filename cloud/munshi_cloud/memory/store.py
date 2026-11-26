"""Persistence for the memory layers. Each layer has its own storage, lifetime and deletion rule.

  Semantic    memory_items(layer='semantic')    durable facts and preferences ("prefers answers in Pashto");
                                                no expiry, versioned, purged after long disuse.
  Episodic    memory_items(layer='episodic')    notable past events ("asked about Bilal's dues on 3 Nov");
                                                expire after MUNSHI_MEMORY_EPISODIC_TTL_DAYS.
  Procedural  memory_items(layer='procedural')  learned routines ("on Saturdays wants the week's sales first");
                                                no expiry, versioned.
  Thread      threads + thread_messages         one conversation: messages, the compacted summary (versioned)
                                                and its state. Messages are flagged compacted, never deleted silently.
  Session     session_memory                    per login session (current shop, language, recent topics);
                                                expires after MUNSHI_MEMORY_SESSION_TTL_HOURS.
  Working     threads.state_json['working']     scratch state for the task in progress (a pending confirmation);
                                                expires after MUNSHI_MEMORY_WORKING_TTL_MINUTES.

Every change to a durable memory is versioned in memory_versions, so a bad update can be inspected and rolled back.
"""

from __future__ import annotations

import json
import re
import time
import uuid

from ..llm import current_trace

SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_items (
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL,
    layer TEXT NOT NULL CHECK (layer IN ('semantic','episodic','procedural')),
    key TEXT NOT NULL, content TEXT NOT NULL, priority REAL NOT NULL DEFAULT 0.5, confidence REAL NOT NULL DEFAULT 0.5,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','pending','superseded','deleted','rejected')),
    version INTEGER NOT NULL DEFAULT 1, source TEXT NOT NULL, source_ref TEXT, language TEXT,
    created_at REAL NOT NULL, updated_at REAL NOT NULL, expires_at REAL, last_used_at REAL, use_count INTEGER NOT NULL DEFAULT 0,
    helpful INTEGER NOT NULL DEFAULT 0, unhelpful INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS memory_items_user ON memory_items(user_id, status, layer);
CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(content, key, item_id UNINDEXED, user_id UNINDEXED, tokenize='unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS memory_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, item_id TEXT NOT NULL, version INTEGER NOT NULL, content TEXT NOT NULL,
    status TEXT NOT NULL, changed_by TEXT NOT NULL, reason TEXT, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS threads (
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, title TEXT, language TEXT,
    summary_json TEXT, summary_version INTEGER NOT NULL DEFAULT 0, state_json TEXT NOT NULL DEFAULT '{}',
    turns INTEGER NOT NULL DEFAULT 0, turns_since_manager INTEGER NOT NULL DEFAULT 0,
    compaction_failed_at REAL, status TEXT NOT NULL DEFAULT 'open', created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS threads_user ON threads(user_id, updated_at);
CREATE TABLE IF NOT EXISTS thread_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id TEXT NOT NULL REFERENCES threads(id), role TEXT NOT NULL,
    content TEXT NOT NULL, language TEXT, tokens INTEGER NOT NULL DEFAULT 0, meta_json TEXT, request_id TEXT,
    compacted INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS thread_messages_thread ON thread_messages(thread_id, compacted, id);
CREATE TABLE IF NOT EXISTS thread_summaries (
    thread_id TEXT NOT NULL, version INTEGER NOT NULL, summary_json TEXT NOT NULL, created_at REAL NOT NULL, run_id TEXT,
    PRIMARY KEY (thread_id, version));
CREATE TABLE IF NOT EXISTS session_memory (
    session_ref TEXT PRIMARY KEY, user_id TEXT NOT NULL, data_json TEXT NOT NULL, updated_at REAL NOT NULL, expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS memory_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, thread_id TEXT, request_id TEXT, kind TEXT NOT NULL,
    detail TEXT, processed INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS compaction_runs (
    id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, started_at REAL NOT NULL, finished_at REAL, status TEXT NOT NULL,
    trigger_tokens INTEGER, threshold_tokens INTEGER, tokens_before INTEGER, tokens_after INTEGER, messages_compacted INTEGER,
    input_tokens INTEGER, output_tokens INTEGER, duration_ms INTEGER, quality_json TEXT, error TEXT);
CREATE INDEX IF NOT EXISTS compaction_runs_time ON compaction_runs(started_at);
"""

LAYERS = ("semantic", "episodic", "procedural")
_TOKEN = re.compile(r"[\w؀-ۿ]+", re.UNICODE)
_STOP = {"the", "a", "an", "is", "are", "of", "to", "and", "in", "on", "for", "my", "me", "i", "ka", "ki", "ke", "hai", "hain", "se", "ko", "ne", "mein"}


def tokens(text: str) -> set[str]:
    return {t for t in (w.lower() for w in _TOKEN.findall(text or "")) if t not in _STOP and len(t) > 1}


def similarity(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _reindex(c, item: dict) -> None:
    """One row per searchable item. Only active and pending items are indexed; everything else drops out immediately."""
    c.execute("DELETE FROM memory_fts WHERE item_id = ?", (item["id"],))
    if item["status"] in ("active", "pending"):
        c.execute("INSERT INTO memory_fts (content, key, item_id, user_id) VALUES (?,?,?,?)", (item["content"], item["key"], item["id"], item["user_id"]))


def _fts_query(text: str) -> str:
    """Tokens OR-joined, each quoted so user text can never be read as FTS syntax."""
    words = sorted(tokens(text))[:24]
    return " OR ".join('"' + w.replace('"', "") + '"' for w in words)


def _emit(**event) -> None:
    """Tell the request being served (if any) what memory just changed, for the observability record. Never raises."""
    trace = current_trace.get()
    if trace is not None:
        trace.memory_events.append({"at": time.time(), **event})


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


class MemoryStore:
    def __init__(self, store):
        self.db = store
        store.extend(SCHEMA)
        # The search index is an SQLite (or PostgreSQL) table; the shared Oracle server has none and keeps no owner memories to search.
        self.fts = getattr(store, "dialect", "sqlite") != "oracle"

    # ---------- Durable items (semantic, episodic, procedural) ----------
    def add_item(self, *, tenant_id, user_id, layer, key, content, priority=0.5, confidence=0.5, status="active", source="manager",
                 source_ref=None, language=None, ttl_days=None, changed_by="manager", reason="") -> dict:
        if layer not in LAYERS:
            raise ValueError(f"Unknown memory layer {layer}")
        now = time.time()
        item = {"id": _id("mem"), "tenant_id": tenant_id, "user_id": user_id, "layer": layer, "key": key[:80], "content": content[:500],
                "priority": _clamp(priority), "confidence": _clamp(confidence), "status": status, "version": 1, "source": source,
                "source_ref": source_ref, "language": language, "created_at": now, "updated_at": now,
                "expires_at": now + ttl_days * 86400 if ttl_days else None}
        cols = list(item)
        with self.db._tx() as c:
            c.execute(f"INSERT INTO memory_items ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [item[k] for k in cols])
            c.execute("INSERT INTO memory_versions (item_id, version, content, status, changed_by, reason, created_at) VALUES (?,?,?,?,?,?,?)",
                      (item["id"], 1, item["content"], status, changed_by, reason[:200], now))
            if self.fts:
                _reindex(c, item)
        _emit(op="create" if status == "active" else "pending", layer=layer, item_id=item["id"], key=item["key"], version_before=None, version_after=1,
              before=None, after=item["content"], actor=changed_by, reason=reason, confidence=item["confidence"])
        return item

    def update_item(self, item_id: str, *, content=None, priority=None, confidence=None, status=None, changed_by="manager", reason="") -> dict | None:
        item = self.get_item(item_id)
        if item is None:
            return None
        changes = {k: v for k, v in {"content": content and content[:500], "priority": priority, "confidence": confidence, "status": status}.items() if v is not None}
        if not changes:
            return item
        changes["version"] = item["version"] + 1
        changes["updated_at"] = time.time()
        with self.db._tx() as c:
            c.execute(f"UPDATE memory_items SET {', '.join(f'{k} = ?' for k in changes)} WHERE id = ?", [*changes.values(), item_id])
            c.execute("INSERT INTO memory_versions (item_id, version, content, status, changed_by, reason, created_at) VALUES (?,?,?,?,?,?,?)",
                      (item_id, changes["version"], changes.get("content", item["content"]), changes.get("status", item["status"]), changed_by, reason[:200], changes["updated_at"]))
            if self.fts:
                _reindex(c, {**item, **changes})
        new_status = changes.get("status", item["status"])
        _emit(op={"superseded": "supersede", "deleted": "delete", "rejected": "reject"}.get(new_status, "update"), layer=item["layer"], item_id=item_id, key=item["key"],
              version_before=item["version"], version_after=changes["version"], before=item["content"], after=changes.get("content", item["content"]), actor=changed_by,
              reason=reason, confidence=changes.get("confidence", item["confidence"]))
        return self.get_item(item_id)

    def get_item(self, item_id: str) -> dict | None:
        return self.db._one("SELECT * FROM memory_items WHERE id = ?", (item_id,))

    def items(self, user_id: str, statuses=("active",), layers=LAYERS) -> list[dict]:
        now = time.time()
        q = (f"SELECT * FROM memory_items WHERE user_id = ? AND status IN ({','.join('?' * len(statuses))}) "
             f"AND layer IN ({','.join('?' * len(layers))}) AND (expires_at IS NULL OR expires_at > ?) ORDER BY priority DESC, updated_at DESC")
        return self.db._all(q, (user_id, *statuses, *layers, now))

    def search(self, user_id: str, query: str, limit: int = 40) -> dict[str, float]:
        """Relevance of this user's memories to a query, as {item_id: 0..1}. BM25 order from FTS5, so Urdu script and Roman
        text both work. Scores are rank-based (first hit 1.0) because BM25 magnitudes mean little on a corpus this small."""
        match = _fts_query(query)
        if not match or not self.fts:
            return {}
        if self.db.dialect == "postgresql":
            # to_tsquery over the 'simple' configuration (no stemming or stop words), so Urdu script and Roman text both match.
            # Every token is a \w-only word and is quoted, so user text can never be read as tsquery syntax.
            query_text = " | ".join("'" + w + "'" for w in sorted(tokens(query))[:24])
            rows = self.db._all("SELECT item_id FROM memory_fts WHERE tsv @@ to_tsquery('simple', ?) AND user_id = ? "
                                "ORDER BY ts_rank(tsv, to_tsquery('simple', ?)) DESC, item_id LIMIT ?", (query_text, user_id, query_text, limit))
        else:
            rows = self.db._all("SELECT item_id FROM memory_fts WHERE memory_fts MATCH ? AND user_id = ? ORDER BY bm25(memory_fts) LIMIT ?", (match, user_id, limit))
        return {r["item_id"]: round(1 - 0.5 * i / max(1, len(rows)), 3) for i, r in enumerate(rows)}

    def versions(self, item_id: str) -> list[dict]:
        return self.db._all("SELECT * FROM memory_versions WHERE item_id = ? ORDER BY version", (item_id,))

    def mark_used(self, item_ids: list[str]) -> None:
        if not item_ids:
            return
        with self.db._tx() as c:
            c.execute(f"UPDATE memory_items SET last_used_at = ?, use_count = use_count + 1 WHERE id IN ({','.join('?' * len(item_ids))})",
                      (time.time(), *item_ids))

    def rate(self, item_ids: list[str], helpful: bool) -> None:
        if not item_ids:
            return
        col = "helpful" if helpful else "unhelpful"
        with self.db._tx() as c:
            c.execute(f"UPDATE memory_items SET {col} = {col} + 1 WHERE id IN ({','.join('?' * len(item_ids))})", item_ids)

    def purge(self, unused_days: int) -> int:
        now = time.time()
        with self.db._tx() as c:
            n = c.execute("UPDATE memory_items SET status = 'deleted', updated_at = ? WHERE status IN ('active','pending') AND expires_at IS NOT NULL AND expires_at < ?",
                          (now, now)).rowcount
            n += c.execute("UPDATE memory_items SET status = 'deleted', updated_at = ? WHERE status = 'active' AND COALESCE(last_used_at, updated_at) < ?",
                           (now, now - unused_days * 86400)).rowcount
            # Deleted and rejected content is erased after 30 days; the version trail keeps only the fact that it existed.
            old = now - 30 * 86400
            c.execute("UPDATE memory_versions SET content = '[erased]' WHERE item_id IN (SELECT id FROM memory_items WHERE status IN ('deleted','rejected') AND updated_at < ?)", (old,))
            c.execute("DELETE FROM memory_items WHERE status IN ('deleted','rejected') AND updated_at < ?", (old,))
            if self.fts:
                c.execute("DELETE FROM memory_fts WHERE item_id NOT IN (SELECT id FROM memory_items WHERE status IN ('active','pending'))")
        return n

    def forget_user(self, user_id: str) -> None:
        """Hard delete for 'delete my data': every layer, every version, every thread."""
        with self.db._tx() as c:
            c.execute("DELETE FROM memory_versions WHERE item_id IN (SELECT id FROM memory_items WHERE user_id = ?)", (user_id,))
            if self.fts:
                c.execute("DELETE FROM memory_fts WHERE user_id = ?", (user_id,))
            c.execute("DELETE FROM memory_items WHERE user_id = ?", (user_id,))
            c.execute("DELETE FROM thread_messages WHERE thread_id IN (SELECT id FROM threads WHERE user_id = ?)", (user_id,))
            c.execute("DELETE FROM thread_summaries WHERE thread_id IN (SELECT id FROM threads WHERE user_id = ?)", (user_id,))
            c.execute("DELETE FROM threads WHERE user_id = ?", (user_id,))
            c.execute("DELETE FROM session_memory WHERE user_id = ?", (user_id,))
            c.execute("DELETE FROM memory_feedback WHERE user_id = ?", (user_id,))

    # ---------- Threads ----------
    def open_thread(self, tenant_id: str, user_id: str, thread_id: str | None = None, idle_hours: float = 12) -> dict:
        """Return the requested thread if it belongs to the user, else the user's recent open thread, else a new one."""
        if thread_id:
            t = self.db._one("SELECT * FROM threads WHERE id = ? AND user_id = ?", (thread_id, user_id))
            if t:
                return t
        recent = self.db._one("SELECT * FROM threads WHERE user_id = ? AND status = 'open' AND updated_at > ? ORDER BY updated_at DESC LIMIT 1",
                              (user_id, time.time() - idle_hours * 3600))
        if recent and not thread_id:
            return recent
        now = time.time()
        t = {"id": _id("thr"), "tenant_id": tenant_id, "user_id": user_id, "created_at": now, "updated_at": now, "state_json": "{}"}
        with self.db._tx() as c:
            c.execute("INSERT INTO threads (id, tenant_id, user_id, created_at, updated_at, state_json) VALUES (?,?,?,?,?,?)",
                      (t["id"], tenant_id, user_id, now, now, "{}"))
        return self.db._one("SELECT * FROM threads WHERE id = ?", (t["id"],))

    def get_thread(self, thread_id: str) -> dict | None:
        return self.db._one("SELECT * FROM threads WHERE id = ?", (thread_id,))

    def threads(self, user_id: str, limit: int = 20) -> list[dict]:
        return self.db._all("SELECT id, title, language, turns, status, created_at, updated_at FROM threads WHERE user_id = ? ORDER BY updated_at DESC LIMIT ?", (user_id, limit))

    def add_message(self, thread_id: str, role: str, content: str, *, language=None, tokens=0, meta=None, request_id=None) -> None:
        now = time.time()
        with self.db._tx() as c:
            c.execute("INSERT INTO thread_messages (thread_id, role, content, language, tokens, meta_json, request_id, created_at) VALUES (?,?,?,?,?,?,?,?)",
                      (thread_id, role, content, language, tokens, json.dumps(meta) if meta else None, request_id, now))
            title_sql = ", title = COALESCE(title, ?)" if role == "user" else ""
            params = [now, language] + ([content[:60]] if role == "user" else []) + [thread_id]
            c.execute(f"UPDATE threads SET updated_at = ?, language = COALESCE(?, language){title_sql}"
                      f"{', turns = turns + 1, turns_since_manager = turns_since_manager + 1' if role == 'user' else ''} WHERE id = ?", params)

    def thread_of(self, user_id: str, thread_id: str) -> dict | None:
        """The thread, only when it belongs to the user."""
        return self.db._one("SELECT * FROM threads WHERE id = ? AND user_id = ?", (thread_id, user_id))

    def delete_thread(self, user_id: str, thread_id: str) -> bool:
        """The owner removes a whole conversation: its messages, its summaries and the thread itself."""
        if not self.thread_of(user_id, thread_id):
            return False
        with self.db._tx() as c:
            c.execute("DELETE FROM thread_messages WHERE thread_id = ?", (thread_id,))
            c.execute("DELETE FROM thread_summaries WHERE thread_id = ?", (thread_id,))
            c.execute("DELETE FROM threads WHERE id = ?", (thread_id,))
        return True

    def delete_exchange(self, user_id: str, thread_id: str, message_id: int) -> bool:
        """Remove one message from a conversation. Removing a question also removes the answer right after it."""
        if not self.thread_of(user_id, thread_id):
            return False
        row = self.db._one("SELECT id, role FROM thread_messages WHERE id = ? AND thread_id = ?", (message_id, thread_id))
        if not row:
            return False
        ids = [row["id"]]
        if row["role"] == "user":
            nxt = self.db._one("SELECT id, role FROM thread_messages WHERE thread_id = ? AND id > ? ORDER BY id LIMIT 1", (thread_id, row["id"]))
            if nxt and nxt["role"] == "assistant":
                ids.append(nxt["id"])
        with self.db._tx() as c:
            for mid in ids:
                c.execute("DELETE FROM thread_messages WHERE id = ?", (mid,))
        return True

    def messages(self, thread_id: str, include_compacted: bool = False, limit: int | None = None) -> list[dict]:
        q = "SELECT * FROM thread_messages WHERE thread_id = ?" + ("" if include_compacted else " AND compacted = 0") + " ORDER BY id"
        rows = self.db._all(q, (thread_id,))
        return rows[-limit:] if limit else rows

    def live_tokens(self, thread_id: str) -> int:
        row = self.db._one("SELECT COALESCE(SUM(tokens), 0) AS n FROM thread_messages WHERE thread_id = ? AND compacted = 0", (thread_id,))
        return row["n"]

    def save_summary(self, thread_id: str, summary: dict, compacted_ids: list[int], run_id: str) -> int:
        now = time.time()
        with self.db._tx() as c:
            version = c.execute("SELECT summary_version FROM threads WHERE id = ?", (thread_id,)).fetchone()[0] + 1
            text = json.dumps(summary, ensure_ascii=False)
            c.execute("INSERT INTO thread_summaries VALUES (?,?,?,?,?)", (thread_id, version, text, now, run_id))
            c.execute("UPDATE threads SET summary_json = ?, summary_version = ?, compaction_failed_at = NULL, updated_at = ? WHERE id = ?",
                      (text, version, now, thread_id))
            if compacted_ids:
                c.execute(f"UPDATE thread_messages SET compacted = 1 WHERE id IN ({','.join('?' * len(compacted_ids))})", compacted_ids)
        return version

    def summary_history(self, thread_id: str) -> list[dict]:
        return self.db._all("SELECT version, summary_json, created_at, run_id FROM thread_summaries WHERE thread_id = ? ORDER BY version", (thread_id,))

    def mark_compaction_failed(self, thread_id: str) -> None:
        with self.db._tx() as c:
            c.execute("UPDATE threads SET compaction_failed_at = ? WHERE id = ?", (time.time(), thread_id))

    def reset_manager_counter(self, thread_id: str) -> None:
        with self.db._tx() as c:
            c.execute("UPDATE threads SET turns_since_manager = 0 WHERE id = ?", (thread_id,))

    # ---------- Working memory (inside the thread state) ----------
    def working(self, thread: dict) -> dict:
        state = json.loads(thread.get("state_json") or "{}")
        working = state.get("working") or {}
        if working.get("expires_at", 0) < time.time():
            return {}
        return working

    def set_working(self, thread_id: str, values: dict | None, ttl_minutes: int = 30) -> None:
        with self.db._tx() as c:
            row = c.execute("SELECT state_json FROM threads WHERE id = ?", (thread_id,)).fetchone()
            state = json.loads(row[0] or "{}") if row else {}
            if values is None:
                state.pop("working", None)
            else:
                state["working"] = {**values, "expires_at": time.time() + ttl_minutes * 60}
            c.execute("UPDATE threads SET state_json = ? WHERE id = ?", (json.dumps(state, ensure_ascii=False), thread_id))
        _emit(op="update" if values is not None else "expire", layer="working", item_id=thread_id, key="pending", version_before=None, version_after=None,
              before=None, after=json.dumps(values, ensure_ascii=False) if values is not None else None, actor="system", reason="", confidence=None)

    # ---------- Session memory ----------
    def session(self, session_ref: str | None, user_id: str | None = None) -> dict:
        """Session memory for one login. When user_id is given the row must belong to that user, so a reference
        belonging to someone else yields nothing."""
        if not session_ref:
            return {}
        row = self.db._one("SELECT data_json, expires_at, user_id FROM session_memory WHERE session_ref = ?", (session_ref,))
        if not row or row["expires_at"] < time.time() or (user_id is not None and row["user_id"] != user_id):
            return {}
        return json.loads(row["data_json"])

    def update_session(self, session_ref: str | None, user_id: str, patch: dict, ttl_hours: int = 12) -> dict:
        if not session_ref:
            return {}
        data = {**self.session(session_ref, user_id), **patch}
        topics = data.get("recent_topics", [])[-8:]
        data["recent_topics"] = topics
        now = time.time()
        with self.db._tx() as c:
            c.execute("INSERT OR REPLACE INTO session_memory VALUES (?,?,?,?,?)", (session_ref, user_id, json.dumps(data, ensure_ascii=False), now, now + ttl_hours * 3600))
        _emit(op="update", layer="session", item_id=session_ref, key="session", version_before=None, version_after=None, before=None,
              after=json.dumps(data, ensure_ascii=False), actor="system", reason="", confidence=None)
        return data

    # ---------- Feedback ----------
    def add_feedback(self, user_id: str, kind: str, *, thread_id=None, request_id=None, detail=None) -> None:
        with self.db._tx() as c:
            c.execute("INSERT INTO memory_feedback (user_id, thread_id, request_id, kind, detail, created_at) VALUES (?,?,?,?,?,?)",
                      (user_id, thread_id, request_id, kind, (detail or "")[:500], time.time()))

    def unprocessed_feedback(self, user_id: str) -> list[dict]:
        return self.db._all("SELECT * FROM memory_feedback WHERE user_id = ? AND processed = 0 ORDER BY id", (user_id,))

    def mark_feedback_processed(self, ids: list[int]) -> None:
        if ids:
            with self.db._tx() as c:
                c.execute(f"UPDATE memory_feedback SET processed = 1 WHERE id IN ({','.join('?' * len(ids))})", ids)

    # ---------- Compaction runs ----------
    def start_run(self, thread_id: str, trigger_tokens: int, threshold: int) -> str:
        run_id = _id("cmp")
        with self.db._tx() as c:
            c.execute("INSERT INTO compaction_runs (id, thread_id, started_at, status, trigger_tokens, threshold_tokens) VALUES (?,?,?,?,?,?)",
                      (run_id, thread_id, time.time(), "running", trigger_tokens, threshold))
        return run_id

    def finish_run(self, run_id: str, **fields) -> None:
        fields["finished_at"] = time.time()
        if isinstance(fields.get("quality_json"), dict):
            fields["quality_json"] = json.dumps(fields["quality_json"])
        with self.db._tx() as c:
            c.execute(f"UPDATE compaction_runs SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?", [*fields.values(), run_id])

    def runs(self, limit: int = 50) -> list[dict]:
        return self.db._all("SELECT * FROM compaction_runs ORDER BY started_at DESC LIMIT ?", (limit,))


def _clamp(v) -> float:
    try:
        return max(0.0, min(1.0, float(v)))
    except (TypeError, ValueError):
        return 0.5
