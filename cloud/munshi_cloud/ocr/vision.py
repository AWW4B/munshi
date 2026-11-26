"""Optional reading of a hard page by Munshi AI (a vision model on the Munshi server) for approved shops.

The shop computer sends one small JPEG of the cleaned page (at most 1.5 MB) through the Munshi server; the server asks the model for the
same table shape the local reader makes, and forgets the picture the moment it has answered."""

from __future__ import annotations

import base64
import io

from PIL import Image

MAX_IMAGE_BYTES = 1_500_000
TYPES = ["text", "number", "amount", "date"]

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["columns", "rows", "notes"],
    "properties": {
        "columns": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["name", "type"],
                                                "properties": {"name": {"type": "string"}, "type": {"type": "string", "enum": TYPES}}}},
        "rows": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["cells", "struck"],
                                             "properties": {"cells": {"type": "array", "items": {"type": "string"}}, "struck": {"type": "boolean"}}}},
        "notes": {"type": "array", "items": {"type": "string"}},
    },
}

SYSTEM = """You read a photograph of one page of a small shop's ledger (khata) in Pakistan. The writing is Urdu (right to left), English, or both; it may be printed or handwritten.
Return the page as a table in JSON.
- columns: one entry per column, in reading order for the page (for an Urdu page the first column is the rightmost). name is the heading written on the page, or an empty string when there is none; type is text, number, amount (money) or date.
- rows: one entry per written row, top to bottom, not including the heading row. cells has exactly one string per column; use an empty string for an empty cell; write digits as ASCII digits (0-9) without commas, dates as YYYY-MM-DD when the year is clear. Copy names exactly as written.
- struck: true when the row (or its name) is crossed out by a pen line. Still read its text.
- notes: titles or remarks outside the table, if any.
If a word cannot be read, give your best guess; never leave out a row. Do not add anything that is not on the page."""

USER = "Read this ledger page as a table."


def shrink(jpeg: bytes, limit: int = MAX_IMAGE_BYTES) -> bytes:
    """A JPEG small enough to send: re-encoded at lower quality and, if needed, smaller size until it fits."""
    if len(jpeg) <= limit:
        return jpeg
    img = Image.open(io.BytesIO(jpeg)).convert("L")
    for side, quality in ((1600, 70), (1400, 65), (1200, 60), (1000, 55), (800, 50)):
        work = img
        if max(img.size) > side:
            scale = side / max(img.size)
            work = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
        out = io.BytesIO()
        work.save(out, "JPEG", quality=quality, optimize=True)
        if out.tell() <= limit:
            return out.getvalue()
    return out.getvalue()


def image_message(jpeg: bytes) -> dict:
    url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
    return {"role": "user", "content": [{"type": "text", "text": USER}, {"type": "image_url", "image_url": {"url": url, "detail": "high"}}]}


def to_result(data: dict, size=(0, 0)) -> dict:
    """The model's JSON -> the same result shape the local reader makes (no boxes, no confidences: the model does not measure them)."""
    columns = [{"name": str(c.get("name") or "").strip()[:80], "type": c.get("type") if c.get("type") in TYPES else "text"} for c in (data.get("columns") or [])][:30]
    rows = []
    for r in (data.get("rows") or [])[:500]:
        cells = [str(x or "").strip()[:200] for x in (r.get("cells") or [])]
        cells = (cells + [""] * len(columns))[:len(columns)]
        rows.append({"cells": [{"text": t, "confidence": None, "box": None, "struck": False} for t in cells],
                     "excluded": bool(r.get("struck")), "excluded_reason": "struck_out" if r.get("struck") else None, "unread": False})
    ok = len(columns) >= 1 and len(rows) >= 1
    return {"status": "table" if ok else "unreadable", "reason": None if ok else {"code": "no_text", "en": "Munshi AI could not find a table on this page.",
                                                                                 "ur": "منشی اے آئی کو اس صفحے پر جدول نہیں ملا۔"},
            "warnings": [], "direction": "rtl", "columns": columns, "rows": rows, "lines": [],
            "notes": {"top": [str(n)[:200] for n in (data.get("notes") or [])[:5]], "bottom": []}, "confidence": 0.0, "words": 0, "size": list(size), "skew": 0.0}
