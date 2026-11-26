"""Language detection (English / Urdu script / Roman Urdu) and Urdu term translation.

The pipeline flow for a question like "کل کی فروخت کتنی تھی" or "aaj ki sale kitni hai":
  1. detect_language()      → "ur" | "roman_ur" | "en"
  2. translate_terms()      → appends the English meaning in parentheses after each
                              known Urdu/Roman-Urdu term so BM25 retrieval and the
                              SQL-generation LLM both understand the question.
  3. ANSWER_LANG[lang]      → instruction telling the answer LLM which language to reply in
                              (always the same language the user asked in).
"""
import json
import re
import threading

from .config import GLOSSARY_PATH

# Any character in the Arabic/Urdu script block (covers Urdu 0600–06FF)
URDU_SCRIPT = re.compile(r"[\u0600-\u06FF]")

# Roman-Urdu words that rarely appear in English questions (used for detection only)
ROMAN_URDU_WORDS = {
    "aaj", "kal", "kitna", "kitni", "kitne", "bikri", "farokht", "gahak", "grahak",
    "saman", "saaman", "maal", "kharcha", "kharche", "adaigi", "adaygi", "baqaya",
    "qeemat", "keemat", "munafa", "rasid", "tadad", "meqdar", "miqdar", "dukan",
    "mahina", "mahine", "mahiny", "saal", "hafta", "haftay", "zyada", "paisay",
    "rupaye", "rupay", "rupaya", "dikhao", "batao", "kharidari", "wapsi", "baqi",
    "hai", "hain", "tha", "thi", "thay", "mujhe", "mera", "meri", "kya", "kyun",
    "kyu", "nahi", "nhi", "abhi", "hue", "hua", "liye", "karo", "kar",
}

# How the answer step should phrase its reply, per detected language
ANSWER_LANG = {
    "pa": "Punjabi in Shahmukhi script (پنجابی).",
    "ps": "Pashto (پښتو).",
    "ur": "Urdu (اردو, written in proper right-to-left Urdu script). Use Pakistani shopkeeping vocabulary, e.g. فروخت, گاہک, اسٹاک.",
    "roman_ur": "Roman Urdu (Urdu written in Latin letters, the way Pakistani shopkeepers type, e.g. 'Aaj ki sale 15,000 rupay thi').",
    "en": "English.",
}

_lock = threading.Lock()
_glossary_cache = None


def detect_language(text: str) -> str:
    """Detect 'ur' (Urdu script), 'roman_ur' (Roman Urdu) or 'en' (English)."""
    if not text or not text.strip():
        return "en"
    if re.search(r"[ټډړږښځڅڼۍېۀ]", text):
        return "ps"
    if re.search(r"[\u0a00-\u0a7f]|(?:^|\s)(?:دا|دی|دیاں|نوں|وچ|اے|نیں|تے|کنا|کنی|کنے|دسو)(?=\s|$|؟)", text):
        return "pa"
    urdu_chars = len(URDU_SCRIPT.findall(text))
    if urdu_chars >= 2 and urdu_chars >= len(text) * 0.10:
        return "ur"
    tokens = re.findall(r"[a-z]+", text.lower())
    if not tokens:
        return "en"
    hits = sum(1 for t in tokens if t in ROMAN_URDU_WORDS)
    if hits >= 1 and hits / len(tokens) >= 0.20:
        return "roman_ur"
    return "en"


def load_glossary() -> dict:
    """Load (and cache) urdu_glossary.json → {"urdu_to_en": {...}, "roman_to_en": {...}}."""
    global _glossary_cache
    if _glossary_cache is None:
        with _lock:
            if _glossary_cache is None:
                try:
                    raw = json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    raw = {"urdu_to_en": {}, "roman_to_en": {}}
                raw.pop("_comment", None)
                _glossary_cache = raw
    return _glossary_cache


def translate_terms(text: str) -> str:
    """Append the English meaning after every known Urdu/Roman-Urdu term.

    Example: "کل کی فروخت" → "کل(yesterday) کی فروخت(sales)"
             "aaj ki sale kitni hai" → "aaj(today) ki sale kitni(how much) hai"
    """
    g = load_glossary()
    out = text
    # Urdu script: plain substring replace, longest terms first (phrases before words)
    for term, en in sorted(g.get("urdu_to_en", {}).items(), key=lambda kv: -len(kv[0])):
        if term in out:
            out = out.replace(term, f"{term}({en})")
    # Roman Urdu: word-boundary replace, case-insensitive, keep original casing
    for term, en in sorted(g.get("roman_to_en", {}).items(), key=lambda kv: -len(kv[0])):
        pattern = re.compile(rf"\b{re.escape(term)}\b", re.IGNORECASE)
        if pattern.search(out):
            out = pattern.sub(lambda m: f"{m.group(0)}({en})", out)
    return out


def glossary_block() -> str:
    """Readable glossary text injected into the SQL-generation system prompt."""
    g = load_glossary()
    lines = []
    for term, en in g.get("urdu_to_en", {}).items():
        lines.append(f"  {term} = {en}")
    for term, en in g.get("roman_to_en", {}).items():
        lines.append(f"  {term} = {en}")
    return "\n".join(lines) if lines else "  (none)"
