"""The owner says what is wrong with the table ("teesri row mein raqam 500 hai", "row 3 amount is actually 500", "Ahmed ka naam Ahmad hai"),
the model answers with a short list of cell changes (or one question), and this code checks every change before the screen shows it.

The model never edits anything itself: it proposes {row, column, action, new_value}; `clean_edits` throws away anything that does not
point at a real cell, and the screen marks each applied change so the owner can keep it or undo it."""

from __future__ import annotations

from .digits import clean_amount_text, normalise_digits, parse_date

MAX_ROWS = 150
MAX_INSTRUCTION = 600
MAX_CELL = 200
ACTIONS = ("set", "exclude", "include")

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["edits", "question", "note"],
    "properties": {
        "edits": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["row", "column", "action", "new_value"],
            "properties": {"row": {"type": "integer"}, "column": {"type": "integer"}, "action": {"type": "string", "enum": list(ACTIONS)},
                           "new_value": {"type": "string"}}}},
        "question": {"type": "string"},
        "note": {"type": "string"},
    },
}

SYSTEM = """You help a Pakistani shop owner correct a table that was read from a photo of a ledger (khata). The table is given with numbered columns and numbered rows (both start at 1; row 1 is the first row under the heading). The owner's instruction may be in Urdu script, Roman Urdu or English: "teesri row" is row 3, "doosri" 2, "pehli" 1, "chauthi" 4, "aakhri" the last row; "raqam", "amount", "rakam", "paise" mean the amount column; "naam" is the name column; "tareekh" the date.

Return JSON with:
- edits: the changes the owner asked for, and only those. Each is {row, column, action, new_value}. action "set" puts new_value in that cell (amounts as plain digits, for example 500, no commas; names as the owner spelt them). action "exclude" or "include" marks a whole row as crossed-out or not (use column 0 and new_value "").
- question: one short question, in the owner's own language and script, ONLY when you cannot tell which row or column they mean; then edits is empty. Otherwise an empty string.
- note: one short sentence saying what you changed, in the owner's language; empty when you ask a question.
Never invent changes the owner did not ask for. If a name is given instead of a row number, find the row with that name."""


def compact(table: dict) -> str:
    """The table as text for the model: numbered columns, numbered rows, crossed-out rows marked."""
    columns = table.get("columns") or []
    lines = ["Columns: " + "; ".join(f'{i}. "{(c.get("name") or "").strip() or "(no heading)"}" ({c.get("type", "text")})' for i, c in enumerate(columns, 1))]
    rows = table.get("rows") or []
    for n, row in enumerate(rows[:MAX_ROWS], 1):
        cells = " | ".join(f"{i}={str(c.get('text', ''))[:60]}" for i, c in enumerate(row.get("cells") or [], 1))
        lines.append(f"Row {n}{' [crossed out]' if row.get('excluded') else ''}: {cells}")
    if len(rows) > MAX_ROWS:
        lines.append(f"(+{len(rows) - MAX_ROWS} more rows not shown)")
    return "\n".join(lines)


def normalise_value(column_type: str, value: str) -> str:
    text = normalise_digits(str(value or "")).strip()[:MAX_CELL]
    if column_type in ("amount", "number"):
        return clean_amount_text(text)
    if column_type == "date":
        return parse_date(text) or text
    return text


def clean_edits(raw, table: dict) -> list[dict]:
    """Keep only the changes that point at a real cell; fill in what each one replaces. Returns [{row, column, action, old, new}] (rows and columns 1-based)."""
    rows, columns = table.get("rows") or [], table.get("columns") or []
    out, seen = [], set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            row, column = int(item.get("row")), int(item.get("column") or 0)
        except (TypeError, ValueError):
            continue
        action = item.get("action") if item.get("action") in ACTIONS else "set"
        if not 1 <= row <= min(len(rows), MAX_ROWS):
            continue
        if action == "set":
            if not 1 <= column <= len(columns):
                continue
            cells = rows[row - 1].get("cells") or []
            cell = cells[column - 1] if column <= len(cells) else {}
            new = normalise_value(columns[column - 1].get("type", "text"), item.get("new_value", ""))
            old = str(cell.get("text", ""))
            if new == old or (row, column) in seen:
                continue
            seen.add((row, column))
            out.append({"row": row, "column": column, "action": "set", "old": old, "new": new})
        else:
            excluded = bool(rows[row - 1].get("excluded"))
            if (action == "exclude") == excluded or (row, 0) in seen:
                continue
            seen.add((row, 0))
            out.append({"row": row, "column": 0, "action": action, "old": "excluded" if excluded else "included", "new": "excluded" if action == "exclude" else "included"})
    return out


def apply_edits(table: dict, edits: list[dict]) -> dict:
    """A copy of the table with `edits` (already cleaned) applied. Changed cells carry `changed: true`; the original table is not touched."""
    rows = [{**r, "cells": [dict(c) for c in r.get("cells") or []]} for r in table.get("rows") or []]
    for e in edits:
        row = rows[e["row"] - 1]
        if e["action"] == "set":
            cell = row["cells"][e["column"] - 1]
            cell["text"], cell["changed"], cell["struck"] = e["new"], True, False
        else:
            row["excluded"] = e["action"] == "exclude"
            row["excluded_reason"] = "owner" if row["excluded"] else None
            row["changed"] = True
    return {**table, "rows": rows}
