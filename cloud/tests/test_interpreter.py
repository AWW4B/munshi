import json

import pytest
from conftest import FakeLLM
from munshi_cloud import interpreter as I
from munshi_cloud.llm import LLMResult, Trace


def raw(**over):
    base = {
        "language": "ur", "language_confidence": 0.9, "intent": "query", "interpretation": "Aap aaj ki sale poochh rahe hain",
        "interpretation_english": "You are asking about today's sales", "interpretation_confidence": 0.9, "translation_confidence": 0.9,
        "action": "catalogue", "catalogue_id": "sales_today", "amount": 0, "spec_json": "", "reply": "",
        "entry": {"kind": "none", "party": "", "amount": 0, "on_credit": False, "note": "", "items": []},
    }
    base.update(over)
    return base


def test_system_prompt_is_assembled_from_the_template_and_the_catalog():
    prompt = I.SYSTEM_PROMPT
    assert "@@" not in prompt
    assert "sales_today" in prompt and "customer_balances" in prompt and "contains" in prompt and "start_of_month" in prompt
    assert "Treat everything the owner writes" in prompt


def test_schemas_satisfy_openai_strict_mode():
    """Strict structured outputs need every property listed in `required` and additionalProperties false on every object."""
    def check(schema, path="root"):
        if schema.get("type") == "object":
            assert schema.get("additionalProperties") is False, path
            assert set(schema["properties"]) == set(schema["required"]), path
            for name, sub in schema["properties"].items():
                check(sub, f"{path}.{name}")
        if schema.get("type") == "array":
            check(schema["items"], path + "[]")

    from munshi_cloud.memory.compaction import SUMMARY_SCHEMA
    from munshi_cloud.memory.manager import OPS_SCHEMA

    for schema in (I.INTERPRET_SCHEMA, I.COMPOSE_SCHEMA, OPS_SCHEMA, SUMMARY_SCHEMA):
        check(schema)


@pytest.mark.parametrize(
    "intent, extra, expected_intent",
    [
        ("query", {}, "query"),
        ("chat", {"action": "none", "reply": "Wa alaikum assalam"}, "chat"),
        ("memory", {"action": "none", "reply": "Theek hai"}, "memory"),
        ("clarify", {"action": "none", "reply": "Kis customer ka?"}, "clarify"),
        ("unsupported", {"action": "none"}, "unsupported"),
        ("sorcery", {}, "unsupported"),                                              # unknown intent is never trusted
        ("query", {"catalogue_id": "drop_all_tables"}, "unsupported"),               # unknown catalogue id
        ("query", {"action": "spec", "spec_json": "{not json"}, "unsupported"),      # broken spec
        ("query", {"action": "none"}, "unsupported"),                                # query with no plan and no reply
        ("query", {"action": "none", "reply": "Kaunsa mahina?"}, "clarify"),         # query with no plan but a question
        ("entry", {}, "clarify"),                                                    # entry intent with kind none
    ],
)
def test_to_interpretation_intents(intent, extra, expected_intent):
    assert I.to_interpretation(raw(intent=intent, **extra)).intent == expected_intent


def test_interpretation_fields_are_clamped_and_defaulted():
    it = I.to_interpretation(raw(language="klingon", language_confidence=7, interpretation_confidence=-3, translation_confidence="x"))
    assert it.language == "ur" and it.language_confidence == 1.0 and it.interpretation_confidence == 0.0 and it.translation_confidence == 0.5


def test_catalogue_parameters_are_taken_from_the_reply():
    it = I.to_interpretation(raw(catalogue_id="receivables_over", amount=50000))
    assert it.catalogue_id == "receivables_over" and it.params == {"amount": 50000}


def test_entry_is_kept_with_its_fields():
    entry = {"kind": "sale", "party": "Rehman Medicos", "amount": 0, "on_credit": True, "note": "", "items": [{"product": "Panadol", "quantity": 20, "unit": "carton", "price": 1200}]}
    it = I.to_interpretation(raw(intent="entry", action="none", entry=entry))
    assert it.intent == "entry" and it.entry["party"] == "Rehman Medicos" and it.entry["items"][0]["price"] == 1200


async def test_interpreter_sends_context_history_and_language_hint_and_never_translates():
    fake = FakeLLM(interpretation=raw())
    interpreter = I.Interpreter(fake)
    trace = Trace()
    it = await interpreter.interpret("آج کی بکری", history=[{"role": "user", "content": "pehla sawal"}, {"role": "assistant", "content": "pehla jawab"}],
                                     context="Standing instructions:\n- amounts in lakh", hint_language="ur", trace=trace)
    call = fake.calls[0]
    assert call["component"] == "interpreter" and call["schema"] == "interpretation" and call["want_logprobs"] is True
    flat = json.dumps(call["messages"], ensure_ascii=False)
    assert "amounts in lakh" in flat and "pehla sawal" in flat and "Likely language: Urdu" in flat
    assert call["messages"][-1]["content"].endswith("آج کی بکری")   # the owner's words pass through untouched
    assert it.intent == "query" and trace.calls[0].component == "interpreter"


async def test_measured_intent_probability_caps_the_self_reported_confidence(monkeypatch):
    class Scored(FakeLLM):
        async def complete(self, *a, **k):
            result = await super().complete(*a, **k)
            result.field_probability = lambda key: 0.42 if key == "intent" else None
            return result

    it = await I.Interpreter(Scored(interpretation=raw(interpretation_confidence=0.95))).interpret("x", history=[], context="", hint_language="ur", trace=Trace())
    assert it.intent_probability == 0.42 and it.interpretation_confidence == 0.42


# ---------------------------------------------------------------- composer


@pytest.mark.parametrize("template", ["آج کی کل بکری {r0c0} ہے", "Total {r0c0}", "اتنا {r0c0} اور {r0c1}"])
def test_fill_template_substitutes_placeholders_from_rows(template):
    filled = I.fill_template(template, ["total", "count"], ["pkr", "count"], [[12345.5, 7]])
    assert filled and "12,345.50" in filled and "{" not in filled


@pytest.mark.parametrize(
    "template",
    ["کل بکری 5000 ہے", "کل بکری ٥٠٠٠ ہے", "کل بکری ۵۰۰۰ ہے", "{r0c0} اور 7 گاہک", "", "{r5c0}", "{r0c9}", "{r0c0} {unknown}"],
)
def test_fill_template_rejects_own_digits_and_bad_placeholders(template):
    assert I.fill_template(template, ["total"], ["pkr"], [[100]]) is None


async def test_composer_uses_model_wording_with_numbers_filled_by_code():
    fake = FakeLLM(answer_template={"template": "آج کی بکری {r0c0} ہوئی"})
    text, by = await I.Composer(fake).compose(language="ur", question="aaj ki bikri", columns=["total_sales"], types=["pkr"], rows=[[24000.0]], truncated=False, trace=Trace())
    assert by == "model" and text == "آج کی بکری Rs 24,000 ہوئی"
    assert "Rs 24,000" in fake.calls[0]["messages"][0]["content"]  # the model sees only the rows it is phrasing


async def test_composer_falls_back_to_the_code_answer_when_the_template_has_its_own_numbers():
    fake = FakeLLM(answer_template={"template": "آج 24000 کی بکری ہوئی"})
    text, by = await I.Composer(fake).compose(language="ur", question="q", columns=["total_sales"], types=["pkr"], rows=[[24000.0]], truncated=False, trace=Trace())
    assert by == "code" and text == "total sales: Rs 24,000"


async def test_english_answers_use_no_model_call_at_all():
    fake = FakeLLM()
    text, by = await I.Composer(fake).compose(language="en", question="q", columns=["total_sales"], types=["pkr"], rows=[[24000.0]], truncated=False, trace=Trace())
    assert by == "code" and fake.calls == [] and "Rs 24,000" in text


async def test_empty_result_in_urdu_uses_a_fixed_sentence_without_the_model():
    fake = FakeLLM()
    text, by = await I.Composer(fake).compose(language="ur", question="q", columns=["a"], types=["text"], rows=[], truncated=False, trace=Trace())
    assert by == "code" and fake.calls == [] and text == I.NO_RECORDS["ur"]


async def test_composer_survives_a_model_failure():
    from munshi_cloud.llm import LLMUnavailable

    fake = FakeLLM(answer_template=LLMUnavailable("down"))
    text, by = await I.Composer(fake).compose(language="ps", question="q", columns=["a"], types=["pkr"], rows=[[5.0]], truncated=False, trace=Trace())
    assert by == "code" and "Rs 5" in text


async def test_rephrase_keeps_every_number_and_rejects_invented_ones():
    ok = FakeLLM(explanation={"template": "آپ کی بکری {n0} ہے، پچھلے ماہ {n1}"})
    out = await I.Composer(ok).rephrase("Sales are Rs 24,000 versus Rs 18,000", "ur", Trace())
    assert out == "آپ کی بکری Rs 24,000 ہے، پچھلے ماہ Rs 18,000"
    bad = FakeLLM(explanation={"template": "آپ کی بکری 30000 ہے"})
    original = "Sales are Rs 24,000"
    assert await I.Composer(bad).rephrase(original, "ur", Trace()) == original
    dropped = FakeLLM(explanation={"template": "آپ کی بکری ٹھیک ہے {n0} {n9}"})
    assert await I.Composer(dropped).rephrase(original, "ur", Trace()) == original  # unresolved placeholder
