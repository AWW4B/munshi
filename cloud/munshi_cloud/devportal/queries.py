"""Read-only analytics over the request log, written by the main application (telemetry.py, memory/, evals).

Every query is parameterised, bounded (MAX_ROWS), and returns plain dicts. Percentiles are computed in Python over at most MAX_ROWS rows,
which covers the 30-day default retention of a pilot comfortably; the bound is reported so a truncated figure is never mistaken for a full one.
"""

from __future__ import annotations

import json
import time
from datetime import datetime

MAX_ROWS = 100_000
BUCKETS = {"hour": 3600, "day": 86400}
FILTER_COLUMNS = {"user": "user_id", "tenant": "tenant_id", "model": "model", "provider": "provider", "status": "status", "language": "language", "channel": "channel"}


def parse_time(value: str | None, default: float) -> float:
    """Epoch seconds, or an ISO date/datetime. Anything else falls back to the default rather than failing."""
    if not value:
        return default
    try:
        return float(value)
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return default


def window(query, days: int = 7) -> tuple[float, float]:
    now = time.time()
    return parse_time(query.get("from"), now - days * 86400), parse_time(query.get("to"), now + 1)


def percentile(values: list[float], p: float):
    clean = sorted(v for v in values if v is not None)
    if not clean:
        return None
    return clean[min(len(clean) - 1, int(p * len(clean)))]


def where(query, since: float, until: float, *, allow_text_search: bool = False, table: str = "") -> tuple[str, list]:
    prefix = f"{table}." if table else ""
    clauses, params = [f"{prefix}created_at >= ?", f"{prefix}created_at < ?"], [since, until]
    for key, column in FILTER_COLUMNS.items():
        value = query.get(key)
        if key == "status" and value == "failed":      # the same definition the overview uses for "failed"
            clauses.append(f"{prefix}status IN ('error', 'offline')")
        elif value:
            clauses.append(f"{prefix}{column} = ?")
            params.append(value[:120])
    text = query.get("q")
    if text and allow_text_search:
        clauses.append(f"{prefix}query LIKE ? ESCAPE '\\'")
        params.append("%" + text[:100].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    return " AND ".join(clauses), params


def kpis(store, since: float, until: float) -> dict:
    rows = store._all("SELECT status, total_ms, ttft_ms, input_tokens, output_tokens, cost_usd, needed_confirmation, user_corrected, stt_confidence, retries "
                      "FROM ai_requests WHERE created_at >= ? AND created_at < ? LIMIT ?", (since, until, MAX_ROWS))
    n = len(rows)
    errors = sum(1 for r in rows if r["status"] in ("error", "offline"))
    stt = [r["stt_confidence"] for r in rows if r["stt_confidence"] is not None]
    compactions = store._one("SELECT COUNT(*) AS n, SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed FROM compaction_runs WHERE started_at >= ? AND started_at < ?", (since, until))
    return {
        "requests": n, "truncated": n >= MAX_ROWS, "errors": errors, "error_rate": round(errors / n, 4) if n else 0.0,
        "ttft_ms": {"p50": percentile([r["ttft_ms"] for r in rows], 0.5), "p95": percentile([r["ttft_ms"] for r in rows], 0.95)},
        "latency_ms": {"p50": percentile([r["total_ms"] for r in rows], 0.5), "p95": percentile([r["total_ms"] for r in rows], 0.95)},
        "input_tokens": sum(r["input_tokens"] or 0 for r in rows), "output_tokens": sum(r["output_tokens"] or 0 for r in rows),
        "cost_usd": round(sum(r["cost_usd"] or 0 for r in rows), 4),
        "confirmation_rate": round(sum(r["needed_confirmation"] or 0 for r in rows) / n, 4) if n else 0.0,
        "correction_rate": round(sum(r["user_corrected"] or 0 for r in rows) / n, 4) if n else 0.0,
        "stt_confidence_avg": round(sum(stt) / len(stt), 3) if stt else None, "retries": sum(r["retries"] or 0 for r in rows),
        "compaction_runs": compactions["n"] or 0, "compaction_failures": compactions["failed"] or 0,
    }


def timeseries(store, metric: str, bucket: str, since: float, until: float) -> list[dict]:
    size = BUCKETS.get(bucket, 3600)
    rows = store._all("SELECT created_at, status, input_tokens, output_tokens, cost_usd, ttft_ms, total_ms, model FROM ai_requests WHERE created_at >= ? AND created_at < ? ORDER BY created_at LIMIT ?",
                      (since, until, MAX_ROWS))
    grouped: dict[int, list[dict]] = {}
    for r in rows:
        grouped.setdefault(int(r["created_at"] // size) * size, []).append(r)
    out = []
    for t in sorted(grouped):
        g = grouped[t]
        value = {
            "requests": len(g), "errors": sum(1 for r in g if r["status"] in ("error", "offline")),
            "tokens": sum((r["input_tokens"] or 0) + (r["output_tokens"] or 0) for r in g), "cost": round(sum(r["cost_usd"] or 0 for r in g), 5),
            "ttft_p95": percentile([r["ttft_ms"] for r in g], 0.95), "latency_p95": percentile([r["total_ms"] for r in g], 0.95),
        }.get(metric)
        if value is None and metric not in ("ttft_p95", "latency_p95"):
            raise ValueError("Unknown metric.")
        out.append({"t": t, "value": value})
    return out


def request_list(store, query, since: float, until: float, *, allow_text_search: bool, page: int, page_size: int) -> dict:
    clause, params = where(query, since, until, allow_text_search=allow_text_search)
    total = store._one(f"SELECT COUNT(*) AS n FROM ai_requests WHERE {clause}", params)["n"]
    rows = store._all(
        f"""SELECT id, created_at, user_id, tenant_id, thread_id, channel, language, status, model, provider, input_tokens, output_tokens, ttft_ms, total_ms, retries,
                   needed_confirmation, user_corrected, query, output, error
            FROM ai_requests WHERE {clause} ORDER BY created_at DESC LIMIT ? OFFSET ?""", [*params, page_size, page * page_size])
    return {"total": total, "page": page, "page_size": page_size, "items": rows}


def request_detail(store, request_id: str) -> dict | None:
    row = store._one("SELECT * FROM ai_requests WHERE id = ?", (request_id,))
    if row is None:
        return None
    calls = store._all("SELECT component, provider, model, status, input_tokens, cached_tokens, output_tokens, reasoning_tokens, ttft_ms, total_ms, retries, cost_usd, units, error, created_at FROM ai_calls WHERE request_id = ? ORDER BY id", (request_id,))
    row["calls"] = calls
    row["raw_available"] = {key: row.get(f"{key}_ct") is not None for key in ("query", "transcript", "interpretation", "output")}
    row["memory_used"] = json.loads(row["memory_used"]) if row.get("memory_used") else []
    return row


def usage_by(store, group: str, since: float, until: float) -> list[dict]:
    if group == "users":
        return store._all(
            """SELECT r.user_id, COALESCE(t.name, r.tenant_id) AS tenant, COUNT(*) AS requests, SUM(r.input_tokens) AS input_tokens, SUM(r.output_tokens) AS output_tokens,
                      SUM(r.memory_tokens) AS memory_tokens, SUM(r.compaction_tokens) AS compaction_tokens, ROUND(CAST(SUM(r.cost_usd) AS NUMERIC), 4) AS cost_usd,
                      SUM(CASE WHEN r.status IN ('error','offline') THEN 1 ELSE 0 END) AS errors, MAX(r.created_at) AS last_seen
               FROM ai_requests r LEFT JOIN tenants t ON t.id = r.tenant_id WHERE r.created_at >= ? AND r.created_at < ?
               GROUP BY r.user_id, COALESCE(t.name, r.tenant_id) ORDER BY cost_usd DESC, requests DESC LIMIT 500""", (since, until))
    if group == "models":
        return store._all(
            """SELECT provider, model, COUNT(*) AS calls, SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens, ROUND(CAST(SUM(cost_usd) AS NUMERIC), 4) AS cost_usd,
                      ROUND(AVG(total_ms)) AS avg_ms, SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS errors, SUM(retries) AS retries
               FROM ai_calls WHERE created_at >= ? AND created_at < ? GROUP BY provider, model ORDER BY calls DESC""", (since, until))
    if group == "components":
        return store._all(
            """SELECT component, COUNT(*) AS calls, SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens, ROUND(CAST(SUM(cost_usd) AS NUMERIC), 4) AS cost_usd,
                      ROUND(CAST(SUM(units) AS NUMERIC), 1) AS units, ROUND(AVG(total_ms)) AS avg_ms, SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS errors
               FROM ai_calls WHERE created_at >= ? AND created_at < ? GROUP BY component ORDER BY calls DESC""", (since, until))
    raise ValueError("Unknown grouping.")


def performance(store, since: float, until: float) -> dict:
    rows = store._all("SELECT ttft_ms, total_ms, stt_ms, tts_ms, memory_ms, compaction_ms, retries FROM ai_requests WHERE created_at >= ? AND created_at < ? LIMIT ?", (since, until, MAX_ROWS))

    def stats(column):
        values = [r[column] for r in rows if r[column] is not None]
        return {"count": len(values), "p50": percentile(values, 0.5), "p95": percentile(values, 0.95), "p99": percentile(values, 0.99), "max": max(values) if values else None}

    calls = store._all("SELECT component, total_ms, status FROM ai_calls WHERE created_at >= ? AND created_at < ? LIMIT ?", (since, until, MAX_ROWS))
    by_component: dict[str, list] = {}
    for c in calls:
        by_component.setdefault(c["component"], []).append(c)
    histogram: dict[int, int] = {}
    for r in rows:
        histogram[r["retries"] or 0] = histogram.get(r["retries"] or 0, 0) + 1
    return {
        "metrics": {name: stats(col) for name, col in (("ttft", "ttft_ms"), ("total", "total_ms"), ("stt", "stt_ms"), ("tts", "tts_ms"), ("memory", "memory_ms"), ("compaction", "compaction_ms"))},
        "api_latency_by_component": {k: {"calls": len(v), "p50": percentile([c["total_ms"] for c in v], 0.5), "p95": percentile([c["total_ms"] for c in v], 0.95),
                                         "failed": sum(1 for c in v if c["status"] == "error")} for k, v in by_component.items()},
        "retry_histogram": [{"retries": k, "requests": histogram[k]} for k in sorted(histogram)],
        "failed_requests": sum(1 for r in store._all("SELECT status FROM ai_requests WHERE created_at >= ? AND created_at < ? AND status IN ('error','offline')", (since, until))),
    }


def errors(store, since: float, until: float) -> list[dict]:
    rows = store._all("SELECT request_id, component, provider, model, error, created_at FROM ai_calls WHERE status = 'error' AND created_at >= ? AND created_at < ? ORDER BY created_at DESC LIMIT ?",
                      (since, until, MAX_ROWS))
    groups: dict[tuple, dict] = {}
    for r in rows:
        message = (r["error"] or "unknown").strip()
        key = (r["component"], message[:80])
        g = groups.setdefault(key, {"component": r["component"], "provider": r["provider"], "model": r["model"], "message": message[:200], "count": 0, "first_seen": r["created_at"], "last_seen": r["created_at"], "sample_request_ids": []})
        g["count"] += 1
        g["first_seen"], g["last_seen"] = min(g["first_seen"], r["created_at"]), max(g["last_seen"], r["created_at"])
        if r["request_id"] and len(g["sample_request_ids"]) < 3:
            g["sample_request_ids"].append(r["request_id"])
    failed_requests = store._all("SELECT status, error, COUNT(*) AS n FROM ai_requests WHERE status IN ('error','offline') AND created_at >= ? AND created_at < ? GROUP BY status, error ORDER BY n DESC LIMIT 50", (since, until))
    return {"call_errors": sorted(groups.values(), key=lambda g: -g["count"]), "request_failures": failed_requests}


def quality(store, since: float, until: float) -> dict:
    rows = store._all("SELECT language, language_confidence, stt_confidence, interpretation_confidence, translation_confidence, needed_confirmation, confirmation_reason, user_corrected, feedback, channel "
                      "FROM ai_requests WHERE created_at >= ? AND created_at < ? LIMIT ?", (since, until, MAX_ROWS))
    n = len(rows)

    def distribution(column, edges=(0.5, 0.65, 0.8, 0.9)):
        values = [r[column] for r in rows if r[column] is not None]
        labels = [f"<{edges[0]}"] + [f"{a}-{b}" for a, b in zip(edges, edges[1:])] + [f">={edges[-1]}"]
        counts = [0] * len(labels)
        for v in values:
            counts[sum(1 for e in edges if v >= e)] += 1
        return {"count": len(values), "mean": round(sum(values) / len(values), 3) if values else None, "buckets": [{"label": l, "count": c} for l, c in zip(labels, counts)]}

    reasons: dict[str, int] = {}
    for r in rows:
        for reason in (r["confirmation_reason"] or "").split(","):
            if reason:
                reasons[reason] = reasons.get(reason, 0) + 1
    languages: dict[str, int] = {}
    for r in rows:
        languages[r["language"] or "unknown"] = languages.get(r["language"] or "unknown", 0) + 1
    memory = store._one("SELECT COALESCE(SUM(helpful), 0) AS helpful, COALESCE(SUM(unhelpful), 0) AS unhelpful, COALESCE(SUM(use_count), 0) AS uses, COUNT(*) AS items FROM memory_items WHERE status = 'active'")
    runs = store._all("SELECT status, tokens_before, tokens_after, messages_compacted, quality_json FROM compaction_runs WHERE started_at >= ? AND started_at < ?", (since, until))
    coverage = [json.loads(r["quality_json"])["coverage"] for r in runs if r["quality_json"]]
    restored = sum(json.loads(r["quality_json"])["restored_items"] for r in runs if r["quality_json"])
    langid_eval = store._one("SELECT SUM(passed) AS passed, COUNT(*) AS cases FROM eval_results WHERE category = 'language_id' AND run_id = (SELECT id FROM eval_runs WHERE finished_at IS NOT NULL ORDER BY created_at DESC LIMIT 1)")
    return {
        "requests": n, "languages": languages,
        "confidence": {"stt": distribution("stt_confidence"), "language": distribution("language_confidence"), "interpretation": distribution("interpretation_confidence"),
                       "translation": distribution("translation_confidence")},
        "human_in_the_loop": {"confirmations": sum(r["needed_confirmation"] or 0 for r in rows), "confirmation_rate": round(sum(r["needed_confirmation"] or 0 for r in rows) / n, 4) if n else 0.0,
                              "reasons": reasons, "corrections": sum(r["user_corrected"] or 0 for r in rows), "thumbs_up": sum(1 for r in rows if r["feedback"] == "up"), "thumbs_down": sum(1 for r in rows if r["feedback"] == "down")},
        "language_identification_eval": {"cases": langid_eval["cases"] or 0, "passed": langid_eval["passed"] or 0,
                                         "note": "Accuracy comes from the evaluation suite (ground truth). In production only confidence and the confirmations it triggered can be observed."},
        "memory": {"active_items": memory["items"], "times_used": memory["uses"], "rated_helpful": memory["helpful"], "rated_unhelpful": memory["unhelpful"],
                   "effectiveness": round(memory["helpful"] / (memory["helpful"] + memory["unhelpful"]), 3) if (memory["helpful"] + memory["unhelpful"]) else None},
        "compaction": {"runs": len(runs), "failed": sum(1 for r in runs if r["status"] == "failed"), "fallback": sum(1 for r in runs if r["status"] == "fallback"),
                       "mean_coverage": round(sum(coverage) / len(coverage), 3) if coverage else None, "items_restored_by_guard": restored,
                       "mean_reduction": round(1 - sum(r["tokens_after"] for r in runs if r["tokens_after"]) / max(1, sum(r["tokens_before"] for r in runs if r["tokens_before"])), 3) if runs else None},
    }


def eval_runs(store, limit: int = 50) -> list[dict]:
    return store._all("SELECT id, created_at, finished_at, mode, model, cases, passed, summary FROM eval_runs ORDER BY created_at DESC LIMIT ?", (limit,))


def eval_detail(store, run_id: str) -> dict | None:
    run = store._one("SELECT * FROM eval_runs WHERE id = ?", (run_id,))
    if run is None:
        return None
    run["results"] = store._all("SELECT case_id, category, passed, latency_ms, input_tokens, output_tokens, detail FROM eval_results WHERE run_id = ? ORDER BY id", (run_id,))
    return run


def compactions(store, limit: int = 100) -> list[dict]:
    return store._all("SELECT id, thread_id, started_at, finished_at, status, trigger_tokens, threshold_tokens, tokens_before, tokens_after, messages_compacted, input_tokens, output_tokens, duration_ms, quality_json, error "
                      "FROM compaction_runs ORDER BY started_at DESC LIMIT ?", (limit,))
