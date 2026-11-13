import json
from pathlib import Path

import pytest
from munshi_cloud.language import combine, detect

CASES = [json.loads(line) for line in (Path(__file__).parent / "data" / "language_cases.jsonl").read_text(encoding="utf-8").splitlines()]


def test_accuracy_on_the_case_file_is_at_least_ninety_percent():
    assert len(CASES) >= 40
    wrong = [(c["text"], c["language"], detect(c["text"]).language) for c in CASES if detect(c["text"]).language != c["language"]]
    accuracy = 1 - len(wrong) / len(CASES)
    assert accuracy >= 0.90, f"{accuracy:.0%} correct; misses: {wrong}"


@pytest.mark.parametrize("language", ["ur", "en", "pa", "ps"])
def test_every_language_is_covered_by_the_case_file(language):
    assert sum(1 for c in CASES if c["language"] == language) >= 6


def test_script_and_flags():
    assert detect("آج کتنی بکری ہوئی؟").script == "arabic" and detect("آج کتنی بکری ہوئی؟").romanized is False
    roman = detect("aaj ki bikri kitni hui")
    assert roman.language == "ur" and roman.romanized is True and roman.script == "latin"
    assert detect("Who owes me the most?").romanized is False
    assert detect("last month ki top 5 products dikhao").mixed is True


def test_pashto_only_letters_are_decisive():
    guess = detect("ښه ورځ ده")
    assert guess.language == "ps" and guess.confidence >= 0.9


def test_empty_or_wordless_text_falls_back_to_the_default_with_zero_confidence():
    assert detect("") == detect("   ") and detect("").confidence == 0.0
    assert detect("", default="en").language == "en"


def test_unknown_latin_text_is_low_confidence_english():
    guess = detect("xyzzy plugh")
    assert guess.language == "en" and guess.confidence <= 0.3


def test_combine_agreement_raises_confidence():
    heuristic = detect("aaj ki bikri kitni hui")
    language, confidence = combine(heuristic, "ur", 0.8)
    assert language == "ur" and confidence >= 0.8


def test_combine_disagreement_lowers_confidence_and_the_model_wins():
    heuristic = detect("aaj ki bikri kitni hui")
    language, confidence = combine(heuristic, "pa", 0.9)
    assert language == "pa" and confidence < 0.9 * 0.9


def test_combine_cannot_overrule_pashto_letters():
    heuristic = detect("ښه ورځ ده")
    language, confidence = combine(heuristic, "ur", 0.95)
    assert language == "ps" and confidence <= 0.6


def test_combine_without_a_model_opinion_returns_the_heuristic():
    heuristic = detect("Who owes me the most?")
    assert combine(heuristic, None, None) == (heuristic.language, heuristic.confidence)


@pytest.mark.parametrize("text", ["Which medicines expire soon", "How much did I sell today?", "Show customers who are overdue", "What is my total balance receivable", "Remind everyone who owes more than ten thousand"])
def test_ordinary_english_is_recognised_with_enough_confidence_not_to_trigger_a_confirmation(text):
    """Regression (found by the offline eval): English questions made of words outside a small lexicon scored no evidence, were treated as unclear,
    and the owner got an Urdu "did you mean ...?" prompt for a plain English question."""
    guess = detect(text)
    assert guess.language == "en" and guess.confidence >= 0.6, (text, guess)
