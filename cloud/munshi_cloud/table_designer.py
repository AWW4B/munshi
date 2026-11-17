"""Designing a table with Munshi (docs/RECORDS.md, "Designing with Munshi").

An owner who cannot design a table describes what they keep track of; Munshi asks a few short questions, one at a time, then proposes a
table: a name and columns with types. The owner edits the proposal before anything is created, and nothing is final: columns can be
added, renamed or hidden later without losing what was entered. Munshi says so plainly, because a first table usually needs a few weeks
of use before it fits the shop.

Two ways to the same result:
  * with a configured AI model: a short interview in the owner's language (English, Urdu or Roman Urdu);
  * without one (or if the model fails): a guided interview over ready-made shop tables, and a table built from the things the owner lists.
Either way the proposal is checked here (types, names, choices, limits) before the app shows it, and created only when the owner presses Create.
"""

from __future__ import annotations

import json
import re

TYPES = ("text", "integer", "number", "money", "date", "boolean", "choice")
MAX_COLUMNS, MAX_LABEL = 40, 80
ADVICE = ("This is a starting point. Use it for a few weeks: you can add, rename or hide columns at any time, and nothing you have "
          "entered is lost. When something is missing, press \"Improve with Munshi\".")

DESIGN_SCHEMA = {
    "type": "object",
    "properties": {
        "say": {"type": "string"},
        "question": {"type": "string"},
        "suggestions": {"type": "array", "items": {"type": "string"}},
        "proposal_json": {"type": "string"},
        "changes_json": {"type": "string"},
    },
    "required": ["say", "question", "suggestions", "proposal_json", "changes_json"],
    "additionalProperties": False,
}

SYSTEM = """You help a small shop owner in Pakistan design ONE table to keep a record in the Munshi app. They may not know what a table is.
Speak the owner's language (English, Urdu script or Roman Urdu, whichever they use), in short, plain sentences. No jargon: say "column" only
as "the things you write for each entry".

Interview: ask ONE short question at a time (say it in "question", with 2-5 likely short answers in "suggestions"). Find out what they keep
track of, what they write for each entry, and whether something has fixed options (for example paid / not paid). Stop asking after at most
4 questions, or sooner when you know enough, and propose.

To propose a NEW table, put JSON in "proposal_json":
{"label": "...", "description": "one sentence", "columns": [{"label": "...", "type": "text|integer|number|money|date|boolean|choice",
 "required": true|false, "choices": ["...", "..."], "unit": "", "why": "a few words"}]}
Rules: 2 to 12 columns, names short and in the owner's words, "money" for rupee amounts, "integer" for counts, "date" for dates,
"boolean" for yes/no, "choice" only with 2-10 fixed options (else text). Mark only 1-2 columns required. Never add id or created-at columns
(the app keeps those). Do not repeat an existing table's name.

When CURRENT TABLE is given, the owner wants to change it: ask what is missing or wrong, then put JSON in "changes_json":
{"add_columns": [ {column as above} ], "rename_columns": [{"column_id": "...", "label": "new name"}]}
Never remove columns (the app hides them instead, which the owner does themselves).

When you propose or change, "question" is "" and "say" tells them, in one or two sentences, that this is a first version they can adjust
over the next few weeks. Leave proposal_json and changes_json as "" while still asking. Use only the information the owner gave or
ordinary shop practice."""

# ------------------------------------------------------------------ ready-made tables for the guided interview
TEMPLATES = [
    {"key": "credit", "words": ("udhaar", "udhar", "udhaar", "khata", "credit", "owe", "qarz", "baqaya", "ادھار", "کھاتہ"),
     "label": "Udhaar book", "description": "Who took goods on credit, how much, and when they paid.",
     "columns": [("Customer", "text", True), ("Phone", "text", False), ("Date", "date", True), ("Amount", "money", True),
                 ("Paid back", "money", False), ("Status", "choice", False, ["Not paid", "Part paid", "Paid"]), ("Note", "text", False)]},
    {"key": "medicine", "words": ("medicine", "dawai", "dawa", "expiry", "batch", "pharmacy", "tablet", "دوائی", "دوا"),
     "label": "Medicines and expiry", "description": "Medicines in stock with their batch and expiry date.",
     "columns": [("Medicine", "text", True), ("Company", "text", False), ("Batch", "text", False), ("Expiry date", "date", True),
                 ("Quantity", "integer", False), ("Rack", "text", False)]},
    {"key": "suppliers", "words": ("supplier", "wholesaler", "distributor", "company", "purchase", "maal", "سپلائر"),
     "label": "Suppliers", "description": "The people you buy from and how to reach them.",
     "columns": [("Supplier", "text", True), ("Phone", "text", False), ("What they supply", "text", False), ("Pays on", "choice", False, ["Cash", "Credit", "Cheque"]),
                 ("Balance", "money", False)]},
    {"key": "expenses", "words": ("expense", "kharcha", "kharch", "bill", "rent", "bijli", "kiraya", "خرچہ", "خرچ"),
     "label": "Shop expenses", "description": "Money spent on running the shop.",
     "columns": [("Date", "date", True), ("What for", "choice", True, ["Rent", "Electricity", "Salaries", "Transport", "Repairs", "Other"]),
                 ("Amount", "money", True), ("Paid by", "text", False), ("Note", "text", False)]},
    {"key": "staff", "words": ("staff", "salary", "tankhwa", "tankhwah", "attendance", "employee", "worker", "naukar", "تنخواہ", "ملازم"),
     "label": "Staff and pay", "description": "Who worked, when, and what they were paid.",
     "columns": [("Name", "text", True), ("Date", "date", True), ("Present", "boolean", False), ("Advance", "money", False), ("Salary paid", "money", False)]},
    {"key": "orders", "words": ("order", "booking", "repair", "delivery", "customer order", "silai", "tailor", "آرڈر"),
     "label": "Customer orders", "description": "Orders and repairs customers left with you, and their progress.",
     "columns": [("Customer", "text", True), ("Phone", "text", False), ("Item", "text", True), ("Received on", "date", False), ("Ready by", "date", False),
                 ("Price", "money", False), ("Advance", "money", False), ("Status", "choice", False, ["Received", "In progress", "Ready", "Delivered"])]},
]
OTHER = "Something else"


def _template_proposal(t: dict) -> dict:
    cols = []
    for spec in t["columns"]:
        col = {"label": spec[0], "type": spec[1], "required": spec[2], "choices": spec[3] if len(spec) > 3 else [], "unit": ""}
        cols.append(col)
    return {"label": t["label"], "description": t["description"], "columns": cols}


_TYPE_HINTS = [
    ("date", ("date", "tareekh", "tarikh", "din", "day", "expiry", "due", "when", "تاریخ")),
    ("money", ("amount", "price", "rate", "rs", "rupees", "raqam", "qeemat", "keemat", "paisa", "paise", "cost", "balance", "salary", "advance", "paid", "fee", "رقم", "قیمت")),
    ("integer", ("qty", "quantity", "tadaad", "count", "pieces", "number of", "units", "packs", "تعداد")),
    ("boolean", ("yes/no", "done?", "present", "paid?", "received?")),
]


def guess_type(label: str, samples: list[str] | None = None) -> str:
    lowered = label.lower()
    samples = [s.strip() for s in (samples or []) if s and s.strip()]
    if samples:
        if all(re.fullmatch(r"\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}", s) for s in samples):
            return "date"
        if all(s.lower() in {"yes", "no", "y", "n", "true", "false", "haan", "nahi", "1", "0"} for s in samples) and len({s.lower() for s in samples}) <= 2 and not all(s in {"1", "0"} for s in samples):
            return "boolean"
        numeric = [s.replace(",", "").replace("Rs", "").replace("rs", "").strip() for s in samples]
        if all(re.fullmatch(r"-?\d+", n) for n in numeric):
            return "money" if any(w in lowered for w in _TYPE_HINTS[1][1]) else "integer"
        if all(re.fullmatch(r"-?\d+(\.\d+)?", n) for n in numeric):
            return "money" if any(w in lowered for w in _TYPE_HINTS[1][1]) or "rs" in " ".join(samples).lower() else "number"
        distinct = {s.lower() for s in samples}
        if 2 <= len(distinct) <= 6 and len(samples) >= 8 and all(len(s) <= 20 for s in samples):
            return "choice"
        return "text"
    for kind, words in _TYPE_HINTS:
        if any(w in lowered for w in words):
            return kind
    return "text"


def _clean_label(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip(" .,:;-")[:MAX_LABEL]


def from_list(things: str, name: str = "My records") -> dict:
    """'customer, phone, amount, date' -> a table with guessed types."""
    parts = [_clean_label(p) for p in re.split(r"[,\n،;]|\band\b|\baur\b", things) if _clean_label(p)]
    seen, cols = set(), []
    for p in parts:
        if p.lower() in seen:
            continue
        seen.add(p.lower())
        cols.append({"label": p[:1].upper() + p[1:], "type": guess_type(p), "required": not cols, "choices": [], "unit": ""})
    return {"label": _clean_label(name) or "My records", "description": "", "columns": cols[:MAX_COLUMNS]}


def from_csv(headings: list[str], rows: list[list[str]], filename: str = "") -> dict:
    cols, seen = [], set()
    for i, h in enumerate(headings):
        label = _clean_label(h) or f"Column {i + 1}"
        while label.lower() in seen:
            label = f"{label} {i + 1}"
        seen.add(label.lower())
        samples = [r[i] for r in rows if i < len(r)]
        kind = guess_type(label, samples)
        col = {"label": label, "type": kind, "required": False, "choices": [], "unit": "", "source": h}
        if kind == "choice":
            col["choices"] = sorted({s.strip() for s in samples if s.strip()})[:10]
            if len(col["choices"]) < 2:
                col["type"], col["choices"] = "text", []
        cols.append(col)
    name = re.sub(r"\.(csv|txt)$", "", filename or "", flags=re.I).replace("_", " ").replace("-", " ").strip() or "Imported records"
    return {"label": _clean_label(name[:1].upper() + name[1:]), "description": f"Imported from {filename}" if filename else "", "columns": cols[:MAX_COLUMNS]}


def check_proposal(proposal: dict, existing: list[str]) -> dict:
    """Make a proposal safe to show: known types, unique short names, valid choices, within limits, no clash with an existing table."""
    if not isinstance(proposal, dict):
        raise ValueError("no proposal")
    label = _clean_label(proposal.get("label", "")) or "My records"
    taken = {e.lower() for e in existing}
    base, n = label, 2
    while label.lower() in taken:
        label, n = f"{base} {n}", n + 1
    cols, seen = [], set()
    for c in proposal.get("columns") or []:
        if not isinstance(c, dict):
            continue
        name = _clean_label(c.get("label", ""))
        if not name or name.lower() in seen or name.lower() in {"id", "_id", "created", "created at"}:
            continue
        seen.add(name.lower())
        kind = c.get("type") if c.get("type") in TYPES else "text"
        choices = [_clean_label(x) for x in (c.get("choices") or []) if _clean_label(x)][:30] if kind == "choice" else []
        if kind == "choice" and len(set(choices)) < 2:
            kind, choices = "text", []
        out = {"label": name, "type": kind, "required": bool(c.get("required")), "choices": list(dict.fromkeys(choices)), "unit": _clean_label(c.get("unit") or "")[:20]}
        if c.get("why"):
            out["why"] = str(c["why"])[:120]
        cols.append(out)
    if not cols:
        raise ValueError("no columns")
    return {"label": label, "description": str(proposal.get("description") or "")[:500], "columns": cols[:MAX_COLUMNS]}


def check_changes(changes: dict, current: dict) -> dict:
    taken = {c["label"].lower() for c in current["columns"]}
    ids = {c["id"] for c in current["columns"]}
    add = []
    for c in (changes.get("add_columns") or [])[:10]:
        try:
            checked = check_proposal({"label": "x", "columns": [c]}, [])["columns"][0]
        except ValueError:
            continue
        if checked["label"].lower() in taken:
            continue
        taken.add(checked["label"].lower())
        checked["required"] = False          # a table with rows cannot gain a required column
        add.append(checked)
    rename = [{"column_id": r["column_id"], "label": _clean_label(r.get("label", ""))} for r in (changes.get("rename_columns") or [])
              if isinstance(r, dict) and r.get("column_id") in ids and _clean_label(r.get("label", ""))]
    return {"add_columns": add, "rename_columns": rename}


# ------------------------------------------------------------------ the interview
def _answers(conversation: list[dict]) -> list[str]:
    return [str(m.get("text", ""))[:600] for m in conversation if m.get("role") == "owner" and str(m.get("text", "")).strip()]


def guided(conversation: list[dict], current: dict | None, existing: list[str]) -> dict:
    """The interview without an AI model."""
    answers = _answers(conversation)
    if current is not None:
        if not answers:
            return {"say": "", "question": f"What is missing from \"{current['label']}\"? List the things you also want to write for each entry, separated by commas.",
                    "suggestions": [], "source": "guided"}
        extra = from_list(answers[-1])["columns"]
        changes = check_changes({"add_columns": extra}, current)
        if not changes["add_columns"]:
            return {"say": "Those are already in the table.", "question": "What else do you want to write for each entry?", "suggestions": [], "source": "guided"}
        return {"say": "Here are the columns I would add. Check them, then press Apply.", "question": "", "suggestions": [], "changes": changes, "advice": ADVICE, "source": "guided"}
    if not answers:
        return {"say": "Let's make a table for something you keep track of.", "question": "What do you want to keep a record of?",
                "suggestions": [t["label"] for t in TEMPLATES] + [OTHER], "source": "guided"}
    first = answers[0].lower()
    template = next((t for t in TEMPLATES if first == t["label"].lower() or any(w in first for w in t["words"])), None)
    if template is not None:
        proposal = check_proposal(_template_proposal(template), existing)
        if len(answers) > 1 and answers[-1].lower() not in {"no", "nothing", "nahi", "bas", "that's all"}:
            more = check_changes({"add_columns": from_list(answers[-1])["columns"]}, {"columns": [{"id": "", "label": c["label"]} for c in proposal["columns"]]})
            proposal["columns"] += more["add_columns"]
            return {"say": "Here is your table. Change anything below before you create it.", "question": "", "suggestions": [], "proposal": proposal, "advice": ADVICE, "source": "guided"}
        if len(answers) == 1:
            listed = ", ".join(c["label"] for c in proposal["columns"])
            return {"say": f"A table like this usually has: {listed}.", "question": "Anything else you write down each time? List it, or say No.",
                    "suggestions": ["No"], "source": "guided", "draft": proposal}
        return {"say": "Here is your table. Change anything below before you create it.", "question": "", "suggestions": [], "proposal": proposal, "advice": ADVICE, "source": "guided"}
    # Something else: its name (unless the first answer already was one), then what is written for each entry.
    named = answers[1:] if answers[0].strip().lower() == OTHER.lower() else answers
    if not named:
        return {"say": "", "question": "What should this record be called? For example: Gas cylinders, Rentals, Committee.", "suggestions": [], "source": "guided"}
    if len(named) == 1:
        return {"say": "", "question": "What do you write down each time? Separate them with commas, for example: customer, phone, date, amount.",
                "suggestions": [], "source": "guided"}
    proposal = check_proposal(from_list(named[-1], named[0][:1].upper() + named[0][1:]), existing)
    return {"say": "Here is your table. I guessed what kind of value each column holds; change anything below before you create it.",
            "question": "", "suggestions": [], "proposal": proposal, "advice": ADVICE, "source": "guided"}


async def design(llm, conversation: list[dict], *, current: dict | None, existing: list[str], types: list[str]) -> dict:
    """One turn of the interview. Uses the AI model when one is configured and answers sensibly; otherwise the guided interview."""
    if llm is not None and getattr(llm, "enabled", False):
        try:
            return await _with_model(llm, conversation, current, existing)
        except Exception:  # noqa: BLE001 - any model problem: the guided interview still works
            pass
    return guided(conversation, current, existing)


async def _with_model(llm, conversation, current, existing) -> dict:
    context = f"EXISTING TABLES: {', '.join(existing) or 'none'}"
    if current is not None:
        context += "\nCURRENT TABLE: " + json.dumps({"label": current["label"], "columns": [{"column_id": c["id"], "label": c["label"], "type": c["type"]} for c in current["columns"]]}, ensure_ascii=False)
    messages = [{"role": "user", "content": context}]
    for m in conversation:
        role = "assistant" if m.get("role") == "munshi" else "user"
        text = str(m.get("text", ""))[:600]
        if text.strip():
            messages.append({"role": role, "content": text})
    if len(messages) == 1:
        messages.append({"role": "user", "content": "I want to change this table." if current else "I want to keep a record of something."})
    asked = sum(1 for m in conversation if m.get("role") == "munshi")
    if asked >= 4:
        messages.append({"role": "user", "content": "(Propose now; do not ask more questions.)"})
    result = await llm.for_component("table_designer").complete(messages, system=SYSTEM, json_schema=DESIGN_SCHEMA, schema_name="table_design", max_tokens=1200, temperature=0.3)
    data = result.json()
    out = {"say": str(data.get("say", ""))[:600], "question": str(data.get("question", ""))[:300],
           "suggestions": [str(s)[:60] for s in (data.get("suggestions") or [])][:5], "source": "ai"}
    if current is not None and data.get("changes_json"):
        out["changes"] = check_changes(json.loads(data["changes_json"]), current)
        out.update(question="", advice=ADVICE)
    elif current is None and data.get("proposal_json"):
        out["proposal"] = check_proposal(json.loads(data["proposal_json"]), existing)
        out.update(question="", advice=ADVICE)
    elif not out["question"]:
        raise ValueError("the model neither asked nor proposed")
    return out
