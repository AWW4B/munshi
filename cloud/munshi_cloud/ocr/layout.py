"""From word boxes to rows, columns and cells. Only positions are used, so it works the same for a printed table, a ruled notebook and a
plain list, and it is tested with made-up words (no image, no Tesseract)."""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

from .digits import is_arabic_script, normalise_digits
from .engine import Word

NOISE = re.compile(r"^[\|¦_\-–—~=.,:;'`´’‘\"“”()\[\]{}<>!\\/•·°^*]{1,6}$")


@dataclass
class Cell:
    col: int
    words: list[Word] = field(default_factory=list)
    text: str = ""
    conf: float = 0.0
    struck: bool = False
    reread: bool = False           # the text came from the second look at this cell alone

    @property
    def box(self) -> tuple[float, float, float, float] | None:
        if not self.words:
            return None
        return (min(w.left for w in self.words), min(w.top for w in self.words), max(w.right for w in self.words), max(w.bottom for w in self.words))


@dataclass
class Row:
    words: list[Word]
    cells: list[Cell] = field(default_factory=list)
    struck: bool = False
    unread: bool = False           # a row of writing the reader skipped altogether: only its place is known
    place: tuple[float, float, float, float] | None = None   # (x0, centre y, x1, height) of an unread row

    @property
    def cy(self) -> float:
        return sum(w.cy for w in self.words) / len(self.words) if self.words else self.place[1]

    @property
    def height(self) -> float:
        return statistics.median(w.height for w in self.words) if self.words else self.place[3]

    @property
    def box(self) -> tuple[float, float, float, float]:
        if not self.words:
            x0, cy, x1, h = self.place
            return (x0, cy - h / 2, x1, cy + h / 2)
        return (min(w.left for w in self.words), min(w.top for w in self.words), max(w.right for w in self.words), max(w.bottom for w in self.words))


def clean_words(words: list[Word]) -> list[Word]:
    out = []
    for w in words:
        text = w.text.strip()
        if not text or (NOISE.match(text) and w.conf < 90):
            continue
        out.append(Word(w.left, w.top, w.width, w.height, w.conf, normalise_digits(text), w.line))
    return out


def joined_text(words: list[Word], rtl: bool | None = None) -> str:
    """Words of one cell or line in reading order: right to left when the text is Urdu."""
    if not words:
        return ""
    text = " ".join(w.text for w in words)
    if rtl is None:
        rtl = is_arabic_script(text)
    ordered = sorted(words, key=lambda w: w.cx, reverse=rtl)
    return " ".join(w.text for w in ordered)


def mean_conf(words: list[Word]) -> float:
    total = sum(max(1, len(w.text)) for w in words)
    return sum(w.conf * max(1, len(w.text)) for w in words) / total if total else 0.0


def median_height(words: list[Word]) -> float:
    return statistics.median(w.height for w in words) if words else 20.0


def classify_h_rules(rules: list[dict], words: list[Word]) -> tuple[list[dict], list[dict]]:
    """Split horizontal lines into ruling (between lines of writing) and crossing-out strokes (through the middle of words)."""
    ruling, through = [], []
    for line in rules:
        hits = sum(1 for w in words if w.left < line["end"] and w.right > line["start"] and w.top + 0.25 * w.height < line["at"] < w.bottom - 0.2 * w.height)
        (through if hits >= 1 else ruling).append(line)
    return ruling, through


def group_rows(words: list[Word], ruling: list[dict], med: float) -> list[Row]:
    """Words whose centres are on the same level form a row; a ruled line always separates two rows."""
    cuts = sorted(line["at"] for line in ruling)

    def band(w: Word) -> int:
        return sum(1 for c in cuts if c < w.cy)

    rows: list[list[Word]] = []
    keys: list[int] = []
    for w in sorted(words, key=lambda w: w.cy):
        if rows:
            mean = sum(x.cy for x in rows[-1]) / len(rows[-1])
            if abs(w.cy - mean) <= 0.55 * med and band(w) == keys[-1]:
                rows[-1].append(w)
                continue
        rows.append([w])
        keys.append(band(w))
    return [Row(words=r) for r in rows]


def column_edges(rows: list[Row], med: float, vertical: list[dict], y_range: tuple[float, float]) -> list[float]:
    """The x positions that separate columns, left to right. Ruled vertical lines when there are some, else the empty gaps that run down the page."""
    top, bottom = y_range
    lines = sorted(v["at"] for v in vertical if v["start"] <= top + 0.3 * (bottom - top) and v["end"] >= top + 0.6 * (bottom - top))
    if len(lines) >= 2:
        return lines
    words = [w for r in rows for w in r.words]
    left, right = int(min(w.left for w in words)), int(max(w.right for w in words)) + 1
    count = [0] * (right - left + 1)
    for r in rows:
        spans = []                                           # words of one row closer than a gap belong to one block: they count once
        for w in sorted(r.words, key=lambda w: w.left):
            if spans and w.left - spans[-1][1] < 0.9 * med:
                spans[-1][1] = max(spans[-1][1], w.right)
            else:
                spans.append([w.left, w.right])
        for a, b in spans:
            for x in range(int(a) - left, int(b) - left + 1):
                count[x] += 1
    allowed = max(0, int(0.08 * len(rows)))                  # a stray long word may cross a gap in a few rows
    min_gap = max(12, 1.3 * med)
    edges, start = [], None
    for x, c in enumerate(count + [allowed + 1]):
        if c <= allowed and start is None:
            start = x
        elif c > allowed and start is not None:
            if x - start >= min_gap and start > 0 and x < len(count):
                edges.append(left + (start + x) / 2)
            start = None
    return edges


def assign_cells(rows: list[Row], edges: list[float]) -> list[tuple[float, float]]:
    """Put each word into the column its centre falls in. Returns the x range of every column, left to right (columns nobody wrote in are not made)."""
    def column_of(w: Word) -> int:
        return sum(1 for e in edges if e < w.cx)

    used = sorted({column_of(w) for r in rows for w in r.words})
    index = {c: i for i, c in enumerate(used)}
    bands = []
    for c in used:
        mine = [w for r in rows for w in r.words if column_of(w) == c]
        lo = edges[c - 1] if c > 0 else min(w.left for w in mine) - 6
        hi = edges[c] if c < len(edges) else max(w.right for w in mine) + 6
        bands.append((lo, hi))
    for r in rows:
        buckets: dict[int, list[Word]] = {}
        for w in r.words:
            buckets.setdefault(index[column_of(w)], []).append(w)
        r.cells = [Cell(col=i, words=buckets.get(i, [])) for i in range(len(used))]
    return bands


def drop_junk_columns(rows: list[Row], bands: list[tuple[float, float]]) -> None:
    """A column whose only content is a stray mark or two (a ruled line misread as 'l') is not a column."""
    if not rows or len(rows[0].cells) <= 2:
        return
    keep = []
    for i in range(len(rows[0].cells)):
        texts = [joined_text(r.cells[i].words) for r in rows if r.cells[i].words]
        junk = len(texts) <= max(1, len(rows) // 12) and all(len(t) <= 1 and not t.isdigit() for t in texts)
        keep.append(not junk)
    if all(keep):
        return
    bands[:] = [b for b, k in zip(bands, keep) if k]
    for r in rows:
        r.cells = [c for c, k in zip(r.cells, keep) if k]
        for i, c in enumerate(r.cells):
            c.col = i


def finish_cells(rows: list[Row], rtl: bool) -> None:
    for r in rows:
        for c in r.cells:
            c.text = joined_text(c.words, None)
            c.conf = mean_conf(c.words)


def reading_is_rtl(words: list[Word]) -> bool:
    """A page is right-to-left when most of its letters are Arabic script (Urdu)."""
    arabic = sum(len(w.text) for w in words if is_arabic_script(w.text))
    other = sum(len(w.text) for w in words if not is_arabic_script(w.text) and any(c.isalpha() for c in w.text))
    return arabic >= other and arabic > 0


def blocks(row: Row, med: float) -> int:
    """How many separate pieces of writing a row has (words closer than a gap are one piece)."""
    count, last = 0, None
    for w in sorted(row.words, key=lambda w: w.left):
        if last is None or w.left - last >= 0.9 * med:
            count += 1
        last = w.right if last is None else max(last, w.right)
    return count


def split_notes(rows: list[Row], med: float) -> tuple[list[Row], list[Row], list[Row]]:
    """(title rows, body rows, footer rows): a single piece of writing above or below a page of several-column rows is a title or a note, not data."""
    if len(rows) < 4 or sum(1 for r in rows if blocks(r, med) >= 2) < 0.6 * len(rows):
        return [], rows, []
    top = 0
    while top < len(rows) - 2 and blocks(rows[top], med) == 1 and top < 2:
        top += 1
    bottom = len(rows)
    while bottom > top + 2 and blocks(rows[bottom - 1], med) == 1 and len(rows) - bottom < 2:
        bottom -= 1
    return rows[:top], rows[top:bottom], rows[bottom:]


def infer_missing_rows(rows: list[Row], med: float) -> list[tuple[int, float]]:
    """Where a whole row of writing was not read at all: (position in `rows`, expected centre) wherever the gap between two rows is about two row pitches."""
    if len(rows) < 3:
        return []
    gaps = [b.cy - a.cy for a, b in zip(rows, rows[1:])]
    pitch = statistics.median(gaps)
    if pitch < 0.8 * med:
        return []
    found = []
    for i, gap in enumerate(gaps):
        missing = round(gap / pitch) - 1
        if missing >= 1 and gap > 1.6 * pitch:
            for k in range(1, missing + 1):
                found.append((i + 1, rows[i].cy + k * gap / (missing + 1)))
    return found
