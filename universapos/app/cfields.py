"""Custom fields on protected core tables.

Custom fields live in separate extension tables (`cf_customers`, ...) that are
linked to the core record by id. The core schema is NEVER altered - the owner
can only add fields, and every field is a column on the extension table.
"""
import json

from . import audit
from .db import atomic, shop_now, table_exists
from .builder import (BuilderError, FTYPE_SQL, NUMERIC_TYPES, _check_settings,
                      sanitize_identifier, coerce_value, field_dict,
                      schema_change)

# Only these core tables accept extension fields (spec section 5).
CORE_CF_TABLES = ["customers", "products", "suppliers", "sales"]
CF_LABELS = {
    "customers": "Customers", "products": "Products",
    "suppliers": "Suppliers", "sales": "Sales",
}


def ensure_extension_table(conn, core_table: str):
    if core_table not in CORE_CF_TABLES:
        raise BuilderError("Custom fields are only available on Customers, "
                           "Products, Suppliers and Sales.")
    if not table_exists(conn, f"cf_{core_table}"):
        conn.execute(
            f'CREATE TABLE "cf_{core_table}" ('
            f"id INTEGER PRIMARY KEY REFERENCES {core_table}(id) ON DELETE CASCADE)")


def cfields_for(conn, core_table: str, include_archived=False):
    q = "SELECT * FROM cfields WHERE core_table=?"
    if not include_archived:
        q += " AND is_archived=0"
    return conn.execute(q + " ORDER BY display_order, id", (core_table,)).fetchall()


@atomic
def add_cfield(conn, user_id, core_table, spec):
    if spec.get("ftype") not in FTYPE_SQL:
        raise BuilderError("Unknown field type")
    settings = spec.get("settings") or {}
    _check_settings(spec["ftype"], settings)
    ensure_extension_table(conn, core_table)
    # uniqueness of the internal column name within THIS core table's
    # extension fields (case-insensitive)
    taken = {r["col_name"].lower() for r in conn.execute(
        "SELECT col_name FROM cfields WHERE core_table=?", (core_table,))}
    col = sanitize_identifier(spec.get("name", ""), "f_", taken)
    schema_change(
        conn, user_id, "add_custom_field", f"cf_{core_table}", None,
        None, {"name": spec.get("name"), "col": col, "ftype": spec["ftype"]},
        [f'ALTER TABLE "cf_{core_table}" ADD COLUMN "{col}" '
         f'{FTYPE_SQL[spec["ftype"]]}'])
    if settings.get("searchable"):
        conn.execute(
            f'CREATE INDEX IF NOT EXISTS "ix_cf_{core_table}_{col}" '
            f'ON "cf_{core_table}"("{col}")')
    cur = conn.execute(
        "INSERT INTO cfields(core_table,name,col_name,ftype,settings,"
        "display_order,created_at) VALUES(?,?,?,?,?,?,?)",
        (core_table, (spec.get("name") or "").strip(), col, spec["ftype"],
         json.dumps(settings), spec.get("display_order", 0), shop_now()),
    )
    audit.log(conn, user_id, "create", "cfield", cur.lastrowid,
              {"core_table": core_table, "name": spec.get("name")})
    return cur.lastrowid


def cfield_dict(f) -> dict:
    """Registry row for a custom field on a core table (no table_id column)."""
    return {
        "id": f["id"], "core_table": f["core_table"], "name": f["name"],
        "col_name": f["col_name"], "ftype": f["ftype"],
        "settings": json.loads(f["settings"] or "{}"),
        "display_order": f["display_order"], "is_archived": f["is_archived"],
    }


@atomic
def archive_cfield(conn, user_id, cfield_id):
    f = conn.execute("SELECT * FROM cfields WHERE id=?", (cfield_id,)).fetchone()
    if not f:
        raise BuilderError("Field not found")
    conn.execute("UPDATE cfields SET is_archived=1 WHERE id=?", (cfield_id,))
    audit.log(conn, user_id, "archive", "cfield", cfield_id, {"name": f["name"]})


def merge_cfields(conn, core_table: str, rows: list) -> list:
    """Attach custom-field values (as {'custom': {...}}) to core record dicts."""
    fields = cfields_for(conn, core_table)
    if not rows:
        return rows
    if not fields:
        for r in rows:
            r["custom"] = {}
        return rows
    cols = ",".join(f'"{f["col_name"]}"' for f in fields)
    ids = [r["id"] for r in rows]
    ph = ",".join("?" * len(ids))
    try:
        ext = {r["id"]: r for r in conn.execute(
            f'SELECT id, {cols} FROM "cf_{core_table}" WHERE id IN ({ph})', ids)}
    except Exception:
        ext = {}
    for r in rows:
        e = ext.get(r["id"])
        custom = {}
        for f in fields:
            v = e[f["col_name"]] if e else None
            if f["ftype"] == "multiselect" and v:
                try:
                    v = json.loads(v)
                except Exception:
                    pass
            custom[f["name"]] = v
        r["custom"] = custom
    return rows


@atomic
def save_cfield_values(conn, core_table: str, record_id: int, values: dict,
                       user_id=None):
    """values maps custom-field DISPLAY name -> raw value (from API payloads)."""
    fields = [f for f in cfields_for(conn, core_table)
              if (values is None or f["name"] in values)]
    if not fields:
        return
    old_row = conn.execute(
        f'SELECT * FROM "cf_{core_table}" WHERE id=?', (record_id,)).fetchone()
    old = {f["name"]: old_row[f["col_name"]] for f in fields} if old_row else {}
    conn.execute(
        f'INSERT OR IGNORE INTO "cf_{core_table}"(id) VALUES(?)', (record_id,))
    sets, params, new = [], [], {}
    for f in fields:
        raw = (values or {}).get(f["name"])
        fd = {"name": f["name"], "ftype": f["ftype"],
              "settings": json.loads(f["settings"] or "{}")}
        v = coerce_value(fd, raw)
        sets.append(f'"{f["col_name"]}"=?')
        params.append(v)
        new[f["name"]] = v
    conn.execute(
        f'UPDATE "cf_{core_table}" SET {", ".join(sets)} WHERE id=?',
        (*params, record_id))
    if user_id is not None:
        audit.log_record_change(conn, user_id, "update", f"cf_{core_table}",
                                record_id, old, new)


def unique_cfield_check(conn, core_table: str, values: dict):
    """Enforce 'unique' on extension fields; raises on a clash."""
    for f in cfields_for(conn, core_table):
        st = json.loads(f["settings"] or "{}")
        if not st.get("unique") or f["name"] not in values:
            continue
        raw = values.get(f["name"])
        if raw in (None, ""):
            continue
        row = conn.execute(
            f'SELECT id FROM "cf_{core_table}" WHERE "{f["col_name"]}"=?',
            (raw,)).fetchone()
        if row:
            raise BuilderError(
                f"'{raw}' is already used in the custom field '{f['name']}' "
                f"(record #{row['id']}).")

