"""Read one page: clean the photo, run the reader, build a table (or, failing that, plain lines and the reason).

The result is a plain dict (it goes to the screen as JSON):

    {status: "table" | "lines" | "unreadable", reason: {code, en, ur} | None, warnings: [{code, en, ur}],
     direction: "rtl" | "ltr", columns: [{name, type}], rows: [{cells: [{text, confidence, box, struck}], excluded, excluded_reason}],
     notes: {top: [text], bottom: [text]}, lines: [{text, confidence, box, parts: [{text, kind}]}], confidence, words, size: [w, h], skew}

`type` is text, number, amount or date. Boxes are fractions of the picture (x0, y0, x1, y1), so they fit any display size.

Two looks at the page: the whole page once (to find where the rows and columns are), then the cells again in strips, one band per
cell, which reads short numbers and weak words much better than the page did.
"""

from __future__ import annotations

import re
import statistics
import time
from collections.abc import Callable

from PIL import Image, ImageStat

from . import layout, preprocess
from .digits import clean_amount_text, normalise_digits, parse_amount, parse_date
from .engine import Word
from .strike import struck

LOW_CONFIDENCE = 60.0
HEADER_HINT = re.compile(r"(?i)(amount|rs|price|total|balance|udhaar|udhar|qty|رقم|بقایا|قیمت|کل|ادھار|اُدھار|روپے|مبلغ|وصولی|جمع|باقی)")
NUMERIC_TYPES = ("number", "amount", "date")

REASONS = {
    "not_columns": ("The writing is not in straight columns, so Munshi could not make a table by itself.", "تحریر سیدھے کالموں میں نہیں ہے، اس لیے منشی خود جدول نہیں بنا سکا۔"),
    "blurry": ("The photo is blurry. Take it again holding the phone steady, close enough to read.", "تصویر دھندلی ہے۔ فون کو سیدھا اور مستحکم پکڑ کر دوبارہ کھینچیں۔"),
    "too_dark": ("The photo is too dark. Take it again in better light.", "تصویر بہت اندھیری ہے۔ بہتر روشنی میں دوبارہ کھینچیں۔"),
    "handwriting": ("This looks like handwriting that Munshi cannot read well.", "یہ ایسی ہاتھ کی لکھائی لگتی ہے جسے منشی ٹھیک سے نہیں پڑھ سکتا۔"),
    "no_text": ("No writing could be found on this page.", "اس صفحے پر کوئی تحریر نہیں ملی۔"),
    "cut_off": ("The page is cut off at the edge. Take the photo again with the whole page inside.", "صفحہ کنارے سے کٹا ہوا ہے۔ پورے صفحے کے ساتھ دوبارہ تصویر کھینچیں۔"),
    "low_confidence": ("Many words were hard to read. Please check the highlighted cells.", "کئی الفاظ پڑھنا مشکل تھا۔ نمایاں خانوں کو دیکھ لیں۔"),
    "no_urdu_model": ("The Urdu reading model is not installed on this computer, so only English and numbers can be read.", "اردو پڑھنے کا ماڈل اس کمپیوٹر پر نہیں ہے، اس لیے صرف انگریزی اور ہندسے پڑھے جا سکتے ہیں۔"),
}


def reason(code: str) -> dict:
    en, ur = REASONS[code]
    return {"code": code, "en": en, "ur": ur}


def _norm_box(box: tuple[float, float, float, float] | None, size: tuple[int, int]) -> list[float] | None:
    if box is None:
        return None
    w, h = size
    return [round(max(0, min(1, box[0] / w)), 4), round(max(0, min(1, box[1] / h)), 4), round(max(0, min(1, box[2] / w)), 4), round(max(0, min(1, box[3] / h)), 4)]


# ---------------------------------------------------------------- column types
def _fix_digits(text: str) -> str:
    """Letters a reader mistakes for digits, inside a cell that is mostly digits."""
    s = normalise_digits(text)
    if len(s) >= 2 and sum(c.isdigit() for c in s) >= len(s) / 2:
        s = s.translate(str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1"}))
    return s


def _numericish(text: str) -> bool:
    return bool(text) and parse_amount(_fix_digits(text)) is not None


def guess_type(header: str, values: list[str]) -> str:
    filled = [v for v in values if v.strip()]
    if not filled:
        return "text"
    if sum(1 for v in filled if parse_date(v)) >= 0.7 * len(filled):
        return "date"
    nums = [parse_amount(_fix_digits(v)) for v in filled]
    good = [n for n in nums if n is not None]
    if len(good) >= 0.7 * len(filled):
        if HEADER_HINT.search(header or "") or any("rs" in v.lower() or "/-" in v or "روپ" in v for v in filled):
            return "amount"
        if statistics.median(good) >= 100 and all(n == int(n) for n in good):
            return "amount"
        return "number"
    return "text"


def _kind_of(text: str) -> str:
    if parse_date(text):
        return "date"
    if _numericish(text):
        return "amount"
    return "name"


def _find_header(rows: list[layout.Row], ncols: int) -> bool:
    """The first row is a heading when it holds no numbers while some column below it is mostly numbers."""
    if len(rows) < 2:
        return False
    first = [c.text for c in rows[0].cells if c.text]
    if not first or any(_numericish(t) or parse_date(t) for t in first):
        return False
    for i in range(ncols):
        values = [r.cells[i].text for r in rows[1:] if r.cells[i].text]
        if len(values) >= 2 and sum(1 for v in values if _numericish(v) or parse_date(v)) >= 0.6 * len(values):
            return True
    return False


# ---------------------------------------------------------------- the second look: one band per cell
def _read_strips(engine, gray: Image.Image, jobs: list[tuple[int, tuple[float, float, float, float]]], lang: str) -> dict[int, tuple[str, float]]:
    """Cut each cell out of the page, stack the pieces with white between them, read the stack once. {job id: (text, confidence)}."""
    pieces = []
    for key, (x0, y0, x1, y1) in jobs:
        box = (max(0, int(x0)), max(0, int(y0)), min(gray.width, int(x1)), min(gray.height, int(y1)))
        if box[2] - box[0] >= 8 and box[3] - box[1] >= 8:
            pieces.append((key, gray.crop(box)))
    if not pieces:
        return {}
    margin, gap = 30, max(36, int(statistics.median(p.height for _, p in pieces)))
    width = max(p.width for _, p in pieces) + 2 * margin
    height = sum(p.height + gap for _, p in pieces) + gap
    sheet = Image.new("L", (width, height), 255)
    spans, y = [], gap
    for key, crop in pieces:
        sheet.paste(crop, (margin, y))
        spans.append((key, y - gap / 2, y + crop.height + gap / 2))
        y += crop.height + gap
    found: dict[int, list[Word]] = {}
    for w in engine.recognise(sheet, lang=lang, psm=6):
        for key, a, b in spans:
            if a <= w.cy < b:
                found.setdefault(key, []).append(w)
                break
    return {key: (layout.joined_text(ws), layout.mean_conf(ws)) for key, ws in found.items()}


def _is_better(kind: str, old: str, old_conf: float, new: str, new_conf: float) -> bool:
    if not new:
        return False
    if kind in NUMERIC_TYPES:
        if kind == "date":
            ok = bool(parse_date(new))
        else:
            ok = _numericish(new)
        if not ok:
            return False
        old_ok = bool(parse_date(old)) if kind == "date" else _numericish(old)
        return not old_ok or new_conf >= old_conf - 3
    return (not old and new_conf >= 30) or (bool(old) and new_conf > old_conf + 5)


def _refine(engine, gray: Image.Image, rows: list[layout.Row], bands: list[tuple[float, float]], header_row: bool, types: list[str]) -> None:
    """Read again, cell by cell, the cells the first look got wrong or missed: numbers in a column of numbers, weak words, whole rows it skipped."""
    jobs_num: list = []
    jobs_text: list = []
    where: dict[int, tuple[layout.Row, layout.Cell, str]] = {}
    for ri, r in enumerate(rows):
        if header_row and ri == 0:
            continue
        top, bottom = r.box[1] - 4, r.box[3] + 4
        if r.unread:
            top, bottom = r.cy - 0.75 * r.height, r.cy + 0.75 * r.height
        for ci, c in enumerate(r.cells):
            kind = types[ci]
            key = ri * 100 + ci
            job = (key, (bands[ci][0] + 2, top, bands[ci][1] - 2, bottom))
            if kind in NUMERIC_TYPES:
                if c.words or r.unread:
                    jobs_num.append(job)
                    where[key] = (r, c, kind)
            elif r.unread or (c.words and c.conf < 80):
                jobs_text.append(job)
                where[key] = (r, c, kind)
    for jobs, lang in ((jobs_num, "eng"), (jobs_text, "urd+eng")):
        if not jobs:
            continue
        for key, (text, conf) in _read_strips(engine, gray, jobs, lang).items():
            r, c, kind = where[key]
            if _is_better(kind, c.text, c.conf if c.words else 0.0, text, conf):
                c.text, c.conf, c.reread = text, conf, True


# ---------------------------------------------------------------- the page
def read_words(page: preprocess.Page, words: list[Word], *, has_urdu: bool = True, rules: dict | None = None, engine=None) -> dict:
    """Everything after the first look: rows, columns, crossed-out rows, the second look, the verdict."""
    size = page.gray.size
    words = layout.clean_words(words)
    quality = page.quality
    result: dict = {"status": "unreadable", "reason": None, "warnings": [], "direction": "ltr", "columns": [], "rows": [], "lines": [],
                    "notes": {"top": [], "bottom": []}, "confidence": 0.0, "words": len(words), "size": list(size), "skew": page.angle}
    if not has_urdu:
        result["warnings"].append(reason("no_urdu_model"))
    if len(words) < 3:
        result["reason"] = reason(_why_nothing(quality))
        return result
    result["confidence"] = round(layout.mean_conf(words), 1)
    rtl = layout.reading_is_rtl(words)
    result["direction"] = "rtl" if rtl else "ltr"

    rules = rules or preprocess.find_rules(page.ink)
    ruling, _through = layout.classify_h_rules(rules["h"], words)
    med = layout.median_height(words)
    all_rows = layout.group_rows(words, ruling, med)
    title, rows, footer = layout.split_notes(all_rows, med)
    result["notes"] = {"top": [layout.joined_text(r.words) for r in title], "bottom": [layout.joined_text(r.words) for r in footer]}
    ink = preprocess.erase_vertical_rules(page.gray, page.ink, rules)[1]

    # Rows the reader skipped completely (typically a crossed-out line): the gap between two rows is two pitches wide and there is ink in it.
    body_words = [w for r in rows for w in r.words]
    x0, x1 = min(w.left for w in body_words), max(w.right for w in body_words)
    for position, cy in reversed(layout.infer_missing_rows(rows, med)):
        h = statistics.median(r.height for r in rows)
        band = ink.crop((int(x0), max(0, int(cy - 0.3 * h)), int(x1), min(size[1], int(cy + 0.3 * h) + 1)))
        if ImageStat.Stat(band).mean[0] / 255 >= 0.01:
            rows.insert(position, layout.Row(words=[], unread=True, place=(x0, cy, x1, h)))

    # Crossed-out rows: judged on the whole row, then cell by cell below.
    for r in rows:
        bx0, _, bx1, _ = r.box
        r.struck = struck(ink, bx0, bx1, r.cy - 0.3 * r.height, r.cy + 0.3 * r.height)

    edges = layout.column_edges([r for r in rows if r.words], med, rules["v"], (min(r.box[1] for r in rows), max(r.box[3] for r in rows)))
    bands = layout.assign_cells(rows, edges)
    layout.drop_junk_columns(rows, bands)
    ncols = len(rows[0].cells)
    layout.finish_cells(rows, rtl)
    result["lines"] = _lines(rows, size, rtl, med)

    if not _is_table(rows, ncols):
        result["status"] = "lines"
        result["reason"] = reason("not_columns")
        _diagnose(result, words, size, quality)
        return result

    names_guess = _find_header(rows, ncols)
    types = [guess_type("", [r.cells[i].text for r in (rows[1:] if names_guess else rows) if not r.struck]) for i in range(ncols)]
    if engine is not None:
        _refine(engine, page.gray, rows, bands, names_guess, types)
    if rtl:                                           # Urdu is read from the right: the first column is the rightmost
        for r in rows:
            r.cells.reverse()
            for i, c in enumerate(r.cells):
                c.col = i
    for r in rows:
        if r.struck:
            continue
        for c in r.cells:
            if c.words and not c.reread:
                b = c.box
                h = statistics.median(w.height for w in c.words)
                cy = (b[1] + b[3]) / 2
                c.struck = (b[2] - b[0]) >= 40 and struck(ink, b[0], b[2], cy - 0.3 * h, cy + 0.3 * h)
    header = _find_header(rows, ncols)
    body = rows[1:] if header else rows
    names = [c.text for c in rows[0].cells] if header else [""] * ncols
    columns = [{"name": names[i], "type": guess_type(names[i], [r.cells[i].text for r in body if not r.struck])} for i in range(ncols)]
    result["columns"] = columns
    result["rows"] = [_row_json(r, columns, size) for r in body]
    result["status"] = "table"
    _diagnose(result, words, size, quality)
    return result


def _is_table(rows: list[layout.Row], ncols: int) -> bool:
    if ncols < 2 or len(rows) < 2:
        return False
    filled = [sum(1 for c in r.cells if c.words) for r in rows if not r.unread]
    multi = sum(1 for f in filled if f >= 2)
    return multi >= max(2, 0.6 * len(filled))


def _row_json(r: layout.Row, columns: list[dict], size) -> dict:
    cells = []
    for c, col in zip(r.cells, columns):
        text = c.text
        if col["type"] in ("amount", "number") and text:
            text = clean_amount_text(_fix_digits(text)) if _numericish(text) else normalise_digits(text)
        elif col["type"] == "date" and text and parse_date(text):
            text = parse_date(text)
        box = c.box if c.words else (None if r.unread else None)
        cells.append({"text": text, "confidence": round(c.conf, 1) if (c.words or c.text) else None, "box": _norm_box(box, size),
                      "struck": bool(c.struck and not r.struck)})
    return {"cells": cells, "excluded": bool(r.struck), "excluded_reason": "struck_out" if r.struck else None,
            "unread": bool(r.unread and not any(c["text"] for c in cells))}


def _lines(rows: list[layout.Row], size, rtl: bool, med: float) -> list[dict]:
    out = []
    for r in rows:
        if not r.words:
            continue
        ordered = sorted(r.words, key=lambda w: w.left, reverse=rtl)
        parts, current, kind = [], [], None
        for w in ordered:                       # a piece is a run of words of the same kind (name, amount, date) with no wide gap
            k = _kind_of(w.text)
            far = current and abs(w.left - current[-1].left) > 0 and (w.left - current[-1].right > 1.0 * med if not rtl else current[-1].left - w.right > 1.0 * med)
            if current and (k != kind or far):
                parts.append(current)
                current = []
            current.append(w)
            kind = k
        if current:
            parts.append(current)
        pieces = [{"text": layout.joined_text(p), "kind": _kind_of(layout.joined_text(p))} for p in parts]
        out.append({"text": " ".join(p["text"] for p in pieces), "confidence": round(layout.mean_conf(r.words), 1),
                    "box": _norm_box(r.box, size), "parts": pieces, "struck": bool(r.struck)})
    return out


def _why_nothing(q: preprocess.Quality) -> str:
    if q.brightness < 55:
        return "too_dark"
    if q.sharpness < 25 and q.contrast > 8:
        return "blurry"
    if q.ink < 0.002:
        return "no_text"
    return "handwriting"


def _diagnose(result: dict, words: list[Word], size, q: preprocess.Quality) -> None:
    """Warnings that apply even to a good table, and the right reason when the reader had little to go on."""
    w, h = size
    edge = [x for x in words if x.left < 0.012 * w or x.right > 0.988 * w or x.top < 0.012 * h or x.bottom > 0.988 * h]
    if len(edge) >= max(3, 0.08 * len(words)):
        result["warnings"].append(reason("cut_off"))
    if q.brightness < 55:
        result["warnings"].append(reason("too_dark"))
    elif q.sharpness < 25 and q.contrast > 8:
        result["warnings"].append(reason("blurry"))
    low = sum(1 for x in words if x.conf < LOW_CONFIDENCE)
    if result["confidence"] < 45 or low > 0.5 * len(words):
        if result["status"] == "table":
            result["warnings"].append(reason("handwriting"))
        elif result["confidence"] < 35:
            result["status"] = "unreadable"
            result["reason"] = reason(_why_nothing(q) if q.brightness < 55 or q.sharpness < 25 else "handwriting")
    elif low > 0.25 * len(words):
        result["warnings"].append(reason("low_confidence"))


def read_page(data: bytes, engine, progress: Callable[[str, int], None] | None = None) -> tuple[dict, bytes, dict]:
    """Photo bytes -> (result, JPEG of the cleaned page for display, timings in seconds)."""
    note = progress or (lambda stage, pct: None)
    times: dict = {}
    t0 = time.perf_counter()
    note("Cleaning the photo", 10)
    page = preprocess.prepare(data)
    times["clean"] = round(time.perf_counter() - t0, 2)
    note("Reading the writing", 30)
    t1 = time.perf_counter()
    rules = preprocess.find_rules(page.ink)
    gray, _ = preprocess.erase_vertical_rules(page.gray, page.ink, rules)
    words = engine.recognise(gray)
    times["read"] = round(time.perf_counter() - t1, 2)
    note("Finding rows and columns", 70)
    t2 = time.perf_counter()
    result = read_words(page, words, has_urdu=getattr(engine, "has_urdu", True), rules=rules, engine=engine)
    times["layout"] = round(time.perf_counter() - t2, 2)
    times["total"] = round(time.perf_counter() - t0, 2)
    preview = preprocess.to_jpeg(page.gray)
    note("Done", 100)
    return result, preview, times
