"""Thread-safe tenant-attributed observability and a bounded schema-aware cache."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections import Counter, OrderedDict, deque
from datetime import datetime, timezone

from . import config

_lock = threading.Lock()
_io_lock = threading.Lock()

MODEL_PRICES = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-nano": (0.10, 0.40),
    "o4-mini": (1.10, 4.40),
}
DEFAULT_PRICE = (0.15, 0.60)
STT_USD_PER_MIN = 0.003
TTS_USD_PER_1M_CHARS = 15.0

_totals = {
    "requests": 0, "llm_calls": 0, "cache_hits": 0,
    "tokens_in": 0, "tokens_out": 0,
    "cost_usd": 0.0, "llm_latency_ms": 0, "errors": 0,
    "by_language": Counter(), "by_model": Counter(),
}
_recent = deque(maxlen=300)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _append_jsonl(record: dict) -> None:
    try:
        path = config.ANALYTICS_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
        with _io_lock:
            fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(line)
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
    except OSError as exc:
        # Analytics must not break answering, but failures must not be silent.
        print(f"WARNING: could not append AI analytics: {exc}", file=sys.stderr)


def cost_for(model: str, tokens_in: int, tokens_out: int, cached_tokens: int = 0) -> float:
    pin, pout = MODEL_PRICES.get(model, DEFAULT_PRICE)
    # tokens served from the provider's cache are billed at about half price or less
    return round(((tokens_in - cached_tokens / 2) * pin + tokens_out * pout) / 1_000_000, 6)


def log_llm_call(stage: str, model: str, tokens_in: int, tokens_out: int,
                 latency_ms: int, kind: str = "chat", business_id: int | None = None,
                 username: str | None = None, error: str | None = None, cached_tokens: int = 0) -> dict:
    cost = cost_for(model, tokens_in, tokens_out, cached_tokens)
    record = {
        "ts": _now_iso(), "type": kind, "stage": stage, "model": model,
        "business_id": business_id, "username": username,
        "tokens_in": tokens_in, "tokens_out": tokens_out, "cached_tokens": cached_tokens,
        "cost_usd": cost, "latency_ms": latency_ms, "error": error,
    }
    print(f"[LLM {stage}] tenant={business_id} {model} in={tokens_in} cached={cached_tokens} out={tokens_out} "
          f"cost=${cost:.6f} {latency_ms}ms" + (f" error={error}" if error else ""))
    with _lock:
        _totals["llm_calls"] += 1
        _totals["tokens_in"] += tokens_in
        _totals["tokens_out"] += tokens_out
        _totals["cost_usd"] = round(_totals["cost_usd"] + cost, 6)
        _totals["llm_latency_ms"] += latency_ms
        _totals["by_model"][model] += 1
        if error:
            _totals["errors"] += 1
        _recent.append(record)
    _append_jsonl(record)
    return record


def log_audio(kind: str, model: str, latency_ms: int, seconds: float = 0.0,
              chars: int = 0, business_id: int | None = None,
              username: str | None = None, error: str | None = None) -> dict:
    cost = round(STT_USD_PER_MIN * (seconds / 60.0), 6) if kind == "stt" else round(
        TTS_USD_PER_1M_CHARS * chars / 1_000_000, 6)
    record = {
        "ts": _now_iso(), "type": kind, "model": model, "business_id": business_id,
        "username": username, "cost_usd": cost, "latency_ms": latency_ms,
        "seconds": seconds, "chars": chars, "error": error,
    }
    with _lock:
        _totals["llm_calls"] += 1
        _totals["cost_usd"] = round(_totals["cost_usd"] + cost, 6)
        _totals["by_model"][model] += 1
        if error:
            _totals["errors"] += 1
        _recent.append(record)
    _append_jsonl(record)
    return record


def log_request(question: str, language: str, business_id, tables, sql,
                answer_chars: int, tokens_in: int, tokens_out: int,
                cost_usd: float, latency_ms: int, cached: bool,
                error: str | None = None, username: str | None = None) -> None:
    with _lock:
        _totals["requests"] += 1
        _totals["by_language"][language] += 1
        if error:
            _totals["errors"] += 1
        record = {
            "ts": _now_iso(), "type": "request",
            "question": question[:200], "language": language,
            "business_id": business_id, "username": username,
            "tables": tables, "sql": sql,
            "answer_chars": answer_chars, "tokens_in": tokens_in,
            "tokens_out": tokens_out, "cost_usd": cost_usd,
            "latency_ms": latency_ms, "cached": cached, "error": error,
        }
        _recent.append(record)
    _append_jsonl(record)


def tenant_usage() -> dict:
    """Aggregate all tenant-attributed request and LLM/audio failure events."""
    agg: dict = {}
    try:
        with open(config.ANALYTICS_PATH, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                bid = rec.get("business_id")
                if bid is None:
                    continue
                a = agg.setdefault(bid, {
                    "requests": 0, "cache_hits": 0, "tokens_in": 0,
                    "tokens_out": 0, "cost_usd": 0.0, "errors": 0})
                if rec.get("type") == "request":
                    a["requests"] += 1
                    a["cache_hits"] += 1 if rec.get("cached") else 0
                a["tokens_in"] += rec.get("tokens_in") or 0
                a["tokens_out"] += rec.get("tokens_out") or 0
                a["cost_usd"] = round(a["cost_usd"] + (rec.get("cost_usd") or 0), 6)
                a["errors"] += 1 if rec.get("error") else 0
    except OSError:
        pass
    return agg


def snapshot(recent: int = 30) -> dict:
    with _lock:
        avg_llm = (_totals["llm_latency_ms"] / _totals["llm_calls"] if _totals["llm_calls"] else 0)
        hits, reqs = _totals["cache_hits"], _totals["requests"]
        return {
            "totals": {
                **{k: v for k, v in _totals.items() if k not in ("by_language", "by_model")},
                "by_language": dict(_totals["by_language"]),
                "by_model": dict(_totals["by_model"]),
            },
            "avg_llm_latency_ms": round(avg_llm),
            "cache_hit_rate": round(hits / reqs, 3) if reqs else 0.0,
            "recent": list(_recent)[-max(0, min(recent, 300)):],
            "analytics_file": str(config.ANALYTICS_PATH),
        }


class QueryCache:
    """Bounded LRU TTL cache; callers include DB/WAL/schema and role in namespace."""

    def __init__(self, ttl: int = 300, max_entries: int | None = None):
        self.ttl = ttl
        self.max_entries = max(1, max_entries or config.CACHE_MAX_ENTRIES)
        self._store: OrderedDict[str, tuple[float, dict]] = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def key(question: str, business_id, namespace: str = "") -> str:
        return f"{namespace}|{business_id}|{' '.join(question.lower().split())}"

    def get(self, key: str):
        with self._lock:
            item = self._store.get(key)
            if not item:
                return None
            expires_at, value = item
            if time.monotonic() > expires_at:
                del self._store[key]
                return None
            self._store.move_to_end(key)
            return value

    def put(self, key: str, value) -> None:
        with self._lock:
            now = time.monotonic()
            while self._store:
                first_key = next(iter(self._store))
                if self._store[first_key][0] > now:
                    break
                del self._store[first_key]
            self._store[key] = (now + self.ttl, value)
            self._store.move_to_end(key)
            while len(self._store) > self.max_entries:
                self._store.popitem(last=False)

    def hit(self) -> None:
        with _lock:
            _totals["cache_hits"] += 1

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._store)


CACHE = QueryCache(ttl=config.CACHE_TTL)
