"""The real reader on real pictures. Skipped when Tesseract (with the Urdu model) is not installed.

The pictures in tests/data were rendered from HTML with the app's Noto Naskh font (Pillow here cannot join Arabic letters by itself):
a ruled Urdu table, a plain list, and the table with one row crossed out by a pen line."""

from __future__ import annotations

from pathlib import Path

import pytest

from munshi_cloud.ocr import reader
from munshi_cloud.ocr.engine import OcrUnavailable, TesseractEngine

DATA = Path(__file__).parent / "data"
try:
    ENGINE = TesseractEngine()
    skip = "urd" not in ENGINE.languages
except OcrUnavailable:
    ENGINE, skip = None, True

pytestmark = pytest.mark.skipif(skip, reason="Tesseract with the Urdu model is not installed")


def read(name: str) -> dict:
    result, preview, times = reader.read_page((DATA / name).read_bytes(), ENGINE)
    assert preview[:2] == b"\xff\xd8"
    return result


def test_ruled_urdu_table_names_amounts_and_dates():
    result = read("khata_ruled.png")
    assert result["status"] == "table" and result["direction"] == "rtl"
    assert [c["type"] for c in result["columns"]] == ["text", "amount", "date"]
    rows = [[c["text"] for c in r["cells"]] for r in result["rows"]]
    assert len(rows) == 6
    names = [r[0] for r in rows]
    assert sum(n in ("احمد علی", "رحمان", "فاطمہ بی بی", "بشیر احمد", "نعیم", "سلیم خان") for n in names) >= 5
    assert [r[1] for r in rows] == ["1500", "2500", "800", "3200", "450", "1000"]
    assert [r[2] for r in rows] == ["2026-11-12", "2026-11-13", "2026-11-13", "2026-11-14", "2026-11-15", "2026-11-16"]


def test_plain_list_of_names_and_amounts():
    result = read("khata_list.png")
    assert result["status"] == "table" and len(result["columns"]) == 2
    amounts = [r["cells"][1]["text"] for r in result["rows"]]
    assert len(amounts) == 6 and sum(a in ("1500", "2500", "800", "3200", "450", "1000") for a in amounts) >= 5


def test_crossed_out_row_is_greyed_out_not_dropped():
    result = read("khata_struck.png")
    assert result["status"] == "table"
    assert len(result["rows"]) == 6
    excluded = [i for i, r in enumerate(result["rows"]) if r["excluded"]]
    assert excluded == [2]
