"""Digits, amounts and dates as they are written in a khata: Urdu and Arabic-Indic digits, commas, "Rs", "/-"."""

from __future__ import annotations

import re

_DIGITS = {**{ord(c): str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")}, **{ord(c): str(i) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")},
           ord("٫"): ".", ord("٬"): ",", ord("،"): ",", ord("−"): "-", ord("–"): "-", ord("—"): "-"}
_ARABIC_LETTER = re.compile("[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
_RS = re.compile(r"(?i)\b(?:rs|pkr)\b\.?|₨|روپے|روپیے|روپیہ")
_NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")
_DATE = re.compile(r"^(\d{1,2})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{2,4})$")


def normalise_digits(text: str) -> str:
    """Urdu (۰-۹) and Arabic-Indic (٠-٩) digits become ASCII; Arabic separators and dashes become the ASCII ones."""
    return (text or "").translate(_DIGITS)


def parse_amount(text: str) -> float | None:
    """'Rs 1,500/-' -> 1500.0, '۱۵۰۰' -> 1500.0. None when the text is not just an amount."""
    s = normalise_digits(text or "").strip()
    s = _RS.sub(" ", s)
    s = re.sub(r"[/\=_|]+-?\s*$", "", s.strip())          # trailing "/-", "/="
    s = s.strip().strip("-").strip() if s.strip().endswith("-") and not s.strip().startswith("-") else s.strip()
    s = s.replace(",", "").replace(" ", "")
    s = s.replace("O", "0").replace("o", "0") if re.fullmatch(r"[0-9Oo.]+", s) and any(c.isdigit() for c in s) else s
    if not _NUMBER.match(s):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def clean_amount_text(text: str) -> str:
    """The cell text with an amount normalised ('۱,۵۰۰/-' -> '1500'); anything else is only digit-normalised."""
    value = parse_amount(text)
    if value is None:
        return normalise_digits(text or "").strip()
    return str(int(value)) if value == int(value) else f"{value:.2f}".rstrip("0").rstrip(".")


def parse_date(text: str) -> str | None:
    """'16/11/26' or '۱۶-۱۱-۲۰۲۶' -> '2026-11-16' (day first, as it is written in Pakistan). None when it is not a date."""
    m = _DATE.match(normalise_digits(text or "").strip())
    if not m:
        return None
    day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if year < 100:
        year += 2000
    if not (1 <= month <= 12 and 1 <= day <= 31 and 1990 <= year <= 2100):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def is_arabic_script(text: str) -> bool:
    return bool(_ARABIC_LETTER.search(text or ""))


def letters_in(text: str) -> bool:
    return any(c.isalpha() for c in text or "")
