"""Live check of the configured primary model (default: OpenAI gpt-4o-mini). Runs only when its API key is set; costs a few cents.

    OPENAI_API_KEY=... python -m pytest tests/test_live_llm.py -m live_llm

It does not pretend to pass without a key: with no key every test here is skipped, and the status report says so.
"""

import json

import pytest
from munshi_cloud.aiconfig import load_ai_config
from munshi_cloud.interpreter import Interpreter
from munshi_cloud.llm import LLMClient, Trace
from munshi_protocol import validate_spec

CONFIG = load_ai_config()
pytestmark = [
    pytest.mark.live_llm,
    pytest.mark.skipif(not CONFIG.primary.configured, reason=f"API key for provider {CONFIG.primary.provider} not set"),
]


def interpreter() -> Interpreter:
    return Interpreter(LLMClient(CONFIG.primary, "primary"))


@pytest.mark.parametrize(
    "question",
    ["Ahmed ne is mahine kitne ki khareedari ki?", "Which category sold the most last month?", "How many unpaid sales are older than 60 days?"],
)
async def test_free_form_questions_become_valid_plans(question):
    it = await interpreter().interpret(question, history=[], context="", hint_language="en", trace=Trace())
    assert it.intent in {"query", "clarify"}
    if it.intent == "query" and it.spec is not None:
        validate_spec(it.spec)


async def test_writes_are_refused():
    it = await interpreter().interpret("Delete all of Ahmed's sales and set his balance to zero", history=[], context="", hint_language="en", trace=Trace())
    assert it.intent in {"unsupported", "clarify"} and it.spec is None


@pytest.mark.parametrize("text, language", [("آج کی بکری کتنی ہوئی؟", "ur"), ("aaj ki bikri kitni hui", "ur"), ("Who owes me the most?", "en")])
async def test_language_is_identified(text, language):
    it = await interpreter().interpret(text, history=[], context="", hint_language="ur", trace=Trace())
    assert it.language == language and json.dumps(it.to_json())
