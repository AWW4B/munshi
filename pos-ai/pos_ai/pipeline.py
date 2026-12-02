"""NL→SQL→answer pipeline with physical, request-scoped tenant enforcement."""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import os
import threading
import time
from collections import OrderedDict
from collections.abc import Iterable
from functools import lru_cache

from . import config, executor, language, observability, retriever, schema_kb, tenant, validator

_docs_cache: OrderedDict[tuple, list[dict]] = OrderedDict()
_docs_lock = threading.Lock()


def _client(api_key: str | None = None, base_url: str | None = None):
    key = config.OPENAI_API_KEY if api_key is None else api_key
    if not key:
        raise RuntimeError("OPENAI_API_KEY is not set. Export it or pass it from the integration.")
    return _kept_client(key, config.OPENAI_BASE_URL if base_url is None else base_url)


@lru_cache(maxsize=4)
def _kept_client(key: str, base_url: str | None):
    """Kept between requests so each call reuses the open connection instead of a new TLS handshake."""
    from openai import OpenAI

    return OpenAI(api_key=key, base_url=base_url, timeout=90, max_retries=1)


def database_fingerprint(conn, db_path: str) -> tuple:
    """Invalidate on schema, main-file and WAL changes (mtime alone misses WAL)."""
    stats = []
    for suffix in ("", "-wal", "-shm"):
        try:
            st = os.stat(db_path + suffix)
            stats.append((st.st_mtime_ns, st.st_size))
        except OSError:
            stats.append(None)
    try:
        schema_version = conn.execute("PRAGMA main.schema_version").fetchone()[0]
    except Exception:  # noqa: BLE001
        schema_version = 0
    return str(os.path.realpath(db_path)), schema_version, tuple(stats)


def _docs(conn, fingerprint: tuple):
    """Small bounded cache keyed by real path, tenant, schema and WAL state."""
    with _docs_lock:
        if fingerprint in _docs_cache:
            docs = _docs_cache.pop(fingerprint)
            _docs_cache[fingerprint] = docs
            return docs
    docs = schema_kb.build_docs(conn)
    with _docs_lock:
        _docs_cache[fingerprint] = docs
        _docs_cache.move_to_end(fingerprint)
        while len(_docs_cache) > config.DOCS_CACHE_MAX_ENTRIES:
            _docs_cache.popitem(last=False)
    return docs


def llm(messages: list[dict], json_mode: bool = False, temperature: float = 0.0,
        stage: str = "call", track: list | None = None, *, api_key: str | None = None,
        base_url: str | None = None, model: str | None = None,
        business_id: int | None = None, username: str | None = None, timeout: float | None = None) -> str:
    """One tracked call using only request-scoped key/model/base URL settings."""
    selected_model = model or config.OPENAI_MODEL
    kwargs = {"model": selected_model, "messages": messages, "temperature": temperature}
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    if selected_model.startswith("gpt"):
        # requests that share a long beginning go to the same provider cache
        kwargs["extra_body"] = {"prompt_cache_key": f"upos-{stage.split('#')[0]}"}
    t0 = time.time()
    try:
        res = _client(api_key, base_url).with_options(timeout=timeout or config.LLM_TIMEOUT_S).chat.completions.create(**kwargs)
    except Exception as exc:
        record = observability.log_llm_call(
            stage=stage, model=selected_model, tokens_in=0, tokens_out=0,
            latency_ms=int((time.time() - t0) * 1000), business_id=business_id,
            username=username, error=str(exc)[:300],
        )
        if track is not None:
            track.append(record)
        raise
    latency_ms = int((time.time() - t0) * 1000)
    usage = getattr(res, "usage", None)
    record = observability.log_llm_call(
        stage=stage, model=getattr(res, "model", selected_model),
        tokens_in=getattr(usage, "prompt_tokens", 0) or 0,
        tokens_out=getattr(usage, "completion_tokens", 0) or 0,
        latency_ms=latency_ms, business_id=business_id, username=username,
        cached_tokens=getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0) or 0,
    )
    if track is not None:
        track.append(record)
    return res.choices[0].message.content


def get_client(api_key: str | None = None, base_url: str | None = None):
    return _client(api_key, base_url)


def _date_block() -> str:
    now = datetime.date.today()
    yesterday = now - datetime.timedelta(days=1)
    month_start = now.replace(day=1)
    return (
        f"Today: {now.isoformat()} ({now.strftime('%A')}); Yesterday: {yesterday.isoformat()}; "
        f"This month: {month_start.isoformat()} to {now.isoformat()}; Current year: {now.year}."
    )


def _system_prompt(schema_block: str, biz: dict) -> str:
    scope = (
        f"CURRENT TENANT: '{biz['name']}' (business_id = {biz['id']}). "
        "Every exposed table name is already a tenant-scoped TEMP view. Do not add or remove "
        "tenant predicates to bypass it, never use main.<table>, and never query another business."
    )
    # The unchanging part comes first and what differs per shop and day comes last: providers cache a
    # request's beginning, which costs less and answers sooner.
    return f"""You are a senior SQLite data analyst for a multi-tenant point-of-sale (POS) system.
The user may ask in English, Urdu script (اردو) or Roman Urdu. Use the glossary to understand Urdu terms.

URDU / ROMAN-URDU GLOSSARY (term = english meaning):
{language.glossary_block()}

RULES:
1. ONE read-only SELECT statement, SQLite syntax (date functions: date(), strftime()). Stored times are local: write date('now','localtime'), never date('now').
2. Use ONLY unqualified view names and columns listed above. If missing, return {{"sql": null}}.
3. Never return an id column to the user. Resolve IDs to human-readable names (product name, customer name) with JOIN / LEFT JOIN, and put the name first. A ranking of products shows product names, not product ids.
4. Wrap money/decimal output in ROUND(col, 2), including inside aggregates.
5. Summary questions → aggregates; ranking questions → ORDER BY DESC + LIMIT; lists → LIMIT 200.
6. "sales"/فروخت = sales.total; "stock"/اسٹاک = products.stock_qty; outstanding = customer balance.
7. Products may have Urdu names — match with LIKE '%...%' where sensible.
8. If the question cannot be answered, reply {{"sql": null, "reason": "why"}} in English.

OUTPUT: JSON only — {{"sql": "<one sqlite SELECT>", "label": "<short title of the result, in English, no numbers>", "money": ["<result column names that are amounts of money, never counts or quantities>"]}}
or {{"sql": null, "reason": "<why>"}}.

APPROVED SCHEMA (these are the ONLY tenant-scoped views/columns that exist — never invent names):
{schema_block}

{scope}

EXACT DATES: {_date_block()}"""


# The model never words or computes a figure: results are shown by this code.
NO_DATA = {"en": "No matching records were found.", "ur": "کوئی متعلقہ ریکارڈ نہیں ملا۔",
           "roman_ur": "Koi matching record nahi mila."}
_NOT_MONEY = re.compile(r"count|qty|quantity|number|units|_id$|^id$", re.I)


def describe(cols, rows, lang: str, label, money, sql: str, currency: str = "") -> str:
    """Turn query results into text deterministically."""
    if not rows or all(v is None for v in rows[0]):
        return NO_DATA.get(lang, NO_DATA["en"])
    # an id means nothing to a shopkeeper: show names, and keep an id only when it is all there is
    keep = [i for i, c in enumerate(cols) if not re.search(r"(^|_)id$", c, re.I)]
    if keep and len(keep) < len(cols):
        cols = [cols[i] for i in keep]
        rows = [[(r.values() if isinstance(r, dict) else r) for r in [row]][0] for row in rows]
        rows = [[list(values)[i] for i in keep] for values in rows]
    named = money if isinstance(money, list) else []
    amounts = {c for c in cols if c in named and not _NOT_MONEY.search(c)
               and not re.search(rf"count\s*\([^()]*\)\s*(?:as\s+)?{re.escape(c)}\b", sql or "", re.I)}

    def show(col, value):
        if value is None:
            return "-"
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return str(value)
        text = f"{value:,.2f}".removesuffix(".00") if isinstance(value, float) or col in amounts else f"{value:,}"
        return f"{currency} {text}".strip() if col in amounts else text

    title = label.strip() if isinstance(label, str) and label.strip() and not re.search(r"\d", label) else ""
    if len(rows) == 1 and len(cols) == 1:
        return f"{title or cols[0].replace('_', ' ')}: {show(cols[0], rows[0][0])}"
    lines = [f"{title}:"] if title else []
    for row in rows[:10]:
        values = row.values() if isinstance(row, dict) else row
        pairs = list(zip(cols, values))
        if len(pairs) > 1 and isinstance(pairs[0][1], str):  # "• Basmati Rice: total sales Rs. 1,650"
            lines.append(f"• {pairs[0][1]}: " + ", ".join(f"{c.replace('_', ' ')} {show(c, v)}" for c, v in pairs[1:]))
        else:
            lines.append("• " + ", ".join(f"{c.replace('_', ' ')}: {show(c, v)}" for c, v in pairs))
    if len(rows) > 10:
        lines.append(f"… ({len(rows)})")
    return "\n".join(lines)


def _usage(track: list) -> dict:
    return {
        "llm_calls": len(track),
        "tokens_in": sum(r["tokens_in"] for r in track),
        "tokens_out": sum(r["tokens_out"] for r in track),
        "cost_usd": round(sum(r["cost_usd"] for r in track), 6),
    }


def ask(question: str, business_id: int | None = None,
        username: str | None = None, *, db_path: str | None = None,
        api_key: str | None = None, base_url: str | None = None,
        model: str | None = None, allowed_tables: Iterable[str] | None = None,
        currency: str = "", answer_lang: str = "en", plan: dict | None = None, context: str = "") -> dict:
    """Run one isolated request.

    Integrations should pass session-derived business_id/username plus their
    current DB path/key.  allowed_tables optionally narrows retrieval and the
    physical authorizer for role permissions; denied system tables cannot be
    re-enabled by it.  plan is the "plan" of an earlier answer to the same
    question: its query is checked and run again with no model call.
    """
    if not question or not question.strip():
        raise ValueError("Empty question.")
    if len(question) > config.MAX_QUESTION_CHARS:
        raise ValueError(f"Question exceeds {config.MAX_QUESTION_CHARS} characters.")
    if business_id is None:
        raise ValueError("A business_id is required; cross-tenant queries are disabled.")

    t0 = time.time()
    lang = language.detect_language(question)
    q_expanded = language.translate_terms(question)
    track: list = []
    conn = None
    sql, tables, result = None, [], None
    path = config.resolve_db_path(db_path)
    role_scope = tuple(sorted({str(t) for t in allowed_tables})) if allowed_tables is not None else None

    try:
        conn = schema_kb.connect_ro(path)
        views = tenant.apply_tenant_views(conn, business_id)
        biz_list = schema_kb.businesses(conn)
        biz = next((b for b in biz_list if b["id"] == int(business_id)), None)
        if not biz:
            raise ValueError("Business not found or not accessible.")

        fingerprint = database_fingerprint(conn, path) + (int(business_id),)
        role_hash = hashlib.sha256(repr(role_scope).encode()).hexdigest()[:16] if role_scope is not None else "all"
        namespace = repr(fingerprint) + "|" + role_hash + "|" + (model or config.OPENAI_MODEL) + "|" + currency
        cache_key = observability.QueryCache.key(question, business_id, namespace)
        cached_value = observability.CACHE.get(cache_key)
        if cached_value is not None:
            observability.CACHE.hit()
            result = dict(cached_value)
            result["cached"] = True
            result["elapsed_ms"] = int((time.time() - t0) * 1000)
            observability.log_request(
                question=question, language=lang, business_id=business_id,
                tables=result.get("tables") or [], sql=result.get("sql"),
                answer_chars=len(result.get("answer") or ""), tokens_in=0,
                tokens_out=0, cost_usd=0.0, latency_ms=result["elapsed_ms"],
                cached=True, username=username,
            )
            return result

        docs = _docs(conn, fingerprint)
        if role_scope is not None:
            permitted = {t for t in role_scope if t in views and not tenant.is_hidden_table(t)}
            docs = [d for d in docs if d["kind"] == "joins" or d.get("table") in permitted]
        allowed, selected_docs = retriever.select_tables(q_expanded, docs)
        if not allowed:
            raise ValueError("The current role has no tables available for this question.")
        tables = sorted(allowed)
        schema_block = "\n\n".join(d["text"] for d in selected_docs)
        msgs = [
            {"role": "system", "content": _system_prompt(schema_block, biz)},
            {"role": "user", "content": f"Question (original): {question}\nQuestion (term-expanded): {q_expanded}"
                f"\nWrite \"label\" and \"reason\" in: {language.ANSWER_LANG[answer_lang]}"
                # last, so the fixed part of the prompt stays cacheable; only a short question can lean on the talk so far
                + (f"\nThe conversation so far, only for words such as \"that\" or \"and last week?\":\n{context}"
                   if context and len(question.split()) <= 8 else "")},
        ]

        cols, rows = [], []
        for attempt in range(2):
            out = plan or json.loads(llm(
                msgs, json_mode=True, stage=f"sql-gen#{attempt + 1}", track=track,
                api_key=api_key, base_url=base_url, model=model,
                business_id=business_id, username=username,
            ))
            if not out.get("sql"):
                result = {
                    "answer": out.get("reason") or "No answer.", "sql": None,
                    "columns": [], "rows": [], "language": lang, "tables": [],
                    "elapsed_ms": int((time.time() - t0) * 1000), "usage": _usage(track),
                }
                _finish_request(question, lang, business_id, result, track, False, t0, username)
                observability.CACHE.put(cache_key, result)
                return {**result, "cached": False}
            try:
                sql = validator.validate(out["sql"], allowed)
                cols, rows = executor.execute(conn, sql, allowed)
                break
            except Exception as exc:  # one bounded retry with a sanitized SQL error
                if plan or attempt == 1:
                    raise
                msgs += [
                    {"role": "assistant", "content": json.dumps(out)},
                    {"role": "user", "content": f"That SQL failed: {str(exc)[:300]}. Fix it and reply JSON again."},
                ]

        if rows and isinstance(rows[0], dict):
            rows_in_order = [[r.get(c) for c in cols] for r in rows]
        else:
            rows_in_order = rows
        answer = describe(cols, rows_in_order, answer_lang, out.get("label"), out.get("money"), sql, currency)
        result = {
            "answer": answer, "sql": sql, "columns": cols, "rows": rows,
            "language": lang, "tables": tables,
            "elapsed_ms": int((time.time() - t0) * 1000), "usage": _usage(track),
            "plan": {"sql": out["sql"], "label": out.get("label"), "money": out.get("money")},
        }
        _finish_request(question, lang, business_id, result, track, False, t0, username)
        observability.CACHE.put(cache_key, result)
        return {**result, "cached": False}
    except Exception as exc:
        # Covers SQL generation, execution, answer generation and all early failures.
        usage = _usage(track)
        observability.log_request(
            question=question, language=lang, business_id=business_id,
            tables=tables, sql=sql, answer_chars=len((result or {}).get("answer") or ""),
            tokens_in=usage["tokens_in"], tokens_out=usage["tokens_out"],
            cost_usd=usage["cost_usd"], latency_ms=int((time.time() - t0) * 1000),
            cached=False, error=str(exc)[:300], username=username,
        )
        raise
    finally:
        if conn is not None:
            conn.close()


def _finish_request(question, lang, business_id, result, track, cached, t0,
                    username=None) -> None:
    usage = result.get("usage") or _usage(track)
    observability.log_request(
        question=question, language=lang, business_id=business_id,
        tables=result.get("tables") or [], sql=result.get("sql"),
        answer_chars=len(result.get("answer") or ""),
        tokens_in=usage["tokens_in"], tokens_out=usage["tokens_out"],
        cost_usd=usage["cost_usd"], latency_ms=result["elapsed_ms"],
        cached=cached, username=username,
    )
