"""The conversation pipeline end to end over HTTP, with a scripted model and a scripted shop agent (no network).

Covers the behaviours in docs/blueprint/03_SPECIFICATIONS.md section 3.
"""

import json
import re
import time

import pytest
from conftest import FakeLLM, interp
from harness import SALES, make_env  # noqa: F401  (make_env is a fixture)
from munshi_cloud.api import ASSISTANT, STORE
from munshi_cloud.posport import AgentError, AgentUnavailable

DEBTORS = {"columns": ["customer_name", "balance_due", "last_sale_date"], "rows": [["Bilal Medical", 82000.0, "2026-11-10"], ["Noor Hall", 51000.0, "2026-11-02"]],
           "truncated": False, "elapsed_ms": 5}

ENTRY = {"kind": "sale", "party": "Rehman Medicos", "amount": 0, "on_credit": True, "note": "",
         "items": [{"product": "Panadol", "quantity": 20, "unit": "carton", "price": 1200}]}


def template(text):
    return {"template": text}


# ------------------------------------------------------------------ language behaviour


async def test_english_catalogue_question_uses_no_model_calls_at_all(make_env):
    llm = FakeLLM()
    env = await make_env(llm)
    status, out = await env.ask("sales today")
    assert status == 200 and out["kind"] == "result" and out["route"] == "catalogue" and out["language"] == "en"
    assert out["written_by"] == "code" and "Rs 24,000" in out["answer"]
    assert llm.calls == []                                                           # 0 interpreter calls, 0 composer calls
    assert env.queries[0]["dataset"] == "sales"


async def test_roman_urdu_catalogue_question_skips_the_interpreter_and_answers_in_urdu(make_env):
    llm = FakeLLM(answer_template=template("آج کی بکری {r0c0} ہوئی"))
    env = await make_env(llm)
    status, out = await env.ask("aaj ki bikri kitni hui")
    assert status == 200 and out["language"] == "ur" and out["route"] == "catalogue"
    assert llm.count("interpretation") == 0 and llm.count("answer_template") == 1      # one composer call, no interpreter call
    assert out["answer"] == "آج کی بکری Rs 24,000 ہوئی" and out["written_by"] == "model"
    assert out["confidence"]["interpretation"]["source"] == "catalogue rule"


async def test_urdu_script_question_goes_to_the_interpreter_and_the_answer_stays_in_urdu_script(make_env):
    llm = FakeLLM(interpretation=interp(language="ur", catalogue_id="sales_today"), answer_template=template("آج {r0c1} فروخت ہوئیں، کل {r0c0}"))
    env = await make_env(llm)
    status, out = await env.ask("آج کتنی بکری ہوئی؟")
    assert status == 200 and out["language"] == "ur" and out["answer"] == "آج 7 فروخت ہوئیں، کل Rs 24,000"
    assert llm.count("interpretation") == 1
    # the owner's words reach the model untranslated
    assert llm.calls[0]["messages"][-1]["content"].endswith("آج کتنی بکری ہوئی؟")


@pytest.mark.parametrize("language, question, reply", [("pa", "اج کنی وکری ہوئی اے؟", "اج دی وکری {r0c0} اے"), ("ps", "نن ورځ څومره خرڅلاو شوی دی؟", "نن خرڅلاو {r0c0} دی")])
async def test_punjabi_and_pashto_questions_get_answers_in_their_own_language(make_env, language, question, reply):
    llm = FakeLLM(interpretation=interp(language=language, catalogue_id="sales_today"), answer_template=template(reply))
    env = await make_env(llm)
    status, out = await env.ask(question)
    assert status == 200 and out["language"] == language and "Rs 24,000" in out["answer"] and out["answer"].startswith(reply[:4])
    composer_prompt = [c for c in llm.calls if c["schema"] == "answer_template"][0]["messages"][0]["content"]
    assert {"pa": "Punjabi", "ps": "Pashto"}[language] in composer_prompt


async def test_the_default_language_is_urdu_when_nothing_is_clear(make_env):
    llm = FakeLLM(interpretation=interp(language="ur", language_confidence=0.2, intent="chat", action="none", reply="جی فرمائیے"))
    env = await make_env(llm)
    status, out = await env.ask("hmm")
    assert status == 200 and out["language"] == "ur"


async def test_a_session_language_beats_an_unclear_message(make_env):
    llm = FakeLLM(interpretation=[interp(language="ps", language_confidence=0.95, intent="chat", action="none", reply="ښه ورځ"),
                                  interp(language="ur", language_confidence=0.2, intent="chat", action="none", reply="جی")])
    env = await make_env(llm)
    await env.ask("زه ښه یم")
    status, out = await env.ask("ok")
    assert out["language"] == "ps"                                                    # the session's language, not the unclear guess


# ------------------------------------------------------------------ the numbers guarantee


async def test_a_template_with_its_own_digits_is_rejected_and_the_code_answer_is_used(make_env):
    llm = FakeLLM(answer_template=template("آج 24000 کی بکری ہوئی"))
    env = await make_env(llm)
    status, out = await env.ask("aaj ki bikri kitni hui")
    assert out["written_by"] == "code" and out["answer"] == "total sales: Rs 24,000; number of sales: 7; on credit: Rs 9,000"


async def test_every_number_in_a_result_answer_comes_from_the_rows(make_env):
    llm = FakeLLM(answer_template=template("{r0c0} پر {r0c1} اور {r1c0} پر {r1c1}"))
    env = await make_env(llm, results=[DEBTORS])
    status, out = await env.ask("kis ne sab se zyada udhaar dena hai")
    assert status == 200 and out["written_by"] == "model" and out["answer"] == "Bilal Medical پر Rs 82,000 اور Noor Hall پر Rs 51,000"
    figures = {f.replace(",", "") for f in re.findall(r"\d[\d,.]*", out["answer"])}
    row_text = json.dumps(out["rows"])
    assert figures and all(f in row_text for f in figures)


async def test_a_malformed_agent_reply_is_never_phrased_by_the_model(make_env):
    llm = FakeLLM(answer_template=template("{r0c0}"))
    env = await make_env(llm, results=[DEBTORS])                                       # three columns for a two-column query
    status, out = await env.ask("kul udhaar kitna hai")
    assert status == 200 and out["written_by"] == "code" and llm.count("answer_template") == 0


async def test_a_chat_reply_carrying_figures_the_owner_did_not_say_is_replaced_with_help(make_env):
    llm = FakeLLM(interpretation=interp(language="en", intent="chat", action="none", reply="Your sales were 124,500 yesterday"))
    env = await make_env(llm)
    status, out = await env.ask("hello there my friend")
    assert out["kind"] == "message" and "124,500" not in out["answer"] and "I answer from your shop records" in out["answer"]


async def test_a_chat_reply_may_repeat_figures_the_owner_said(make_env):
    llm = FakeLLM(interpretation=interp(language="en", intent="chat", action="none", reply="Noted, 50,000 it is"))
    env = await make_env(llm)
    status, out = await env.ask("remind people above 50,000 later")
    assert "50,000" in out["answer"]


# ------------------------------------------------------------------ the confirmation gate (human in the loop)


async def test_low_confidence_returns_a_confirm_card_in_the_owners_language_and_runs_nothing(make_env):
    llm = FakeLLM(interpretation=interp(language="ur", interpretation="کیا آپ آج کی بکری پوچھ رہے ہیں؟", interpretation_confidence=0.4))
    env = await make_env(llm)
    status, out = await env.ask("آج کی ____ کتنی")
    assert status == 200 and out["kind"] == "confirm" and out["reasons"] == ["interpretation"] and out["confirm_token"]
    assert out["answer"] == "کیا آپ یہ پوچھ رہے ہیں: «کیا آپ آج کی بکری پوچھ رہے ہیں؟»؟" and out["interpretation"].startswith("کیا آپ")
    assert env.queries == []                                                          # nothing was looked up on a guess
    row = env.row(out["request_id"])
    assert row["needed_confirmation"] == 1 and row["confirmation_reason"] == "interpretation" and row["status"] == "confirm"


async def test_yes_runs_what_was_understood_with_no_new_interpreter_call(make_env):
    llm = FakeLLM(interpretation=interp(language="en", interpretation_confidence=0.3, interpretation_english="Sales today"))
    env = await make_env(llm)
    _, card = await env.ask("sles tday??")
    assert card["kind"] == "confirm" and card["answer"] == "Did you mean: “Aap aaj ki sale poochh rahe hain”?"
    assert llm.count("interpretation") == 1
    status, out = await env.ask("", confirm_token=card["confirm_token"], confirm=True, thread_id=card["thread_id"])
    assert status == 200 and out["kind"] == "result" and "Rs 24,000" in out["answer"]
    assert llm.count("interpretation") == 1                                           # still one: "Yes" did not re-interpret
    assert len(env.queries) == 1
    fb = env.app[STORE]._all("SELECT kind FROM memory_feedback")
    assert [f["kind"] for f in fb] == ["confirm"]
    assert env.app[STORE]._one("SELECT query FROM ai_requests WHERE id = ?", (out["request_id"],))["query"] == "sles tday??"


async def test_a_token_can_only_be_used_once_and_only_with_the_right_value(make_env):
    llm = FakeLLM(interpretation=interp(language="en", interpretation_confidence=0.3))
    env = await make_env(llm)
    _, card = await env.ask("sles tday??")
    status, out = await env.ask("", confirm_token="wrong-token", confirm=True, thread_id=card["thread_id"])
    assert out["kind"] == "message" and env.queries == []                             # a wrong token executes nothing
    await env.ask("", confirm_token=card["confirm_token"], confirm=True, thread_id=card["thread_id"])
    status, out = await env.ask("", confirm_token=card["confirm_token"], confirm=True, thread_id=card["thread_id"])
    assert out["kind"] == "message" and len(env.queries) == 1                         # replaying it does nothing


async def test_change_marks_the_original_request_corrected_and_feeds_the_memory_loop(make_env):
    llm = FakeLLM(interpretation=[interp(language="ur", interpretation_confidence=0.3, interpretation_english="top debtors"), interp(language="ur", catalogue_id="sales_today")],
                  answer_template=template("بکری {r0c0}"))
    env = await make_env(llm)
    _, card = await env.ask("sab se zyada wala ___")
    status, out = await env.ask("nahi, aaj ki bikri batao", confirm_token=card["confirm_token"], confirm=False, thread_id=card["thread_id"])
    assert status == 200 and out["kind"] == "result"
    original = env.row(card["request_id"])
    assert original["user_corrected"] == 1 and original["feedback"] == "corrected"
    feedback = env.app[STORE]._all("SELECT kind, detail FROM memory_feedback")
    assert feedback[0]["kind"] == "correction" and "top debtors" in feedback[0]["detail"] and "aaj ki bikri" in feedback[0]["detail"]
    assert env.row(out["request_id"])["user_corrected"] == 1


async def test_a_pending_confirmation_expires_with_working_memory(make_env):
    llm = FakeLLM(interpretation=interp(language="en", interpretation_confidence=0.3))
    env = await make_env(llm)
    _, card = await env.ask("sles tday??")
    store = env.app[STORE]
    state = json.loads(store._one("SELECT state_json FROM threads WHERE id = ?", (card["thread_id"],))["state_json"])
    state["working"]["expires_at"] = time.time() - 1
    with store._tx() as c:
        c.execute("UPDATE threads SET state_json = ?", (json.dumps(state),))
    status, out = await env.ask("", confirm_token=card["confirm_token"], confirm=True, thread_id=card["thread_id"])
    assert out["kind"] == "message" and env.queries == []


async def test_weak_speech_recognition_asks_before_acting_even_on_a_catalogue_match(make_env):
    env = await make_env(FakeLLM())
    status, out = await env.ask("sales today", stt_confidence=0.55)
    assert out["kind"] == "confirm" and out["reasons"] == ["transcription"] and env.queries == []
    assert out["confidence"]["stt"] == {"value": 0.55, "source": "measured (speech provider)"}
    status, out = await env.ask("sales today", stt_confidence=0.93)
    assert out["kind"] == "result"                                                    # confident speech is not interrupted


async def test_high_confidence_is_never_interrupted_and_chat_is_never_gated(make_env):
    llm = FakeLLM(interpretation=[interp(language="ur", interpretation_confidence=0.9), interp(language="ur", intent="chat", action="none", interpretation_confidence=0.1,
                                                                                                language_confidence=0.9, reply="وعلیکم السلام")],
                  answer_template=template("{r0c0}"))
    env = await make_env(llm)
    assert (await env.ask("آج کی بکری"))[1]["kind"] == "result"
    assert (await env.ask("السلام علیکم"))[1]["kind"] == "message"


async def test_an_unsure_language_never_stops_a_plain_question(make_env):
    # Plain Roman Urdu read as Punjabi with low confidence: a question is still answered (it only reads), never "did you mean".
    llm = FakeLLM(interpretation=interp(language="pa", language_confidence=0.3, interpretation="کی تسی کل دی گل پچھ رہے او؟"))
    env = await make_env(llm)
    _, out = await env.ask("kal dukaan ka kya haal tha")
    assert out["kind"] == "result" and len(env.queries) == 1


async def test_an_unsure_language_still_asks_before_writing_an_entry(make_env):
    llm = FakeLLM(interpretation=interp(language="pa", language_confidence=0.3, intent="entry", action="none",
                                        entry={"kind": "sale", "party": "Ahmed", "items": [], "amount": 500, "on_credit": False, "note": ""}))
    env = await make_env(llm)
    _, out = await env.ask("Ahmed nu 500 di sale")
    assert out["kind"] == "confirm" and "language" in out["reasons"]


async def test_agreement_between_text_and_model_keeps_a_modest_model_score_from_interrupting(make_env):
    llm = FakeLLM(interpretation=interp(language="pa", language_confidence=0.4, intent="chat", action="none", reply="جی"))
    env = await make_env(llm)
    _, out = await env.ask("tusi kithe ho aj")                                           # clearly Roman Punjabi, and the model agrees
    assert out["kind"] == "message" and out["language"] == "pa"


# ------------------------------------------------------------------ entries are drafted, never saved without a yes


async def test_a_spoken_entry_returns_a_draft_for_read_back_and_saves_nothing(make_env):
    llm = FakeLLM(interpretation=interp(language="ur", intent="entry", action="none", entry=ENTRY))
    env = await make_env(llm)
    status, out = await env.ask("Rehman Medicos ko 20 carton Panadol 1200 rupay carton udhaar par diye")
    assert status == 200 and out["kind"] == "draft"
    draft = out["draft"]
    assert draft["party"] == "Rehman Medicos" and draft["total"] == 24000.0 and draft["on_credit"] is True and draft["lines"][0]["quantity"] == 20
    assert "Rs 24,000" in out["answer"] and "Save kar doon?" in out["answer"]       # Roman input gets a Roman read-back
    assert env.queries == []
    stored = env.app[STORE]._one("SELECT status, total FROM entries WHERE id = ?", (draft["id"],))
    assert stored["status"] == "draft" and stored["total"] == 24000.0                # nothing is confirmed until the owner says yes


async def test_an_entry_sentence_never_reaches_the_catalogue_fast_path(make_env):
    llm = FakeLLM(interpretation=interp(language="ur", intent="entry", action="none", entry=ENTRY))
    env = await make_env(llm)
    await env.ask("Noor Hall ko 50 hazaar udhaar diye")
    assert llm.count("interpretation") == 1 and env.queries == []
    llm2 = FakeLLM()
    env2 = await make_env(llm2)
    _, out = await env2.ask("kis ne mujhe 50 hazaar se zyada udhaar dena hai")        # same words, but a question: catalogue
    assert out["kind"] == "result" and llm2.count("interpretation") == 0


async def test_entries_are_read_back_in_native_script_for_native_input(make_env):
    llm = FakeLLM(interpretation=interp(language="ur", intent="entry", action="none", entry=ENTRY))
    env = await make_env(llm)
    _, out = await env.ask("رحمان میڈیکوس کو بیس کارٹن ادھار")
    assert out["answer"].startswith("فروخت ادھار: Rehman Medicos") and "محفوظ کر دوں؟" in out["answer"]


# ------------------------------------------------------------------ safety and degradation


async def test_unsupported_requests_get_no_lookup_and_no_digits(make_env):
    llm = FakeLLM(interpretation=interp(language="ur", intent="unsupported", action="none", reply="میں ریکارڈ حذف نہیں کر سکتا۔"))
    env = await make_env(llm)
    _, out = await env.ask("Bilal ka udhaar delete kar do")
    assert out["kind"] == "message" and env.queries == [] and not any(ch.isdigit() for ch in out["answer"])


async def test_an_invalid_model_spec_is_rejected_before_it_reaches_the_agent(make_env):
    bad = {"dataset": "sales", "select": [{"column": "password"}], "limit": 5}
    llm = FakeLLM(interpretation=interp(language="en", action="spec", catalogue_id="", spec_json=json.dumps(bad)))
    env = await make_env(llm)
    _, out = await env.ask("show me the secret column")
    assert out["kind"] == "message" and env.queries == []
    assert env.app[STORE]._one("SELECT status FROM query_log ORDER BY id DESC")["status"] == "rejected"


async def test_without_a_model_catalogue_questions_still_work_and_others_get_help_in_the_detected_language(make_env):
    env = await make_env(FakeLLM(enabled=False))
    _, out = await env.ask("aaj ki bikri kitni hui")
    assert out["kind"] == "result" and "Rs 24,000" in out["answer"]                   # no model: code-written answer
    _, out = await env.ask("آج کی کوئی عجیب بات بتاؤ")
    assert out["kind"] == "message" and out["answer"].startswith("میں آپ کی دکان")
    _, out = await env.ask("which cat sat on the mat today")
    assert out["answer"].startswith("I answer from your shop records")
    _, out = await env.ask("aaj kuch ajeeb batao yaar")
    assert out["answer"].startswith("Main aap ki dukaan")


async def test_a_busy_model_is_a_clean_503(make_env):
    from munshi_cloud.llm import LLMUnavailable

    env = await make_env(FakeLLM(interpretation=LLMUnavailable("rate limited")))
    status, out = await env.ask("آج کی بکری")
    assert status == 503 and "busy" in out["error"]


async def test_the_shop_computer_being_offline_is_answered_in_the_owners_language(make_env):
    env = await make_env(FakeLLM(), results=[AgentUnavailable()])
    status, out = await env.ask("aaj ki bikri kitni hui")
    assert status == 503 and out["error"].startswith("Aap ka dukaan wala computer offline hai")
    assert env.app[STORE]._one("SELECT status FROM ai_requests")["status"] == "offline"


async def test_agent_errors_are_a_502(make_env):
    env = await make_env(FakeLLM(), results=[AgentError("timeout", "The shop computer took too long.")])
    status, out = await env.ask("sales today")
    assert status == 502 and "too long" in out["error"]


async def test_the_monthly_quota_is_enforced(make_env):
    env = await make_env(FakeLLM(), quota=1)
    assert (await env.ask("sales today"))[0] == 200
    status, out = await env.ask("sales today")
    assert status == 402 and "limit" in out["error"]


async def test_input_validation(make_env):
    env = await make_env(FakeLLM())
    assert (await env.ask(""))[0] == 400
    assert (await env.ask("x" * 501))[0] == 400
    assert (await env.ask("sales today", shop_id="not-a-shop"))[0] == 404
    assert (await env.call("POST", "/api/ask", {"question": "sales today"}, token="bogus"))[0] == 401


# ------------------------------------------------------------------ the request log


async def test_every_request_is_logged_with_confidence_tokens_and_timings(make_env):
    llm = FakeLLM(interpretation=interp(language="ur", catalogue_id="sales_today", interpretation_confidence=0.9), answer_template=template("بکری {r0c0}"))
    env = await make_env(llm)
    _, out = await env.ask("آج کی بکری")
    row = env.row(out["request_id"])
    assert row["status"] == "ok" and row["language"] == "ur" and row["channel"] == "text" and row["thread_id"] == out["thread_id"]
    assert row["interpretation_confidence"] == 0.9 and row["translation_confidence"] == 0.95 and row["memory_ms"] is not None
    assert row["input_tokens"] > 0 and row["output_tokens"] > 0 and row["ttft_ms"] == 5 and row["total_ms"] >= 0 and row["prompt_version"]
    assert row["written_by"] is None or row["written_by"] == "model"
    calls = env.app[STORE]._all("SELECT component FROM ai_calls WHERE request_id = ?", (out["request_id"],))
    assert sorted(c["component"] for c in calls) == ["composer", "interpreter"]
    assert row["session_ref"] and env.token not in json.dumps(dict(row))               # a hash of the session, never the token


async def test_feedback_is_scoped_to_the_owner_of_the_request(make_env):
    env = await make_env(FakeLLM())
    _, out = await env.ask("sales today")
    assert (await env.call("POST", "/api/feedback", {"request_id": out["request_id"], "kind": "down"}))[0] == 200
    assert env.row(out["request_id"])["feedback"] == "down"
    assert (await env.call("POST", "/api/feedback", {"request_id": "req_nope", "kind": "up"}))[0] == 404
    assert (await env.call("POST", "/api/feedback", {"request_id": out["request_id"], "kind": "meh"}))[0] == 400


# ------------------------------------------------------------------ memory in the loop


async def test_the_memory_package_reaches_the_interpreter_and_persists_across_threads(make_env):
    llm = FakeLLM(interpretation=[interp(language="ur", intent="memory", action="none", reply="ٹھیک ہے"), interp(language="ur", catalogue_id="sales_today")],
                  memory_ops={"operations": [{"op": "add", "layer": "procedural", "key": "units", "content": "Always show amounts in lakh", "target_id": "", "priority": 0.8,
                                              "confidence": 0.95, "sensitive": False, "reason": ""}], "needs_human": False, "note": ""},
                  answer_template=template("{r0c0}"))
    env = await make_env(llm)
    _, out = await env.ask("yaad rakhna ke mujhe amounts lakh mein batana")
    assert out["kind"] == "message"
    await env.app[ASSISTANT].drain()                                                    # the supervisor ran in the background, on the "remember" signal
    assert llm.count("memory_ops") == 1
    with env.app[STORE]._tx() as c:
        c.execute("UPDATE threads SET status = 'closed'")                               # a brand new conversation
    _, out2 = await env.ask("آج کی بکری")
    assert out2["thread_id"] != out["thread_id"]
    interpret_call = [c for c in llm.calls if c["schema"] == "interpretation"][1]
    assert "Always show amounts in lakh" in json.dumps(interpret_call["messages"], ensure_ascii=False)
    components = {r["component"] for r in env.app[STORE]._all("SELECT component FROM ai_calls")}
    assert "memory_manager" in components


async def test_ordinary_questions_never_wake_the_memory_models(make_env):
    llm = FakeLLM(answer_template=template("{r0c0}"))
    env = await make_env(llm)
    for _ in range(5):
        await env.ask("aaj ki bikri kitni hui")
    await env.app[ASSISTANT].drain()
    assert llm.count("memory_ops") == 0 and llm.count("thread_summary") == 0


async def test_conversation_history_is_kept_and_reaches_the_next_interpretation(make_env):
    llm = FakeLLM(interpretation=[interp(language="ur", intent="chat", action="none", reply="ٹھیک ہے"), interp(language="ur", intent="chat", action="none", reply="جی")])
    env = await make_env(llm)
    _, first = await env.ask("بلال میڈیکل کا ادھار کتنا ہے")
    _, second = await env.ask("اور اس کی آخری سیل؟", thread_id=first["thread_id"])
    assert second["thread_id"] == first["thread_id"]
    prompt = json.dumps([c for c in llm.calls if c["schema"] == "interpretation"][1]["messages"], ensure_ascii=False)
    assert "بلال میڈیکل کا ادھار کتنا ہے" in prompt


async def test_compaction_runs_in_the_background_only_past_the_threshold(make_env):

    llm = FakeLLM(interpretation=interp(language="ur", intent="chat", action="none", reply="جی"),
                  thread_summary={"summary": "Owner chatted", "user_instructions": [], "decisions": [], "active_tasks": [], "open_questions": [], "constraints": [],
                                  "preferences": [], "facts": [], "entities": [], "resolved": [], "language": "ur"})
    env = await make_env(llm)
    engine = env.app[ASSISTANT].compaction
    thread = env.app[ASSISTANT].memory.open_thread(env.tenant["id"], env.app[STORE].user_by_username("owner1")["id"])
    for i in range(30):
        env.app[ASSISTANT].memory.add_message(thread["id"], "user" if i % 2 == 0 else "assistant", f"پیغام {i}", tokens=400)
    assert engine.prompt_tokens(env.app[ASSISTANT].memory.get_thread(thread["id"])) > engine.threshold_tokens
    await env.ask("کچھ اور بات", thread_id=thread["id"])
    await env.app[ASSISTANT].drain()
    assert llm.count("thread_summary") == 1
    assert env.app[STORE]._one("SELECT status FROM compaction_runs")["status"] == "ok"
    assert env.app[STORE]._one("SELECT SUM(compacted) AS n FROM thread_messages")["n"] > 0


async def test_an_english_question_in_uncommon_words_is_answered_in_english_without_a_prompt(make_env):
    """Regression from the offline eval: this used to produce an Urdu confirmation card."""
    env = await make_env(FakeLLM(enabled=False))
    status, out = await env.ask("Which medicines expire soon")
    assert status == 200 and out["kind"] == "result" and out["language"] == "en"


async def test_a_shop_computer_has_no_local_question_allowance(make_env):
    """Its tenant row is made with quota 0 because the Munshi server counts the questions at its AI proxy."""
    env = await make_env(FakeLLM(), quota=0)
    assert (await env.ask("sales today"))[0] == 402           # an ordinary account with no allowance left
    with env.app[STORE]._tx() as c:
        c.execute("UPDATE tenants SET plan = 'shop-server' WHERE id = ?", (env.tenant["id"],))
    assert (await env.ask("sales today"))[0] == 200


async def test_a_query_with_a_wrong_column_is_sent_back_to_the_model_once(make_env):
    """gpt-4o-mini wrote {"column": "date"} on sales (the column is sale_date): the owner got the help sentence. Now the model gets one more try."""
    bad = interp(intent="query", action="spec", spec_json='{"dataset": "sales", "select": [{"column": "*", "agg": "sum", "as": "x"}], "filters": [{"column": "date", "op": "=", "value": {"relative": "today"}}], "limit": 1}')
    good = interp(intent="query", action="spec", spec_json='{"dataset": "sales", "select": [{"column": "total", "agg": "sum", "as": "total_sales"}], "filters": [{"column": "sale_date", "op": "=", "value": {"relative": "today"}}], "limit": 1}')
    llm = FakeLLM(interpretation=[bad, good])
    env = await make_env(llm)
    status, out = await env.ask("what did my shop bring in over the last twenty four hours")
    assert status == 200 and "I answer from your shop records" not in out["answer"]
    assert llm.count("interpretation") == 2


def test_earned_and_income_questions_use_the_sales_today_rule():
    from munshi_cloud import catalogue
    for q in ("how much did i earned today ?", "aaj ki kamai", "today's income", "aaj ki bikri"):
        assert catalogue.match(q) == ("sales_today", {}), q


async def test_chats_can_be_listed_reopened_and_deleted_by_their_owner_only(make_env):
    env = await make_env(FakeLLM())
    env.add_user("owner2", "owner")
    other = await env.login("owner2")
    status, first = await env.ask("sales today")
    assert status == 200
    thread = first["thread_id"]
    status, chats = await env.call("GET", "/api/conversations")
    assert status == 200 and [c["id"] for c in chats] == [thread] and chats[0]["title"] == "sales today"
    status, chat = await env.call("GET", f"/api/conversations/{thread}")
    assert [m["role"] for m in chat["messages"]] == ["user", "assistant"]
    # another account cannot read or delete it
    assert (await env.call("GET", f"/api/conversations/{thread}", token=other))[0] == 404
    assert (await env.call("DELETE", f"/api/conversations/{thread}", token=other))[0] == 404
    # deleting the question removes the answer after it too
    assert (await env.call("DELETE", f"/api/conversations/{thread}/messages/{chat['messages'][0]['id']}"))[0] == 200
    assert (await env.call("GET", f"/api/conversations/{thread}"))[1]["messages"] == []
    assert (await env.call("DELETE", f"/api/conversations/{thread}/messages/999999"))[0] == 404
    assert (await env.call("DELETE", f"/api/conversations/{thread}"))[0] == 200
    assert (await env.call("GET", f"/api/conversations/{thread}"))[0] == 404
    assert (await env.call("GET", "/api/conversations"))[1] == []
