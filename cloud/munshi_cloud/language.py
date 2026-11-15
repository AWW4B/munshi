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
_PA_NATIVE = {"نوں", "تُسی", "تسی", "کتھے", "کنّا", "کنا", "کنی", "کنے", "کنیاں", "اے", "ہیگا", "ساڈا", "ساڈی", "ساڈے", "تہاڈا", "تہاڈی", "کیہ",
              "ایتھے", "اوتھے", "اوہ", "وچ", "مینوں", "تینوں", "اسی", "ودھ", "دسو", "دَسو", "کہڑے", "کہڑی", "کہڑا", "توں", "اج", "وکری", "نیں", "بچیا", "ہوئی اے"}
# Words that are Punjabi and not Urdu (Urdu says آج, میں, سے, ہے): these count double.
_PA_DISTINCT_NATIVE = {"تسی", "تُسی", "کتھے", "کنا", "کنی", "کنے", "مینوں", "ودھ", "دسو", "کہڑے", "کہڑی", "ایتھے", "اوتھے", "اے", "توں", "وچ", "اج", "وکری", "نیں", "ساڈی", "ساڈا", "تہاڈا"}
_PS_NATIVE = {"دی", "ده", "زه", "ته", "څه", "څومره", "چې", "کې", "سره", "نن", "پیسې", "ولې", "دلته", "هغه", "یم", "یې", "زما", "ستا", "څوک", "ورځ", "ما", "ووایه", "دي", "لري", "ټولو", "زیات"}
_UR_NATIVE = {"ہے", "ہیں", "کا", "کی", "کے", "میں", "نے", "کو", "سے", "کتنا", "کتنی", "کیا", "آج", "ادھار", "بکری", "مجھے", "ہمیں", "کون", "ہوں"}

_ROMAN_UR = {"wali", "wale", "cheez", "cheezein", "cheezen", "chahiye", "report", "hafte", "hafta", "dawai", "dawaiyan", "hai", "hain", "ka", "ki", "ke", "mein", "main", "ne", "ko", "se", "kitna", "kitni", "kya", "aaj", "aj", "udhaar", "udhar",
             "bikri", "mujhe", "kaun", "kon", "kis", "zyada", "ziada", "kal", "batao", "bataen", "dikhao", "hua", "hui", "wala", "wali",
             "mahine", "pichle", "diye", "liye", "becha", "kharcha", "baqaya", "dena", "dene", "hazaar", "lakh", "ab", "aur", "nahi", "haan"}
_ROMAN_PA = {"tusi", "tussi", "kithe", "kinna", "kinni", "kinne", "hega", "hegi", "noo", "sanu", "tuhada", "tuhadi", "saada", "sadi", "sada",
             "kehda", "kehde", "kiddan", "aithe", "ithe", "othe", "vich", "dasso", "dass", "ae", "oh", "ne", "ton", "vadh", "hoi", "bacheya", "maal",
             "menu", "tenu", "asi"}
_PA_DISTINCT_ROMAN = {"tusi", "tussi", "kithe", "kinna", "kinni", "kinne", "hega", "sanu", "tuhada", "tuhadi", "sadi", "kiddan", "dasso", "kehde", "kehda",
                      "vich", "ae", "ton", "vadh", "bacheya", "menu", "tenu", "aithe", "ithe", "asi"}
_ROMAN_PS = {"sanga", "za", "che", "chi", "kho", "wror", "wroor", "dalta", "tsumra", "sumra", "pase", "da", "dee", "di", "shawe", "shta", "ghwaram",
             "khabara", "manana", "kawal", "kawam", "nan", "parun", "zama", "sta", "yam", "yi", "dokan", "ke", "pa"}
_PS_DISTINCT_ROMAN = {"sanga", "za", "wror", "wroor", "tsumra", "sumra", "khabara", "zama", "sta", "kawam", "dalta", "shawe", "shta", "ghwaram", "dokan", "dee", "nan"}
_ENGLISH = {"the", "is", "are", "was", "were", "what", "who", "whom", "which", "when", "where", "why", "how", "much", "many", "my", "me", "i", "we", "you", "it", "show", "tell", "give", "list",
            "today", "yesterday", "tomorrow", "week", "month", "year", "last", "next", "this", "that", "these", "those", "sales", "sale", "sell", "sold", "selling", "owe", "owes", "owed",
            "stock", "low", "top", "best", "most", "least", "biggest", "highest", "lowest", "products", "product", "items", "item", "medicines", "medicine", "expire", "expires", "expiring",
            "expired", "expiry", "soon", "please", "and", "or", "of", "to", "for", "in", "on", "at", "from", "with", "by", "customers", "customer", "suppliers", "supplier", "did", "does", "do",
            "have", "has", "any", "all", "total", "balance", "credit", "limit", "paid", "payment", "payments", "received", "receivable", "receivables", "purchase", "purchases", "price", "profit",
            "than", "more", "less", "over", "under", "above", "below", "can", "could", "would", "should", "need", "want", "check", "find", "send", "reminder", "remind", "report", "reports",
            "sell", "name", "names", "second", "first", "third", "bought", "buy", "buying", "ordered", "order", "pending", "unpaid", "overdue", "ago", "older", "newer", "between", "about"}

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
        scores = {"ur": _hits(words, _UR_NATIVE), "pa": _hits(words, _PA_NATIVE) + _hits(words, _PA_DISTINCT_NATIVE), "ps": _hits(words, _PS_NATIVE)}
        best, conf = _pick(scores, default="ur")
        # Arabic-script text with no function-word evidence is most likely Urdu in this market, with low confidence.
        return LanguageGuess(best, conf if sum(scores.values()) else 0.55, script, bool(latin), False)

    scores = {"en": _hits(words, _ENGLISH), "ur": _hits(words, _ROMAN_UR), "pa": _hits(words, _ROMAN_PA) + _hits(words, _PA_DISTINCT_ROMAN),
              "ps": _hits(words, _ROMAN_PS) + _hits(words, _PS_DISTINCT_ROMAN)}
    # Roman Urdu is full of English nouns ("low stock", "top products"), so a native function word wins over English
    # nouns; pure English has none of them.
    native = max(("ur", "pa", "ps"), key=lambda k: scores[k])
    if scores[native] >= 1 and scores[native] >= 0.4 * scores["en"]:
        scores["en"] = min(scores["en"], scores[native] - 0.01)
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
    if heuristic.language == "en" and heuristic.script == "latin" and heuristic.confidence >= 0.8:
        return "en", max(0.6, min(0.9, heuristic.confidence))
    return model_language, round(model_confidence * (1 - 0.5 * heuristic.confidence), 2)


SPEECH_LOCALE = {"ur": "ur-PK", "en": "en-PK", "pa": "pa-PK", "ps": "ps-AF"}
NAMES = {"ur": "Urdu", "en": "English", "pa": "Punjabi", "ps": "Pashto"}
