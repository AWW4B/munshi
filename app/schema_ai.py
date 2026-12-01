"""Lists described in words (A19.2). The model only suggests; this file decides what is allowed, and the
ordinary list builder creates it after the Owner approves. Only new lists: nothing existing is changed or removed."""
import json
import re

from . import builder
from .builder import BuilderError, CORE_REL_TARGETS

TYPES = ("text", "long_text", "number", "decimal", "currency", "date", "datetime", "yesno", "dropdown", "phone",
         "email", "relation")
CORE = ("customers", "products", "suppliers", "sales")
MAX_LISTS, MAX_LIST_FIELDS = 6, 20

PROMPT = """You design extra record lists for a small shop's point-of-sale app. The app ALREADY has customers (with
balances and payment history), products, suppliers and sales: never recreate them, link to them with a "relation" field.
Reply with JSON only:
{"explanation": "two or three plain sentences in the user's language",
 "lists": [{"name": "Repairs", "fields": [{"name": "Customer", "type": "relation", "target": "customers", "required": true},
   {"name": "Status", "type": "dropdown", "choices": ["Open", "Done"]}]}]}
Types: %s. A relation target is customers, products, suppliers, sales, an existing list, or the name of another list in
your reply. At most %d lists and %d fields each. You can only add new lists. If the request is to delete, rename or change
anything that exists, or has nothing to do with keeping records, reply {"explanation": "why not", "lists": []}.""" % (
    ", ".join(TYPES), MAX_LISTS, MAX_LIST_FIELDS)


def ask(llm, description: str, previous: dict | None, existing: list) -> dict:
    """One model call. Only the description, the last suggestion and the names of the shop's lists are sent."""
    messages = [{"role": "system", "content": PROMPT},
                {"role": "user", "content": json.dumps({"existing_lists": existing, "previous_suggestion": previous,
                                                        "request": description}, ensure_ascii=False)}]
    text = re.sub(r"^```(?:json)?|```$", "", str(llm(messages)).strip(), flags=re.M).strip()
    try:
        reply = json.loads(text)
        assert isinstance(reply, dict)
    except (ValueError, AssertionError):
        raise BuilderError("The suggestion could not be read. Say it another way and try again.")
    return reply


def check(conn, business: int, proposal) -> dict:
    """The proposal made safe and ordered so that a list comes after the lists it points to; raises if it cannot be."""
    lists = proposal.get("lists") if isinstance(proposal, dict) else None
    if not isinstance(lists, list) or not all(isinstance(t, dict) for t in lists):
        raise BuilderError("There is no list in this suggestion.")
    if not 1 <= len(lists) <= MAX_LISTS:
        raise BuilderError(str(proposal.get("explanation") or "") or f"Suggest between 1 and {MAX_LISTS} lists.")
    existing = {r["name"].strip().lower(): r["tname"] for r in conn.execute(
        "SELECT name, tname FROM bb_tables WHERE is_archived=0 AND business_id=?", (business,))}
    names = [str(t.get("name") or "").strip() for t in lists]
    lower = [n.lower() for n in names]
    if len(set(lower)) != len(lower):
        raise BuilderError("Two lists have the same name.")
    clean = []
    for name, table in zip(names, lists):
        if not 2 <= len(name) <= 60:
            raise BuilderError("Every list needs a name of 2 to 60 letters.")
        if name.lower() in existing or name.lower() in CORE:
            raise BuilderError(f"“{name}” already exists. Only new lists can be added here.")
        builder.table_internal_name(name, conn)  # refuses reserved words and clashes
        fields, seen, needs = [], set(), []
        raw = table.get("fields")
        if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_LIST_FIELDS:
            raise BuilderError(f"“{name}” needs between 1 and {MAX_LIST_FIELDS} fields.")
        for item in raw:
            item = item if isinstance(item, dict) else {}
            field, kind = str(item.get("name") or "").strip(), item.get("type")
            if not field or len(field) > 60 or kind not in TYPES:
                raise BuilderError(f"“{name}” has a field without a name or with a type that is not supported.")
            column = builder.sanitize_identifier(field, "f_")
            if column in seen:
                raise BuilderError(f"“{name}” has two fields called “{field}”.")
            seen.add(column)
            entry = {"name": field, "type": kind, "required": bool(item.get("required"))}
            if kind == "dropdown":
                entry["choices"] = [str(c).strip()[:60] for c in item.get("choices") or [] if str(c).strip()][:30]
                if not entry["choices"]:
                    raise BuilderError(f"“{field}” needs its choices.")
            if kind == "relation":
                target = str(item.get("target") or "").strip()
                key = target.lower()
                if key in CORE and key in CORE_REL_TARGETS:
                    entry["target"] = key
                elif key in existing:
                    entry["target"] = names_or(existing, key)
                elif key in lower and key != name.lower():
                    entry["target"] = names[lower.index(key)]
                    needs.append(entry["target"])
                else:
                    raise BuilderError(f"“{field}” points to “{target}”, which does not exist.")
            fields.append(entry)
        clean.append({"name": name, "fields": fields, "needs": needs})
    ordered, placed = [], set()
    while clean:
        ready = [t for t in clean if set(t["needs"]) <= placed]
        if not ready:
            raise BuilderError("The lists point to each other in a circle. Ask for one of the links to be removed.")
        for t in ready:
            clean.remove(t)
            placed.add(t["name"])
            ordered.append({"name": t["name"], "fields": t["fields"]})
    return {"explanation": str(proposal.get("explanation") or "")[:600], "lists": ordered}


def names_or(existing: dict, key: str) -> str:
    return existing[key]


def apply(conn, user_id: int, business: int, proposal) -> list:
    """Create the approved lists through the same builder the Lists screen uses."""
    checked = check(conn, business, proposal)
    made = {}
    for table in checked["lists"]:
        fields = []
        for f in table["fields"]:
            settings = {k: f[k] for k in ("required", "choices") if f.get(k)}
            if f["type"] == "relation":
                settings["target"] = made.get(f["target"], f["target"])
            fields.append({"name": f["name"], "ftype": f["type"], "settings": settings})
        table_id = builder.create_table(conn, user_id, table["name"], fields, description="Suggested by the assistant",
                                        business_id=business)
        made[table["name"]] = builder.table_row(conn, table_id, by="id")["tname"]
    return [{"name": name, "tname": tname} for name, tname in made.items()]
