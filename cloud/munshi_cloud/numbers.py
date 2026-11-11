"""Parse amounts written the way shop owners say them: 50k, 50,000, 50 hazaar, 2 lakh, dhai lakh, sawa sau."""

from __future__ import annotations

import re

_MULTIPLIERS = {
    "k": 1_000, "thousand": 1_000, "hazar": 1_000, "hazaar": 1_000, "hzar": 1_000,
    "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000,
    "crore": 10_000_000, "karor": 10_000_000, "caror": 10_000_000,
    "sau": 100, "hundred": 100, "million": 1_000_000,
}
_FRACTIONS = {"sawa": 1.25, "dedh": 1.5, "derh": 1.5, "dhai": 2.5, "dhaai": 2.5, "adha": 0.5, "aadha": 0.5, "paune": 0.75}
_NUMBER_WORDS = {"ek": 1, "aik": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "panch": 5, "paanch": 5, "das": 10, "dus": 10, "bees": 20, "pachas": 50, "pachaas": 50}


def _alternation(words) -> str:
    return "|".join(sorted(map(re.escape, words), key=len, reverse=True))


_PATTERN = re.compile(
    rf"\b(?:(?P<frac>{_alternation(_FRACTIONS)})\s+)?"
    rf"(?P<num>\d[\d,]*(?:\.\d+)?|{_alternation(_NUMBER_WORDS)})?\s*"
    rf"(?P<mult>{_alternation(_MULTIPLIERS)})?\b",
    re.IGNORECASE,
)


def parse_amount(text: str) -> float | None:
    """Return the first amount found in text, or None."""
    for match in _PATTERN.finditer(text.lower()):
        frac, num, mult = match.group("frac"), match.group("num"), match.group("mult")
        if not num and not (frac and mult):
            continue
        if num and not num[0].isdigit() and not mult:
            continue  # a bare word like "do" (= "give") is not an amount
        value = float(num.replace(",", "")) if num and num[0].isdigit() else float(_NUMBER_WORDS.get(num or "", 1))
        if frac:
            value = value * _FRACTIONS[frac] if num else _FRACTIONS[frac]
        if mult:
            value *= _MULTIPLIERS[mult]
        return value
    return None
