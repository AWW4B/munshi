"""Fast, deterministic language identification for Urdu, English, Punjabi and Pashto, in native script or Roman.

This is a first opinion that costs nothing. The primary model gives its own reading of the language while it
interprets the message. `combine()` reconciles the two, and disagreement lowers the confidence, so the
confirmation policy can ask the user. Scores are evidence ratios, not calibrated probabilities.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Letters that exist in Pashto script but not in Urdu: a near-certain signal.
_PASHTO_LETTERS = set("ټډړږښګڼۍېځڅ")
# Frequent function words. Shahmukhi Punjabi shares Urdu's alphabet, so words decide.
_PA_NATIVE = {"نوں", "دا", "دی", "دے", "تُسی", "تسی", "کتھے", "کنّا", "کنا", "اے", "سی", "ہیگا", "ساڈا", "تہاڈا", "کیہ", "ایتھے", "اوہ", "وچ", "نال"}
_PS_NATIVE = {"دی", "ده", "زه", "ته", "څه", "څومره", "چې", "کې", "سره", "نن", "پیسې", "ولې", "دلته", "هغه", "یم", "یې"}
_UR_NATIVE = {"ہے", "ہیں", "کا", "کی", "کے", "میں", "نے", "کو", "سے", "کتنا", "کتنی", "کیا", "آج", "ادھار", "بکری", "مجھے", "ہمیں", "کون", "ہوں"}

_ROMAN_UR = {"hai", "hain", "ka", "ki", "ke", "mein", "main", "ne", "ko", "se", "kitna", "kitni", "kya", "aaj", "aj", "udhaar", "udhar",
             "bikri", "mujhe", "kaun", "kon", "kis", "zyada", "ziada", "kal", "batao", "bataen", "dikhao", "hua", "hui", "wala", "wali",
             "mahine", "pichle", "diye", "liye", "becha", "kharcha", "baqaya", "dena", "dene", "hazaar", "lakh", "ab", "aur", "nahi", "haan"}
_ROMAN_PA = {"tusi", "tussi", "kithe", "kinna", "kinni", "hega", "hegi", "nu", "noo", "da", "di", "de", "sanu", "tuhada", "saada",
             "kehda", "kiddan", "aithe", "othe", "vich", "naal", "ki haal", "karo ji", "kar do", "dasso", "dass"}
_ROMAN_PS = {"sanga", "sanga", "za", "ta", "che", "kho", "wror", "dalta", "tsumra", "sumra", "pase", "paise", "ka", "da", "de", "wa",
             "khabara", "manana", "kawal", "kawam", "nan", "parun", "zama", "sta", "yam", "yi"}
_ENGLISH = {"the", "is", "are", "what", "who", "how", "much", "many", "my", "me", "show", "today", "sales", "owe", "owes", "stock",
            "low", "top", "products", "this", "month", "last", "please", "and", "of", "to", "for", "in", "customers", "expiring", "did", "does"}

_WORD = re.compile(r"[\w؀-ۿݐ-ݿ]+", re.UNICODE)
_ARABIC_SCRIPT = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_LATIN = re.compile(r"[A-Za-z]")


@dataclass(frozen=True)
class LanguageGuess:
    language: str            # ur | en | pa | ps
    confidence: float        # 0..1, evidence strength
    script: str              # arabic | latin | mixed | none
    mixed: bool              # code-switching detected (e.g. Urdu with English words)
    romanized: bool          # Roman Urdu/Punjabi/Pashto written in Latin letters


def detect(text: str, default: str = "ur") -> LanguageGuess:
    words = [w.lower() for w in _WORD.findall(text or "")]
    arabic = len(_ARABIC_SCRIPT.findall(text or ""))
    latin = len(_LATIN.findall(text or ""))
    if not words:
        return LanguageGuess(default, 0.0, "none", False, False)
    script = "arabic" if arabic and not latin else "latin" if latin and not arabic else "mixed"

    if arabic:
        if any(ch in _PASHTO_LETTERS for ch in text):
            return LanguageGuess("ps", 0.9, script, bool(latin), False)
        scores = {"ur": _hits(words, _UR_NATIVE), "pa": _hits(words, _PA_NATIVE), "ps": _hits(words, _PS_NATIVE)}
        best, conf = _pick(scores, default="ur")
        # Arabic-script text with no function-word evidence is most likely Urdu in this market, with low confidence.
        return LanguageGuess(best, conf if sum(scores.values()) else 0.55, script, bool(latin), False)

    scores = {"en": _hits(words, _ENGLISH), "ur": _hits(words, _ROMAN_UR), "pa": _hits(words, _ROMAN_PA), "ps": _hits(words, _ROMAN_PS)}
    # Shared short words ("da", "de", "ka") make Punjabi and Pashto look stronger than they are; only distinctive words count double.
    scores["pa"] += sum(1 for w in words if w in {"tusi", "tussi", "kithe", "kinna", "hega", "sanu", "tuhada", "kiddan", "dasso"})
    scores["ps"] += sum(1 for w in words if w in {"sanga", "za", "wror", "tsumra", "khabara", "zama", "sta", "kawam", "dalta"})
    best, conf = _pick(scores, default=default)
    roman = best in {"ur", "pa", "ps"}
    mixed = scores["en"] > 0 and any(scores[k] > 0 for k in ("ur", "pa", "ps"))
    if not sum(scores.values()):
        return LanguageGuess(default if latin == 0 else "en", 0.3, script, False, False)
    return LanguageGuess(best, conf, script, mixed, roman)


def _hits(words: list[str], vocab: set[str]) -> int:
    return sum(1 for w in words if w in vocab)


def _pick(scores: dict[str, float], default: str) -> tuple[str, float]:
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (best, top), second = ranked[0], ranked[1][1] if len(ranked) > 1 else 0
    if top == 0:
        return default, 0.3
    # Margin-based evidence: a clear winner approaches 0.95, a tie sits near 0.5.
    return best, round(min(0.95, 0.5 + 0.45 * (top - second) / top), 2)


def combine(heuristic: LanguageGuess, model_language: str | None, model_confidence: float | None) -> tuple[str, float]:
    """Reconcile the deterministic guess with the model's reading. Agreement raises confidence, disagreement lowers it."""
    if not model_language:
        return heuristic.language, heuristic.confidence
    model_confidence = 0.5 if model_confidence is None else max(0.0, min(1.0, model_confidence))
    if model_language == heuristic.language:
        return model_language, round(min(0.99, max(model_confidence, heuristic.confidence) + 0.1 * min(model_confidence, heuristic.confidence)), 2)
    # The model sees meaning and context, so it wins a disagreement unless the script makes it impossible
    # (Pashto-only letters present), but confidence drops so a borderline case gets confirmed.
    if heuristic.language == "ps" and heuristic.confidence >= 0.9:
        return "ps", 0.6
    return model_language, round(model_confidence * (1 - 0.5 * heuristic.confidence), 2)


SPEECH_LOCALE = {"ur": "ur-PK", "en": "en-PK", "pa": "pa-PK", "ps": "ps-AF"}
NAMES = {"ur": "Urdu", "en": "English", "pa": "Punjabi", "ps": "Pashto"}
