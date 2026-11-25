"""Platform-side AI engine for standalone pos-agent customers (AI-only SKU).

Agents are NOT POS tenants: the agent runs the NL2SQL loop locally against its
own database and calls the platform for the two LLM steps (SQL generation and
answer narration), billed against the platform's key. Every call is appended
to the shared data/ai_analytics.jsonl trail with source="agent" so the
Platform Console can audit usage — without ever receiving the agent's database
credentials or query result rows.
"""
import json
import logging
import os
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import HTTPException

from .db import DATA_DIR, connect, get_setting

logger = logging.getLogger("universapos.agentai")

ANALYTICS_PATH = DATA_DIR / "ai_analytics.jsonl"
MAX_QUESTION_CHARS = 1000
MAX_CONTEXT_CHARS = 12000
MAX_ROWS_FOR_NARRATION = 50

_io_lock = threading.Lock()

# Small per-agent throttle (in-memory; protects the platform key from abuse).
_RATE: dict = defaultdict(lambda: deque(maxlen=64))
RATE_WINDOW_S = 60.0
RATE_MAX = 20

# Fallback pricing if pos-ai is unavailable (USD per 1M tokens, in/out).
_DEFAULT_PRICE = (0.60, 2.40)


def platform_model() -> str:
    try:
        from pos_ai import config as pos_ai_config
        return os.getenv("OPENAI_MODEL") or pos_ai_config.OPENAI_MODEL
    except Exception:  # noqa: BLE001 — AI engine optional
        return os.getenv("OPENAI_MODEL", "gpt-4o-mini")


def platform_key(conn=None) -> str:
    """Resolve the platform OpenAI key: env, then pos-ai .env, then settings."""
    key = (os.getenv("OPENAI_API_KEY") or "").strip()
    if key:
        return key
    try:
        from pos_ai import config as pos_ai_config
        key = (pos_ai_config.OPENAI_API_KEY or "").strip()
        if key:
            return key
    except Exception:  # noqa: BLE001
        pass
    if conn is None:
        conn = connect()
        try:
            return (get_setting(conn, "openai_api_key", "") or "").strip()
        finally:
            conn.close()
    return (get_setting(conn, "openai_api_key", "") or "").strip()


def _cost(model: str, tokens_in: int, tokens_out: int) -> float:
    try:
        from pos_ai.observability import cost_for
        return cost_for(model, tokens_in, tokens_out)
    except Exception:  # noqa: BLE001
        pin, pout = _DEFAULT_PRICE
        return round((tokens_in * pin + tokens_out * pout) / 1_000_000, 6)


def _record(agent: dict, stage: str, model: str, question: str, sql,
            tokens_in: int, tokens_out: int, latency_ms: int,
            error: str | None = None) -> None:
    """Append one agent usage record to the shared AI audit trail."""
    record = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + "Z",
        "type": "request", "source": "agent", "stage": stage,
        "agent_id": agent.get("id"), "business_id": None,
        "username": agent.get("username"), "question": question[:200],
        "language": None, "tables": [], "sql": sql,
        "answer_chars": 0, "tokens_in": tokens_in, "tokens_out": tokens_out,
        "cost_usd": _cost(model, tokens_in, tokens_out),
        "latency_ms": latency_ms, "cached": False, "error": error,
        "model": model,
    }
    try:
        path = Path(ANALYTICS_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        with _io_lock:
            fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
    except OSError as exc:  # analytics must never break answering
        logger.warning("Could not append agent AI analytics: %s", exc)


def _bump(agent: dict, tokens_in: int, tokens_out: int, model: str) -> None:
    """Keep the agents table counters in sync with platform AI usage."""
    try:
        conn = connect()
        try:
            conn.execute(
                "UPDATE agents SET questions=questions+1, tokens=tokens+?, "
                "cost_usd=cost_usd+? WHERE id=?",
                (tokens_in + tokens_out, _cost(model, tokens_in, tokens_out),
                 agent.get("id") or 0))
            conn.commit()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 — accounting must not break answering
        pass


def _check_rate(agent: dict) -> None:
    now = time.time()
    hits = _RATE[agent["id"]]
    while hits and now - hits[0] > RATE_WINDOW_S:
        hits.popleft()
    if len(hits) >= RATE_MAX:
        raise HTTPException(429, "Too many AI requests — slow down a little.")
    hits.append(now)


def _chat(agent: dict, stage: str, messages: list, json_mode: bool,
          question: str) -> tuple[str, dict]:
    """One tracked LLM call with the platform key. Returns (content, meta)."""
    _check_rate(agent)
    key = platform_key()
    if not key:
        raise HTTPException(503, "No platform AI key is configured. Contact the administrator.")
    model = platform_model()
    from openai import OpenAI
    t0, ti, to, err = time.time(), 0, 0, None
    try:
        kw = {"model": model, "messages": messages, "temperature": 0}
        if json_mode:
            kw["response_format"] = {"type": "json_object"}
        res = OpenAI(api_key=key).chat.completions.create(**kw)
        content = res.choices[0].message.content or ""
        if res.usage:
            ti, to = res.usage.prompt_tokens, res.usage.completion_tokens
        meta = {"model": model, "tokens_in": ti, "tokens_out": to,
                "latency_ms": int((time.time() - t0) * 1000)}
        _bump(agent, ti, to, model)
        return content, meta
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — provider/network failures
        err = str(exc)[:300]
        logger.warning("Agent AI %s failed: %s", stage, err)
        raise HTTPException(502, "The AI provider could not answer this request.") from exc
    finally:
        _record(agent, stage, model, question, None, ti, to,
                int((time.time() - t0) * 1000), err)


def _check(question: str, context: str) -> None:
    if not question or not question.strip():
        raise HTTPException(400, "Empty question.")
    if len(question) > MAX_QUESTION_CHARS:
        raise HTTPException(400, "Question is too long.")
    if len(context) > MAX_CONTEXT_CHARS:
        raise HTTPException(400, "Schema context is too large.")


SQL_SYSTEM = (
    "You write {dialect} SQL for a business owner asking questions about their "
    "own database. Use ONLY the tables and columns described in the context. "
    "One read-only SELECT statement, no comments, no semicolons; add LIMIT 200 "
    "for listing questions unless aggregating. Quote identifiers with the "
    "correct {dialect} syntax. Wrap money/decimal output in ROUND(col, 2). "
    "The question may be in English, Urdu script or Roman Urdu. "
    'Reply JSON only: {{"sql": "..."}} or {{"sql": null, "reason": "why"}}.'
)


def generate_sql(agent: dict, question: str, dialect: str, context: str) -> str:
    """Turn a natural-language question into one validated read-only SELECT."""
    _check(question, context)
    messages = [
        {"role": "system", "content": SQL_SYSTEM.format(dialect=dialect)},
        {"role": "user", "content": f"DATABASE CONTEXT:\n{context}\n\nQUESTION: {question}"},
    ]
    content, meta = _chat(agent, "agent-sql", messages, True, question)
    try:
        out = json.loads(content)
    except ValueError as exc:
        raise HTTPException(502, "The AI returned an unreadable response.") from exc
    sql = (out.get("sql") or "").strip().rstrip(";").strip()
    if not sql:
        raise HTTPException(400, out.get("reason") or "The agent could not answer that question.")
    if not _is_readonly_select(sql):
        raise HTTPException(400, "Blocked: only a single read-only SELECT is allowed.")
    return sql


def narrate(agent: dict, question: str, columns: list, rows: list) -> str:
    """Narrate query results for the shopkeeper in plain language."""
    cols = [str(c) for c in (columns or [])][:40]
    data = [[str(v)[:120] for v in r] for r in (rows or [])[:MAX_ROWS_FOR_NARRATION]]
    _check(question, json.dumps(data, default=str)[:MAX_CONTEXT_CHARS])
    messages = [
        {"role": "system", "content":
            "You answer a shopkeeper's question about their own business data, "
            "briefly, clearly and friendly. The question may be in English, "
            "Urdu script or Roman Urdu — reply in the same language. No SQL "
            "jargon, no table names. If rows are empty, say no matching data "
            "was found."},
        {"role": "user", "content":
            f"Question: {question}\nColumns: {cols}\nRows: {data}"},
    ]
    content, _ = _chat(agent, "agent-answer", messages, False, question)
    return content.strip()


def _is_readonly_select(sql: str) -> bool:
    """Platform-side defence in depth; the agent re-validates locally too."""
    import re
    if ";" in sql or "--" in sql or "/*" in sql:
        return False
    if not re.match(r"(?is)^\s*(select|with)\b", sql):
        return False
    banned = re.compile(
        r"\b(insert|update|delete|drop|alter|create|attach|detach|pragma|"
        r"replace|truncate|grant|revoke|exec|execute|merge|vacuum|reindex|"
        r"analyze|load_extension)\b", re.I)
    return not banned.search(sql)
