"""Business Builder engine.

Everything the owner builds lives here:
- Custom tables (`cx_*`) with auto columns id/created_at/updated_at/created_by/is_archived
- Fields of many types, stored as real typed columns (fast, indexable)
- Safety: sanitized identifiers, allowlisted DDL, reserved names, limits,
  archive-before-delete, auto-backup before every schema change.

Identifiers are NEVER taken raw from user input: display names are converted
to safe internal names (`cx_vehicles`, `f_plate_no`) and every identifier used
in SQL is validated against the metadata allowlist first.
"""
import ast
import decimal
import json
import re
import sqlite3

from . import audit
from .backup import create_backup
from .db import atomic, tx, shop_now, next_counter

MAX_TABLES = 50
MAX_FIELDS_PER_TABLE = 60
MAX_IMPORT_ROWS = 5000
MAX_IMPORT_BYTES = 10 * 1024 * 1024
MAX_XLSX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_XLSX_COMPRESSION_RATIO = 200
MAX_FORMULA_LENGTH = 512
MAX_FORMULA_NODES = 100
MAX_PATTERN_LENGTH = 128
MAX_PATTERN_VALUE_LENGTH = 2048

# --- Field types -----------------------------------------------------------
FTYPE_SQL = {
    "text": "TEXT", "long_text": "TEXT", "number": "INTEGER",
    "decimal": "REAL", "currency": "REAL", "percentage": "REAL",
    "date": "TEXT", "time": "TEXT", "datetime": "TEXT",
    "yesno": "INTEGER", "dropdown": "TEXT", "multiselect": "TEXT",
    "phone": "TEXT", "email": "TEXT", "url": "TEXT",
    "image": "TEXT", "file": "TEXT", "barcode": "TEXT",
    "autonumber": "TEXT", "calculated": "TEXT", "relation": "INTEGER",
    "relation_multi": "TEXT",  # many-to-many: JSON array of target ids
}
FTYPES = list(FTYPE_SQL)
NUMERIC_TYPES = {"number", "decimal", "currency", "percentage"}
CHOICE_TYPES = {"dropdown", "multiselect"}
RELATION_TYPES = {"relation", "relation_multi"}

# Core tables a relation field may point to, and the column used as the
# option label. Anything else must be a `cx_*` builder table.
CORE_REL_TARGETS = {
    "products": "name",
    "customers": "name",
    "suppliers": "name",
    "sales": "receipt_no",
    "users": "username",
}

# Safe type conversions only (spec: risky conversions are blocked).
SAFE_CONVERSIONS = {
    "number": {"text", "decimal", "currency", "percentage"},
    "decimal": {"text", "currency", "percentage"},
    "currency": {"text", "decimal", "percentage"},
    "percentage": {"text", "decimal", "currency"},
    "text": {"long_text", "phone", "email", "url", "barcode"},
    "phone": {"text"}, "email": {"text"}, "url": {"text"}, "barcode": {"text"},
    "long_text": {"text"},
    "date": {"datetime"}, "datetime": {"date"},
}

# --- Reserved names --------------------------------------------------------
CORE_TABLES = {
    "users", "roles", "permissions", "sessions", "products", "categories",
    "units", "customers", "suppliers", "sales", "sale_items", "payments",
    "purchases", "purchase_items", "stock_movements", "expenses", "shifts",
    "audit_log", "backups", "counters", "settings", "schema_migrations",
    "bb_tables", "bb_fields", "cfields", "sqlite_master", "sqlite_sequence",
}
SQL_KEYWORDS = {
    "select", "insert", "update", "delete", "drop", "alter", "create", "table",
    "index", "view", "where", "from", "join", "order", "group", "having",
    "limit", "values", "set", "into", "and", "or", "not", "null", "primary",
    "key", "foreign", "references", "unique", "check", "default", "constraint",
}
RESERVED = CORE_TABLES | SQL_KEYWORDS


class BuilderError(Exception):
    """User-facing builder/validation error."""


def sanitize_identifier(display: str, prefix: str, taken=(), max_len: int = 40) -> str:
    """Turn a display name into a safe internal identifier."""
    base = re.sub(r"[^a-z0-9_]+", "_", (display or "").strip().lower()).strip("_")
    base = re.sub(r"_+", "_", base)
    if not base or not re.match(r"^[a-z]", base):
        base = "f_" + base if prefix == "f_" else "t_" + base
    name = prefix + base[len(prefix):] if base.startswith(prefix) else prefix + base
    name = name[:max_len].rstrip("_")
    if name in {t.lower() for t in taken}:
        raise BuilderError(f"The name '{display}' is already used (names that "
                           "differ only by capitalisation are not allowed).")
    stem = name[len(prefix):]
    if stem in SQL_KEYWORDS:
        raise BuilderError(f"'{display}' is a reserved word. "
                           "Please choose another name.")
    return name


# --------------------------------------------------------------------------
# Metadata accessors
# --------------------------------------------------------------------------
def table_row(conn, key, by="tname", business_id=None):
    col = "id" if by == "id" else "tname"
    sql = f"SELECT * FROM bb_tables WHERE {col}=? AND is_archived=0"
    params = [key]
    if business_id is not None:
        sql += " AND business_id=?"
        params.append(business_id)
    row = conn.execute(sql, params).fetchone()
    if not row:
        raise BuilderError("Table not found")
    return row


def fields_for(conn, table_id, include_archived=False):
    q = "SELECT * FROM bb_fields WHERE table_id=?"
    if not include_archived:
        q += " AND is_archived=0"
    return conn.execute(q + " ORDER BY display_order, id", (table_id,)).fetchall()


def field_dict(f) -> dict:
    return {
        "id": f["id"], "table_id": f["table_id"], "name": f["name"],
        "col_name": f["col_name"], "ftype": f["ftype"],
        "settings": json.loads(f["settings"] or "{}"),
        "formula": f["formula"], "display_order": f["display_order"],
        "is_archived": f["is_archived"],
    }


def table_dict(conn, t) -> dict:
    fields = [field_dict(f) for f in fields_for(conn, t["id"])]
    display_name = None
    for f in fields:
        if t["display_field_id"] and f["id"] == t["display_field_id"]:
            display_name = f["name"]
    return {
        "id": t["id"], "name": t["name"], "tname": t["tname"],
        "icon": t["icon"], "color": t["color"], "description": t["description"],
        "display_field": display_name,
        "perms": json.loads(t["perms"] or "{}"),
        "public_form": json.loads(t["public_form"] or "{}")
                       if "public_form" in t.keys() else {},
        "is_archived": t["is_archived"], "fields": fields,
    }


def schema_change(conn, user_id, action, entity, entity_id, before, after, ddl=None):
    """Wrap every structure change: auto-backup -> DDL in a transaction ->
    versioned migration record -> audit with before/after."""
    create_backup(conn, kind="auto-schema",
                  note=f"before {action} on {entity} #{entity_id}")
    version = conn.execute(
        "SELECT COALESCE(MAX(version),0)+1 FROM schema_migrations").fetchone()[0]
    if ddl:
        conn.execute("SAVEPOINT app_tx")
        try:
            for stmt in ddl:
                conn.execute(stmt)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES(?,?)",
                (version, shop_now()),
            )
            conn.execute("RELEASE app_tx")
        except Exception:
            conn.execute("ROLLBACK TO app_tx")
            raise
    audit.log_schema_change(conn, user_id, action, entity, entity_id, before, after)
    return version


# --------------------------------------------------------------------------
# Table & field operations
# --------------------------------------------------------------------------
def create_table(conn, user_id, name, fields, icon="table", color="#2563eb",
                 description="", business_id=1):
    if conn.execute(
        "SELECT COUNT(*) c FROM bb_tables WHERE is_archived=0 AND business_id=?",
        (business_id,),
    ).fetchone()["c"] >= MAX_TABLES:
        raise BuilderError(f"You have reached the limit of {MAX_TABLES} lists. "
                           "Archive the ones you no longer need.")
    if not fields:
        raise BuilderError("Add at least one field.")
    tname = table_internal_name(name, conn)
    with tx(conn):
        conn.execute(
            f'CREATE TABLE "{tname}" ('
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "created_at TEXT, updated_at TEXT, created_by INTEGER, "
            "is_archived INTEGER DEFAULT 0)")
        conn.execute(
            f'CREATE INDEX IF NOT EXISTS "ix_{tname}_arch" '
            f'ON "{tname}"(is_archived)')
        cur = conn.execute(
            "INSERT INTO bb_tables(name,tname,icon,color,description,"
            "business_id,created_at,created_by) VALUES(?,?,?,?,?,?,?,?)",
            (name.strip(), tname, icon, color, description, business_id,
             shop_now(), user_id),
        )
        table_id = cur.lastrowid
        # Metadata and every generated column share one transaction. A bad
        # field must not leave a half-created list behind.
        for order, f in enumerate(fields):
            _create_field(conn, user_id, table_id, f, order)
        audit.log(conn, user_id, "create", "bb_table", table_id,
                  {"name": name, "tname": tname})
    create_backup(conn, kind="auto-schema", note=f"after create table {tname}")
    return table_id


def _check_settings(ftype, settings):
    choices = settings.get("choices") or []
    if ftype in CHOICE_TYPES and len(choices) < 1:
        raise BuilderError("A dropdown / multi-select needs at least one option.")
    for k in ("min", "max"):
        if settings.get(k) not in (None, "") and ftype not in NUMERIC_TYPES:
            raise BuilderError("min/max only apply to number-style fields.")
    if settings.get("unique") and settings.get("default") not in (None, ""):
        raise BuilderError("A unique field cannot also have a default value "
                           "(it would collide after the first row).")
    if settings.get("pattern"):
        _validate_pattern(settings["pattern"])


def validate_relation_target(conn, target, business_id=None):
    """Relation targets must be a live builder list or an allowlisted core
    table. Never interpolate anything else into SQL."""
    if not target:
        raise BuilderError("A relation field needs a target list.")
    if target in CORE_REL_TARGETS:
        return target
    if target.startswith("cx_"):
        try:
            table_row(conn, target, business_id=business_id)
            return target
        except BuilderError:
            raise BuilderError(
                f"The relation target '{target}' is not an existing list.")
    raise BuilderError(
        f"'{target}' is not a valid relation target. Choose one of your "
        "lists, or Customers / Products / Suppliers / Sales.")


@atomic
def _create_field(conn, user_id, table_id, spec, order=0):
    t = conn.execute("SELECT * FROM bb_tables WHERE id=?", (table_id,)).fetchone()
    if not t:
        raise BuilderError("Table not found")
    count = conn.execute(
        "SELECT COUNT(*) c FROM bb_fields WHERE table_id=? AND is_archived=0",
        (table_id,)).fetchone()["c"]
    if count >= MAX_FIELDS_PER_TABLE:
        raise BuilderError(f"A list can have at most {MAX_FIELDS_PER_TABLE} fields.")
    ftype = spec.get("ftype")
    if ftype not in FTYPE_SQL:
        raise BuilderError(f"Unknown field type '{ftype}'")
    settings = spec.get("settings") or {}
    _check_settings(ftype, settings)
    if ftype in RELATION_TYPES:
        validate_relation_target(conn, settings.get("target"),
                                 business_id=t["business_id"])
    col = column_internal_name(spec.get("name", ""), conn, table_id)
    sql_type = FTYPE_SQL[ftype]
    ddl = [f'ALTER TABLE "{t["tname"]}" ADD COLUMN "{col}" {sql_type}']
    if settings.get("searchable") or ftype == "relation":
        ddl.append(f'CREATE INDEX IF NOT EXISTS "ix_{t["tname"]}_{col}" '
                   f'ON "{t["tname"]}"("{col}")')
    schema_change(conn, user_id, "add_field", "bb_table", table_id,
                  None, {"name": spec.get("name"), "col": col, "ftype": ftype}, ddl)
    cur = conn.execute(
        "INSERT INTO bb_fields(table_id,name,col_name,ftype,settings,formula,"
        "display_order,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (table_id, (spec.get("name") or "").strip(), col, ftype,
         json.dumps(settings), spec.get("formula") or "", order, shop_now()),
    )
    fid = cur.lastrowid
    if not t["display_field_id"]:
        conn.execute("UPDATE bb_tables SET display_field_id=? WHERE id=?",
                     (fid, table_id))
    return fid


def add_field(conn, user_id, table_id, spec):
    return _create_field(conn, user_id, table_id, spec)


def rename_field(conn, user_id, table_id, field_id, new_display):
    """Only the display name changes; the internal column never moves."""
    f = conn.execute("SELECT * FROM bb_fields WHERE id=? AND table_id=?",
                     (field_id, table_id)).fetchone()
    if not f:
        raise BuilderError("Field not found")
    before = field_dict(f)
    conn.execute("UPDATE bb_fields SET name=? WHERE id=?",
                 (new_display.strip(), field_id))
    after = dict(before, name=new_display.strip())
    audit.log_schema_change(conn, user_id, "rename_field", "bb_table", table_id,
                            before, after)
    return after


def change_field_type(conn, user_id, table_id, field_id, new_ftype):
    f = conn.execute("SELECT * FROM bb_fields WHERE id=? AND table_id=?",
                     (field_id, table_id)).fetchone()
    if not f:
        raise BuilderError("Field not found")
    if new_ftype not in FTYPE_SQL:
        raise BuilderError("Unknown field type")
    if new_ftype not in SAFE_CONVERSIONS.get(f["ftype"], set()):
        raise BuilderError(
            f"Converting '{f['name']}' from {f['ftype']} to {new_ftype} could lose "
            "or corrupt data, so it is blocked. Add a new field instead and "
            "archive this one.")
    t = table_row(conn, table_id, by="id")
    ddl = []
    if FTYPE_SQL[new_ftype] != FTYPE_SQL[f["ftype"]]:
        ddl = [
            f'ALTER TABLE "{t["tname"]}" RENAME COLUMN "{f["col_name"]}" '
            f'TO "{f["col_name"]}_old"',
            f'ALTER TABLE "{t["tname"]}" ADD COLUMN "{f["col_name"]}" '
            f'{FTYPE_SQL[new_ftype]}',
            f'UPDATE "{t["tname"]}" SET "{f["col_name"]}" = '
            f'CAST("{f["col_name"]}_old" AS {FTYPE_SQL[new_ftype]})',
            f'ALTER TABLE "{t["tname"]}" DROP COLUMN "{f["col_name"]}_old"',
        ]
    before = field_dict(f)
    schema_change(conn, user_id, "change_field_type", "bb_table", table_id,
                  before, dict(before, ftype=new_ftype), ddl)
    conn.execute("UPDATE bb_fields SET ftype=? WHERE id=?", (new_ftype, field_id))
    return dict(before, ftype=new_ftype)


def update_field_settings(conn, user_id, table_id, field_id, settings):
    f = conn.execute("SELECT * FROM bb_fields WHERE id=? AND table_id=?",
                     (field_id, table_id)).fetchone()
    if not f:
        raise BuilderError("Field not found")
    _check_settings(f["ftype"], settings)
    t = table_row(conn, table_id, by="id")
    if f["ftype"] in RELATION_TYPES:
        validate_relation_target(conn, settings.get("target"),
                                 business_id=t["business_id"])
    if settings.get("required") or settings.get("unique"):
        _check_existing_violations(conn, table_row(conn, table_id, by="id")["tname"],
                                   f, settings)
    before = field_dict(f)
    conn.execute("UPDATE bb_fields SET settings=? WHERE id=?",
                 (json.dumps(settings), field_id))
    after = dict(before, settings=settings)
    audit.log_schema_change(conn, user_id, "field_settings", "bb_table", table_id,
                            before, after)
    return after


def _check_existing_violations(conn, tname, f, settings):
    """Block required/unique when existing data would violate it; report rows."""
    if settings.get("unique"):
        rows = conn.execute(
            f'SELECT id, "{f["col_name"]}" v FROM "{tname}" WHERE '
            f'"{f["col_name"]}" IS NOT NULL AND is_archived=0').fetchall()
        seen, conflicts = set(), []
        for r in rows:
            key = str(r["v"]).strip().lower()
            if key in seen:
                conflicts.append(r["id"])
                if len(conflicts) >= 5:
                    break
            seen.add(key)
        if conflicts:
            raise BuilderError(
                "Cannot make this field unique: existing rows share values "
                f"(rows #{', #'.join(map(str, conflicts))} ...). Fix them first.")
    if settings.get("required"):
        row = conn.execute(
            f"SELECT COUNT(*) c FROM \"{tname}\" WHERE is_archived=0 AND "
            f"(\"{f['col_name']}\" IS NULL OR \"{f['col_name']}\" = '')"
        ).fetchone()
        if row["c"]:
            raise BuilderError(
                f"Cannot make this field required: {row['c']} existing row(s) "
                "are empty. Fill them in first.")


def update_table_meta(conn, user_id, table_id, updates):
    """Display name, icon, colour, description, display field, permissions."""
    known = {"name", "icon", "color", "description", "display_field_id",
             "perms", "public_form"}
    unknown = set(updates) - known
    if unknown:
        raise BuilderError(
            "Unknown setting(s): " + ", ".join(sorted(unknown)) +
            ". Use the field endpoints to change fields.")
    t = table_row(conn, table_id, by="id")
    before = table_dict(conn, t)
    cols = {}
    if "name" in updates and updates["name"]:
        # display-only rename: internal tname stays stable
        cols["name"] = str(updates["name"]).strip()
    for k in ("icon", "color", "description"):
        if k in updates:
            cols[k] = updates[k]
    if "display_field_id" in updates:
        fid = updates["display_field_id"]
        if fid is not None and not conn.execute(
            "SELECT 1 FROM bb_fields WHERE id=? AND table_id=?",
            (fid, table_id)).fetchone():
            raise BuilderError("Display field must belong to this list.")
        cols["display_field_id"] = fid
    if "perms" in updates:
        cols["perms"] = json.dumps(updates["perms"] or {})
    if "public_form" in updates:
        pf = updates["public_form"] or {}
        if not isinstance(pf, dict):
            raise BuilderError("public_form must be an object.")
        cols["public_form"] = json.dumps(pf)
    if cols:
        sets = ", ".join(f"{k}=?" for k in cols)
        conn.execute(f"UPDATE bb_tables SET {sets} WHERE id=?",
                     (*cols.values(), table_id))
    after = table_dict(conn, conn.execute(
        "SELECT * FROM bb_tables WHERE id=?", (table_id,)).fetchone())
    audit.log_schema_change(conn, user_id, "update_table", "bb_table", table_id,
                            before, after)
    return after


@atomic
def archive_table(conn, user_id, table_id):
    t = table_row(conn, table_id, by="id")
    schema_change(conn, user_id, "archive_table", "bb_table", table_id,
                  {"name": t["name"]}, {"archived": True})
    conn.execute("UPDATE bb_tables SET is_archived=1, archived_at=? WHERE id=?",
                 (shop_now(), table_id))
    audit.log(conn, user_id, "archive", "bb_table", table_id, {"name": t["name"]})


@atomic
def purge_table(conn, user_id, table_id, confirm_name: str):
    """Permanent deletion: needs the display name typed exactly, archives first,
    auto-backup is taken by schema_change."""
    t = conn.execute("SELECT * FROM bb_tables WHERE id=?",
                     (table_id,)).fetchone()
    if not t:
        raise BuilderError("Table not found")
    if confirm_name.strip().lower() != t["name"].strip().lower():
        raise BuilderError("Type the list's name exactly to confirm deletion.")
    create_backup(conn, kind="auto-schema", note=f"before delete table {t['tname']}")
    conn.execute('DROP TABLE IF EXISTS "%s"' % t["tname"])
    conn.execute("DELETE FROM bb_fields WHERE table_id=?", (table_id,))
    conn.execute("DELETE FROM bb_tables WHERE id=?", (table_id,))
    audit.log(conn, user_id, "purge", "bb_table", table_id, {"name": t["name"]})


@atomic
def restore_table(conn, user_id, table_id):
    """Bring an archived list back: new records can be added again and the
    retention countdown is cleared."""
    t = conn.execute(
        "SELECT * FROM bb_tables WHERE id=? AND is_archived=1",
        (table_id,)).fetchone()
    if not t:
        raise BuilderError("List not found (it may not be archived).")
    conn.execute(
        "UPDATE bb_tables SET is_archived=0, archived_at=NULL WHERE id=?",
        (table_id,))
    audit.log(conn, user_id, "restore", "bb_table", table_id,
              {"name": t["name"], "tname": t["tname"]})


@atomic
def archive_field(conn, user_id, table_id, field_id):
    f = conn.execute("SELECT * FROM bb_fields WHERE id=? AND table_id=?",
                     (field_id, table_id)).fetchone()
    if not f:
        raise BuilderError("Field not found")
    before = field_dict(f)
    schema_change(conn, user_id, "archive_field", "bb_table", table_id,
                  before, {"archived": True})
    conn.execute("UPDATE bb_fields SET is_archived=1 WHERE id=?", (field_id,))
    t = conn.execute("SELECT display_field_id FROM bb_tables WHERE id=?",
                     (table_id,)).fetchone()
    if t and t["display_field_id"] == field_id:
        conn.execute("UPDATE bb_tables SET display_field_id=NULL WHERE id=?",
                     (table_id,))
    audit.log(conn, user_id, "archive", "bb_field", field_id, {"name": f["name"]})


def purge_field(conn, user_id, table_id, field_id):
    """Permanently drop a previously-archived field's column."""
    f = conn.execute(
        "SELECT * FROM bb_fields WHERE id=? AND table_id=? AND is_archived=1",
        (field_id, table_id)).fetchone()
    if not f:
        raise BuilderError("Archive the field first, then it can be removed "
                           "permanently.")
    t = table_row(conn, table_id, by="id")
    schema_change(conn, user_id, "purge_field", "bb_table", table_id,
                  field_dict(f), {"dropped": True},
                  [f'ALTER TABLE "{t["tname"]}" DROP COLUMN "{f["col_name"]}"'])
    conn.execute("DELETE FROM bb_fields WHERE id=?", (field_id,))


@atomic
def restore_field(conn, user_id, table_id, field_id):
    """Un-archive a field: its column still exists, so data comes back."""
    f = conn.execute(
        "SELECT * FROM bb_fields WHERE id=? AND table_id=? AND is_archived=1",
        (field_id, table_id)).fetchone()
    if not f:
        raise BuilderError("Field not found (it may not be archived).")
    conn.execute("UPDATE bb_fields SET is_archived=0 WHERE id=?", (field_id,))
    t = conn.execute("SELECT display_field_id FROM bb_tables WHERE id=?",
                     (table_id,)).fetchone()
    if t and not t["display_field_id"]:
        conn.execute("UPDATE bb_tables SET display_field_id=? WHERE id=?",
                     (field_id, table_id))
    audit.log(conn, user_id, "restore", "bb_field", field_id,
              {"name": f["name"]})


# --------------------------------------------------------------------------
# Retention: archived lists are purged automatically after N days
# --------------------------------------------------------------------------
@atomic
def purge_expired_archived_tables(conn, days: int = 30):
    """Permanently remove lists that have been archived for more than
    `days` days. One auto-backup is taken before the batch; every purge is
    audited (user_id NULL = system job)."""
    import datetime as _dt
    cutoff = (_dt.datetime.strptime(shop_now(), "%Y-%m-%d %H:%M:%S")
              - _dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    expired = conn.execute(
        "SELECT id, tname, name FROM bb_tables WHERE is_archived=1 "
        "AND archived_at IS NOT NULL AND archived_at < ?",
        (cutoff,)).fetchall()
    if not expired:
        return 0
    create_backup(conn, kind="auto-schema",
                  note=f"before retention purge of {len(expired)} archived list(s)")
    count = 0
    for t in expired:
        conn.execute('DROP TABLE IF EXISTS "%s"' % t["tname"])
        conn.execute("DELETE FROM bb_fields WHERE table_id=?", (t["id"],))
        conn.execute("DELETE FROM bb_tables WHERE id=?", (t["id"],))
        audit.log(conn, None, "retention_purge", "bb_table", t["id"],
                  {"name": t["name"], "tname": t["tname"]})
        count += 1
    return count


# --------------------------------------------------------------------------
# Field-type change preview (user decides: auto-convert or fix manually)
# --------------------------------------------------------------------------
def convert_preview(conn, table_id, field_id, new_ftype):
    """Show what would happen before a type conversion is applied.
    Non-empty values that cannot become the new type are reported so the
    user can choose to convert anyway (they will be blanked) or fix them
    first via CSV export."""
    f = conn.execute("SELECT * FROM bb_fields WHERE id=? AND table_id=?",
                     (field_id, table_id)).fetchone()
    if not f:
        raise BuilderError("Field not found")
    if new_ftype not in FTYPE_SQL:
        raise BuilderError("Unknown field type")
    if new_ftype not in SAFE_CONVERSIONS.get(f["ftype"], set()):
        return {
            "allowed": False, "convertible": 0, "problem_rows": [],
            "reason": f"Converting '{f['name']}' from {f['ftype']} to "
                      f"{new_ftype} is not supported automatically. Export "
                      "the data as CSV, fix it in the file, and import it "
                      "back — or archive this field and add a new one.",
        }
    t = table_row(conn, table_id, by="id")
    rows = conn.execute(
        f'SELECT id, "{f["col_name"]}" v FROM "{t["tname"]}" '
        f'WHERE "{f["col_name"]}" IS NOT NULL AND is_archived=0').fetchall()
    problems, convertible = [], 0
    for r in rows:
        v = r["v"]
        try:
            if new_ftype in NUMERIC_TYPES:
                float(str(v).replace(",", "").strip())
            convertible += 1
        except (TypeError, ValueError):
            if len(problems) < 5:
                problems.append({"id": r["id"], "value": str(v)[:60]})
    return {"allowed": True, "convertible": convertible,
            "problem_rows": problems, "reason": ""}


# --------------------------------------------------------------------------
# Value validation & coercion (used by the generic records API)
# --------------------------------------------------------------------------
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[0-9+\-() ]{5,20}$")
URL_RE = re.compile(r"^https?://\S+$")


def _validate_pattern(pattern):
    """Accept a deliberately small, backtracking-safe regex subset.

    Python's stdlib regex engine has no portable timeout. Bounded inputs plus
    rejection of backreferences, lookarounds and risky quantified groups avoid
    catastrophic backtracking without adding a dependency or worker process.
    """
    if not isinstance(pattern, str) or not pattern:
        raise BuilderError("The validation pattern must be a non-empty string.")
    if len(pattern) > MAX_PATTERN_LENGTH:
        raise BuilderError(
            f"Validation patterns are limited to {MAX_PATTERN_LENGTH} characters.")
    if re.search(r"\\[1-9]|\(\?(?:[=!]|<[=!]|\()|\\\\[gk]", pattern):
        raise BuilderError("Backreferences and lookaround are not allowed in "
                           "validation patterns.")
    try:
        re.compile(pattern)
    except re.error as exc:
        raise BuilderError(f"The validation pattern is invalid: {exc}.")
    stack, escaped, in_class = [], False, False
    quantifiers = 0
    for i, ch in enumerate(pattern):
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == "[":
            in_class = True
            continue
        if ch == "]" and in_class:
            in_class = False
            continue
        if in_class:
            continue
        if ch == "(":
            stack.append({"risky": False, "nested": False})
        elif ch == ")" and stack:
            group = stack.pop()
            follows = pattern[i + 1:i + 2]
            if follows in ("*", "+", "{") and (group["risky"] or group["nested"]):
                raise BuilderError("Nested or alternated quantified groups are "
                                   "not allowed in validation patterns.")
            if stack:
                stack[-1]["nested"] = True
        elif ch in "*+" or ch == "{":
            quantifiers += 1
            if stack:
                stack[-1]["risky"] = True
        elif ch == "|" and stack:
            stack[-1]["risky"] = True
    if quantifiers > 8:
        raise BuilderError("The validation pattern has too many quantifiers.")


def coerce_value(f: dict, value):
    """Clean + validate one value against a field definition.
    Raises BuilderError with a plain-language message on failure."""
    ftype, st = f["ftype"], f.get("settings") or {}
    name = f["name"]
    empty = value is None or value == "" or (
        isinstance(value, str) and not value.strip())
    if empty:
        if st.get("required"):
            raise BuilderError(f"'{name}' is required.")
        return None
    try:
        if ftype in NUMERIC_TYPES:
            v = float(value)
            if ftype == "number" and v != int(v):
                raise BuilderError(f"'{name}' must be a whole number.")
            if ftype == "number":
                v = int(v)
            if st.get("min") not in (None, "") and v < float(st["min"]):
                raise BuilderError(f"'{name}' must be at least {st['min']}.")
            if st.get("max") not in (None, "") and v > float(st["max"]):
                raise BuilderError(f"'{name}' must be at most {st['max']}.")
            return v
        if ftype == "yesno":
            return 1 if str(value).lower() in ("1", "true", "yes", "y", "on") else 0
        if ftype == "relation":
            return int(value)
        if ftype == "relation_multi":
            if isinstance(value, str):
                ids = [x.strip() for x in value.split(",") if x.strip()]
            else:
                ids = list(value or [])
            seen, out = set(), []
            for x in ids:
                try:
                    iv = int(x)
                except (TypeError, ValueError):
                    raise BuilderError(
                        f"'{name}' must be a list of records from the "
                        "target list.")
                if iv not in seen:
                    seen.add(iv)
                    out.append(iv)
            return json.dumps(out)
        if ftype == "dropdown":
            v = str(value).strip()
            if st.get("choices") and v not in st["choices"]:
                raise BuilderError(
                    f"'{v}' is not one of the allowed options for '{name}'.")
            return v
        if ftype == "multiselect":
            if isinstance(value, str):
                vals = [x.strip() for x in value.split(",") if x.strip()]
            else:
                vals = [str(x).strip() for x in value]
            if st.get("choices"):
                bad = [v for v in vals if v not in st["choices"]]
                if bad:
                    raise BuilderError(
                        f"'{', '.join(bad)}' are not allowed options for '{name}'.")
            return json.dumps(vals)
        v = str(value).strip()
        if ftype == "email" and not EMAIL_RE.match(v):
            raise BuilderError(f"'{v}' is not a valid email address.")
        if ftype == "phone" and not PHONE_RE.match(v):
            raise BuilderError(f"'{v}' is not a valid phone number.")
        if ftype == "url" and not URL_RE.match(v):
            raise BuilderError(f"'{v}' must start with http:// or https://")
        if st.get("max_length") and len(v) > int(st["max_length"]):
            raise BuilderError(
                f"'{name}' can be at most {st['max_length']} characters.")
        if st.get("pattern"):
            _validate_pattern(st["pattern"])
            if len(v) > MAX_PATTERN_VALUE_LENGTH:
                raise BuilderError(
                    f"'{name}' is too long for pattern validation.")
            if not re.match(st["pattern"], v):
                raise BuilderError(
                    f"'{v}' does not match the required pattern for '{name}'.")
        if st.get("no_past") and ftype in ("date", "datetime"):
            import datetime as dt
            fmt = "%Y-%m-%d %H:%M" if ftype == "datetime" else "%Y-%m-%d"
            try:
                d = dt.datetime.strptime(v, fmt)
            except ValueError:
                raise BuilderError(f"'{name}' must look like {fmt}.")
            if d < dt.datetime.now() - dt.timedelta(minutes=1):
                raise BuilderError(f"'{name}' cannot be in the past.")
        return v
    except BuilderError:
        raise
    except (TypeError, ValueError):
        raise BuilderError(f"'{value}' is not a valid value for '{name}'.")


def _formula_source(expr, row_values):
    """Normalize display field names and Excel-style equality for ``ast``."""
    replacements = {
        name: re.sub(r"\W", "_", name)
        for name in row_values if re.sub(r"\W", "_", name) != name
    }
    out, chunk, quote, escaped = [], [], None, False

    def flush():
        text = "".join(chunk)
        for name in sorted(replacements, key=len, reverse=True):
            text = re.sub(rf"(?<![\w]){re.escape(name)}(?![\w])",
                          replacements[name], text)
        out.append(text)
        chunk.clear()

    for ch in expr:
        if quote:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            flush()
            quote = ch
            out.append(ch)
        else:
            chunk.append(ch)
    flush()
    normalized = "".join(out)
    # A second small scanner changes = to == and <> to != outside strings.
    out, quote, escaped = [], None, False
    i = 0
    while i < len(normalized):
        ch = normalized[i]
        if quote:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == "<" and normalized[i + 1:i + 2] == ">":
            out.append("!=")
            i += 1
        elif (ch == "=" and normalized[i - 1:i] not in ("<", ">", "!", "=")
              and normalized[i + 1:i + 2] != "="):
            out.append("==")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _formula_decimal(value):
    if value in (None, ""):
        return decimal.Decimal(0)
    try:
        result = decimal.Decimal(str(value).strip())
    except (decimal.InvalidOperation, ValueError, TypeError):
        raise BuilderError("Formula arithmetic only accepts numeric values.")
    if not result.is_finite() or (result and abs(result.adjusted()) > 1000):
        raise BuilderError("Formula numbers are too large or not finite.")
    return result


def compute_calculated(f: dict, row_values: dict):
    """Evaluate bounded Decimal arithmetic without ``eval``.

    Field names, numeric/string literals, + - * /, parentheses, comparisons,
    and ``if(condition, yes, no)`` are supported. Every other Python syntax is
    rejected. AST size and source length limits keep evaluation inexpensive.
    """
    expr = (f.get("formula") or "").strip()
    if not expr:
        return None
    if len(expr) > MAX_FORMULA_LENGTH:
        raise BuilderError(
            f"Formulas are limited to {MAX_FORMULA_LENGTH} characters.")
    raw = {re.sub(r"\W", "_", k): ("" if v is None else v)
           for k, v in row_values.items()}
    try:
        tree = ast.parse(_formula_source(expr, row_values), mode="eval")
    except (SyntaxError, ValueError):
        raise BuilderError("The formula syntax is invalid.")
    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_FORMULA_NODES or any(
            isinstance(n, (ast.Tuple, ast.List, ast.Dict, ast.Set, ast.Lambda,
                           ast.Attribute, ast.Subscript, ast.comprehension))
            for n in nodes):
        raise BuilderError("The formula is too complex or uses unsupported syntax.")

    def arithmetic(op, left, right):
        left, right = _formula_decimal(left), _formula_decimal(right)
        if isinstance(op, ast.Add):
            return left + right
        if isinstance(op, ast.Sub):
            return left - right
        if isinstance(op, ast.Mult):
            return left * right
        if isinstance(op, ast.Div):
            return left / right
        raise BuilderError("The formula uses an unsupported operator.")

    def compare(op, left, right):
        try:
            left, right = _formula_decimal(left), _formula_decimal(right)
        except BuilderError:
            left, right = str(left).strip().lower(), str(right).strip().lower()
        if isinstance(op, ast.Eq):
            return left == right
        if isinstance(op, ast.NotEq):
            return left != right
        if isinstance(op, ast.Lt):
            return left < right
        if isinstance(op, ast.LtE):
            return left <= right
        if isinstance(op, ast.Gt):
            return left > right
        if isinstance(op, ast.GtE):
            return left >= right
        raise BuilderError("The formula uses an unsupported comparison.")

    def evaluate(node, depth=0):
        if depth > 32:
            raise BuilderError("The formula is nested too deeply.")
        if isinstance(node, ast.Expression):
            return evaluate(node.body, depth + 1)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(
                    node.value, (str, int, float)):
                raise BuilderError("The formula contains an unsupported value.")
            return node.value
        if isinstance(node, ast.Name):
            key = node.id
            if key in raw:
                return raw[key]
            if key.lower() in ("true", "yes"):
                return 1
            if key.lower() in ("false", "no"):
                return 0
            raise BuilderError(f"Formula references unknown field '{key}'.")
        if isinstance(node, ast.BinOp):
            return arithmetic(node.op, evaluate(node.left, depth + 1),
                              evaluate(node.right, depth + 1))
        if isinstance(node, ast.UnaryOp) and isinstance(
                node.op, (ast.UAdd, ast.USub)):
            value = _formula_decimal(evaluate(node.operand, depth + 1))
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            return compare(node.ops[0], evaluate(node.left, depth + 1),
                           evaluate(node.comparators[0], depth + 1))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id.lower() == "if" and len(node.args) == 3 \
                and not node.keywords:
            branch = node.args[1] if evaluate(node.args[0], depth + 1) else node.args[2]
            return evaluate(branch, depth + 1)
        raise BuilderError("The formula uses unsupported syntax.")

    try:
        with decimal.localcontext() as ctx:
            ctx.prec = 28
            ctx.traps[decimal.DivisionByZero] = True
            ctx.traps[decimal.Overflow] = True
            ctx.traps[decimal.InvalidOperation] = True
            result = evaluate(tree)
            if isinstance(result, decimal.Decimal):
                if not result.is_finite():
                    raise BuilderError("The formula result is not finite.")
                converted = float(result)
                if converted in (float("inf"), float("-inf")):
                    raise BuilderError("The formula result is too large.")
                return converted
            if isinstance(result, (int, float)):
                return float(result)
            return result
    except BuilderError:
        raise
    except (decimal.DecimalException, ArithmeticError, TypeError, ValueError):
        raise BuilderError(
            "Formula could not be calculated. Check its fields and values.")


def autonumber_value(conn, f: dict) -> str:
    st = f.get("settings") or {}
    prefix = st.get("prefix", "")
    digits = int(st.get("digits", 4) or 4)
    n = next_counter(conn, f"bbfield_{f['id']}")
    return f"{prefix}{n:0{digits}d}"


def validate_relation_record(conn, f: dict, value, business_id=None):
    """Ensure a relation points to a live list and a record in this tenant."""
    target = (f.get("settings") or {}).get("target")
    if not target:
        raise BuilderError(f"The relation '{f['name']}' has no target list.")
    if target.startswith("cx_"):
        try:
            tt = table_row(conn, target, business_id=business_id)
        except BuilderError:
            raise BuilderError(f"'{f['name']}' points to an unavailable list.")
        row = conn.execute(f'SELECT id FROM "{tt["tname"]}" WHERE id=?',
                           (value,)).fetchone()
    elif target in CORE_REL_TARGETS:
        sql = f"SELECT id FROM {target} WHERE id=?"
        params = [value]
        if business_id is not None:
            sql += " AND business_id=?"
            params.append(business_id)
        row = conn.execute(sql, params).fetchone()
    else:
        raise BuilderError(f"'{f['name']}' points to an unknown list.")
    if not row:
        raise BuilderError(f"The selected record for '{f['name']}' does not "
                           "exist in this business.")


def resolve_relation_display(conn, f: dict, display, business_id=None):
    """Resolve an imported relation label without crossing tenant boundaries."""
    target = (f.get("settings") or {}).get("target")
    if not target:
        raise BuilderError(f"No target list for relation '{f['name']}'.")
    if target.startswith("cx_"):
        tt = table_row(conn, target, business_id=business_id)
        df = conn.execute(
            "SELECT col_name FROM bb_fields WHERE id=? AND table_id=?",
            (tt["display_field_id"], tt["id"])).fetchone()
        if not df:
            raise BuilderError(f"The list '{tt['name']}' has no display field.")
        row = conn.execute(
            f'SELECT id FROM "{tt["tname"]}" WHERE "{df["col_name"]}"=?',
            (display,)).fetchone()
    elif target in CORE_REL_TARGETS:
        sql = (f"SELECT id FROM {target} WHERE "
               f"{CORE_REL_TARGETS[target]}=?")
        params = [display]
        if business_id is not None:
            sql += " AND business_id=?"
            params.append(business_id)
        row = conn.execute(sql, params).fetchone()
    else:
        raise BuilderError(f"'{f['name']}' points to an unknown list.")
    if not row:
        raise BuilderError(f"'{display}' was not found in the list that "
                           f"'{f['name']}' points to.")
    return row["id"]


def check_unique_values(conn, t, fields, values, exclude_id=None, seen=None):
    """Apply unique constraints uniformly to CRUD, bulk, imports and forms."""
    for f in fields:
        if not (f.get("settings") or {}).get("unique"):
            continue
        value = values.get(f["name"])
        if value in (None, ""):
            continue
        key = str(value).strip().lower()
        if seen is not None:
            bucket = seen.setdefault(f["col_name"], set())
            if key in bucket:
                raise BuilderError(f"'{value}' is already used in '{f['name']}'. "
                                   "It must be unique.")
        sql = (f'SELECT id FROM "{t["tname"]}" WHERE '
               f'LOWER("{f["col_name"]}")=LOWER(?) AND is_archived=0')
        params = [value]
        if exclude_id is not None:
            sql += " AND id != ?"
            params.append(exclude_id)
        row = conn.execute(sql, params).fetchone()
        if row:
            raise BuilderError(f"'{value}' is already used in '{f['name']}'. "
                               "It must be unique.")
        if seen is not None:
            bucket.add(key)


def prepare_record_values(conn, t, fields, payload, old_row=None,
                          allowed_cols=None, business_id=None,
                          check_unique=True, seen=None):
    """Central record coercion, generation and referential validation.

    ``old_row`` selects partial-update semantics; without it every required
    non-generated field is validated, including fields omitted by an import or
    public form. ``allowed_cols`` restricts writable input but never required,
    autonumber or calculated processing.
    """
    business_id = t["business_id"] if business_id is None else business_id
    updating = old_row is not None
    assignments, changed = {}, {}
    values = ({f["name"]: old_row[f["col_name"]] for f in fields}
              if updating else {})
    allowed = set(allowed_cols) if allowed_cols is not None else None
    for f in fields:
        col, ftype = f["col_name"], f["ftype"]
        if ftype == "autonumber":
            if not updating:
                value = autonumber_value(conn, f)
                assignments[col] = value
                values[f["name"]] = value
                changed[f["name"]] = value
            continue
        if ftype == "calculated":
            values.setdefault(f["name"], old_row[col] if updating else None)
            continue
        if allowed is not None and col not in allowed:
            if updating or not (f.get("settings") or {}).get("required"):
                values.setdefault(f["name"], None)
                continue
        if updating and col not in payload:
            continue
        value = coerce_value(f, payload.get(col))
        if ftype == "relation" and value is not None:
            if not updating or value != old_row[col]:
                validate_relation_record(conn, f, value, business_id)
        elif ftype == "relation_multi" and value not in (None, "[]"):
            for rid in json.loads(value or "[]"):
                validate_relation_record(conn, f, rid, business_id)
        assignments[col] = value
        values[f["name"]] = value
        changed[f["name"]] = value
    if updating and not assignments:
        return {"assignments": {}, "values": values, "changed": {}}
    for f in fields:
        if f["ftype"] != "calculated":
            continue
        value = compute_calculated(f, values)
        assignments[f["col_name"]] = value
        values[f["name"]] = value
        changed[f["name"]] = value
    if check_unique:
        check_unique_values(conn, t, fields, values,
                            exclude_id=old_row["id"] if updating else None,
                            seen=seen)
    return {"assignments": assignments, "values": values, "changed": changed}


def relation_target(conn, f: dict):
    st = f.get("settings") or {}
    target = st.get("target") or ""
    return st, target




def table_internal_name(display: str, conn, exclude_id=None) -> str:
    existing = {
        r["tname"].lower()
        for r in conn.execute(
            "SELECT tname FROM bb_tables" + (" WHERE id != ?" if exclude_id else ""),
            (exclude_id,) if exclude_id else (),
        )
    }
    if (display or "").strip().lower() in RESERVED:
        raise BuilderError(f"'{display}' clashes with a protected core table or an "
                           "SQL keyword. Please choose another name.")
    return sanitize_identifier(display, "cx_", existing)


def column_internal_name(display: str, conn, table_id, exclude_id=None) -> str:
    existing = {
        r["col_name"].lower()
        for r in conn.execute(
            "SELECT col_name FROM bb_fields WHERE table_id=? AND id != ?",
            (table_id, exclude_id or 0),
        )
    }
    return sanitize_identifier(display, "f_", existing)
