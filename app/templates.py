"""Business templates: one-click starter structure per industry.

A template only creates Business Builder lists (tables + fields) — it never
touches core POS data. Applying a template skips lists whose name already
exists in the business, so it is safe to re-apply or mix templates.
"""
from .templates_data import TEMPLATES  # noqa: F401  (re-exported)


def template_summaries():
    return [{"key": k, "label": v["label"], "description": v["description"],
             "lists": [l["name"] for l in v["lists"]]}
            for k, v in TEMPLATES.items()]


def apply_template(conn, user_id, business_id, key):
    """Create every list in the template, skipping names that already exist
    in this business. Returns {created: [...], skipped: [...]}."""
    from .builder import create_table

    tpl = TEMPLATES.get(key)
    if not tpl:
        raise KeyError(key)
    existing = {r["name"].strip().lower() for r in conn.execute(
        "SELECT name FROM bb_tables WHERE business_id=? AND is_archived=0",
        (business_id,))}
    created, skipped = [], []
    for lst in tpl["lists"]:
        if lst["name"].strip().lower() in existing:
            skipped.append(lst["name"])
            continue
        create_table(
            conn, user_id, lst["name"],
            [{"name": f["name"], "ftype": f["ftype"],
              "settings": f.get("settings") or {},
              "formula": f.get("formula") or ""}
             for f in lst["fields"]],
            icon=lst.get("icon", "table"),
            color=lst.get("color", "#2563eb"),
            description=lst.get("description", ""),
            business_id=business_id)
        created.append(lst["name"])
    return {"created": created, "skipped": skipped}
