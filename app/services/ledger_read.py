"""Reading a photographed ledger page on this computer.

The reader is Tesseract, if it is installed (with its Urdu data). It is made for print: on handwriting expect it to
get little right. So nothing it reads is trusted: every value is a draft for a person to check against the picture.
Without a reader the page is still kept and typed in beside the picture.
"""
import csv
import datetime as dt
import io
import os
import re
import shutil
import subprocess
from pathlib import Path

# Urdu and Arabic digits to Western ones
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
DATE = re.compile(r"(?<!\d)(\d{1,4})\s*[-/.۔]\s*(\d{1,2})\s*[-/.۔]\s*(\d{2,4})(?!\d)")
NUMBER = re.compile(r"(?<![\d.])\d[\d,]*(?:\.\d{1,2})?(?![\d.])")
PAID = re.compile(r"wasool|wasul|jama|paid|received|وصول|جمع|ادا", re.I)
SURE = 75  # the reader's own confidence below this is flagged


def engine() -> dict | None:
    """The installed reader: {"path", "languages"}; None when there is none."""
    found = os.environ.get("POS_TESSERACT") or shutil.which("tesseract")
    if not found:
        for folder in ("ProgramFiles", "LOCALAPPDATA"):
            candidate = Path(os.environ.get(folder, "")) / "Tesseract-OCR" / "tesseract.exe"
            if candidate.is_file():
                found = str(candidate)
                break
    if not found:
        return None
    try:
        listed = subprocess.run([found, "--list-langs"], capture_output=True, text=True, encoding="utf-8", timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    languages = [x for x in ("urd", "eng") if x in listed.split()]
    return {"path": found, "languages": languages} if languages else None


def lines_of(tsv: str) -> list:
    """[(text, confidence)] for each line of Tesseract's table output."""
    lines: dict = {}
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        word = (row.get("text") or "").strip()
        if not word or float(row.get("conf") or -1) < 0:
            continue
        key = (row["block_num"], row["par_num"], row["line_num"])
        lines.setdefault(key, []).append((word, float(row["conf"])))
    return [(" ".join(w for w, _ in words), round(sum(c for _, c in words) / len(words))) for words in lines.values()]


def _date(day, month, year):
    if len(day) == 4:  # year first
        day, year = year, day
    year = int(year) + (2000 if len(year) == 2 else 0)
    try:
        return dt.date(year, int(month), int(day)).isoformat()
    except ValueError:
        return ""


def entry(text: str, confidence: int) -> dict:
    """A draft ledger entry from one line of text."""
    plain = text.translate(DIGITS)
    found = DATE.search(plain)
    date = _date(*found.groups()) if found else ""
    rest = plain[:found.start()] + " " + plain[found.end():] if found else plain
    numbers = [float(n.replace(",", "")) for n in NUMBER.findall(rest)]
    name = re.sub(r"\s+", " ", NUMBER.sub(" ", rest)).strip(" -|:=،_")
    return {"raw": text, "date": date, "name": name[:80], "amount": numbers[-1] if len(numbers) == 1 else (max(numbers) if numbers else ""),
            "type": "payment" if PAID.search(plain) else "credit", "note": "", "confidence": confidence,
            "several_numbers": len(numbers) > 1}


def read(image: Path) -> tuple[str, list]:
    """(reader used, draft entries). Raises RuntimeError with words a person can act on."""
    found = engine()
    if not found:
        return "none", []
    try:
        done = subprocess.run([found["path"], str(image), "stdout", "-l", "+".join(found["languages"]), "--psm", "6", "tsv"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("The reader did not finish. Type the entries beside the picture.")
    if done.returncode:
        raise RuntimeError("The reader could not read this picture. Type the entries beside it.")
    drafts = [entry(text, confidence) for text, confidence in lines_of(done.stdout)]
    return "tesseract " + "+".join(found["languages"]), [d for d in drafts if d["amount"] != "" or d["date"]][:200]
