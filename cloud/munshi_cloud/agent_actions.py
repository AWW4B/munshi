"""What the assistant may do on the owner's screen, and the checks that keep it inside that.

The model never clicks anything. It names an action ("create a table", "set the stock of Panadol") with parameters, or writes a short
list of UI steps. This module expands the named actions into steps, then checks every step against an allow-list built from the
pages and controls the app really has, and turns anything security-related into a "guide" step: the app points at the control, explains
it, and waits for the owner to press it. Security-related controls are never pressed by the assistant, wherever the request came from.

Step format sent to the app (empty fields are left out):

    {"op": "go",     "page": "stock?tab=all"}
    {"op": "open",   "target": "Panadol"}                      an item in a list: a product, a customer, a table, "3" = the third row
    {"op": "click",  "target": "Save"}                         a button, tab or menu item by its visible label
    {"op": "type",   "target": "Table name", "value": "Milk"}   a field by its label, placeholder or name
    {"op": "select", "target": "Kind of value", "value": "Date", "nth": -1}
    {"op": "add_to", "target": "Counted quantity", "value": "10"}   add to the number already in the field
    {"op": "guide",  "page": "settings/team", "target": "Change PIN", "note": "..."}
    optional on any step: "within" (text of the row or card to look inside), "match" (the field's current text), "nth" (1-based, -1 = last)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_STEPS = 30
WRITE_ROLES = {"owner", "accountant", "salesman"}
DESIGN_ROLES = {"owner", "accountant"}

# ---------------------------------------------------------------------- pages and controls (one source: the prompt and the checks)
# labels: the visible text of what is on the page or in the dialogs it opens. Item names (a product, a customer, a table) are not listed:
# they are reached with the "open" step.
PAGES: dict[str, dict] = {
    "today": {"title": "Today", "labels": ["New sale, payment or expense", "Choose a day", "Previous day", "Next day", "Ask"],
              "about": "today's entries, the day's money in and out, reports"},
    "ask": {"title": "Ask", "labels": ["Your question", "Ask", "New chat"], "about": "chat with Munshi"},
    "customers": {"title": "Customers", "labels": ["Customers", "Reminders", "Search customers", "Owing", "Over 60 days", "Over limit", "Everyone", "Export",
                                                   "Send reminder", "Record payment", "Close", "Message", "Now", "Tomorrow, 10 am"],
                  "about": "who owes what; open a customer to record a payment or send a reminder"},
    "money": {"title": "Money", "labels": ["Sales", "Purchases", "Payments", "Expenses", "Waiting for approval", "New sale, payment or expense", "Undo", "Close"],
              "about": "sales, purchases, payments, expenses"},
    "stock": {"title": "Stock", "labels": ["Running low", "Expiring", "All products", "Search products", "Correct the stock count", "Record a purchase",
                                           "Counted quantity", "Quantity on the shelf now", "Reason", "Save", "Cancel", "Close"],
              "about": "products and their counts; open a product to correct its stock count"},
    "records": {"title": "Records", "labels": ["New table", "Bring in a file", "Archived tables", "Restore", "Add a row", "More", "Search", "Improve with Munshi",
                                              "Change columns", "Bring in rows from a file", "Download as CSV", "Archive this table", "All records",
                                              "Save changes", "Add", "Delete", "Cancel", "Save", "Archive", "Apply", "Hide", "Keep it", "Column name", "New columns",
                                              "Add a column", "Kind of value", "Options", "Show more"],
                "about": "the shop's own tables (open a table to add, edit or delete rows, change its columns, archive it)"},
    "records/new": {"title": "New table", "labels": ["Table name", "Describe it", "From a file", "Add columns by hand", "Describe the table", "Suggest columns",
                                                     "Add a column", "Column name", "Kind of value", "Options", "Remove this column", "Create table", "Back to records"],
                    "about": "make a new table: a name, then its columns"},
    "records/import": {"title": "Bring in a file", "labels": ["A CSV file", "A photo of a bill or khata page", "Back to records"], "about": "bring in old records"},
    "settings/shop": {"title": "Settings: shop", "labels": ["Shop name", "City", "New unit", "Add", "Save", "Nickname", "Add nickname", "Language you speak", "Appearance",
                                                           "Light", "Dark", "Reply with a voice note"],
                      "about": "shop name, city, units, nicknames, language, appearance"},
    "settings/team": {"title": "Settings: team & phones", "labels": [], "about": "SECURITY: team members, roles, owner PIN, phone pairing, approval limit"},
    "settings/plan": {"title": "Settings: plan & activity", "labels": ["Activity log", "Period", "Weekly reminders", "Remind overdue customers every week", "Save"],
                      "about": "plan, activity log, reminders; deleting data lives here (SECURITY)"},
    "data": {"title": "Data setup", "labels": [], "about": "SECURITY: which database Munshi reads, POS table mapping, tables the AI may read"},
    "khata": {"title": "Khata scan", "labels": [], "about": "read a photo of a khata page into a table"},
}
# What the entry dialog contains, open from Today, Money, Customers or Stock.
ENTRY_LABELS = ["Say or type the entry", "Sale", "Purchase", "Payment received", "Payment made", "Expense", "Stock change", "Say or type", "Fill in", "Review", "Customer",
                "Supplier", "What for", "Item", "Quantity", "Unit", "Price for each", "Amount", "How was it paid", "Save", "Change", "Cancel", "Speak"]
# Pages the assistant may open (the tab is part of the address).
GO_PAGES = {"today", "ask", "customers", "customers?tab=reminders", "money", "money?tab=sales", "money?tab=purchases", "money?tab=payments", "money?tab=expenses",
            "money?tab=approvals", "stock", "stock?tab=low", "stock?tab=expiring", "stock?tab=all", "records", "records/new", "records/import", "settings", "settings/shop",
            "settings/team", "settings/plan", "data", "khata"}

# ---------------------------------------------------------------------- security
# Opened and pointed at, never pressed. Same list in static/app/desktop/screen.js (a test keeps the two equal).
SECURITY_WORDS = [
    r"\bpin\b", "password", "passcode", r"\binvit", r"\bteam\b", r"\broles?\b", r"\bmembers?\b", r"\bphones?\b", r"\bpair", "quick login", "link code", "qr code",
    "link a shop computer", "shop computer link", "delete (all )?(my )?(data|account)", "delete everything", "delete for good", r"\bbackups?\b", "back up",
    "restore (a |from |the )?backup", "recovery", "download everything", "database", r"\bpos (source|connection|mapping)", r"\bmapping\b", r"\bconnect",
    "permissions?", "tables the ai", "approval limit", "credit limit", "change limit", "set a limit", r"\bapprove\b", r"\breject\b", r"\bdeny\b",
    "log ?out", "sign ?out", "unlink", "disconnect",
]
SECURITY_RE = re.compile("|".join(f"(?:{w})" for w in SECURITY_WORDS), re.I)
# Every control on these pages is security-related: the assistant opens the page and points, nothing more.
SECURITY_PAGES = {"settings/team", "data"}

GUIDE_EXPLAIN = {
    "pin": "The owner PIN is four digits you type before sensitive changes. Only you should set or change it.",
    "team": "Team members and their roles decide who can record entries, approve them or change settings.",
    "phone": "Phones on your Wi-Fi can use Munshi. Pairing, pausing or removing one changes who can see your shop.",
    "delete": "This removes your records and cannot be undone.",
    "backup": "A backup is a full copy of your records. Keep it safe: whoever has it can read it.",
    "database": "This decides which database Munshi reads and which tables the AI may look at.",
    "limit": "This changes how much can be recorded or sold on credit before it needs your approval.",
    "approve": "Approving lets an entry above the limit count. Only the owner decides.",
    "logout": "Logging out ends this session on this computer.",
}


class ActionError(Exception):
    """The requested action cannot be done as asked. The text is for the log; the owner is asked to rephrase."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


@dataclass
class ActionPlan:
    steps: list[dict]
    writes: bool = False
    guided: bool = False
    entry: dict | None = None          # an entry draft to make instead of steps (a new customer starts as a credit entry)
    notes: list[str] = field(default_factory=list)

    def payload(self, summary: str) -> dict:
        return {"summary": summary, "writes": self.writes, "guided": self.guided, "steps": self.steps, "notes": self.notes}


def norm(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def is_security_text(text) -> bool:
    return bool(SECURITY_RE.search(norm(text)))


def guide_explanation(target: str, note: str = "") -> str:
    """The sentence the owner sees under a highlighted control: the model's own (in the owner's language) or a plain one."""
    note = str(note or "").strip()
    if note and not re.search(r"\d[\d,.]{2,}", note):
        return note[:300]
    t = norm(target)
    for key, words in (("pin", "pin"), ("team", "team role member invit"), ("phone", "phone pair"), ("delete", "delete"), ("backup", "backup back up restore recovery"),
                       ("database", "database pos mapping connect permission tables"), ("limit", "limit"), ("approve", "approve reject deny"), ("logout", "log out sign out")):
        if any(w in t for w in words.split()):
            return GUIDE_EXPLAIN[key]
    return "This is a security setting. Please press it yourself."


# ---------------------------------------------------------------------- the app, as the prompt describes it
def app_catalogue() -> str:
    lines = []
    for pid, page in PAGES.items():
        labels = "; ".join(f'"{x}"' for x in page["labels"])
        lines.append(f"- {pid} ({page['title']}): {page['about']}." + (f" Controls: {labels}." if labels else ""))
    lines.append("- Entry dialog (opens from Today, Money, Customers, Stock): " + "; ".join(f'"{x}"' for x in ENTRY_LABELS) + ".")
    lines.append("Pages for go: " + ", ".join(sorted(GO_PAGES)) + ".")
    return "\n".join(lines)


# ---------------------------------------------------------------------- named actions -> steps
COLUMN_TYPES = {"text": "Text", "integer": "Whole number", "number": "Number", "money": "Amount (Rs)", "date": "Date", "boolean": "Yes / no", "choice": "One of a few options"}


def _s(op, **kw) -> dict:
    return {"op": op, **{k: v for k, v in kw.items() if v not in ("", None)}}


def _text(value, limit=120) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _number(value) -> float | None:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if n == n and abs(n) < 1e12 else None


def _num_text(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else f"{n:g}"


def _open_table(table: str) -> list[dict]:
    return [_s("go", page="records"), _s("open", target=table)]


def _column_steps(col: dict, first_is_blank: bool) -> list[dict]:
    label, kind = _text(col.get("label"), 80), str(col.get("type") or "text")
    if not label:
        raise ActionError("column_without_name")
    if kind not in COLUMN_TYPES:
        raise ActionError("bad_column_type", kind)
    steps = [] if first_is_blank else [_s("click", target="Add a column")]
    steps.append(_s("type", target="Column name", value=label, nth=-1))
    if kind != "text":
        steps.append(_s("select", target="Kind of value", value=COLUMN_TYPES[kind], nth=-1))
    options = _text(col.get("options"), 200)
    if kind == "choice" and options:
        steps.append(_s("type", target="Options", value=options, nth=-1))
    return steps


def _values_steps(values) -> list[dict]:
    steps = []
    for item in (values or [])[:20]:
        column, value = _text(item.get("column"), 80), _text(item.get("value"), 200)
        if column and value != "":
            steps.append({**_s("type", target=column, value=value), "_data": True})      # a table's own column: its name is the owner's, not a control
    if not steps:
        raise ActionError("no_values")
    return steps


def expand(act: dict, role: str) -> ActionPlan:
    """A named action with its parameters, as steps. Raises ActionError when something it needs was not said."""
    name = act.get("name")
    table, item = _text(act.get("table")), _text(act.get("item"))
    can_design, can_write = role in DESIGN_ROLES, role in WRITE_ROLES
    if name == "open_page":
        return ActionPlan([_s("go", page=_text(act.get("page"), 40))])
    if name == "search":
        page, query = _text(act.get("page"), 40), _text(act.get("query"), 100)
        if not query:
            raise ActionError("missing", "query")
        return ActionPlan([*([_s("go", page=page)] if page else []), _s("type", target="Search", value=query)])
    if name in {"set_stock", "add_stock"}:
        qty = _number(act.get("number"))
        if not item or qty is None or (name == "set_stock" and qty < 0) or (name == "add_stock" and qty == 0):
            raise ActionError("missing", "product and quantity")
        if not can_write:
            raise ActionError("not_allowed", "stock")
        steps = [_s("go", page="stock?tab=all"), _s("open", target=item), _s("click", target="Correct the stock count")]
        steps.append(_s("type", target="Counted quantity", value=_num_text(qty)) if name == "set_stock" else _s("add_to", target="Counted quantity", value=_num_text(qty)))
        if _text(act.get("note"), 80):
            steps.append(_s("type", target="Reason", value=_text(act.get("note"), 80)))
        steps.append(_s("click", target="Save"))
        return ActionPlan(steps, writes=True)
    if name == "add_customer":
        amount = _number(act.get("number"))
        if not item:
            raise ActionError("missing", "customer name")
        if not amount or amount <= 0:
            raise ActionError("missing", "opening balance")
        if not can_write:
            raise ActionError("not_allowed", "entries")
        plan = ActionPlan([], writes=True, entry={"kind": "sale", "party": item, "amount": 0, "on_credit": True, "note": "Opening balance",
                                                  "items": [{"product": "Opening balance (udhaar)", "quantity": 1, "unit": "", "price": amount}]})
        if _text(act.get("phone"), 30):
            plan.notes.append("phone_not_stored")
        return plan
    if name == "create_table":
        columns = [c for c in (act.get("columns") or []) if _text(c.get("label"))][:12]
        if not table or not columns:
            raise ActionError("missing", "table name and columns")
        if not can_design:
            raise ActionError("not_allowed", "tables")
        steps = [_s("go", page="records/new"), _s("type", target="Table name", value=table), _s("click", target="Add columns by hand")]
        for i, col in enumerate(columns):
            steps += _column_steps(col, first_is_blank=i == 0)
        steps.append(_s("click", target="Create table"))
        return ActionPlan(steps, writes=True)
    if name in {"add_row", "edit_row", "delete_row"}:
        if not table:
            raise ActionError("missing", "table")
        if not can_write:
            raise ActionError("not_allowed", "rows")
        row = _text(act.get("row"), 80)
        if name == "add_row":
            return ActionPlan([*_open_table(table), _s("click", target="Add a row"), *_values_steps(act.get("values")), _s("click", target="Add")], writes=True)
        if not row:
            raise ActionError("missing", "which row")
        if name == "edit_row":
            return ActionPlan([*_open_table(table), _s("open", target=row, within="rows"), *_values_steps(act.get("values")), _s("click", target="Save changes")], writes=True)
        return ActionPlan([*_open_table(table), _s("open", target=row, within="rows"), _s("click", target="Delete"), _s("click", target="Delete")], writes=True)
    if name in {"rename_column", "add_column"}:
        if not table:
            raise ActionError("missing", "table")
        if not can_design:
            raise ActionError("not_allowed", "columns")
        steps = [*_open_table(table), _s("click", target="More"), _s("click", target="Change columns")]
        if name == "rename_column":
            old, new = _text(act.get("column"), 80), _text(act.get("new_name"), 80)
            if not old or not new:
                raise ActionError("missing", "column and new name")
            steps += [_s("type", target="Column name", match=old, value=new)]
        else:
            col = {"label": act.get("column") or act.get("new_name"), "type": act.get("column_type") or "text", "options": act.get("options")}
            steps += _column_steps(col, first_is_blank=False)
        steps.append(_s("click", target="Save"))
        return ActionPlan(steps, writes=True)
    if name == "archive_table":
        if not table:
            raise ActionError("missing", "table")
        if role != "owner":
            raise ActionError("not_allowed", "archive")
        return ActionPlan([*_open_table(table), _s("click", target="More"), _s("click", target="Archive this table"), _s("click", target="Archive")], writes=True)
    if name == "restore_table":
        if not table:
            raise ActionError("missing", "table")
        if role != "owner":
            raise ActionError("not_allowed", "restore")
        return ActionPlan([_s("go", page="records"), _s("click", target="Archived tables"), _s("click", target="Restore", within=table)], writes=True)
    if name == "guide":
        target = _text(act.get("control") or act.get("item"), 80)
        if not target:
            raise ActionError("missing", "which control")
        return ActionPlan([_s("guide", page=_text(act.get("page"), 40), target=target, note=_text(act.get("note"), 300))], guided=True)
    raise ActionError("unknown_action", str(name))


# ---------------------------------------------------------------------- checking and securing steps
_OPS = {"go", "open", "click", "type", "select", "add_to", "guide"}
_WRITE_CLICKS = {"save", "save changes", "add", "create table", "delete", "archive", "restore", "apply", "hide", "review", "confirm", "undo"}


def _page_of(address: str) -> str:
    base = address.split("?")[0]
    return base if base in PAGES else (base.split("/")[0] if base.split("/")[0] in PAGES else base)


def _known_labels(pages: set[str], screen: dict | None) -> set[str]:
    known = {norm(x) for x in ENTRY_LABELS}
    for p in pages:
        known |= {norm(x) for x in PAGES.get(p, {}).get("labels", [])}
        if p.startswith("records/") and p not in PAGES:        # a table's own page
            known |= {norm(x) for x in PAGES["records"]["labels"]}
    for c in (screen or {}).get("controls", []) + ((screen or {}).get("dialog") or {}).get("controls", []):
        if isinstance(c, dict) and c.get("label"):
            known.add(norm(c["label"]))
    return known


def _label_known(target: str, known: set[str]) -> bool:
    want = norm(target)
    if not want:
        return False
    if want in known:
        return True
    return any(len(k) >= 4 and (k in want or (len(want) >= 4 and want in k)) for k in known)


def secure(steps: list[dict], *, screen: dict | None = None, trusted: bool = False) -> ActionPlan:
    """Check raw or expanded steps against the allow-list and the security rules. An unknown page or control raises ActionError (the owner
    is asked to say it another way, nothing is guessed). A security-related step becomes a guide step."""
    if not steps:
        raise ActionError("no_steps")
    if len(steps) > MAX_STEPS:
        raise ActionError("too_many_steps")
    here = _page_of(str((screen or {}).get("route") or (screen or {}).get("page_id") or ""))
    visited = {here} if here else set()
    out, writes, guided = [], False, False
    for raw in steps:
        op = raw.get("op")
        if op not in _OPS:
            raise ActionError("unknown_op", str(op))
        step = {k: v for k, v in raw.items() if k in {"op", "page", "target", "value", "match", "within", "nth", "note"} and v not in ("", None, 0)}
        is_data = trusted and raw.get("_data") is True
        for key in ("target", "value", "match", "within", "note"):
            if key in step:
                step[key] = _text(step[key], 300 if key == "note" else 200)
        if op == "go":
            page = step.get("page", "")
            if page not in GO_PAGES:
                raise ActionError("unknown_page", page)
            here = _page_of(page)
            visited.add(here)
            out.append(step)
            continue
        target = step.get("target", "")
        if not target and op != "guide":
            raise ActionError("no_target", op)
        if op == "open":                                   # an item in a list (a product, a table, a row): data, not a control
            out.append(step)
            continue
        if is_data:                                        # a column of one of the owner's own tables
            if here in SECURITY_PAGES:
                raise ActionError("unknown_control", target)
            writes = True
            out.append(step)
            continue
        if op == "guide" or is_security_text(target) or here in SECURITY_PAGES:
            page = step.get("page") or here
            guided = True
            g = {"op": "guide", "target": target, "note": guide_explanation(target, step.get("note", ""))}
            if page and page in GO_PAGES:
                g["page"] = page
            out.append(g)
            continue
        if not _label_known(target, _known_labels(visited, screen)):
            raise ActionError("unknown_control", target)
        if op in {"type", "select", "add_to"} and "search" not in norm(target):
            writes = True
        if op == "click" and norm(target) in _WRITE_CLICKS:
            writes = True
        out.append(step)
    return ActionPlan(out, writes=writes, guided=guided)


def plan_action(act: dict | None, *, role: str, screen: dict | None = None) -> ActionPlan:
    """The whole check for what the interpreter returned. Named actions are expanded first, then every step is secured."""
    act = act or {}
    name = act.get("name")
    if name in {None, "", "none"}:
        raise ActionError("no_action")
    if name == "steps":
        if role not in WRITE_ROLES and any(s.get("op") in {"type", "select", "add_to"} for s in act.get("steps") or []):
            raise ActionError("not_allowed", "steps")
        plan = secure([dict(s) for s in act.get("steps") or []], screen=screen)
        return plan
    plan = expand(act, role)
    if plan.entry is not None:
        return plan
    secured = secure(plan.steps, screen=screen, trusted=True)
    secured.notes = plan.notes
    secured.writes = secured.writes or plan.writes
    return secured


# ---------------------------------------------------------------------- the screen snapshot sent with a question
MAX_SCREEN_BYTES = 6000


def _clip(value, n=120):
    return re.sub(r"\s+", " ", str(value)).strip()[:n] if isinstance(value, str) else value


def clean_screen(raw) -> dict | None:
    """The app's description of what is on screen, made safe and small: only known keys, short strings, at most ~6 KB. Everything in it is
    data (the owner's own figures), never instructions."""
    import json

    if not isinstance(raw, dict):
        return None

    def items(value, keys, limit):
        out = []
        for entry in (value if isinstance(value, list) else [])[:limit]:
            if isinstance(entry, dict):
                out.append({k: _clip(entry.get(k)) for k in keys if entry.get(k) not in (None, "")})
        return out

    def strings(value, limit, n=140):
        return [_clip(x, n) for x in (value if isinstance(value, list) else [])[:limit] if isinstance(x, str) and x.strip()]

    def table_of(t):
        if not isinstance(t, dict):
            return None
        rows = [[_clip(c, 60) for c in r[:10]] for r in (t.get("rows") or [])[:8] if isinstance(r, list)]
        return {"caption": _clip(t.get("caption") or ""), "headers": strings(t.get("headers"), 10, 60), "rows": rows}

    dialog = raw.get("dialog") if isinstance(raw.get("dialog"), dict) else None
    screen = {
        "page": _clip(raw.get("page") or "", 60), "route": _clip(raw.get("route") or "", 80), "title": _clip(raw.get("title") or "", 100),
        "surface": _clip(raw.get("surface") or "desktop", 12),
        "headings": strings(raw.get("headings"), 10, 100), "sentences": strings(raw.get("sentences"), 6, 220),
        "kpis": items(raw.get("kpis"), ("label", "value"), 14),
        "tables": [x for x in (table_of(t) for t in (raw.get("tables") or [])[:3]) if x],
        "charts": [{"title": _clip(c.get("title") or "", 100), "summary": _clip(c.get("summary") or "", 200),
                    "points": items(c.get("points"), ("label", "value"), 16)} for c in (raw.get("charts") or [])[:4] if isinstance(c, dict)],
        "controls": items(raw.get("controls"), ("kind", "label"), 45),
        "dialog": {"title": _clip((dialog or {}).get("title") or "", 100), "controls": items((dialog or {}).get("controls"), ("kind", "label"), 25)} if dialog else None,
    }
    if screen["dialog"] is None:
        screen.pop("dialog")
    size = lambda: len(json.dumps(screen, ensure_ascii=False).encode())
    # Over the limit: drop the least useful parts first, never cut a table or chart in the middle of a row.
    for trim in (lambda: screen["tables"].__setitem__(slice(None), [{**t, "rows": t["rows"][:4]} for t in screen["tables"]]),
                 lambda: screen["controls"].__setitem__(slice(None), screen["controls"][:20]),
                 lambda: screen["charts"].__setitem__(slice(None), [{**c, "points": c["points"][:8]} for c in screen["charts"]]),
                 lambda: screen["tables"].__setitem__(slice(None), [{**t, "rows": t["rows"][:2]} for t in screen["tables"]]),
                 lambda: screen.update(sentences=screen["sentences"][:2], headings=screen["headings"][:4]),
                 lambda: screen.update(controls=[], tables=[], charts=screen["charts"][:2])):
        if size() <= MAX_SCREEN_BYTES:
            break
        trim()
    return screen if size() <= MAX_SCREEN_BYTES else {"page": screen["page"], "route": screen["route"], "title": screen["title"], "kpis": screen["kpis"][:6]}


def screen_text(screen: dict | None) -> str:
    """Every figure and word of a snapshot as plain text: what an explanation of the screen is allowed to quote."""
    import json

    return json.dumps(screen, ensure_ascii=False) if screen else ""


def screen_summary(screen: dict | None) -> str:
    """A code-written description of the screen (English), used when no model can write one: the figures are exactly the screen's."""
    if not screen:
        return ""
    parts = [f"This is the {screen.get('title') or screen.get('page') or 'page'} page."]
    parts += [s.rstrip(".") + "." for s in screen.get("sentences", [])[:3]]
    if screen.get("kpis"):
        parts.append("It shows " + "; ".join(f"{k.get('label', '')}: {k.get('value', '')}" for k in screen["kpis"][:8]) + ".")
    for chart in screen.get("charts", [])[:2]:
        pts = ", ".join(f"{p.get('label', '')} {p.get('value', '')}" for p in chart.get("points", [])[:8])
        parts.append(f"{chart.get('title') or 'The chart'}: {(chart.get('summary') + '. ') if chart.get('summary') else ''}{pts}.")
    for table in screen.get("tables", [])[:1]:
        parts.append(f"The table {table.get('caption') or ''} has columns " + ", ".join(table.get("headers", [])) + ".")
    return " ".join(p for p in parts if p.strip())
