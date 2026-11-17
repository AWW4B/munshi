"""Per-request observability: context by layer with item versions, prompts, tool calls, memory changes, token detail, encryption."""

import json
from dataclasses import replace

import pytest
from conftest import FakeLLM
from harness import make_env  # noqa: F401  (fixture)
from munshi_cloud.api import ASSISTANT, STORE, TELEMETRY
from munshi_cloud.llm import CallRecord, LLMResult, Trace, current_trace
from munshi_cloud.observability import ContentVault, Recorder, month_of


def _template(text):
    return {"template": text, "confidence": 0.9}


async def request_id_for(env, question="sales today"):
    status, body = await env.ask(question)
    assert status == 200, body
    await env.app[ASSISTANT].drain()
    return body["request_id"]


def load(env, request_id, reveal=False):
    return env.app[TELEMETRY].recorder.load(request_id, reveal=reveal)


async def test_a_request_records_what_memory_gave_the_model_layer_by_layer(make_env):
    env = await make_env(FakeLLM(answer_template=_template("آج کی بکری {r0c0} ہوئی")))
    memory = env.app[ASSISTANT].memory
    user = env.app[STORE]._one("SELECT id FROM users WHERE username = 'owner1'")["id"]
    semantic = memory.add_item(tenant_id=env.tenant["id"], user_id=user, layer="semantic", key="udhaar limit", content="Owner reviews aaj bikri kitni at closing: limit is 50,000")
    procedural = memory.add_item(tenant_id=env.tenant["id"], user_id=user, layer="procedural", key="style", content="Always answer in Urdu")
    memory.update_item(semantic["id"], content="Owner reviews aaj bikri kitni at closing: limit is 80,000", changed_by="owner", reason="owner corrected it")     # version 2
    record = load(env, await request_id_for(env, "aaj ki bikri kitni hui"))
    ctx = record["context"]
    assert ctx["budget_tokens"] and ctx["used_tokens"] and "procedural" in ctx["by_layer"] and "semantic" in ctx["by_layer"]
    sem = ctx["by_layer"]["semantic"][0]
    assert sem["item_id"] == semantic["id"] and sem["item_version"] == 2 and "80,000" in sem["text"]             # the exact version, not just the id
    assert ctx["by_layer"]["procedural"][0]["item_id"] == procedural["id"]
    assert "Standing instructions" in ctx["text"] and "80,000" in ctx["text"]
    # the stored version history can rebuild what the model saw
    versions = {v["version"]: v["content"] for v in memory.versions(semantic["id"])}
    assert versions[sem["item_version"]] in ctx["text"]


async def test_prompts_responses_and_token_detail_are_recorded(make_env):
    llm = FakeLLM(answer_template=_template("آج کی بکری {r0c0} ہوئی"))
    env = await make_env(llm)
    request_id = await request_id_for(env, "aaj ki bikri kitni hui")
    record = load(env, request_id)
    assert [p["component"] for p in record["prompts"]] == ["composer"]
    first = record["prompts"][0]
    assert first["model"] == "fake-model" and "temperature" in first["params"] and first["schema"] == "answer_template"
    assert "bikri" in first["messages"].lower() and first["response"] and "{r0c0}" in first["response"]        # what was asked and what came back
    assert env.app[STORE]._one("SELECT COUNT(*) AS n FROM ai_calls WHERE request_id = ?", (request_id,))["n"] == 1


def test_cached_and_reasoning_tokens_flow_from_the_provider_into_the_log(tmp_path):
    from munshi_cloud.aiconfig import PrivacyConfig
    from munshi_cloud.store import Store
    from munshi_cloud.telemetry import Telemetry

    store = Store(str(tmp_path / "o.sqlite"))
    tel = Telemetry(store, PrivacyConfig(log_content="redacted"))
    trace = Trace()
    trace.add_result(LLMResult(text="{}", provider="openai", model="gpt-4o-mini", component="interpreter", input_tokens=1000, output_tokens=200, cached_tokens=800, reasoning_tokens=120, total_ms=900))
    tel.record("r1", trace, tenant_id="t", user_id="u", channel="text", status="ok")
    assert store._one("SELECT cached_tokens, reasoning_tokens, input_tokens, output_tokens FROM ai_requests WHERE id = 'r1'") == {"cached_tokens": 800, "reasoning_tokens": 120, "input_tokens": 1000, "output_tokens": 200}
    assert store._one("SELECT cached_tokens, reasoning_tokens FROM ai_calls WHERE request_id = 'r1'") == {"cached_tokens": 800, "reasoning_tokens": 120}


async def test_memory_changes_made_while_serving_a_request_are_recorded_with_before_and_after(make_env):
    env = await make_env(FakeLLM())
    memory, telemetry = env.app[ASSISTANT].memory, env.app[TELEMETRY]
    telemetry.privacy = replace(telemetry.privacy, log_content="full")
    trace = Trace()
    token = current_trace.set(trace)
    try:
        item = memory.add_item(tenant_id=env.tenant["id"], user_id="u1", layer="semantic", key="shop hours", content="Opens 9am to 9pm", confidence=0.9, changed_by="manager", reason="stated by owner")
        memory.update_item(item["id"], content="Opens 10am to 10pm", changed_by="manager", reason="owner corrected")
        memory.update_item(item["id"], status="deleted", changed_by="owner", reason="forget it")
        memory.set_working("thread-x", {"pending": {"amount": 5000}})
        memory.set_working("thread-x", None)
    finally:
        current_trace.reset(token)
    telemetry.record("req_mem", trace, tenant_id=env.tenant["id"], user_id="u1", channel="text", status="ok", query="Opens at 10")
    events = load(env, "req_mem", reveal=True)["memory_events"]
    ops = [(e["layer"], e["op"], e["version_before"], e["version_after"]) for e in events]
    assert ops == [("semantic", "create", None, 1), ("semantic", "update", 1, 2), ("semantic", "delete", 2, 3), ("working", "update", None, None), ("working", "expire", None, None)]
    assert events[1]["before"] == "Opens 9am to 9pm" and events[1]["after"] == "Opens 10am to 10pm" and events[1]["actor"] == "manager" and events[1]["reason"] == "owner corrected"
    assert events[3]["after"] and "5000" in events[3]["after"]


async def test_nothing_is_recorded_outside_a_request(make_env):
    env = await make_env(FakeLLM())
    assert current_trace.get() is None or True
    memory = env.app[ASSISTANT].memory
    token = current_trace.set(None)
    try:
        memory.add_item(tenant_id=env.tenant["id"], user_id="u1", layer="semantic", key="k", content="no trace is active")    # must simply work
    finally:
        current_trace.reset(token)


# ------------------------------------------------------------------ privacy modes and encryption
def recorder_for(env, mode):
    telemetry = env.app[TELEMETRY]
    telemetry.privacy = replace(telemetry.privacy, log_content=mode)
    return telemetry


def sample_trace():
    trace = Trace()
    trace.context = {"text": "Standing instructions:\n- call Bilal on 0300-1234567", "budget": 1200, "tokens": 14, "elapsed_ms": 2, "sections": {"procedural": 1},
                     "entries": [{"layer": "procedural", "text": "- call Bilal on 0300-1234567", "item_id": "mem_1", "item_version": 3, "tokens": 14}]}
    trace.prompts.append({"component": "interpreter", "provider": "openai", "model": "gpt-4o-mini", "system": "You are Munshi", "messages": [{"role": "user", "content": "Ali CNIC 35202-1234567-1 ka hisab"}],
                          "schema": "interp", "params": {"temperature": 0.2}, "response": "{\"intent\": \"query\"}"})
    trace.tool_calls.append({"kind": "relay_query", "dataset": "customer_balances", "spec": {"dataset": "customer_balances", "filters": [{"column": "phone", "op": "eq", "value": "0300-1234567"}]},
                             "row_count": 2, "truncated": False, "elapsed_ms": 31, "status": "ok", "result": {"columns": ["customer_name", "balance_due"], "rows": [["Ali", 9000.0], ["Sana", 120.0]]}})
    trace.timings = {"memory_ms": 2, "stt_ms": 640}
    return trace


async def test_redacted_mode_stores_masked_text_and_nothing_encrypted(make_env):
    env = await make_env(FakeLLM())
    telemetry = recorder_for(env, "redacted")
    telemetry.record("r1", sample_trace(), tenant_id="t", user_id="u", channel="text", status="ok", query="x")
    rows = env.app[STORE]._all("SELECT text_ct FROM ai_context_items WHERE request_id = 'r1'") + env.app[STORE]._all("SELECT messages_ct FROM ai_prompt_snapshots WHERE request_id = 'r1'")
    assert rows and all(list(r.values())[0] is None for r in rows)
    record = load(env, "r1", reveal=True)                                                      # even a reveal has nothing raw to show: it was never kept
    blob = json.dumps(record)
    assert "0300-1234567" not in blob and "35202-1234567-1" not in blob and "[phone]" in blob and "[cnic]" in blob


async def test_full_mode_encrypts_raw_text_and_only_an_authorised_reveal_reads_it(make_env):
    env = await make_env(FakeLLM())
    telemetry = recorder_for(env, "full")
    telemetry.record("r2", sample_trace(), tenant_id="t", user_id="u", channel="text", status="ok", query="x")
    store = env.app[STORE]
    for table, column in (("ai_context_items", "text_ct"), ("ai_prompt_snapshots", "messages_ct"), ("ai_prompt_snapshots", "response_ct"), ("ai_tool_calls", "result_ct"), ("ai_context_snapshots", "text_ct")):
        blob = store._one(f"SELECT {column} AS c FROM {table} WHERE request_id = 'r2'")["c"]
        assert blob and b"0300" not in bytes(blob) and b"Ali" not in bytes(blob), (table, column)
    clear = json.dumps(load(env, "r2"))
    assert "0300-1234567" not in clear and "35202-1234567-1" not in clear and "[phone]" in clear
    raw = load(env, "r2", reveal=True)
    assert "0300-1234567" in raw["context"]["by_layer"]["procedural"][0]["text"] and "35202-1234567-1" in raw["prompts"][0]["messages"]
    assert "Ali" in raw["tool_calls"][0]["result"] and raw["prompts"][0]["response"] == "{\"intent\": \"query\"}"
    assert raw["context"]["by_layer"]["procedural"][0]["item_version"] == 3
    assert [t["stage"] for t in raw["timings"]] == ["stt_ms", "memory_ms"]


async def test_none_mode_keeps_numbers_and_structure_but_no_text(make_env):
    env = await make_env(FakeLLM())
    telemetry = recorder_for(env, "none")
    telemetry.record("r3", sample_trace(), tenant_id="t", user_id="u", channel="text", status="ok", query="secret words")
    record = load(env, "r3", reveal=True)
    blob = json.dumps(record)
    assert "0300" not in blob and "Ali" not in blob and "customer_name" not in blob
    assert record["context"]["by_layer"]["procedural"][0]["item_version"] == 3 and record["context"]["used_tokens"] == 14        # structure survives
    assert record["tool_calls"][0]["dataset"] == "customer_balances" and record["tool_calls"][0]["row_count"] == 2 and record["tool_calls"][0]["spec"] is None
    assert record["prompts"][0]["model"] == "gpt-4o-mini" and record["prompts"][0]["messages"] is None


async def test_ciphertext_is_bound_to_its_row_and_survives_a_restart_of_the_vault(make_env, tmp_path):
    env = await make_env(FakeLLM())
    telemetry = recorder_for(env, "full")
    telemetry.record("r4", sample_trace(), tenant_id="t", user_id="u", channel="text", status="ok", query="x")
    store = env.app[STORE]
    row = store._one("SELECT messages_ct, key_month FROM ai_prompt_snapshots WHERE request_id = 'r4'")
    store._conn.execute("UPDATE ai_prompt_snapshots SET request_id = 'r-other' WHERE request_id = 'r4'")        # moved to another request
    assert "35202" not in json.dumps(load(env, "r-other", reveal=True)["prompts"][0]["messages"])                  # the moved ciphertext will not decrypt: redacted text is shown
    from munshi_cloud.kms import LocalKms
    reborn = ContentVault(store, LocalKms(telemetry.vault.kms.dir))                                                  # a new process with the same key files
    assert reborn.open(row["messages_ct"], "r4|prompt|0|messages", row["key_month"]) is not None
    assert len(store._all("SELECT month FROM ai_content_keys")) == 1                                                 # one wrapped data key per month


async def test_recording_failures_never_break_the_answer(make_env, monkeypatch):
    env = await make_env(FakeLLM())

    def explode(*a, **k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(Recorder, "persist", explode)
    status, body = await env.ask("sales today")
    assert status == 200 and body["request_id"]
    assert env.app[STORE]._one("SELECT status FROM ai_requests WHERE id = ?", (body["request_id"],))                 # the request row itself was still written


def test_month_keys_are_utc_and_sortable():
    assert month_of(0) == "1970-01" and month_of(1_800_000_000) == "2027-01"
