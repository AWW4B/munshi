import json
import time

import pytest
from conftest import FakeLLM
from munshi_cloud.aiconfig import MemoryConfig, ModelConfig
from munshi_cloud.llm import LLMUnavailable, Trace
from munshi_cloud.memory import CompactionEngine, MemoryManager, MemoryStore
from munshi_cloud.memory.compaction import SUMMARY_SCHEMA, _extractive
from munshi_cloud.store import Store


@pytest.fixture
def mem(tmp_path):
    return MemoryStore(Store(str(tmp_path / "m.sqlite")))


def item(mem, user="u1", layer="semantic", key="k", content="c", **kw):
    return mem.add_item(tenant_id="t1", user_id=user, layer=layer, key=key, content=content, **kw)


def manager(mem, llm=None, **cfg):
    return MemoryManager(mem, llm or FakeLLM(), MemoryConfig(**cfg))


def summary(**over):
    base = {"summary": "Owner asked about dues.", "user_instructions": [], "decisions": [], "active_tasks": [], "open_questions": [], "constraints": [],
            "preferences": [], "facts": [], "entities": [], "resolved": [], "language": "ur"}
    base.update(over)
    return base


# ------------------------------------------------------------------ layers


def test_durable_items_are_versioned_on_every_change(mem):
    m = item(mem, content="Prefers answers in Urdu", priority=0.7)
    assert m["version"] == 1 and m["status"] == "active"
    mem.update_item(m["id"], content="Prefers answers in Pashto", changed_by="user", reason="correction")
    mem.update_item(m["id"], status="deleted", changed_by="user")
    current = mem.get_item(m["id"])
    assert current["version"] == 3 and current["status"] == "deleted"
    history = mem.versions(m["id"])
    assert [v["version"] for v in history] == [1, 2, 3]
    assert history[1]["content"] == "Prefers answers in Pashto" and history[1]["changed_by"] == "user" and history[1]["reason"] == "correction"


def test_unknown_layer_is_refused(mem):
    with pytest.raises(ValueError):
        item(mem, layer="telepathic")


def test_episodic_items_expire(mem):
    live = item(mem, layer="episodic", content="Disputed Bilal balance", ttl_days=180)
    gone = item(mem, layer="episodic", content="Old event", ttl_days=180)
    with mem.db._tx() as c:
        c.execute("UPDATE memory_items SET expires_at = ? WHERE id = ?", (time.time() - 10, gone["id"]))
    assert [i["id"] for i in mem.items("u1")] == [live["id"]]
    assert mem.purge(unused_days=365) >= 1
    assert mem.get_item(gone["id"])["status"] == "deleted"


def test_unused_memories_are_purged_but_used_ones_survive(mem):
    stale, fresh = item(mem, content="stale"), item(mem, content="fresh")
    with mem.db._tx() as c:
        c.execute("UPDATE memory_items SET updated_at = ? WHERE id = ?", (time.time() - 400 * 86400, stale["id"]))
    mem.mark_used([fresh["id"]])
    mem.purge(unused_days=365)
    assert mem.get_item(stale["id"])["status"] == "deleted" and mem.get_item(fresh["id"])["status"] == "active"


def test_session_memory_expires(mem):
    mem.update_session("sess", "u1", {"language": "pa"}, ttl_hours=12)
    assert mem.session("sess")["language"] == "pa"
    with mem.db._tx() as c:
        c.execute("UPDATE session_memory SET expires_at = ?", (time.time() - 1,))
    assert mem.session("sess") == {} and mem.session(None) == {}


def test_working_memory_expires_and_clears(mem):
    t = mem.open_thread("t1", "u1")
    mem.set_working(t["id"], {"pending": {"token": "abc"}}, ttl_minutes=30)
    assert mem.working(mem.get_thread(t["id"]))["pending"]["token"] == "abc"
    mem.set_working(t["id"], {"pending": {"token": "abc"}}, ttl_minutes=-1)
    assert mem.working(mem.get_thread(t["id"])) == {}
    mem.set_working(t["id"], {"x": 1})
    mem.set_working(t["id"], None)
    assert mem.working(mem.get_thread(t["id"])) == {}


def test_forget_user_removes_every_layer_and_nothing_else(mem):
    item(mem, user="u1", content="mine"), item(mem, user="u2", content="theirs")
    t1, t2 = mem.open_thread("t1", "u1"), mem.open_thread("t1", "u2")
    mem.add_message(t1["id"], "user", "hello", tokens=3)
    mem.update_session("s1", "u1", {"a": 1})
    mem.add_feedback("u1", "down")
    mem.forget_user("u1")
    assert mem.items("u1") == [] and mem.threads("u1") == [] and mem.session("s1") == {} and mem.unprocessed_feedback("u1") == []
    assert mem.db._one("SELECT COUNT(*) AS n FROM thread_messages")["n"] == 0
    assert mem.search("u1", "mine") == {} and len(mem.items("u2")) == 1 and mem.get_thread(t2["id"])


def test_threads_are_reused_when_recent_and_scoped_to_their_owner(mem):
    t = mem.open_thread("t1", "u1")
    assert mem.open_thread("t1", "u1")["id"] == t["id"]               # recent open thread continues
    assert mem.open_thread("t1", "u1", t["id"])["id"] == t["id"]
    assert mem.open_thread("t1", "u2", t["id"])["id"] != t["id"]      # someone else's thread id is never honoured
    with mem.db._tx() as c:
        c.execute("UPDATE threads SET updated_at = ? WHERE id = ?", (time.time() - 20 * 3600, t["id"]))
    assert mem.open_thread("t1", "u1")["id"] != t["id"]               # idle for more than 12 hours: a new thread


# ------------------------------------------------------------------ retrieval


def test_search_finds_urdu_script_and_roman_text(mem):
    urdu = item(mem, content="مالک کو جواب پشتو میں چاہیے")
    roman = item(mem, content="Owner calls Rehman Medicos by the nickname Rehman bhai")
    item(mem, content="Shop closes on Fridays")
    assert urdu["id"] in mem.search("u1", "پشتو میں")
    assert roman["id"] in mem.search("u1", "rehman bhai ka udhaar")
    assert mem.search("u1", "") == {} and mem.search("u1", '" OR 1=1 --') is not None   # query text cannot break the FTS syntax


def test_search_is_scoped_to_the_user_and_ignores_deleted_items(mem):
    mine = item(mem, user="u1", content="prefers lakh units")
    item(mem, user="u2", content="prefers lakh units")
    assert set(mem.search("u1", "lakh")) == {mine["id"]}
    mem.update_item(mine["id"], status="deleted")
    assert mem.search("u1", "lakh") == {}


def test_context_package_respects_the_budget_and_orders_sections(mem):
    mgr = manager(mem, context_budget_tokens=60)
    item(mem, layer="procedural", key="units", content="Always show amounts in lakh", priority=0.9)
    for i in range(30):
        item(mem, content=f"Fact number {i} about the shop and its many customers", priority=0.5)
    thread = mem.open_thread("t1", "u1")
    package = mgr.build_context(user_id="u1", thread=thread, query="shop", session_ref=None)
    assert package.tokens <= 60 and package.text.startswith("Standing instructions:") and "lakh" in package.text
    assert package.elapsed_ms >= 0 and "procedural" in package.sections


def test_context_prefers_relevant_memories_and_records_usage(mem):
    mgr = manager(mem)
    relevant = item(mem, content="Rehman Medicos is the biggest wholesale customer", priority=0.3)
    other = item(mem, content="Shop opens at nine", priority=0.3)
    thread = mem.open_thread("t1", "u1")
    package = mgr.build_context(user_id="u1", thread=thread, query="rehman medicos balance", session_ref=None)
    assert package.text.index("Rehman") < package.text.index("opens")
    assert relevant["id"] in package.item_ids and mem.get_item(relevant["id"])["use_count"] == 1
    assert mem.get_item(other["id"])["use_count"] == 1   # also included (fits the budget), also counted


def test_episodic_memories_appear_only_when_relevant(mem):
    mgr = manager(mem)
    item(mem, layer="episodic", content="Disputed the Noor Hall balance on 3 November", ttl_days=180)
    thread = mem.open_thread("t1", "u1")
    assert "Disputed" not in mgr.build_context(user_id="u1", thread=thread, query="aaj ki bikri", session_ref=None).text
    assert "Disputed" in mgr.build_context(user_id="u1", thread=thread, query="noor hall balance", session_ref=None).text


def test_thread_summary_and_session_state_are_included(mem):
    mgr = manager(mem)
    t = mem.open_thread("t1", "u1")
    mem.save_summary(t["id"], summary(user_instructions=["Answer in Pashto"], active_tasks=[{"task": "Reminders to overdue customers", "status": "in progress", "next_step": "pick the list"}],
                                      open_questions=["Which customers count as overdue?"]), [], "run1")
    mem.update_session("s1", "u1", {"language": "ps", "recent_topics": ["top debtors", "low stock"]})
    package = mgr.build_context(user_id="u1", thread=mem.get_thread(t["id"]), query="x", session_ref="s1")
    for expected in ("Answer in Pashto", "Reminders to overdue customers", "Which customers count as overdue?", "language this session: ps", "top debtors"):
        assert expected in package.text


# ------------------------------------------------------------------ supervision (Instance A)


def op(**over):
    base = {"op": "add", "layer": "semantic", "key": "pref", "content": "Prefers answers in Pashto", "target_id": "", "priority": 0.6,
            "confidence": 0.9, "sensitive": False, "reason": ""}
    base.update(over)
    return base


def apply(mgr, *ops, user="u1"):
    return mgr.apply(list(ops), tenant_id="t1", user_id=user, source="manager", source_ref="thr")


def test_confident_new_memory_is_added_and_episodic_gets_a_ttl(mem):
    mgr = manager(mem)
    counts = apply(mgr, op(), op(layer="episodic", key="event", content="Asked for reminders to Noor Hall", confidence=0.9))
    assert counts["added"] == 2
    episodic = [i for i in mem.items("u1") if i["layer"] == "episodic"][0]
    assert episodic["expires_at"] and episodic["expires_at"] > time.time() + 170 * 86400


def test_duplicates_merge_instead_of_piling_up(mem):
    mgr = manager(mem)
    apply(mgr, op())
    counts = apply(mgr, op(content="Prefers answers in Pashto", key="other-key"), op(content="prefers answers in pashto", priority=0.95))
    assert counts["merged"] == 2 and len(mem.items("u1")) == 1 and mem.items("u1")[0]["priority"] == 0.95


def test_a_refined_fact_updates_the_old_item_with_a_version(mem):
    mgr = manager(mem)
    apply(mgr, op(key="language", content="Prefers answers in Urdu"))
    counts = apply(mgr, op(key="language", content="Prefers answers in Punjabi when asked in Punjabi", confidence=0.85))
    assert counts["updated"] == 1 and len(mem.items("u1")) == 1
    assert mem.items("u1")[0]["version"] == 2


def test_low_confidence_and_sensitive_memories_wait_for_the_owner(mem):
    mgr = manager(mem)
    counts = apply(mgr, op(confidence=0.5), op(key="health", content="Owner mentioned a family illness", confidence=0.95, sensitive=True))
    assert counts["pending"] == 2 and counts["added"] == 0 and mem.items("u1") == []
    assert len(mem.items("u1", statuses=("pending",))) == 2


def test_a_changed_fact_the_owner_confirmed_waits_for_the_owner(mem):
    mgr = manager(mem)
    confirmed = mgr.remember_explicit(tenant_id="t1", user_id="u1", content="Owner name is Bilal")
    counts = apply(mgr, op(key="owner_note", content="Owner name is Billu", confidence=0.8))
    pending = mem.items("u1", statuses=("pending",))
    assert counts["pending"] == 1 and pending[0]["source_ref"] == confirmed["id"]
    assert mem.get_item(confirmed["id"])["content"] == "Owner name is Bilal"   # untouched until the owner decides


def test_an_explicit_high_confidence_correction_overrides_with_a_version(mem):
    mgr = manager(mem)
    old = mgr.remember_explicit(tenant_id="t1", user_id="u1", content="Owner name is Bilal")
    apply(mgr, op(key="owner_note", content="Owner name is Billu", confidence=0.97))
    assert mem.get_item(old["id"])["content"] == "Owner name is Billu" and mem.get_item(old["id"])["version"] == 2


@pytest.mark.parametrize("secret", ["My PIN is 4821", "password is hunter2", "CNIC 35202-1234567-1", "card 4111 1111 1111 1111", "OTP 889900"])
def test_secret_like_content_is_never_stored(mem, secret):
    counts = apply(manager(mem), op(content=secret))
    assert counts["skipped"] == 1 and mem.items("u1", statuses=("active", "pending")) == []


def test_deleting_something_the_owner_confirmed_becomes_a_question(mem):
    mgr = manager(mem)
    confirmed = mgr.remember_explicit(tenant_id="t1", user_id="u1", content="Owner has a nickname for Noor Hall")
    counts = apply(mgr, op(op="delete", target_id=confirmed["id"], confidence=0.95, content=""))
    assert counts["pending"] == 1 and counts["deleted"] == 0 and mem.get_item(confirmed["id"])["status"] == "active"
    pending = mem.items("u1", statuses=("pending",))[0]
    assert pending["content"].startswith("Forget: ")
    mgr.confirm("u1", pending["id"])                    # the owner says yes
    assert mem.get_item(confirmed["id"])["status"] == "deleted"


def test_a_model_proposed_delete_of_a_model_memory_is_applied(mem):
    mgr = manager(mem)
    apply(mgr, op())
    target = mem.items("u1")[0]
    assert apply(mgr, op(op="delete", target_id=target["id"], confidence=0.9, content="")) ["deleted"] == 1


def test_operations_cannot_touch_another_users_memory(mem):
    mgr = manager(mem)
    other = item(mem, user="u2", content="theirs")
    apply(mgr, op(op="delete", target_id=other["id"], confidence=0.95, content=""))
    assert mem.get_item(other["id"])["status"] == "active"


def test_active_memories_are_capped(mem):
    mgr = manager(mem)
    ops = [op(key=f"k{i}", content=f"Distinct fact {i} unique-{i}-token", priority=i / 250) for i in range(20)]
    for batch in range(11):
        apply(mgr, *[op(key=f"k{batch}-{i}", content=f"Batch {batch} fact {i} uniq{batch}x{i}", priority=0.1 + i / 100) for i in range(20)])
    assert len(mem.items("u1")) <= 200


# ------------------------------------------------------------------ human in the loop and feedback


def test_confirming_a_pending_change_supersedes_the_old_item(mem):
    mgr = manager(mem)
    old = mgr.remember_explicit(tenant_id="t1", user_id="u1", content="Owner name is Bilal")
    apply(mgr, op(key="owner_note", content="Owner name is Billu", confidence=0.8))
    pending = mem.items("u1", statuses=("pending",))[0]
    confirmed = mgr.confirm("u1", pending["id"], content="Owner name is Billu Ahmed")
    assert confirmed["status"] == "active" and confirmed["content"] == "Owner name is Billu Ahmed" and confirmed["confidence"] >= 0.9
    assert mem.get_item(old["id"])["status"] == "superseded"
    assert mem.db._one("SELECT source FROM memory_items WHERE id = ?", (pending["id"],))["source"] == "user"


def test_rejecting_and_forgetting(mem):
    mgr = manager(mem)
    apply(mgr, op(confidence=0.5))
    pending = mem.items("u1", statuses=("pending",))[0]
    assert mgr.reject("u1", pending["id"]) and mem.get_item(pending["id"])["status"] == "rejected"
    live = mgr.remember_explicit(tenant_id="t1", user_id="u1", content="Shop opens at nine")
    assert mgr.reject("u1", live["id"]) and mem.get_item(live["id"])["status"] == "deleted"
    assert not mgr.reject("u2", live["id"]) and mgr.confirm("u2", live["id"]) is None   # not theirs


def test_explicit_owner_notes_are_certain(mem):
    note = manager(mem).remember_explicit(tenant_id="t1", user_id="u1", content="Always say Assalam o alaikum first", layer="procedural")
    assert note["confidence"] == 1.0 and note["source"] == "user" and note["layer"] == "procedural"


def test_repeated_thumbs_down_send_a_memory_back_to_the_owner(mem):
    mgr = manager(mem)
    m = item(mem, content="Reports should be weekly")
    for _ in range(3):
        mgr.record_feedback(user_id="u1", kind="down", request_id="r", thread_id=None, detail=None, memory_used=[m["id"]])
    assert mem.get_item(m["id"])["unhelpful"] == 3 and mem.get_item(m["id"])["status"] == "pending"
    helpful = item(mem, content="Prefers lakh")
    mgr.record_feedback(user_id="u1", kind="up", request_id="r", thread_id=None, detail=None, memory_used=[helpful["id"]])
    assert mem.get_item(helpful["id"])["helpful"] == 1 and mem.get_item(helpful["id"])["status"] == "active"


# ------------------------------------------------------------------ when the supervisor runs


@pytest.mark.parametrize(
    "text, expected",
    [
        ("yaad rakhna ke mujhe lakh mein batana", "signal"), ("remember that I close on Fridays", "signal"), ("mera naam Bilal hai", "signal"),
        ("یاد رکھنا میں جمعہ کو بند رہتا ہوں", "signal"), ("ہمیشہ پشتو میں جواب دیں", "signal"), ("yeh galat hai", "signal"),
        ("aaj ki bikri kitni hai", None), ("Who owes me the most?", None),
    ],
)
def test_supervisor_runs_only_on_signals(mem, text, expected):
    mgr = manager(mem)
    assert mgr.should_run(mem.open_thread("t1", "u1"), text, "u1") == expected


def test_supervisor_runs_on_feedback_and_periodically(mem):
    mgr = manager(mem, manager_every_n_turns=3)
    t = mem.open_thread("t1", "u1")
    assert mgr.should_run(t, "aaj ki bikri", "u1") is None
    mem.add_feedback("u1", "correction", detail="x")
    assert mgr.should_run(t, "aaj ki bikri", "u1") == "feedback"
    mem.mark_feedback_processed([f["id"] for f in mem.unprocessed_feedback("u1")])
    for _ in range(2):
        mem.add_message(t["id"], "user", "q", tokens=1)
    assert mgr.should_run(mem.get_thread(t["id"]), "q", "u1") == "periodic"


async def test_supervisor_run_applies_model_operations_and_resets_counters(mem):
    llm = FakeLLM(memory_ops={"operations": [op(content="Prefers answers in Pashto")], "needs_human": False, "note": ""})
    mgr = manager(mem, llm)
    t = mem.open_thread("t1", "u1")
    mem.add_message(t["id"], "user", "mujhe hamesha Pashto mein jawab chahiye", tokens=10)
    mem.add_feedback("u1", "correction", detail="meant Pashto")
    trace = Trace()
    outcome = await mgr.run(tenant_id="t1", user_id="u1", thread_id=t["id"], reason="signal", trace=trace)
    assert outcome["added"] == 1 and mem.get_thread(t["id"])["turns_since_manager"] == 0 and mem.unprocessed_feedback("u1") == []
    assert trace.calls[0].component == "memory_manager"
    prompt = llm.calls[0]["messages"][0]["content"]
    assert "Pashto mein jawab" in prompt and "meant Pashto" in prompt and "EXISTING MEMORIES" in prompt


# ------------------------------------------------------------------ compaction (Instance B)


def engine(mem, llm, window=2000, **cfg):
    cfg.setdefault("context_budget_tokens", 0)
    config = MemoryConfig(compaction_max_tokens=0, **cfg)
    return CompactionEngine(mem, llm, config, ModelConfig(context_window=window), primary_system_tokens=0)


def fill(mem, thread_id, n, tokens=100, owner_text="aaj ki bikri batao"):
    for i in range(n):
        mem.add_message(thread_id, "user" if i % 2 == 0 else "assistant", owner_text if i % 2 == 0 else f"jawab {i}", tokens=tokens)


def test_trigger_is_the_configured_fraction_of_the_window_with_an_absolute_cap(mem):
    llm = FakeLLM()
    e = CompactionEngine(mem, llm, MemoryConfig(compaction_max_tokens=0), ModelConfig(context_window=128_000))
    assert e.threshold_tokens == 76_800                                           # 60% of gpt-4o-mini's window, as requested
    capped = CompactionEngine(mem, llm, MemoryConfig(compaction_max_tokens=8_000), ModelConfig(context_window=128_000))
    assert capped.threshold_tokens == 8_000
    big = CompactionEngine(mem, llm, MemoryConfig(compaction_max_tokens=8_000), ModelConfig(model="gpt-6-luna"))
    assert big.threshold_tokens == 8_000 and CompactionEngine(mem, llm, MemoryConfig(compaction_max_tokens=0), ModelConfig(model="gpt-6-luna")).threshold_tokens == 630_000
    assert CompactionEngine(mem, llm, MemoryConfig(compaction_threshold=0.5, compaction_max_tokens=0), ModelConfig(context_window=1000)).threshold_tokens == 500


def test_no_compaction_below_the_threshold_and_it_fires_at_it(mem):
    t = mem.open_thread("t1", "u1")
    e = engine(mem, FakeLLM())
    fill(mem, t["id"], 11)                                              # 1,100 tokens < 1,200
    assert not e.should_compact(mem.get_thread(t["id"]))
    fill(mem, t["id"], 1)                                               # 1,200 tokens: at the 60% line of a 2,000-token window
    assert e.should_compact(mem.get_thread(t["id"]))


async def test_compaction_folds_old_messages_keeps_recent_ones_and_never_deletes(mem):
    t = mem.open_thread("t1", "u1")
    fill(mem, t["id"], 14)
    llm = FakeLLM(thread_summary=summary(summary="Owner asked for sales and dues.", user_instructions=["Answer in Pashto"],
                                         active_tasks=[{"task": "Reminders for overdue customers", "status": "in progress", "next_step": "choose customers"}]))
    result = await engine(mem, llm).compact(mem.get_thread(t["id"]), Trace())
    assert result["status"] == "ok" and result["version"] == 1 and result["tokens_after"] < result["tokens_before"]
    live = mem.messages(t["id"])
    assert len(live) == 6 and [m["id"] for m in live] == [m["id"] for m in mem.messages(t["id"], include_compacted=True)][-6:]
    assert len(mem.messages(t["id"], include_compacted=True)) == 14               # compacted messages are flagged, not removed
    thread = mem.get_thread(t["id"])
    assert thread["summary_version"] == 1 and json.loads(thread["summary_json"])["user_instructions"] == ["Answer in Pashto"]
    run = mem.runs()[0]
    assert run["status"] == "ok" and run["messages_compacted"] == 8 and run["threshold_tokens"] == 1200 and run["duration_ms"] is not None


async def test_summary_versions_accumulate_and_the_next_run_builds_on_the_previous_one(mem):
    t = mem.open_thread("t1", "u1")
    fill(mem, t["id"], 14)
    llm = FakeLLM(thread_summary=[summary(summary="first", decisions=["Use lakh units"]), summary(summary="second", decisions=["Use lakh units", "Remind on Monday"])])
    e = engine(mem, llm)
    await e.compact(mem.get_thread(t["id"]), Trace())
    fill(mem, t["id"], 10)
    await e.compact(mem.get_thread(t["id"]), Trace())
    assert [v["version"] for v in mem.summary_history(t["id"])] == [1, 2]
    second_prompt = llm.calls[1]["messages"][0]["content"]
    assert "PREVIOUS SUMMARY" in second_prompt and "Use lakh units" in second_prompt            # the earlier summary is an input


async def test_preservation_guard_restores_dropped_instructions_and_tasks(mem):
    t = mem.open_thread("t1", "u1")
    fill(mem, t["id"], 14)
    mem.save_summary(t["id"], summary(user_instructions=["Always answer in Pashto"], constraints=["Never message Noor Hall"],
                                      active_tasks=[{"task": "Weekly dues list", "status": "open", "next_step": "send"}]), [], "prev")
    llm = FakeLLM(thread_summary=summary(summary="Model forgot everything"))
    result = await engine(mem, llm).compact(mem.get_thread(t["id"]), Trace())
    saved = json.loads(mem.get_thread(t["id"])["summary_json"])
    assert "Always answer in Pashto" in saved["user_instructions"] and "Never message Noor Hall" in saved["constraints"]
    assert saved["active_tasks"][0]["task"] == "Weekly dues list" and result["quality"]["restored_items"] == 3


async def test_items_the_model_marks_resolved_are_allowed_to_go(mem):
    t = mem.open_thread("t1", "u1")
    fill(mem, t["id"], 14)
    mem.save_summary(t["id"], summary(active_tasks=[{"task": "Weekly dues list", "status": "open", "next_step": "send"}]), [], "prev")
    await engine(mem, FakeLLM(thread_summary=summary(resolved=["Weekly dues list was sent"]))).compact(mem.get_thread(t["id"]), Trace())
    assert json.loads(mem.get_thread(t["id"])["summary_json"])["active_tasks"] == []


async def test_quality_metrics_measure_coverage_of_names_and_numbers(mem):
    t = mem.open_thread("t1", "u1")
    for i in range(14):
        mem.add_message(t["id"], "user" if i % 2 == 0 else "assistant", "Bilal Medical owes 82000" if i % 2 == 0 else "ok", tokens=100)
    good = await engine(mem, FakeLLM(thread_summary=summary(summary="Bilal Medical owes 82000 rupees"))).compact(mem.get_thread(t["id"]), Trace())
    assert good["quality"]["coverage"] == 1.0 and good["quality"]["compression"] > 1
    t2 = mem.open_thread("t1", "u2")
    for i in range(14):
        mem.add_message(t2["id"], "user" if i % 2 == 0 else "assistant", "Bilal Medical owes 82000" if i % 2 == 0 else "ok", tokens=100)
    bad = await engine(mem, FakeLLM(thread_summary=summary(summary="Owner chatted"))).compact(mem.get_thread(t2["id"]), Trace())
    assert bad["quality"]["coverage"] < 0.5


async def test_malformed_output_is_retried_once_then_succeeds(mem):
    t = mem.open_thread("t1", "u1")
    fill(mem, t["id"], 14)
    llm = FakeLLM(thread_summary=["this is not json", summary(summary="ok")])
    assert (await engine(mem, llm).compact(mem.get_thread(t["id"]), Trace()))["status"] == "ok" and llm.count("thread_summary") == 2


async def test_failed_compaction_changes_nothing_and_backs_off(mem):
    t = mem.open_thread("t1", "u1")
    fill(mem, t["id"], 14)
    llm = FakeLLM(thread_summary=["bad", "still bad"])
    e = engine(mem, llm)
    result = await e.compact(mem.get_thread(t["id"]), Trace())
    assert result["status"] == "failed"
    thread = mem.get_thread(t["id"])
    assert len(mem.messages(t["id"])) == 14 and thread["summary_json"] is None and thread["compaction_failed_at"]
    assert mem.runs()[0]["status"] == "failed" and mem.runs()[0]["error"]
    assert not e.should_compact(thread)                                           # backing off for ten minutes
    with mem.db._tx() as c:
        c.execute("UPDATE threads SET compaction_failed_at = ?", (time.time() - 700,))
    assert e.should_compact(mem.get_thread(t["id"]))                              # the next trigger after the backoff retries


async def test_transport_failure_below_the_hard_limit_is_a_clean_failure(mem):
    t = mem.open_thread("t1", "u1")
    fill(mem, t["id"], 13)
    result = await engine(mem, FakeLLM(thread_summary=LLMUnavailable("down"))).compact(mem.get_thread(t["id"]), Trace())
    assert result["status"] == "failed" and len(mem.messages(t["id"])) == 13


async def test_at_the_hard_limit_a_model_free_fallback_keeps_the_window_safe(mem):
    t = mem.open_thread("t1", "u1")
    fill(mem, t["id"], 20, owner_text="Meri baat yaad rakhna: Bilal Medical ko udhaar nahi dena")   # 2,000 tokens >= 90% of 2,000
    mem.save_summary(t["id"], summary(user_instructions=["Answer in Pashto"]), [], "prev")
    e = engine(mem, FakeLLM(thread_summary=LLMUnavailable("down")))
    assert e.should_compact(mem.get_thread(t["id"]))
    result = await e.compact(mem.get_thread(t["id"]), Trace())
    assert result["status"] == "fallback" and result["tokens_after"] < result["tokens_before"]
    saved = json.loads(mem.get_thread(t["id"])["summary_json"])
    assert saved["user_instructions"] == ["Answer in Pashto"] and "Bilal Medical ko udhaar nahi dena" in saved["summary"]   # only the owner's own words


def test_extractive_fallback_returns_every_schema_field_and_invents_nothing():
    out = _extractive({}, [{"role": "user", "content": "Sirf Pashto mein jawab dena"}, {"role": "assistant", "content": "Jee zaroor"}])
    assert set(out) >= set(SUMMARY_SCHEMA["required"]) and "Jee zaroor" not in out["summary"] and "Sirf Pashto" in out["summary"]


async def test_nothing_to_fold_is_skipped(mem):
    t = mem.open_thread("t1", "u1")
    fill(mem, t["id"], 5, tokens=400)
    result = await engine(mem, FakeLLM()).compact(mem.get_thread(t["id"]), Trace())
    assert result["status"] == "skipped"


async def test_compaction_hands_durable_facts_to_the_memory_manager_without_a_model_call(mem):
    t = mem.open_thread("t1", "u1")
    fill(mem, t["id"], 14)
    mgr = manager(mem, FakeLLM())
    llm = FakeLLM(thread_summary=summary(preferences=["Prefers lakh units"], user_instructions=["Always greet with Assalam o alaikum"],
                                         facts=["Main supplier is Indus Healthcare"], decisions=["Remind Noor Hall on Monday"]))
    result = await engine(mem, llm).compact(mem.get_thread(t["id"]), Trace(), manager=mgr)
    # preference, instruction and decision are filed; the fact was inferred at 0.7 confidence, so it waits for the owner
    assert result["memory"]["added"] == 3 and result["memory"]["pending"] == 1 and mgr.llm.calls == []
    layers = {i["layer"]: i["content"] for i in mem.items("u1")}
    assert layers["procedural"].startswith("Always greet") and "lakh" in str(mem.items("u1")) and "episodic" in layers
    assert [i["content"] for i in mem.items("u1", statuses=("pending",))] == ["Main supplier is Indus Healthcare"]


# ------------------------------------------------------------------ continuity across sessions and threads


def test_a_preference_carries_into_a_new_thread_and_session_but_never_across_users(mem):
    mgr = manager(mem)
    apply(mgr, op(content="Wants answers in Pashto"))
    apply(mgr, op(layer="procedural", key="units", content="Show amounts in lakh", confidence=0.95))
    thread_1 = mem.open_thread("t1", "u1")
    mem.update_session("session-A", "u1", {"language": "ps"})
    first = mgr.build_context(user_id="u1", thread=thread_1, query="aaj ki bikri", session_ref="session-A")
    with mem.db._tx() as c:
        c.execute("UPDATE threads SET status = 'closed'")
    thread_2 = mem.open_thread("t1", "u1")
    second = mgr.build_context(user_id="u1", thread=thread_2, query="nan sumra sale shawe", session_ref="session-B")
    assert thread_2["id"] != thread_1["id"]
    for text in (first.text, second.text):
        assert "Wants answers in Pashto" in text and "Show amounts in lakh" in text
    assert "language this session" in first.text and "language this session" not in second.text      # session memory stays in its session
    stranger = mgr.build_context(user_id="u2", thread=mem.open_thread("t1", "u2"), query="aaj ki bikri", session_ref="session-A")
    assert "Pashto" not in stranger.text and stranger.text == ""


def test_thread_summaries_stay_in_their_own_thread(mem):
    mgr = manager(mem)
    a, b = mem.open_thread("t1", "u1"), None
    with mem.db._tx() as c:
        c.execute("UPDATE threads SET status = 'closed'")
    b = mem.open_thread("t1", "u1")
    mem.save_summary(a["id"], summary(user_instructions=["Only for thread A"]), [], "r")
    assert "Only for thread A" in mgr.build_context(user_id="u1", thread=mem.get_thread(a["id"]), query="x", session_ref=None).text
    assert "Only for thread A" not in mgr.build_context(user_id="u1", thread=mem.get_thread(b["id"]), query="x", session_ref=None).text
