"""Turn a query result into a short answer.

Every figure in the summary is copied from the result rows by code (FR-AO-05, NFR-01):
the language model is not involved in wording numbers, so no unsourced figure can appear.
Display units come from the validated spec's output_types, never from column names.
"""

from __future__ import annotations

from munshi_protocol import PKR
from munshi_protocol.catalog import BOOL


def normalise_rows(rows: list[list], output_types: list[str]) -> list[list]:
    """SQLite returns booleans as 0/1; turn them back into true/false."""
    bool_columns = [i for i, t in enumerate(output_types) if t == BOOL]
    if not bool_columns:
        return rows
    for row in rows:
        for i in bool_columns:
            row[i] = None if row[i] is None else bool(row[i])
    return rows


def format_value(value, output_type: str) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        text = f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"
        return f"Rs {text}" if output_type == PKR else text
    return str(value)


def summarise(columns: list[str], output_types: list[str], rows: list[list], truncated: bool) -> str:
    if not rows:
        return "No matching records found."
    first = rows[0]
    if len(rows) == 1 and len(columns) <= 3 and all(isinstance(v, (int, float)) or v is None for v in first):
        return "; ".join(f"{_label(c)}: {format_value(v, t)}" for c, t, v in zip(columns, output_types, first))
    label_index = next((i for i, v in enumerate(first) if isinstance(v, str)), None)
    value_index = next((i for i, v in enumerate(first) if isinstance(v, (int, float)) and not isinstance(v, bool)), None)
    lead = f"Showing the first {len(rows)} records." if truncated else f"Found {len(rows)} records."
    if label_index is None or value_index is None:
        return lead
    return f"{lead} First: {first[label_index]} ({_label(columns[value_index])} {format_value(first[value_index], output_types[value_index])})."


def _label(column: str) -> str:
    return column.replace("_", " ")
