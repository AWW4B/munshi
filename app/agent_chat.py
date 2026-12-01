"""One chat per person, kept for good on the shop computer, and what the model is told of it.

- Every message is stored as it happens (`chat_messages`). A person never starts or picks a chat.
- At CHAT_LIMIT messages the chat is compressed: its older messages become one gzip log (`chat_archive`), the last
  CARRY_OVER stay as the start of a new chat, and the person sees one unbroken conversation.
- What the model is told is small: a rolling summary of everything older, then the last WINDOW messages as they were
  said. The summary is refreshed in the background (never while the person waits) once FOLD_AT older messages have
  piled up, and at every rotation.
"""
import gzip
import json
import time

CHAT_LIMIT = 200
CARRY_OVER = 20
WINDOW = 20           # messages told to the model word for word
FOLD_AT = 30          # older messages that trigger a new summary
SUMMARY_CHARS = 1800
TEXT_CHARS = 2000
CONTEXT_LINE = 300
ROLES = ("user", "ai", "err")


def _chat(conn, business: int, user_id: int) -> int:
    row = conn.execute("SELECT id FROM chats WHERE business_id=? AND user_id=? ORDER BY id DESC LIMIT 1",
                       (business, user_id)).fetchone()
    if row:
        return row["id"]
    return conn.execute("INSERT INTO chats(business_id, user_id, started_at) VALUES(?,?,?)",
                        (business, user_id, time.time())).lastrowid


def add(conn, business: int, user_id: int, role: str, text: str, tool: str = "") -> int | None:
    """Keep one message. Returns the number of messages ready to be summarised (0 when nothing is due)."""
    text = str(text or "").strip()[:TEXT_CHARS]
    if role not in ROLES or not text:
        return None
    chat = _chat(conn, business, user_id)
    conn.execute("INSERT INTO chat_messages(business_id, user_id, chat_id, role, text, tool, at) VALUES(?,?,?,?,?,?,?)",
                 (business, user_id, chat, role, text, tool, time.time()))
    count = conn.execute("SELECT COUNT(*) c FROM chat_messages WHERE chat_id=?", (chat,)).fetchone()["c"]
    if count >= CHAT_LIMIT:
        rotate(conn, business, user_id, chat)
    conn.commit()
    return due(conn, business, user_id)


def rotate(conn, business: int, user_id: int, chat: int) -> None:
    """Compress the older part of a full chat into a log and start the next chat with the last few messages."""
    rows = conn.execute("SELECT id, role, text, tool, at FROM chat_messages WHERE chat_id=? ORDER BY id",
                        (chat,)).fetchall()
    head = [dict(r) for r in rows[:-CARRY_OVER]]
    if not head:
        return
    new = conn.execute("INSERT INTO chats(business_id, user_id, started_at) VALUES(?,?,?)",
                       (business, user_id, time.time())).lastrowid
    conn.execute("INSERT INTO chat_archive(business_id, user_id, chat_id, first_id, last_id, messages, started_at, ended_at, log) "
                 "VALUES(?,?,?,?,?,?,?,?,?)",
                 (business, user_id, chat, head[0]["id"], head[-1]["id"], len(head), head[0]["at"], head[-1]["at"],
                  gzip.compress(json.dumps(head, ensure_ascii=False).encode("utf-8"))))
    conn.execute("DELETE FROM chat_messages WHERE chat_id=? AND id<=?", (chat, head[-1]["id"]))
    conn.execute("UPDATE chat_messages SET chat_id=? WHERE chat_id=?", (new, chat))


def _memory(conn, business: int, user_id: int) -> dict:
    row = conn.execute("SELECT upto, summary FROM chat_memory WHERE business_id=? AND user_id=?",
                       (business, user_id)).fetchone()
    return {"upto": row["upto"], "summary": row["summary"]} if row else {"upto": 0, "summary": ""}


def _boundary(conn, business: int, user_id: int) -> int:
    """The id just before the messages that are told word for word."""
    row = conn.execute("SELECT id FROM chat_messages WHERE business_id=? AND user_id=? ORDER BY id DESC LIMIT 1 OFFSET ?",
                       (business, user_id, WINDOW)).fetchone()
    return row["id"] if row else 0


def _between(conn, business: int, user_id: int, low: int, high: int) -> list:
    """Messages with low < id <= high, from the live table and from the compressed logs."""
    found = []
    for log in conn.execute("SELECT log FROM chat_archive WHERE business_id=? AND user_id=? AND last_id>? AND first_id<=? ORDER BY id",
                            (business, user_id, low, high)):
        found += [m for m in json.loads(gzip.decompress(log["log"]).decode("utf-8")) if low < m["id"] <= high]
    found += [dict(r) for r in conn.execute(
        "SELECT id, role, text, tool, at FROM chat_messages WHERE business_id=? AND user_id=? AND id>? AND id<=? ORDER BY id",
        (business, user_id, low, high))]
    return sorted(found, key=lambda m: m["id"])


def due(conn, business: int, user_id: int) -> int:
    """How many older messages are waiting for a summary, when that is enough to write one."""
    low, high = _memory(conn, business, user_id)["upto"], _boundary(conn, business, user_id)
    if high <= low:
        return 0
    waiting = conn.execute("SELECT COUNT(*) c FROM chat_messages WHERE business_id=? AND user_id=? AND id>? AND id<=?",
                           (business, user_id, low, high)).fetchone()["c"]
    archived = conn.execute("SELECT COALESCE(SUM(messages),0) c FROM chat_archive WHERE business_id=? AND user_id=? AND last_id>?",
                            (business, user_id, low)).fetchone()["c"]
    return waiting + archived if waiting + archived >= FOLD_AT else 0


def fold(conn, business: int, user_id: int, write) -> bool:
    """Bring the rolling summary up to date. ``write(old_summary, messages)`` returns the new text."""
    memory, high = _memory(conn, business, user_id), _boundary(conn, business, user_id)
    messages = _between(conn, business, user_id, memory["upto"], high)
    if not messages:
        return False
    text = (write(memory["summary"], messages) or "").strip()[:SUMMARY_CHARS]
    if not text:
        return False
    conn.execute("INSERT INTO chat_memory(business_id, user_id, upto, summary) VALUES(?,?,?,?) "
                 "ON CONFLICT(business_id, user_id) DO UPDATE SET upto=excluded.upto, summary=excluded.summary",
                 (business, user_id, high, text))
    conn.commit()
    return True


def rules_summary(old: str, messages: list) -> str:
    """The free summary, built on this computer with no model: what was asked and what was done."""
    asked, done = [], []
    for m in messages:
        line = " ".join(m["text"].split())
        if m["role"] == "user":
            asked.append(line[:90])
        elif m["role"] == "ai" and m.get("tool") in ("operate", "confirmed"):
            done.append(line[:110])
    parts = [old.strip()] if old.strip() else []
    if asked:
        parts.append("Asked: " + "; ".join(dict.fromkeys(asked[-10:])))
    if done:
        parts.append("Done: " + "; ".join(dict.fromkeys(done[-6:])))
    return "\n".join(parts)[-SUMMARY_CHARS:]


def context(conn, business: int, user_id: int) -> str:
    """What the model is told of the conversation: the summary of the older part, then the recent words."""
    memory = _memory(conn, business, user_id)
    recent = conn.execute("SELECT role, text FROM chat_messages WHERE business_id=? AND user_id=? ORDER BY id DESC LIMIT ?",
                          (business, user_id, WINDOW)).fetchall()[::-1]
    lines = [f"{'Shopkeeper' if r['role'] == 'user' else 'Assistant'}: {' '.join(r['text'].split())[:CONTEXT_LINE]}" for r in recent]
    out = []
    if memory["summary"]:
        out.append("Earlier (summary): " + memory["summary"])
    if lines:
        out.append("Recent messages:\n" + "\n".join(lines))
    return "\n".join(out)


def history(conn, business: int, user_id: int, before: int = 0, limit: int = 40) -> dict:
    """The conversation as the person sees it, newest last; ``before`` pages back, through the logs too."""
    limit = max(1, min(limit, 100))
    where, params = "business_id=? AND user_id=?", [business, user_id]
    if before:
        where += " AND id<?"
        params.append(before)
    found = [dict(r) for r in conn.execute(
        f"SELECT id, role, text, tool, at FROM chat_messages WHERE {where} ORDER BY id DESC LIMIT ?", (*params, limit + 1))]
    if len(found) <= limit:  # the live table is used up: continue in the compressed logs, newest first
        low = found[-1]["id"] if found else (before or 1 << 62)
        for log in conn.execute("SELECT log FROM chat_archive WHERE business_id=? AND user_id=? AND first_id<? ORDER BY id DESC",
                                (business, user_id, low)):
            older = [m for m in json.loads(gzip.decompress(log["log"]).decode("utf-8")) if m["id"] < low]
            found += sorted(older, key=lambda m: m["id"], reverse=True)
            if len(found) > limit:
                break
    more = len(found) > limit
    return {"messages": [{"id": m["id"], "role": m["role"], "text": m["text"], "tool": m.get("tool", "")}
                         for m in found[:limit][::-1]], "more": more}
