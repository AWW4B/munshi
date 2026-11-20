"""Which of the shop's tables and columns hold each canonical concept, with how sure Munshi is about each one.

A mapping is plain JSON, stored on the shop PC (never sent anywhere). Its shape:

    {"version": 1, "revision": 2, "fingerprint": "<schema profile fingerprint>", "template": "nexopos" | null,
     "confirmed_at": 1763450000.0 | null,
     "concepts": {
        "sale": {"table": "tbl_invoice",
                 "filters": [{"column": "state", "op": "eq", "values": ["posted"]}],
                 "exists": null, "aggregate": false,
                 "fields": {"date": {"source": {"column": "inv_dt", "date_format": "iso"},
                                     "confidence": 0.9, "confirmed": false}, ...}},
        ...}}

A field's `source` is one of:
    {"column": c}                                            a column of the concept's own table
    {"column": c, "date_format": "iso" | "epoch" | "epoch_ms"}  a date, and how it is stored
    {"column": c, "lookup": {"table": t, "key": k, "value": v}} a code, shown as another table's column (unit_id -> units.name)
    {"concat": [c1, c2], "fallback": c3}                     a name assembled from parts (first + last, else username)
    {"column": c, "concept": "product"}                      a stock field taken from the product the stock row points at

A concept's `filters` keep only the rows that are that concept -- completed sales, not drafts; entries of kind
'expense' -- and `exists` keeps rows linked to another table (a NexoPOS user who has the customer role).

Every name in a mapping is checked against the schema profile before it is used, and every value in a filter is a
short literal checked here; nothing the owner types becomes SQL. A field is usable when the owner confirmed it, or
when it is certain (USABLE_CONFIDENCE) -- which is what a pre-built template gives. Anything less keeps the screens
that need it disabled, with a message, rather than showing a number that might be wrong.
"""

from __future__ import annotations

import copy
import re
import time

from . import profile as P
from .concepts import CONCEPTS, Concept

MAPPING_VERSION = 1
USABLE_CONFIDENCE = 0.9           # at or above: usable without the owner confirming it
# Below USABLE_CONFIDENCE on purpose. A guess from names and keys cannot know what only the owner knows -- that
# state='posted' means a completed sale and 'draft' does not -- so a heuristic suggestion is never used until the owner
# has reviewed it. Only a pre-built template (certain) or the owner's own confirmation drives a screen.
HEURISTIC_CEILING = 0.85
TABLE_THRESHOLD = 0.6
DATE_FORMATS = ("iso", "epoch", "epoch_ms")
FILTER_OPS = ("eq", "ne", "in", "not_in", "not_null", "is_null")
VALUELESS_OPS = ("not_null", "is_null")
MAX_FILTER_VALUES = 20
_FILTER_VALUE = re.compile(r"^[\w .,:/+-]{1,60}$", re.UNICODE)


class MappingError(ValueError):
    """A mapping that names something the schema does not have, or a value that is not allowed."""


# ---------------------------------------------------------------------------- validation
def _need_table(prof: dict, name) -> dict:
    found = P.table(prof, name) if isinstance(name, str) else None
    if found is None:
        raise MappingError(f"There is no table called {name!r} in this database.")
    return found


def _need_column(prof: dict, table: str, name) -> None:
    if not isinstance(name, str) or not P.has_column(prof, table, name):
        raise MappingError(f"Table {table!r} has no column called {name!r}.")


def _check_values(values) -> list:
    if not isinstance(values, list) or len(values) > MAX_FILTER_VALUES:
        raise MappingError("A filter needs a short list of values.")
    out = []
    for v in values:
        if isinstance(v, bool) or not isinstance(v, (str, int, float)):
            raise MappingError("Filter values must be plain text or numbers.")
        if isinstance(v, str) and not _FILTER_VALUE.match(v):
            raise MappingError(f"Filter value {v!r} contains characters a filter value may not have.")
        out.append(v)
    return out


def check_source(prof: dict, concept: Concept, field_name: str, source: dict, table: str, product_table: str | None) -> dict:
    """A field source, checked against the schema. Returns a clean copy; raises MappingError."""
    field = concept.field(field_name)
    if field is None:
        raise MappingError(f"{concept.name} has no field {field_name!r}.")
    if not isinstance(source, dict):
        raise MappingError("A field source must be an object.")
    clean: dict = {}
    owner = table
    if source.get("concept") == "product":
        if not field.from_product or not product_table:
            raise MappingError(f"{concept.name}.{field_name} cannot come from the product.")
        owner = product_table
        clean["concept"] = "product"
    if "concat" in source:
        parts = source["concat"]
        if not isinstance(parts, list) or not 1 <= len(parts) <= 4:
            raise MappingError("A composed name takes one to four columns.")
        for part in parts:
            _need_column(prof, owner, part)
        clean["concat"] = list(parts)
        if source.get("fallback") is not None:
            _need_column(prof, owner, source["fallback"])
            clean["fallback"] = source["fallback"]
        return clean
    _need_column(prof, owner, source.get("column"))
    clean["column"] = source["column"]
    if "lookup" in source:
        lookup = source["lookup"]
        if not isinstance(lookup, dict):
            raise MappingError("A lookup must be an object.")
        target = _need_table(prof, lookup.get("table"))["name"]
        _need_column(prof, target, lookup.get("key"))
        _need_column(prof, target, lookup.get("value"))
        clean["lookup"] = {"table": target, "key": lookup["key"], "value": lookup["value"]}
    if field.kind == "date":
        fmt = source.get("date_format") or default_date_format(P.column(prof, owner, source["column"]))
        if fmt not in DATE_FORMATS:
            raise MappingError(f"Unknown date format {fmt!r}.")
        clean["date_format"] = fmt
    return clean


def default_date_format(column: dict | None) -> str:
    """Numbers are taken as Unix seconds, text as an ISO date or date-time -- the two ways SQLite apps store dates."""
    return "epoch" if column and column["affinity"] in ("INTEGER", "REAL", "NUMERIC") and "DATE" not in column["type"].upper() else "iso"


def check_concept(prof: dict, name: str, entry: dict, product_table: str | None = None, problems: list | None = None) -> dict:
    """A concept's mapping, checked against the schema.

    A missing table, or a filter or link that no longer fits, fails the whole concept (MappingError): without them the
    rows it selects would be the wrong rows. A field that no longer fits is dropped on its own and reported in
    `problems` -- the concept keeps its other fields, and is held for review until the owner fixes that one."""
    concept = CONCEPTS.get(name)
    if concept is None:
        raise MappingError(f"Unknown concept {name!r}.")
    table = _need_table(prof, entry.get("table"))["name"]
    clean = {"table": table, "filters": [], "exists": None, "aggregate": bool(entry.get("aggregate")) and concept.may_aggregate,
             "fields": {}}
    for f in entry.get("filters") or []:
        _need_column(prof, table, f.get("column"))
        if f.get("op") not in FILTER_OPS:
            raise MappingError(f"Unknown filter operation {f.get('op')!r}.")
        values = [] if f["op"] in VALUELESS_OPS else _check_values(f.get("values"))
        clean["filters"].append({"column": f["column"], "op": f["op"], "values": values})
    if entry.get("exists"):
        clean["exists"] = _check_exists(prof, table, entry["exists"])
    for field_name, spec in (entry.get("fields") or {}).items():
        try:
            source = check_source(prof, concept, field_name, spec.get("source", {}), table, product_table)
        except MappingError as exc:
            if problems is None:
                raise
            problems.append(f"{name}.{field_name}: {exc}")
            continue
        confidence = float(spec.get("confidence", 0))
        clean["fields"][field_name] = {"source": source, "confidence": max(0.0, min(1.0, confidence)),
                                       "confirmed": bool(spec.get("confirmed"))}
    return clean


def _check_exists(prof: dict, table: str, spec: dict) -> dict:
    """Rows of `table` linked, through a chain of joins, to a row matching an equality: a NexoPOS user with a role."""
    hops = spec.get("via") or []
    if not isinstance(hops, list) or not 1 <= len(hops) <= 3:
        raise MappingError("A link takes one to three joins.")
    previous, clean_hops = table, []
    for hop in hops:
        target = _need_table(prof, hop.get("table"))["name"]
        on = hop.get("on")
        if not isinstance(on, list) or len(on) != 2:
            raise MappingError("Each join names a column on each side.")
        _need_column(prof, previous, on[0])
        _need_column(prof, target, on[1])
        clean_hops.append({"table": target, "on": [on[0], on[1]]})
        previous = target
    where = spec.get("where") or {}
    if not isinstance(where, dict) or len(where) != 1:
        raise MappingError("A link ends in exactly one equality.")
    (column, value), = where.items()
    _need_column(prof, previous, column)
    _check_values([value])
    return {"via": clean_hops, "where": {column: value}}


def check(prof: dict, mapping: dict) -> dict:
    """A whole mapping, checked. Concepts or fields that no longer fit the schema are dropped, and reported."""
    concepts, problems = {}, []
    raw = mapping.get("concepts") or {}
    product_table = (raw.get("product") or {}).get("table")
    for name, entry in raw.items():
        try:
            concepts[name] = check_concept(prof, name, entry, product_table, problems)
        except MappingError as exc:
            problems.append(f"{name}: {exc}")
    out = {**{k: v for k, v in mapping.items() if k != "concepts"}, "version": MAPPING_VERSION, "concepts": concepts}
    out.setdefault("revision", 0)
    out["problems"] = problems
    return out


# ---------------------------------------------------------------------------- readiness
def field_usable(spec: dict | None) -> bool:
    return bool(spec) and (spec["confirmed"] or spec["confidence"] >= USABLE_CONFIDENCE)


def concept_status(mapping: dict, name: str) -> dict:
    """ready | needs_review | unmapped, and which required fields are holding it back."""
    entry = mapping.get("concepts", {}).get(name)
    if not entry:
        return {"status": "unmapped", "missing": list(CONCEPTS[name].required), "unsure": []}
    missing = [f for f in CONCEPTS[name].required if f not in entry["fields"]]
    unsure = [f for f, spec in entry["fields"].items() if not field_usable(spec)]
    required_unsure = [f for f in unsure if f in CONCEPTS[name].required]
    status = "ready" if not missing and not required_unsure and not mapping.get("stale") else "needs_review"
    return {"status": status, "missing": missing, "unsure": unsure}


def ready(mapping: dict, name: str) -> bool:
    return concept_status(mapping, name)["status"] == "ready"


def usable_fields(mapping: dict, name: str) -> dict[str, dict]:
    """Only the fields that may be used: confirmed, or certain. An unsure optional field is treated as absent."""
    entry = mapping.get("concepts", {}).get(name) or {}
    return {f: spec for f, spec in (entry.get("fields") or {}).items() if field_usable(spec)}


# ---------------------------------------------------------------------------- confirming and changing
def confirm(mapping: dict, prof: dict, edits: dict | None = None) -> dict:
    """The owner's review. `edits` replaces concepts or fields; everything kept is marked confirmed. Re-checked first."""
    working = copy.deepcopy(mapping)
    for name, change in (edits or {}).items():
        if change is None:
            working["concepts"].pop(name, None)
            continue
        current = working["concepts"].get(name, {"fields": {}})
        merged = {**current, **{k: v for k, v in change.items() if k != "fields"}}
        fields = dict(current.get("fields") or {})
        for field_name, spec in (change.get("fields") or {}).items():
            if spec is None:
                fields.pop(field_name, None)
            else:
                fields[field_name] = {"source": spec.get("source", spec), "confidence": 1.0, "confirmed": True}
        merged["fields"] = fields
        working["concepts"][name] = merged
    for entry in working["concepts"].values():
        for spec in entry.get("fields", {}).values():
            spec["confirmed"] = True
    checked = check(prof, working)
    if checked["problems"]:
        raise MappingError("; ".join(checked["problems"]))
    checked.update(fingerprint=prof["fingerprint"], confirmed_at=time.time(), stale=False,
                   revision=int(mapping.get("revision") or 0) + 1)
    return checked


def refresh(mapping: dict, prof: dict) -> dict:
    """The schema may have changed since the mapping was confirmed. Keep what still fits, mark the rest for review.

    Same fingerprint: nothing to do. Different: every concept and field is re-checked against the new profile; what no
    longer exists is dropped, and the mapping is `stale` until the owner reviews it, so every screen that depends on it
    is disabled meanwhile -- a renamed column must never silently become a zero."""
    if mapping.get("fingerprint") == prof["fingerprint"] and not mapping.get("stale"):
        return mapping
    checked = check(prof, mapping)
    if mapping.get("template") == "munshi_default" and not checked["problems"]:
        # Munshi's own tables, all still there: the schema only grew (a table the owner made under Records). Nothing to review, and
        # nothing may stay disabled over it: with the mapping held for review every answer became the fixed help sentence.
        checked.update(fingerprint=prof["fingerprint"], stale=False)
        return checked
    checked["stale"] = True
    checked["fingerprint_was"] = mapping.get("fingerprint")
    checked["fingerprint"] = prof["fingerprint"]
    return checked


# ---------------------------------------------------------------------------- suggesting
_SPLIT = re.compile(r"[^a-z0-9]+")


def tokens(name: str) -> list[str]:
    """`tbl_InvoiceLine2` -> ['tbl', 'invoice', 'line']: split on separators and case, drop digits."""
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    return [t for t in _SPLIT.split(spaced.lower()) if t and not t.isdigit()]


def name_score(name: str, synonyms) -> float:
    """How strongly a name says a synonym. An exact name beats a multi-word phrase inside it, which beats one word,
    which beats a fragment -- so `min_qty` is a threshold before it is a quantity, and `qty_in_hand` is stock on hand."""
    lowered, words = name.lower(), tokens(name)
    joined = "_".join(words)
    best = 0.0
    for syn in synonyms:
        if lowered == syn or joined == syn:
            best = max(best, 1.0)
        elif "_" in syn and syn in joined:
            best = max(best, 0.95)
        elif syn in words:
            best = max(best, 0.85)
        elif len(syn) >= 4 and any(syn in w for w in words):
            best = max(best, 0.6)
    return best


_KINDS_OK = {"number": ("number",), "date": ("date", "number", "text"), "bool": ("bool", "number"), "text": ("text", "number", "date")}


def _kind_fit(field_kind: str, column: dict) -> float:
    if column["kind"] == field_kind:
        return 1.0
    return 0.6 if column["kind"] in _KINDS_OK[field_kind] else 0.0


def _fk_target(table: dict, column: str) -> dict | None:
    return next((f for f in table["foreign_keys"] if f["columns"] == [column]), None)


def _field_score(table: dict, field, column: dict, tables_by_concept: dict) -> float:
    """How well one column fits one field: its name and kind, then the structure that is more reliable than names."""
    if field.name == "id":
        # A primary key is the identifier. Anything else merely named like one (mobile_no) is at best a weak guess.
        return 1.0 if column["primary_key"] else min(0.5, name_score(column["name"], field.synonyms) * _kind_fit("text", column))
    score = name_score(column["name"], field.synonyms) * _kind_fit(field.kind, column)
    if field.references:
        fk = _fk_target(table, column["name"])
        target = tables_by_concept.get(field.references)
        if fk and target and fk["table"] == target:
            return 1.0                                          # a foreign key to the very table that concept lives in
        if fk:
            return max(score, 0.7)
        return min(score, 0.6)
    return score


def _coverage(concept: Concept, table: dict) -> float:
    """The share of a concept's required fields this table has a plausible column for. Structure, not just names:
    a reference field counts if the table has any foreign key, an id if it has a primary key."""
    covered = 0
    for name in concept.required:
        field = concept.field(name)
        if field.name == "id":
            ok = bool(table["primary_key"])
        elif field.references:
            ok = bool(table["foreign_keys"]) or any(name_score(c["name"], field.synonyms) >= 0.6 for c in table["columns"])
        else:
            ok = any(name_score(c["name"], field.synonyms) * _kind_fit(field.kind, c) >= 0.6 for c in table["columns"])
        covered += ok
    return covered / max(1, len(concept.required))


def _table_score(concept: Concept, table: dict) -> float:
    return round(0.45 * name_score(table["name"], concept.synonyms) + 0.55 * _coverage(concept, table), 4)


def _assign_fields(table: dict, concept: Concept, tables_by_concept: dict, skip=()) -> dict[str, tuple[dict, float]]:
    """Fields to columns, strongest matches first, each column used once (an id may also serve as the code)."""
    scored = []
    for field in concept.fields:
        if field.name in skip:
            continue
        for column in table["columns"]:
            score = _field_score(table, field, column, tables_by_concept)
            if score >= 0.5:
                scored.append((score, field.name, column["name"]))
    # The identifier claims its primary key before anything else can; then strongest matches first.
    scored.sort(key=lambda x: (x[1] != "id", -x[0], x[1], x[2]))
    chosen: dict[str, tuple[dict, float]] = {}
    used: set[str] = set()
    for score, field_name, column_name in scored:
        if field_name in chosen or column_name in used:
            continue
        chosen[field_name] = (next(c for c in table["columns"] if c["name"] == column_name), score)
        if field_name != "id":                       # the id column may also be the receipt number shown to people
            used.add(column_name)
    return chosen


def _name_source(prof: dict, table: dict) -> tuple[dict | None, float]:
    """A person's name: one name-like column, or first + last."""
    cols = {c["name"].lower(): c["name"] for c in table["columns"]}
    first = next((cols[k] for k in cols if k in ("first_name", "firstname", "fname")), None)
    last = next((cols[k] for k in cols if k in ("last_name", "lastname", "lname", "surname")), None)
    if first and last:
        fallback = next((cols[k] for k in cols if k in ("username", "user_name", "display_name", "name")), None)
        return ({"concat": [first, last], **({"fallback": fallback} if fallback else {})}, 0.85)
    return None, 0.0


def suggest(prof: dict, templates=None) -> dict:
    """A suggested mapping for a schema: a matching pre-built template if there is one, else name and structure
    heuristics. Nothing in it is confirmed; certain template fields are usable at once, the rest await review."""
    from .templates import TEMPLATES

    for template in (templates if templates is not None else TEMPLATES):
        if template.matches(prof):
            mapping = check(prof, {"concepts": template.mapping(prof), "template": template.name})
            mapping.update(fingerprint=prof["fingerprint"], confirmed_at=None, stale=False)
            return mapping
    return _heuristic(prof)


def _heuristic(prof: dict) -> dict:
    tables = prof["tables"]
    # Tables to concepts, best fit first. A table holds at most one concept here; a shared "entries" table with a
    # kind column is what templates and the owner's review are for.
    candidates = sorted(((_table_score(c, t), c.name, t["name"]) for c in CONCEPTS.values() for t in tables),
                        key=lambda x: (-x[0], x[1], x[2]))
    tables_by_concept: dict[str, str] = {}
    table_scores: dict[str, float] = {}
    used: set[str] = set()
    for score, concept_name, table_name in candidates:
        if score < TABLE_THRESHOLD or concept_name in tables_by_concept or table_name in used:
            continue
        tables_by_concept[concept_name] = table_name
        table_scores[concept_name] = score
        used.add(table_name)
    # Stock kept on the product itself: a quantity-on-hand column on the product table.
    if "stock_level" not in tables_by_concept and "product" in tables_by_concept:
        product = P.table(prof, tables_by_concept["product"])
        quantity = CONCEPTS["stock_level"].field("quantity")
        if any(name_score(c["name"], quantity.synonyms) >= 0.85 and c["kind"] == "number" for c in product["columns"]):
            tables_by_concept["stock_level"] = product["name"]
            table_scores["stock_level"] = 0.8

    concepts = {}
    for concept_name, table_name in tables_by_concept.items():
        concept, table = CONCEPTS[concept_name], P.table(prof, table_name)
        table_confidence = min(1.0, table_scores[concept_name])
        fields: dict[str, dict] = {}
        skip: set[str] = set()
        if concept_name == "stock_level" and table_name == tables_by_concept.get("product"):
            if table["primary_key"]:
                fields["product_ref"] = {"source": {"column": table["primary_key"][0]}, "confidence": 0.8, "confirmed": False}
            skip.add("product_ref")
        if concept_name == "customer":
            source, score = _name_source(prof, table)
            if source:
                fields["name"] = {"source": source, "confidence": score, "confirmed": False}
                skip.add("name")
        for field_name, (column, score) in _assign_fields(table, concept, tables_by_concept, skip).items():
            field = concept.field(field_name)
            source = {"column": column["name"]}
            if field.kind == "date":
                source["date_format"] = default_date_format(column)
            fk = _fk_target(table, column["name"])
            if field.kind == "text" and not field.references and field.name != "id" and fk:
                lookup_table = P.table(prof, fk["table"])
                name_col = next((c for c in (lookup_table or {}).get("columns", []) if "name" in c["name"].lower()), None)
                if name_col:
                    source["lookup"] = {"table": fk["table"], "key": fk["to"][0], "value": name_col["name"]}
            fields[field_name] = {"source": source, "confidence": round(min(HEURISTIC_CEILING, score * table_confidence), 3),
                                  "confirmed": False}
        concepts[concept_name] = {"table": table_name, "filters": [], "exists": None, "aggregate": False, "fields": fields}
    mapping = check(prof, {"concepts": concepts, "template": None})
    mapping.update(fingerprint=prof["fingerprint"], confirmed_at=None, stale=False)
    return mapping
