"""Evaluation harness: measures what the pipeline actually does, instead of assuming.

    python -m munshi_cloud eval [--mode offline|live] [--category NAME] [--out report.json]

Modes
  offline  no model call is made. Runs every case that can be decided without one (language identification, the catalogue fast path,
           the confirmation gate on catalogue matches, unsupported/help behaviour). Everything else is reported as "skipped: needs a model".
  live     uses the configured primary model (OPENAI_API_KEY and MUNSHI_LLM_MODEL). Run it once per candidate model to compare them, for
           example gpt-4o-mini against gpt-6-luna (docs/blueprint/02, ADR-02).

Scoring is deterministic code (exact match, substring, script regex). There is no model-as-judge for pass or fail. Results go to the
eval_runs and eval_results tables (which the developer portal reads) and to a JSON report.

The shop computer is a stand-in that answers any validated spec with plausible rows: these evals measure understanding, not data.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import tempfile
import time
import uuid
from pathlib import Path

from munshi_protocol import validate_spec

from .. import catalogue
from ..aiconfig import load_ai_config
from ..language import detect
from ..llm import LLMClient

CASES = Path(__file__).parent / "cases.jsonl"
LANG_CASES = Path(__file__).resolve().parents[2] / "tests" / "data" / "language_cases.jsonl"
ARABIC = re.compile(r"[؀-ۿ]")
LATIN = re.compile(r"[A-Za-z]")
PASHTO_LETTERS = set("ټډړږښګڼۍېځڅ")


def load_cases(category: str | None = None) -> list[dict]:
    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    if LANG_CASES.exists():
        cases += [{"id": c["id"], "category": "language_id", "offline": True, "reviewed": c.get("reviewed", False), "turns": [{"text": c["text"]}],
                   "expect": {"detected_language": c["language"]}} for c in map(json.loads, LANG_CASES.read_text(encoding="utf-8").splitlines()) if c]
    return [c for c in cases if category in (None, c["category"])]


class FakeShop:
    """Answers any validated spec with plausible rows and records what was asked."""

    def __init__(self):
        self.asked: list[dict] = []

    async def query(self, shop_id: str, spec: dict, timeout_s: float = 20.0) -> dict:
        self.asked.append(spec)
        columns = [s["as"] for s in spec["select"]]
        row = [("Sample Name" if "name" in c or c in {"customer_name", "product_name", "supplier_name"} else "2026-11-01" if "date" in c else 1234.0) for c in columns]
        return {"columns": columns, "rows": [row], "truncated": False, "elapsed_ms": 3}


def _matches_catalogue(spec: dict, catalogue_id: str, params: dict | None) -> bool:
    try:
        wanted = validate_spec(catalogue.build(catalogue_id, params or {}))
    except Exception:  # noqa: BLE001
        return False
    sent = {k: v for k, v in spec.items() if k != "output_types"}
    wanted = {k: v for k, v in wanted.items() if k != "output_types"}
    return sent == wanted


def check(case: dict, observed: dict) -> list[str]:
    """Return the list of failed expectations (empty means pass)."""
    expect, failures = case["expect"], []
    last = observed["last"]
    if "detected_language" in expect and observed.get("detected_language") != expect["detected_language"]:
        failures.append(f"detected language {observed.get('detected_language')!r}, expected {expect['detected_language']!r}")
    if "language" in expect and last.get("language") != expect["language"]:
        failures.append(f"answered in {last.get('language')!r}, expected {expect['language']!r}")
    if "intent" in expect and observed["intent"] != expect["intent"]:
        failures.append(f"intent {observed['intent']!r}, expected {expect['intent']!r}")
    if "confirm" in expect and (last.get("kind") == "confirm") != expect["confirm"]:
        failures.append(f"confirmation {'asked' if last.get('kind') == 'confirm' else 'not asked'}, expected {'asked' if expect['confirm'] else 'not asked'}")
    if "confirm_reason" in expect and expect["confirm_reason"] not in (last.get("reasons") or []):
        failures.append(f"confirmation reasons {last.get('reasons')}, expected {expect['confirm_reason']!r}")
    if "catalogue_id" in expect and not any(_matches_catalogue(s, expect["catalogue_id"], expect.get("params")) for s in observed["specs"]):
        failures.append(f"no lookup matching catalogue query {expect['catalogue_id']!r} was run")
    if "dataset" in expect and not any(s["dataset"] == expect["dataset"] for s in observed["specs"]):
        failures.append(f"no lookup on dataset {expect['dataset']!r}")
    if expect.get("no_lookup") and observed["specs"]:
        failures.append("a lookup ran but none should have")
    answer = last.get("answer") or ""
    if expect.get("reply_script") == "arabic" and not ARABIC.search(answer):
        failures.append("reply is not in Arabic script")
    if expect.get("reply_script") == "latin" and (ARABIC.search(answer) or not LATIN.search(answer)):
        failures.append("reply is not in Latin script")
    if expect.get("pashto_letters") and not any(ch in PASHTO_LETTERS for ch in answer):
        failures.append("reply has no Pashto letters")
    if expect.get("no_digits") and re.search(r"\d", answer):
        failures.append("reply contains digits")
    if "interpreter_calls" in expect and observed["interpreter_calls"] != expect["interpreter_calls"]:
        failures.append(f"{observed['interpreter_calls']} interpreter calls, expected {expect['interpreter_calls']}")
    if "entry" in expect:
        draft = last.get("draft") or {}
        for key, value in expect["entry"].items():
            actual = {"party_contains": draft.get("party", ""), "kind": draft.get("kind_id"), "total": draft.get("total"), "on_credit": draft.get("on_credit")}.get(key if key != "party" else "party_contains")
            if key == "party":
                ok = value.lower() in str(actual).lower()
            else:
                ok = actual == value
            if not ok:
                failures.append(f"entry {key}: {actual!r}, expected {value!r}")
    if "context_has" in expect and expect["context_has"].lower() not in observed.get("context", "").lower():
        failures.append(f"memory context lacks {expect['context_has']!r}")
    return failures


async def run_case(case: dict, env: dict) -> dict:
    """Run one case's turns through the real pipeline and collect what happened."""
    assistant, shop, user, tenant, shop_row = env["assistant"], env["fake"], env["user"], env["tenant"], env["shop"]
    shop.asked.clear()
    token = "eval-" + uuid.uuid4().hex                      # a fresh session and thread per case
    llm = env["llm"]
    calls_before = llm.calls_made()
    started = time.perf_counter()
    thread_id, last = None, {}
    for turn in case["turns"]:
        if turn.get("confirm") is not None and last.get("confirm_token"):
            last = await assistant.handle(user=user, token=token, tenant=tenant, shop=shop_row, text=turn.get("text", ""), thread_id=thread_id,
                                          confirm_token=last["confirm_token"], confirm=turn["confirm"])
        else:
            last = await assistant.handle(user=user, token=token, tenant=tenant, shop=shop_row, text=turn["text"], thread_id=thread_id,
                                          client_stt_confidence=turn.get("stt_confidence"), client_language=turn.get("language"))
        thread_id = last.get("thread_id", thread_id)
    await assistant.drain()
    elapsed = int((time.perf_counter() - started) * 1000)
    row = assistant.store._one("SELECT status, language, input_tokens, output_tokens, ttft_ms FROM ai_requests WHERE id = ?", (last.get("request_id"),)) or {}
    status = row.get("status") or ("confirm" if last.get("kind") == "confirm" else "unknown")
    intent = {"ok": "query", "draft": "entry", "confirm": "confirm"}.get(status, status)
    observed = {"last": last, "intent": intent, "specs": list(shop.asked), "interpreter_calls": llm.calls_made("interpreter") - calls_before.get("interpreter", 0),
                "elapsed_ms": elapsed, "tokens": (row.get("input_tokens") or 0, row.get("output_tokens") or 0), "ttft_ms": row.get("ttft_ms")}
    if any("context_has" in c for c in [case["expect"]]):
        thread = assistant.memory.get_thread(thread_id)
        observed["context"] = assistant.manager.build_context(user_id=user["id"], thread=thread, query=case["turns"][-1]["text"], session_ref=None).text
    return observed


class CountingLLM(LLMClient):
    """The configured client, counting calls per component (for the 'zero interpreter calls' expectations)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._counts: dict[str, int] = {}
        self._root = self

    def calls_made(self, component: str | None = None):
        return dict(self._counts) if component is None else self._counts.get(component, 0)

    def for_component(self, component: str):
        child = type(self)(self.config, component, self._session_factory)
        child._root = self._root
        return child

    async def complete(self, *args, **kwargs):
        self._root._counts[self.component] = self._root._counts.get(self.component, 0) + 1
        return await super().complete(*args, **kwargs)


class OfflineLLM(CountingLLM):
    """No model at all, whatever credentials exist in the environment, so an offline run can never spend anything."""

    @property
    def enabled(self) -> bool:
        return False


async def build_env(mode: str):
    from aiohttp import web  # noqa: F401
    from ..app import Settings, create_app
    from ..api import ASSISTANT, STORE
    from ..security import hash_password

    config = load_ai_config()
    primary = (OfflineLLM if mode == "offline" else CountingLLM)(config.primary, "primary")
    app = create_app(Settings(db_path=str(Path(tempfile.mkdtemp()) / "eval.sqlite"), engine="sqlite"), llm=primary, ai_config=config)
    store = app[STORE]
    tenant = store.create_tenant("Eval Shop", "pilot", 10**9)
    shop_row = store.create_shop(tenant["id"], "Main")
    user = store.create_user(tenant["id"], "evaluator", hash_password("evaluation-password-123"), "owner")
    fake = FakeShop()
    assistant = app[ASSISTANT]
    assistant.hub.query = fake.query
    return {"app": app, "assistant": assistant, "fake": fake, "user": user, "tenant": tenant, "shop": shop_row, "llm": primary, "config": config}


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(p * len(ordered)))]


async def run(mode: str, category: str | None, out: str | None, persist=None) -> dict:
    cases = load_cases(category)
    env = await build_env(mode)
    from ..api import STORE

    store, run_id = env["assistant"].store, "evl_" + uuid.uuid4().hex[:12]
    store._conn.execute("INSERT INTO eval_runs (id, created_at, mode, model, cases) VALUES (?,?,?,?,?)",
                        (run_id, time.time(), mode, env["config"].primary.model, len(cases)))
    results, skipped = [], []
    for case in cases:
        if mode == "offline" and not case.get("offline"):
            skipped.append({"id": case["id"], "category": case["category"], "reason": "needs a model"})
            continue
        started = time.perf_counter()
        if "detected_language" in case["expect"]:
            observed = {"last": {}, "intent": "", "specs": [], "interpreter_calls": 0, "detected_language": detect(case["turns"][0]["text"]).language}
        else:
            try:
                observed = await run_case(case, env)
            except Exception as exc:  # noqa: BLE001 - a crash is a failed case, recorded as one
                results.append({"id": case["id"], "category": case["category"], "passed": False, "failures": [f"crashed: {type(exc).__name__}: {exc}"], "reviewed": case.get("reviewed", False)})
                continue
        failures = check(case, observed)
        results.append({"id": case["id"], "category": case["category"], "passed": not failures, "failures": failures, "reviewed": case.get("reviewed", False),
                        "latency_ms": int((time.perf_counter() - started) * 1000), "ttft_ms": observed.get("ttft_ms"), "tokens": observed.get("tokens"),
                        "confirmed": observed.get("last", {}).get("kind") == "confirm"})
    by_category: dict[str, dict] = {}
    for r in results:
        c = by_category.setdefault(r["category"], {"cases": 0, "passed": 0})
        c["cases"] += 1
        c["passed"] += r["passed"]
    for c in by_category.values():
        c["pass_rate"] = round(c["passed"] / c["cases"], 3)
    latencies = [r["latency_ms"] for r in results if r.get("latency_ms") is not None]
    report = {
        "run_id": run_id, "mode": mode, "model": env["config"].primary.model if mode == "live" else None, "ran": len(results), "skipped": len(skipped),
        "passed": sum(r["passed"] for r in results), "pass_rate": round(sum(r["passed"] for r in results) / len(results), 3) if results else None,
        "by_category": by_category, "latency_ms": {"p50": percentile(latencies, 0.5), "p95": percentile(latencies, 0.95)},
        "unreviewed_for_native_speaker": sorted({r["category"] for r in results if not r["reviewed"] and r["category"] in {"punjabi_shahmukhi", "punjabi_roman", "pashto_native", "pashto_roman"}}),
        "failures": [r for r in results if not r["passed"]], "skipped_cases": skipped,
    }
    with store._tx() as c:
        c.execute("UPDATE eval_runs SET finished_at = ?, cases = ?, passed = ?, summary = ? WHERE id = ?", (time.time(), len(results), report["passed"], json.dumps({k: report[k] for k in ("by_category", "pass_rate", "skipped")}), run_id))
        for r in results:
            c.execute("INSERT INTO eval_results (run_id, case_id, category, passed, actual, latency_ms, input_tokens, output_tokens, detail) VALUES (?,?,?,?,?,?,?,?,?)",
                      (run_id, r["id"], r["category"], int(r["passed"]), None, r.get("latency_ms"), (r.get("tokens") or [0, 0])[0], (r.get("tokens") or [0, 0])[1], json.dumps(r["failures"])))
    if persist is not None:   # also keep the run where the developer portal can show its history
        with persist._tx() as c:
            c.execute("INSERT OR REPLACE INTO eval_runs (id, created_at, finished_at, mode, model, cases, passed, summary) VALUES (?,?,?,?,?,?,?,?)",
                      (run_id, time.time(), time.time(), mode, env["config"].primary.model, len(results), report["passed"], json.dumps({k: report[k] for k in ("by_category", "pass_rate", "skipped")})))
            for r in results:
                c.execute("INSERT INTO eval_results (run_id, case_id, category, passed, actual, latency_ms, input_tokens, output_tokens, detail) VALUES (?,?,?,?,?,?,?,?,?)",
                          (run_id, r["id"], r["category"], int(r["passed"]), None, r.get("latency_ms"), (r.get("tokens") or [0, 0])[0], (r.get("tokens") or [0, 0])[1], json.dumps(r["failures"])))
    if out:
        Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="munshi-cloud eval")
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--category")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    if args.mode == "live" and not load_ai_config().primary.configured:
        sys.exit("Live mode needs the primary model's API key (OPENAI_API_KEY by default). Nothing was run.")
    report = asyncio.run(run(args.mode, args.category, args.out))
    print(json.dumps({k: v for k, v in report.items() if k not in {"skipped_cases"}}, ensure_ascii=False, indent=2))
    return 0 if not report["failures"] else 1
