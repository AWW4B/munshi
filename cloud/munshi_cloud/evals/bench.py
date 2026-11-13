"""`python -m munshi_cloud bench`: measured latency and overheads.

Everything here is measured, not estimated. Scenarios that need a provider (the model, speech) are reported as "not measured" when
no key is configured; they are never filled in with plausible numbers. Conditions (machine, Python, model) are part of the output,
so a number can be read in context.
"""

from __future__ import annotations

import asyncio
import json
import platform
import statistics
import sys
import time
import uuid

from ..aiconfig import load_ai_config
from .runner import build_env, percentile

WARMUP, RUNS = 3, 50


def summarise(samples_ms: list[float]) -> dict:
    return {"runs": len(samples_ms), "p50_ms": round(percentile(samples_ms, 0.5), 2), "p95_ms": round(percentile(samples_ms, 0.95), 2),
            "max_ms": round(max(samples_ms), 2), "mean_ms": round(statistics.mean(samples_ms), 2)}


async def timed(fn, runs=RUNS, warmup=WARMUP) -> list[float]:
    out = []
    for i in range(warmup + runs):
        start = time.perf_counter()
        result = fn()
        if asyncio.iscoroutine(result):
            await result
        if i >= warmup:
            out.append((time.perf_counter() - start) * 1000)
    return out


async def run() -> dict:
    env = await build_env("offline")
    assistant, user, tenant, shop = env["assistant"], env["user"], env["tenant"], env["shop"]
    memory, manager = assistant.memory, assistant.manager
    report: dict = {"conditions": {"platform": platform.platform(), "python": sys.version.split()[0], "cpu": platform.processor() or "unknown",
                                   "model": load_ai_config().primary.model, "network": "none (in-process, no provider calls)"}, "scenarios": {}}
    scenarios = report["scenarios"]

    # 1. a catalogue question, English: the whole pipeline with no model call, the shop computer stubbed
    async def ask():
        await assistant.handle(user=user, token="bench-" + uuid.uuid4().hex, tenant=tenant, shop=shop, text="sales today")
    scenarios["catalogue_question_english_end_to_end"] = {**summarise(await timed(ask)), "note": "pipeline overhead only: language, memory context, catalogue match, spec validation, "
                                                                                              "stubbed agent reply, answer text, thread and request log writes"}

    # 2. memory retrieval with a full memory and a long thread
    thread = memory.open_thread(tenant["id"], user["id"])
    for i in range(200):
        memory.add_item(tenant_id=tenant["id"], user_id=user["id"], layer="semantic" if i % 3 else "procedural", key=f"k{i}",
                        content=f"Fact {i}: the owner prefers item{i % 17} and customer name{i} with amounts in lakh and Roman Urdu answers", priority=(i % 10) / 10)
    for i in range(30):
        memory.add_message(thread["id"], "user" if i % 2 == 0 else "assistant", f"message number {i} about udhaar and stock and aaj ki bikri", tokens=40)
    fresh = memory.get_thread(thread["id"])
    contexts = []

    def retrieve():
        contexts.append(manager.build_context(user_id=user["id"], thread=fresh, query="aaj ka udhaar item3 lakh", session_ref=None))
    scenarios["memory_retrieval_200_items_30_messages"] = {**summarise(await timed(retrieve, 200)), "package_tokens": contexts[-1].tokens, "budget_tokens": assistant.config.memory.context_budget_tokens,
                                                           "target": "p95 under 15 ms"}

    # 3. the cost of asking "does this thread need compacting?" on every request
    scenarios["compaction_check_per_request"] = summarise(await timed(lambda: assistant.compaction.should_compact(fresh), 500))

    # 4. language identification
    from ..language import detect
    texts = ["aaj ki bikri kitni hui", "آج کتنی بکری ہوئی؟", "Who owes me the most?", "tusi dasso kehde gahak ne sab ton vadh udhaar dena ae", "نن ورځ څومره خرڅلاو شوی دی؟"]
    scenarios["language_identification"] = summarise(await timed(lambda: [detect(t) for t in texts], 500))
    scenarios["language_identification"]["note"] = f"per batch of {len(texts)} sentences"

    # 5. request log write
    from ..llm import Trace
    telemetry = assistant.telemetry
    scenarios["request_log_write"] = summarise(await timed(lambda: telemetry.record("req_" + uuid.uuid4().hex[:16], Trace(), tenant_id=tenant["id"], user_id=user["id"], channel="text",
                                                                                    query="bench", status="ok"), 200))

    # what needs a provider
    configured = load_ai_config()
    for name, ready in (("interpreter_ttft_and_total", configured.primary.configured), ("composer_ttft_and_total", configured.primary.configured),
                        ("supervisor_run", configured.memory_manager.configured), ("compaction_run", configured.compaction.configured),
                        ("speech_to_text_5s_clip", configured.stt.configured), ("text_to_speech_120_chars", configured.tts.configured)):
        scenarios[name] = {"measured": False, "reason": "no key configured" if not ready else "needs a live run: use python -m munshi_cloud eval --mode live (it records TTFT, latency and tokens per case)"}
    return report


def main() -> int:
    report = asyncio.run(run())
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0
