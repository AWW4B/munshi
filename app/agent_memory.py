"""What the assistant remembers between requests. All of it stays in the shop's own database.

- working memory:    the unfinished request and the person just talked about (agent_tools, in RAM, 5 minutes)
- procedural memory: how a question was answered (its query), so asking again costs no model call (here)
- episodic memory:   what each person asked and how it was handled, for follow-ups such as "aur kal?" (here)
- semantic memory:   what the app and the records mean: app_map.py, roman_text.py and pos-ai's schema and glossary
"""
import hashlib
import json
import re
import time

PLANS_PER_SHOP = 200
TURNS_PER_PERSON = 100
PLAN_DAYS = 30
FOLLOW_SECONDS = 600
_FOLLOW = re.compile(r"^(and|aur|what about|or what about|اور)\b", re.I)
# a query that names a date answers only on the day it was written
_DATED = re.compile(r"'\d{4}")


def normal(question: str) -> str:
    return " ".join(re.sub(r"[?؟!.,۔]+", " ", question.lower()).split())


def plan_key(question: str, *scope) -> str:
    return hashlib.sha256("|".join((normal(question), *map(str, scope))).encode()).hexdigest()


def recall(conn, business_id: int, key: str, today: str):
    row = conn.execute("SELECT id, value, at FROM agent_memory WHERE business_id=? AND kind='plan' AND key=?",
                       (business_id, key)).fetchone()
    if not row or row["at"] < time.time() - PLAN_DAYS * 86400:
        return None
    plan = json.loads(row["value"])
    return None if plan.get("day") and plan["day"] != today else plan


def learn(conn, business_id: int, key: str, plan: dict, today: str) -> None:
    value = {**plan, "day": today if _DATED.search(plan["sql"]) else None}
    _put(conn, business_id, 0, "plan", key, json.dumps(value, ensure_ascii=False), PLANS_PER_SHOP)


def forget(conn, business_id: int, key: str) -> None:
    conn.execute("DELETE FROM agent_memory WHERE business_id=? AND kind='plan' AND key=?", (business_id, key))
    conn.commit()


def remember_turn(conn, business_id: int, user_id: int, question: str, tool: str) -> None:
    _put(conn, business_id, user_id, "turn", tool, question[:500], TURNS_PER_PERSON)


def with_context(conn, business_id: int, user_id: int, question: str) -> str:
    """A short follow-up carries the data question it continues; anything else is unchanged."""
    if len(question.split()) > 6 or not _FOLLOW.match(question.strip()):
        return question
    row = conn.execute("SELECT value, at FROM agent_memory WHERE business_id=? AND user_id=? AND kind='turn' "
                       "AND key='query' ORDER BY id DESC LIMIT 1", (business_id, user_id)).fetchone()
    if not row or row["at"] < time.time() - FOLLOW_SECONDS:
        return question
    # only the original question is carried, so a chain of follow-ups cannot grow without end
    return f"{row['value'].split(' Follow-up: ')[0]} Follow-up: {question}"


def _put(conn, business_id, user_id, kind, key, value, keep) -> None:
    """One short transaction: replace or add, then drop the oldest beyond the limit."""
    if kind == "plan":
        conn.execute("DELETE FROM agent_memory WHERE business_id=? AND kind='plan' AND key=?", (business_id, key))
    conn.execute("INSERT INTO agent_memory(business_id, user_id, kind, key, value, at) VALUES(?,?,?,?,?,?)",
                 (business_id, user_id, kind, key, value, time.time()))
    conn.execute("DELETE FROM agent_memory WHERE business_id=? AND user_id=? AND kind=? AND id NOT IN ("
                 "SELECT id FROM agent_memory WHERE business_id=? AND user_id=? AND kind=? ORDER BY id DESC LIMIT ?)",
                 (business_id, user_id, kind, business_id, user_id, kind, keep))
    conn.commit()
