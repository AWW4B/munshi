"""Tables the owner defines (product plan: "people should be able to make their own tables").

An owner can describe any table (a delivery log, a rent register, a cold-storage temperature sheet) with typed columns, then add,
change, list, filter, import and export rows. Labels are free text in any language; they are NEVER used as SQL identifiers. Every
table and column gets a generated physical name (ct_xxxxxxxx / c_xxxxxxxx) recorded in a registry, and every value is a bound
parameter, so nothing an owner types can alter the SQL that runs. Structure changes are written to the append-only audit table.

Limits (a pilot shop's PC is not a data warehouse): 50 tables, 40 columns per table, 500,000 rows per table, 2,000 characters per
text value, 5 MB / 50,000 rows per import.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import secrets
import time
from datetime import date

TYPES = ("text", "integer", "number", "money", "date", "boolean", "choice")
SQL_TYPES = {"text": "TEXT", "integer": "INTEGER", "number": "REAL", "money": "REAL", "date": "TEXT", "boolean": "INTEGER", "choice": "TEXT"}
MAX_TABLES, MAX_COLUMNS, MAX_ROWS, MAX_TEXT, MAX_LABEL, MAX_CHOICES = 50, 40, 500_000, 2000, 80, 30
MAX_IMPORT_BYTES, MAX_IMPORT_ROWS, MAX_PAGE = 5 * 1024 * 1024, 50_000, 1000
OPS = {"eq": "=", "ne": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "contains": "LIKE", "startswith": "LIKE", "is_null": "IS NULL", "not_null": "IS NOT NULL", "in": "IN"}
SYSTEM_COLUMNS = {"_id": "INTEGER", "_created_at": "REAL", "_updated_at": "REAL"}
_TRUE, _FALSE = {"true", "yes", "y", "1", "haan", "ہاں"}, {"false", "no", "n", "0", "nahi", "نہیں"}
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class CustomTableError(ValueError):
    """A problem the owner can fix. The message is written for them."""


def _label(value, what: str) -> str:
    text = str(value if value is not None else "").strip()
    if not text or _CONTROL.search(text):
        raise CustomTableError(f"{what} needs a name (letters, digits and spaces).")
    if len(text) > MAX_LABEL:
        raise CustomTableError(f"{what} name is too long (the limit is {MAX_LABEL} characters).")
    return text


def _physical(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(4)}"


def coerce(column: dict, value):
    """Validate and normalise one value for a column. Returns the value to store (None for empty)."""
    kind, label = column["type"], column["label"]
    if value is None or (isinstance(value, str) and not value.strip()):
        if column["required"]:
            raise CustomTableError(f"'{label}' is required.")
        return None
    try:
        if kind == "text":
            text = str(value).strip()
            if len(text) > MAX_TEXT or "\x00" in text:
                raise ValueError
            return text
        if kind == "integer":
            if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
                raise ValueError
            number = int(str(value).replace(",", "").strip()) if isinstance(value, str) else int(value)
            if abs(number) > 2 ** 62:
                raise ValueError
            return number
        if kind in ("number", "money"):
            if isinstance(value, bool):
                raise ValueError
            number = float(str(value).replace(",", "").strip()) if isinstance(value, str) else float(value)
            if not math.isfinite(number) or abs(number) > 1e15:
                raise ValueError
            return round(number, 2) if kind == "money" else number
        if kind == "date":
            return date.fromisoformat(str(value).strip()[:10]).isoformat()
        if kind == "boolean":
            if isinstance(value, bool):
                return int(value)
            text = str(value).strip().lower()
            if text in _TRUE:
                return 1
            if text in _FALSE:
                return 0
            raise ValueError
        if kind == "choice":
            text = str(value).strip()
            if text not in column["choices"]:
                raise CustomTableError(f"'{label}' must be one of: {', '.join(column['choices'])}.")
            return text
    except CustomTableError:
        raise
    except (ValueError, TypeError, OverflowError):
        hint = {"integer": "a whole number", "number": "a number", "money": "an amount", "date": "a date like 2026-11-16", "boolean": "yes or no", "text": "shorter text"}[kind]
        raise CustomTableError(f"'{label}' should be {hint}.") from None
    raise CustomTableError(f"'{label}' has an unknown type.")


class CustomTables:
    def __init__(self, db, actor: str | None = None):
        self.db, self.actor = db, actor

    # ------------------------------------------------------------ structure
    def _columns(self, table_id: str, include_archived=False) -> list[dict]:
        rows = self.db.all("SELECT * FROM custom_columns WHERE table_id = ?" + ("" if include_archived else " AND archived_at IS NULL") + " ORDER BY position, created_at", (table_id,))
        for r in rows:
            r["required"], r["choices"] = bool(r["required"]), json.loads(r["choices"]) if r["choices"] else []
        return rows

    def get_table(self, table_id: str, include_archived=False) -> dict:
        row = self.db.one("SELECT * FROM custom_tables WHERE id = ?", (table_id,))
        if row is None or (row["archived_at"] and not include_archived):
            raise CustomTableError("That table does not exist.")
        row["columns"] = self._columns(table_id)
        return row

    def list_tables(self, include_archived=False) -> list[dict]:
        rows = self.db.all("SELECT * FROM custom_tables" + ("" if include_archived else " WHERE archived_at IS NULL") + " ORDER BY created_at")
        for r in rows:
            r["columns"] = self._columns(r["id"])
            r["row_count"] = self.db.one(f"SELECT COUNT(*) AS n FROM {r['physical']}")["n"]
        return rows

    def _check_column_spec(self, spec: dict, taken: set[str]) -> dict:
        if not isinstance(spec, dict):
            raise CustomTableError("Each column needs a name and a type.")
        label = _label(spec.get("label"), "A column")
        if label.lower() in taken:
            raise CustomTableError(f"There is already a column called '{label}'.")
        kind = spec.get("type", "text")
        if kind not in TYPES:
            raise CustomTableError(f"'{label}': the type must be one of {', '.join(TYPES)}.")
        choices: list[str] = []
        if kind == "choice":
            choices = [str(c).strip() for c in (spec.get("choices") or []) if str(c).strip()]
            if not 2 <= len(choices) <= MAX_CHOICES or len(set(choices)) != len(choices) or any(len(c) > MAX_LABEL for c in choices):
                raise CustomTableError(f"'{label}': give between 2 and {MAX_CHOICES} different choices.")
        unit = str(spec["unit"]).strip()[:20] if spec.get("unit") else None
        return {"label": label, "type": kind, "required": bool(spec.get("required")), "choices": choices, "unit": unit}

    def create_table(self, label: str, columns: list[dict], description: str = "") -> dict:
        label = _label(label, "The table")
        if not isinstance(columns, list) or not 1 <= len(columns) <= MAX_COLUMNS:
            raise CustomTableError(f"A table needs between 1 and {MAX_COLUMNS} columns.")
        if self.db.one("SELECT COUNT(*) AS n FROM custom_tables WHERE archived_at IS NULL")["n"] >= MAX_TABLES:
            raise CustomTableError(f"You can have up to {MAX_TABLES} tables. Archive one you no longer use.")
        if self.db.one("SELECT 1 AS x FROM custom_tables WHERE archived_at IS NULL AND lower(label) = lower(?)", (label,)):
            raise CustomTableError(f"You already have a table called '{label}'.")
        taken, specs = set(), []
        for spec in columns:
            checked = self._check_column_spec(spec, taken)
            taken.add(checked["label"].lower())
            specs.append(checked)
        table_id, physical, now = _physical("tbl"), _physical("ct"), time.time()
        for spec in specs:
            spec["physical"] = _physical("c")
        with self.db.tx() as c:
            body = ", ".join(["_id INTEGER PRIMARY KEY AUTOINCREMENT"] + [f"{s['physical']} {SQL_TYPES[s['type']]}" for s in specs] + ["_created_at REAL NOT NULL", "_updated_at REAL NOT NULL"])
            c.execute(f"CREATE TABLE {physical} ({body})")
            c.execute("INSERT INTO custom_tables (id, label, physical, description, created_at) VALUES (?,?,?,?,?)", (table_id, label, physical, str(description or "")[:500], now))
            for position, s in enumerate(specs):
                c.execute("INSERT INTO custom_columns (id, table_id, position, label, physical, type, required, choices, unit, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (_physical("col"), table_id, position, s["label"], s["physical"], s["type"], int(s["required"]), json.dumps(s["choices"], ensure_ascii=False) if s["choices"] else None, s["unit"], now))
        self.db.audit("custom.table_create", f"{label} ({len(specs)} columns)", self.actor)
        return self.get_table(table_id)

    def add_column(self, table_id: str, spec: dict) -> dict:
        table = self.get_table(table_id)
        if len(table["columns"]) >= MAX_COLUMNS:
            raise CustomTableError(f"A table can have up to {MAX_COLUMNS} columns.")
        checked = self._check_column_spec(spec, {c["label"].lower() for c in table["columns"]})
        if checked["required"] and self.db.one(f"SELECT COUNT(*) AS n FROM {table['physical']}")["n"]:
            raise CustomTableError("This table already has rows, so the new column cannot be required. Add it as optional.")
        physical, now = _physical("c"), time.time()
        with self.db.tx() as c:
            c.execute(f"ALTER TABLE {table['physical']} ADD COLUMN {physical} {SQL_TYPES[checked['type']]}")
            c.execute("INSERT INTO custom_columns (id, table_id, position, label, physical, type, required, choices, unit, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (_physical("col"), table_id, len(table["columns"]), checked["label"], physical, checked["type"], int(checked["required"]),
                       json.dumps(checked["choices"], ensure_ascii=False) if checked["choices"] else None, checked["unit"], now))
        self.db.audit("custom.column_add", f"{table['label']}: {checked['label']}", self.actor)
        return self.get_table(table_id)

    def rename_table(self, table_id: str, label: str) -> dict:
        table, label = self.get_table(table_id), _label(label, "The table")
        if self.db.one("SELECT 1 AS x FROM custom_tables WHERE archived_at IS NULL AND lower(label) = lower(?) AND id <> ?", (label, table_id)):
            raise CustomTableError(f"You already have a table called '{label}'.")
        with self.db.tx() as c:
            c.execute("UPDATE custom_tables SET label = ? WHERE id = ?", (label, table_id))
        self.db.audit("custom.table_rename", f"{table['label']} -> {label}", self.actor)
        return self.get_table(table_id)

    def rename_column(self, table_id: str, column_id: str, label: str) -> dict:
        table, label = self.get_table(table_id), _label(label, "The column")
        column = self._column(table, column_id)
        if any(c["label"].lower() == label.lower() and c["id"] != column["id"] for c in table["columns"]):
            raise CustomTableError(f"There is already a column called '{label}'.")
        with self.db.tx() as c:
            c.execute("UPDATE custom_columns SET label = ? WHERE id = ?", (label, column["id"]))
        self.db.audit("custom.column_rename", f"{table['label']}: {column['label']} -> {label}", self.actor)
        return self.get_table(table_id)

    def archive_column(self, table_id: str, column_id: str) -> dict:
        """Hide a column. Its data stays in the file (and in exports of an archived table), so nothing is lost by accident."""
        table = self.get_table(table_id)
        column = self._column(table, column_id)
        if len(table["columns"]) == 1:
            raise CustomTableError("A table needs at least one column.")
        with self.db.tx() as c:
            c.execute("UPDATE custom_columns SET archived_at = ? WHERE id = ?", (time.time(), column["id"]))
        self.db.audit("custom.column_archive", f"{table['label']}: {column['label']}", self.actor)
        return self.get_table(table_id)

    def archive_table(self, table_id: str) -> None:
        table = self.get_table(table_id)
        with self.db.tx() as c:
            c.execute("UPDATE custom_tables SET archived_at = ? WHERE id = ?", (time.time(), table_id))
        self.db.audit("custom.table_archive", table["label"], self.actor)

    def restore_table(self, table_id: str) -> dict:
        table = self.get_table(table_id, include_archived=True)
        if self.db.one("SELECT 1 AS x FROM custom_tables WHERE archived_at IS NULL AND lower(label) = lower(?)", (table["label"],)):
            raise CustomTableError("A table with that name exists now. Rename one of them first.")
        with self.db.tx() as c:
            c.execute("UPDATE custom_tables SET archived_at = NULL WHERE id = ?", (table_id,))
        self.db.audit("custom.table_restore", table["label"], self.actor)
        return self.get_table(table_id)

    def delete_table_permanently(self, table_id: str, typed_label: str) -> int:
        """Only an archived table, and only with its name typed back. Returns the number of rows that were deleted."""
        table = self.get_table(table_id, include_archived=True)
        if not table["archived_at"]:
            raise CustomTableError("Archive the table first. Deleting is permanent.")
        if str(typed_label).strip() != table["label"]:
            raise CustomTableError("Type the table's name exactly to confirm.")
        rows = self.db.one(f"SELECT COUNT(*) AS n FROM {table['physical']}")["n"]
        with self.db.tx() as c:
            c.execute(f"DROP TABLE {table['physical']}")
            c.execute("DELETE FROM custom_columns WHERE table_id = ?", (table_id,))
            c.execute("DELETE FROM custom_tables WHERE id = ?", (table_id,))
        self.db.audit("custom.table_delete", f"{table['label']} ({rows} rows)", self.actor)
        return rows

    # ------------------------------------------------------------ rows
    @staticmethod
    def _column(table: dict, ref: str) -> dict:
        for c in table["columns"]:
            if ref in (c["id"], c["label"]):
                return c
        raise CustomTableError(f"This table has no column '{ref}'.")

    def _values(self, table: dict, values: dict, *, partial: bool) -> dict:
        if not isinstance(values, dict):
            raise CustomTableError("Send the row as column: value pairs.")
        known = {c["id"] for c in table["columns"]} | {c["label"] for c in table["columns"]}
        extra = [k for k in values if k not in known]
        if extra:
            raise CustomTableError(f"This table has no column '{extra[0]}'.")
        out = {}
        for column in table["columns"]:
            if column["id"] in values or column["label"] in values:
                out[column["physical"]] = coerce(column, values.get(column["id"], values.get(column["label"])))
            elif not partial and column["required"]:
                raise CustomTableError(f"'{column['label']}' is required.")
        return out

    def insert(self, table_id: str, values: dict) -> int:
        table = self.get_table(table_id)
        data = self._values(table, values, partial=False)
        if self.db.one(f"SELECT COUNT(*) AS n FROM {table['physical']}")["n"] >= MAX_ROWS:
            raise CustomTableError(f"A table can hold up to {MAX_ROWS:,} rows.")
        now = time.time()
        with self.db.tx() as c:
            cols = list(data) + ["_created_at", "_updated_at"]
            cur = c.execute(f"INSERT INTO {table['physical']} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [*data.values(), now, now])
            return cur.lastrowid

    def update(self, table_id: str, row_id: int, values: dict) -> None:
        table = self.get_table(table_id)
        data = self._values(table, values, partial=True)
        if not data:
            raise CustomTableError("Nothing to change.")
        with self.db.tx() as c:
            cur = c.execute(f"UPDATE {table['physical']} SET {', '.join(f'{k} = ?' for k in data)}, _updated_at = ? WHERE _id = ?", [*data.values(), time.time(), int(row_id)])
            if cur.rowcount == 0:
                raise CustomTableError("That row does not exist.")

    def delete(self, table_id: str, row_id: int) -> None:
        table = self.get_table(table_id)
        with self.db.tx() as c:
            if c.execute(f"DELETE FROM {table['physical']} WHERE _id = ?", (int(row_id),)).rowcount == 0:
                raise CustomTableError("That row does not exist.")

    def _where(self, table: dict, filters: list[dict]) -> tuple[str, list]:
        clauses, params = [], []
        for f in filters or []:
            if not isinstance(f, dict) or f.get("op") not in OPS:
                raise CustomTableError("A filter needs a column, an operator and a value.")
            ref, op = f.get("column"), f["op"]
            if ref in SYSTEM_COLUMNS:
                column = {"physical": ref, "type": "number" if ref != "_id" else "integer", "label": ref, "required": False, "choices": []}
            else:
                column = self._column(table, ref)
            sql_column = column["physical"]
            if op in ("is_null", "not_null"):
                clauses.append(f"{sql_column} {OPS[op]}")
            elif op in ("contains", "startswith"):
                text = str(f.get("value", "")).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                clauses.append(f"{sql_column} LIKE ? ESCAPE '\\'")
                params.append(f"%{text}%" if op == "contains" else f"{text}%")
            elif op == "in":
                items = f.get("value")
                if not isinstance(items, list) or not 1 <= len(items) <= 50:
                    raise CustomTableError("'in' needs a list of 1 to 50 values.")
                clauses.append(f"{sql_column} IN ({','.join('?' * len(items))})")
                params.extend(coerce({**column, "required": False}, v) if ref not in SYSTEM_COLUMNS else v for v in items)
            else:
                value = f.get("value")
                clauses.append(f"{sql_column} {OPS[op]} ?")
                params.append(coerce({**column, "required": False}, value) if ref not in SYSTEM_COLUMNS else value)
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params

    def rows(self, table_id: str, filters: list[dict] | None = None, order_by: str = "_id", descending: bool = False, limit: int = 100, offset: int = 0) -> dict:
        table = self.get_table(table_id)
        where, params = self._where(table, filters or [])
        if order_by in SYSTEM_COLUMNS:
            order = order_by
        else:
            order = self._column(table, order_by)["physical"]
        limit, offset = max(1, min(int(limit), MAX_PAGE)), max(0, int(offset))
        total = self.db.one(f"SELECT COUNT(*) AS n FROM {table['physical']}{where}", params)["n"]
        names = ", ".join(["_id"] + [c["physical"] for c in table["columns"]] + ["_created_at", "_updated_at"])
        raw = self.db.all(f"SELECT {names} FROM {table['physical']}{where} ORDER BY {order} {'DESC' if descending else 'ASC'}, _id ASC LIMIT ? OFFSET ?", [*params, limit, offset])
        rows = []
        for r in raw:
            row = {"_id": r["_id"], "_created_at": r["_created_at"], "_updated_at": r["_updated_at"]}
            for c in table["columns"]:
                value = r[c["physical"]]
                row[c["id"]] = bool(value) if c["type"] == "boolean" and value is not None else value
            rows.append(row)
        return {"total": total, "rows": rows, "columns": [{k: c[k] for k in ("id", "label", "type", "required", "choices", "unit")} for c in table["columns"]]}

    # ------------------------------------------------------------ import and export
    @staticmethod
    def _safe_cell(value) -> str:
        text = "" if value is None else str(value)
        return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text     # spreadsheet formulas in a cell must stay text

    def export_csv(self, table_id: str, include_archived_table: bool = True) -> str:
        table = self.get_table(table_id, include_archived=include_archived_table)
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow([c["label"] for c in table["columns"]])
        offset = 0
        while True:
            page = self.rows(table_id, limit=MAX_PAGE, offset=offset)["rows"] if not table["archived_at"] else self._raw_page(table, offset)
            if not page:
                break
            for row in page:
                writer.writerow([self._safe_cell(row[c["id"]]) for c in table["columns"]])
            offset += MAX_PAGE
        return out.getvalue()

    def _raw_page(self, table: dict, offset: int) -> list[dict]:
        names = ", ".join(c["physical"] for c in table["columns"])
        raw = self.db.all(f"SELECT {names} FROM {table['physical']} ORDER BY _id LIMIT ? OFFSET ?", (MAX_PAGE, offset))
        return [{c["id"]: r[c["physical"]] for c in table["columns"]} for r in raw]

    def import_csv(self, table_id: str, text: str, mapping: dict[str, str] | None = None, dry_run: bool = False) -> dict:
        """The CSV's first row names the columns. `mapping` maps a CSV heading to a column (by label); unmapped headings that
        match a column label are used as they are. Either every row is valid and all are added, or nothing is (the errors say
        which rows to fix). With dry_run nothing is written."""
        if len(text.encode("utf-8", "ignore")) > MAX_IMPORT_BYTES:
            raise CustomTableError("That file is too large (the limit is 5 MB).")
        table = self.get_table(table_id)
        reader = csv.reader(io.StringIO(text))
        try:
            headings = [h.strip() for h in next(reader)]
        except StopIteration:
            raise CustomTableError("The file is empty.") from None
        mapping = mapping or {}
        targets = []
        for h in headings:
            ref = mapping.get(h, h)
            targets.append(next((c for c in table["columns"] if c["label"].lower() == str(ref).lower()), None) if ref else None)
        if not any(targets):
            raise CustomTableError("None of the file's headings match this table's columns.")
        rows, errors = [], []
        for number, record in enumerate(reader, start=2):
            if not any(cell.strip() for cell in record):
                continue
            if len(rows) >= MAX_IMPORT_ROWS:
                raise CustomTableError(f"That file has more than {MAX_IMPORT_ROWS:,} rows.")
            try:
                rows.append(self._values(table, {t["id"]: record[i] if i < len(record) else None for i, t in enumerate(targets) if t}, partial=False))
            except CustomTableError as exc:
                errors.append({"row": number, "problem": str(exc)})
                if len(errors) >= 50:
                    break
        if errors:
            return {"created": 0, "errors": errors, "dry_run": dry_run}
        if dry_run:
            return {"created": 0, "would_create": len(rows), "errors": [], "dry_run": True}
        if self.db.one(f"SELECT COUNT(*) AS n FROM {table['physical']}")["n"] + len(rows) > MAX_ROWS:
            raise CustomTableError(f"That would take the table past {MAX_ROWS:,} rows.")
        now = time.time()
        with self.db.tx() as c:
            for data in rows:
                cols = list(data) + ["_created_at", "_updated_at"]
                c.execute(f"INSERT INTO {table['physical']} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [*data.values(), now, now])
        self.db.audit("custom.import", f"{table['label']}: {len(rows)} rows", self.actor)
        return {"created": len(rows), "errors": [], "dry_run": False}
