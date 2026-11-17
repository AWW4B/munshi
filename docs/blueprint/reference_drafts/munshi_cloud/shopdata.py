"""Records Munshi keeps in the cloud: entries the owner dictates, approvals, settings, the owner PIN, reminders,
team invites, stock corrections and imports.

The shop computer's agent is read-only by design (see MUNSHI_IMPLEMENTATION_STATUS.md §5). So entries confirmed in
Munshi are kept here as a journal, with pos_sync = 'pending'. They are not written into NexoPOS. A write channel to the
POS is a separate security decision, listed under "Blocked" in docs/IMPLEMENTATION_REPORT.md.
"""

from __future__ import annotations

import csv
import io
import json
import time
import uuid

from .security import hash_password, verify_password

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, shop_id TEXT, user_id TEXT NOT NULL, kind TEXT NOT NULL, party TEXT,
    lines_json TEXT NOT NULL, total REAL NOT NULL, paid REAL NOT NULL DEFAULT 0, on_credit INTEGER NOT NULL DEFAULT 0, note TEXT,
    status TEXT NOT NULL CHECK (status IN ('draft','confirmed','cancelled','undone','awaiting_approval','rejected')),
    source TEXT NOT NULL, heard TEXT, language TEXT, confidence REAL, request_id TEXT, pos_sync TEXT NOT NULL DEFAULT 'pending',
    created_at REAL NOT NULL, confirmed_at REAL, decided_by TEXT, decided_at REAL);
CREATE INDEX IF NOT EXISTS entries_tenant ON entries(tenant_id, status, created_at);
CREATE TABLE IF NOT EXISTS tenant_settings (tenant_id TEXT PRIMARY KEY, data_json TEXT NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS owner_pins (
    user_id TEXT PRIMARY KEY, pin_hash TEXT NOT NULL, failed INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS credit_limits (
    tenant_id TEXT NOT NULL, customer_key TEXT NOT NULL, customer_name TEXT NOT NULL, credit_limit REAL NOT NULL, set_by TEXT NOT NULL,
    updated_at REAL NOT NULL, PRIMARY KEY (tenant_id, customer_key));
CREATE TABLE IF NOT EXISTS reminders (
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, customer_key TEXT NOT NULL, customer_name TEXT NOT NULL,
    phone TEXT, amount REAL, message TEXT NOT NULL, language TEXT, channel TEXT NOT NULL DEFAULT 'whatsapp',
    status TEXT NOT NULL, send_at REAL NOT NULL, sent_at REAL, provider_id TEXT, error TEXT, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS reminders_due ON reminders(status, send_at);
CREATE TABLE IF NOT EXISTS opt_outs (tenant_id TEXT NOT NULL, phone TEXT NOT NULL, created_at REAL NOT NULL, PRIMARY KEY (tenant_id, phone));
CREATE TABLE IF NOT EXISTS invites (
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, phone TEXT NOT NULL, role TEXT NOT NULL, code_hash TEXT NOT NULL, status TEXT NOT NULL,
    invited_by TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS stock_adjustments (
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, product TEXT NOT NULL, change REAL NOT NULL, reason TEXT,
    pos_sync TEXT NOT NULL DEFAULT 'pending', created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS imports (
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, filename TEXT NOT NULL, kind TEXT, mapping_json TEXT,
    rows_json TEXT NOT NULL, issues_json TEXT, status TEXT NOT NULL, created_at REAL NOT NULL, committed_at REAL);
CREATE TABLE IF NOT EXISTS messages_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT, direction TEXT NOT NULL, phone_ref TEXT, provider TEXT, provider_id TEXT,
    template TEXT, status TEXT NOT NULL, error TEXT, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS messages_log_time ON messages_log(created_at);
"""

DEFAULT_SETTINGS = {
    # Matches the settings screen (static/app/desktop/views/settings.js) field for field.
    "shopName": "", "city": "", "businessType": "retail", "trackExpiry": True, "units": ["carton", "dozen", "box", "piece"],
    "nicknames": [], "approvalLimit": 50_000, "undoMinutes": 10,
    "reminders": {"template": "Assalam o alaikum {name}, aap ki taraf Rs {amount} baqaya hain. Meharbani farma kar ada kar dein. - {shop}",
                  "quietFrom": "21:00", "quietTo": "09:00", "autoWeekly": False, "maxPerWeek": 2},
    "briefing": {"enabled": False, "time": "08:30", "channel": "WhatsApp voice note"},
    "alerts": {"lowStock": True, "creditLimit": True, "overdue": True, "expiry": True},
    "retention": "7days", "replyWithVoice": True, "voiceLanguage": "ur-PK", "answerLanguage": "auto",
}
PIN_LOCK_S = 15 * 60
MAX_PIN_FAILURES = 5
ENTRY_LABELS = {"sale": "Sale", "payment_received": "Payment received", "purchase": "Purchase", "payment_made": "Payment made", "expense": "Expense"}
MONEY_TABS = {"sales": ("sale",), "purchases": ("purchase",), "payments": ("payment_received", "payment_made"), "expenses": ("expense",)}


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def customer_key(name: str, phone: str | None = None) -> str:
    """A stable id for a POS customer until the agent exposes POS ids: normalised name plus phone (finding F10)."""
    base = " ".join((name or "").lower().split())
    return f"{base}|{''.join(ch for ch in (phone or '') if ch.isdigit())[-10:]}"


class ShopData:
    def __init__(self, store):
        self.db = store
        store.extend(SCHEMA)

    # ---------- Settings ----------
    def settings(self, tenant_id: str) -> dict:
        row = self.db._one("SELECT data_json FROM tenant_settings WHERE tenant_id = ?", (tenant_id,))
        return {**DEFAULT_SETTINGS, **(json.loads(row["data_json"]) if row else {})}

    def save_settings(self, tenant_id: str, patch: dict) -> dict:
        def same_kind(value, default) -> bool:
            if isinstance(default, bool) or isinstance(value, bool):
                return isinstance(value, bool) and isinstance(default, bool)
            if isinstance(default, (int, float)):
                return isinstance(value, (int, float)) and value >= 0
            return type(value) is type(default)

        allowed = {k: v for k, v in patch.items() if k in DEFAULT_SETTINGS and same_kind(v, DEFAULT_SETTINGS[k])}
        for key in ("shopName", "city"):
            if isinstance(allowed.get(key), str):
                allowed[key] = allowed[key][:120]
        if allowed.get("answerLanguage") not in (None, "auto", "ur", "en", "pa", "ps"):
            allowed.pop("answerLanguage")
        if allowed.get("retention") not in (None, "none", "7days", "keep"):
            allowed.pop("retention")
        current = self.settings(tenant_id)
        for key, value in list(allowed.items()):
            if isinstance(value, dict):  # nested sections merge, and only their known keys are kept
                allowed[key] = {**current[key], **{k: v for k, v in value.items() if k in DEFAULT_SETTINGS[key]}}
        merged = {**current, **allowed}
        with self.db._tx() as c:
            c.execute("INSERT OR REPLACE INTO tenant_settings VALUES (?,?,?)", (tenant_id, json.dumps(merged, ensure_ascii=False), time.time()))
        return merged

    # ---------- Owner PIN ----------
    def has_pin(self, user_id: str) -> bool:
        return self.db._one("SELECT 1 AS x FROM owner_pins WHERE user_id = ?", (user_id,)) is not None

    def set_pin(self, user_id: str, pin: str) -> None:
        with self.db._tx() as c:
            c.execute("INSERT OR REPLACE INTO owner_pins VALUES (?,?,0,0,?)", (user_id, hash_password(pin), time.time()))

    def check_pin(self, user_id: str, pin: str) -> str:
        """'ok' | 'wrong' | 'locked' | 'unset'."""
        row = self.db._one("SELECT * FROM owner_pins WHERE user_id = ?", (user_id,))
        if row is None:
            return "unset"
        if row["locked_until"] > time.time():
            return "locked"
        if verify_password(str(pin), row["pin_hash"]):
            with self.db._tx() as c:
                c.execute("UPDATE owner_pins SET failed = 0 WHERE user_id = ?", (user_id,))
            return "ok"
        with self.db._tx() as c:
            c.execute("UPDATE owner_pins SET failed = failed + 1, locked_until = CASE WHEN failed + 1 >= ? THEN ? ELSE locked_until END WHERE user_id = ?",
                      (MAX_PIN_FAILURES, time.time() + PIN_LOCK_S, user_id))
        return "wrong"

    # ---------- Entries ----------
    def create_draft(self, *, tenant_id, shop_id, user_id, kind, party, lines, amount=0.0, on_credit=False, note="", source="voice",
                     heard="", language=None, confidence=None, request_id=None) -> dict:
        lines = [l for l in (lines or []) if l.get("product")]
        line_total = sum(float(l.get("quantity") or 0) * float(l.get("price") or 0) for l in lines)
        total = round(line_total or float(amount or 0), 2)
        entry = {"id": _id("ent"), "tenant_id": tenant_id, "shop_id": shop_id, "user_id": user_id, "kind": kind, "party": (party or "")[:120],
                 "lines_json": json.dumps(lines, ensure_ascii=False), "total": total, "paid": 0 if on_credit else total, "on_credit": int(bool(on_credit)),
                 "note": (note or "")[:300], "status": "draft", "source": source, "heard": (heard or "")[:500], "language": language,
                 "confidence": confidence, "request_id": request_id, "created_at": time.time()}
        cols = list(entry)
        with self.db._tx() as c:
            c.execute(f"INSERT INTO entries ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [entry[k] for k in cols])
        return self.entry(tenant_id, entry["id"])

    def entry(self, tenant_id: str, entry_id: str) -> dict | None:
        row = self.db._one("SELECT * FROM entries WHERE id = ? AND tenant_id = ?", (entry_id, tenant_id))
        if row:
            row["lines"] = json.loads(row.pop("lines_json"))
        return row

    def confirm(self, tenant_id: str, entry_id: str, user: dict, approval_limit: float) -> dict | None:
        entry = self.entry(tenant_id, entry_id)
        if entry is None or entry["status"] != "draft":
            return entry
        # Staff below owner record large entries for the owner's approval.
        status = "awaiting_approval" if user["role"] != "owner" and entry["total"] > approval_limit else "confirmed"
        with self.db._tx() as c:
            c.execute("UPDATE entries SET status = ?, confirmed_at = ? WHERE id = ?", (status, time.time(), entry_id))
        return self.entry(tenant_id, entry_id)

    def set_status(self, tenant_id: str, entry_id: str, status: str, by: str | None = None, allowed_from=("draft", "confirmed")) -> dict | None:
        entry = self.entry(tenant_id, entry_id)
        if entry is None or entry["status"] not in allowed_from:
            return None
        with self.db._tx() as c:
            c.execute("UPDATE entries SET status = ?, decided_by = COALESCE(?, decided_by), decided_at = ? WHERE id = ?", (status, by, time.time(), entry_id))
        return self.entry(tenant_id, entry_id)

    def entries(self, tenant_id: str, kinds: tuple[str, ...], limit: int = 100) -> list[dict]:
        rows = self.db._all(
            f"""SELECT e.*, u.username FROM entries e LEFT JOIN users u ON u.id = e.user_id WHERE e.tenant_id = ? AND e.kind IN ({','.join('?' * len(kinds))})
                AND e.status IN ('confirmed','awaiting_approval','undone','rejected') ORDER BY e.created_at DESC LIMIT ?""", (tenant_id, *kinds, limit))
        for r in rows:
            r["lines"] = json.loads(r.pop("lines_json"))
        return rows

    def approvals(self, tenant_id: str) -> list[dict]:
        rows = self.db._all("SELECT e.*, u.username FROM entries e LEFT JOIN users u ON u.id = e.user_id WHERE e.tenant_id = ? AND e.status = 'awaiting_approval' ORDER BY e.created_at",
                            (tenant_id,))
        for r in rows:
            r["lines"] = json.loads(r.pop("lines_json"))
        return rows

    # ---------- Credit limits ----------
    def set_credit_limit(self, tenant_id: str, key: str, name: str, limit: float, by: str) -> None:
        with self.db._tx() as c:
            c.execute("INSERT OR REPLACE INTO credit_limits VALUES (?,?,?,?,?,?)", (tenant_id, key, name, limit, by, time.time()))

    def credit_limits(self, tenant_id: str) -> dict[str, float]:
        return {r["customer_key"]: r["credit_limit"] for r in self.db._all("SELECT customer_key, credit_limit FROM credit_limits WHERE tenant_id = ?", (tenant_id,))}

    # ---------- Reminders ----------
    def add_reminder(self, *, tenant_id, user_id, key, name, phone, amount, message, language, send_at, status) -> dict:
        r = {"id": _id("rem"), "tenant_id": tenant_id, "user_id": user_id, "customer_key": key, "customer_name": name, "phone": phone,
             "amount": amount, "message": message[:1000], "language": language, "status": status, "send_at": send_at, "created_at": time.time()}
        cols = list(r)
        with self.db._tx() as c:
            c.execute(f"INSERT INTO reminders ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [r[k] for k in cols])
        return r

    def reminders(self, tenant_id: str, limit: int = 100) -> list[dict]:
        return self.db._all("SELECT * FROM reminders WHERE tenant_id = ? ORDER BY created_at DESC LIMIT ?", (tenant_id, limit))

    def due_reminders(self, now: float) -> list[dict]:
        return self.db._all("SELECT * FROM reminders WHERE status = 'scheduled' AND send_at <= ? ORDER BY send_at LIMIT 50", (now,))

    def update_reminder(self, reminder_id: str, **fields) -> None:
        with self.db._tx() as c:
            c.execute(f"UPDATE reminders SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?", [*fields.values(), reminder_id])

    def reminder_by_provider_id(self, provider_id: str) -> dict | None:
        return self.db._one("SELECT * FROM reminders WHERE provider_id = ?", (provider_id,))

    def opt_out(self, tenant_id: str | None, phone: str) -> None:
        with self.db._tx() as c:
            if tenant_id:
                c.execute("INSERT OR IGNORE INTO opt_outs VALUES (?,?,?)", (tenant_id, phone, time.time()))
            else:  # an inbound STOP without a known tenant opts the number out everywhere it was messaged from
                for row in c.execute("SELECT DISTINCT tenant_id FROM reminders WHERE phone = ?", (phone,)).fetchall():
                    c.execute("INSERT OR IGNORE INTO opt_outs VALUES (?,?,?)", (row[0], phone, time.time()))

    def opted_out(self, tenant_id: str) -> set[str]:
        return {r["phone"] for r in self.db._all("SELECT phone FROM opt_outs WHERE tenant_id = ?", (tenant_id,))}

    def log_message(self, **fields) -> None:
        fields.setdefault("created_at", time.time())
        cols = list(fields)
        with self.db._tx() as c:
            c.execute(f"INSERT INTO messages_log ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [fields[k] for k in cols])

    # ---------- Team ----------
    def invite(self, tenant_id: str, phone: str, role: str, by: str, code_hash: str) -> dict:
        now = time.time()
        inv = {"id": _id("inv"), "tenant_id": tenant_id, "phone": phone, "role": role, "code_hash": code_hash, "status": "pending",
               "invited_by": by, "created_at": now, "expires_at": now + 7 * 86400}
        cols = list(inv)
        with self.db._tx() as c:
            c.execute(f"INSERT INTO invites ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [inv[k] for k in cols])
        return inv

    def invites(self, tenant_id: str) -> list[dict]:
        return self.db._all("SELECT id, phone, role, status, created_at, expires_at FROM invites WHERE tenant_id = ? ORDER BY created_at DESC", (tenant_id,))

    # ---------- Stock corrections ----------
    def adjust_stock(self, tenant_id: str, user_id: str, product: str, change: float, reason: str) -> dict:
        adj = {"id": _id("adj"), "tenant_id": tenant_id, "user_id": user_id, "product": product[:120], "change": change, "reason": (reason or "")[:200],
               "pos_sync": "pending", "created_at": time.time()}
        cols = list(adj)
        with self.db._tx() as c:
            c.execute(f"INSERT INTO stock_adjustments ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [adj[k] for k in cols])
        return adj

    # ---------- Imports ----------
    def stage_import(self, tenant_id: str, user_id: str, filename: str, content: bytes) -> dict:
        rows, mapping, issues, kind = parse_import(filename, content)
        imp = {"id": _id("imp"), "tenant_id": tenant_id, "user_id": user_id, "filename": filename[:120], "kind": kind,
               "mapping_json": json.dumps(mapping), "rows_json": json.dumps(rows, ensure_ascii=False), "issues_json": json.dumps(issues),
               "status": "staged", "created_at": time.time()}
        cols = list(imp)
        with self.db._tx() as c:
            c.execute(f"INSERT INTO imports ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [imp[k] for k in cols])
        return {"id": imp["id"], "file": filename, "kind": kind, "found": len(rows), "mapping": mapping, "issues": issues, "sample": rows[:5]}

    def commit_import(self, tenant_id: str, import_id: str | None, user_id: str) -> dict | None:
        q = "SELECT * FROM imports WHERE tenant_id = ? AND status = 'staged'" + (" AND id = ?" if import_id else "") + " ORDER BY created_at DESC LIMIT 1"
        imp = self.db._one(q, (tenant_id, import_id) if import_id else (tenant_id,))
        if imp is None:
            return None
        rows = json.loads(imp["rows_json"])
        created = 0
        for row in rows:
            if row.get("amount", 0) <= 0:
                continue
            draft = self.create_draft(tenant_id=tenant_id, shop_id=None, user_id=user_id, kind=row["kind"], party=row.get("party", ""),
                                      lines=[], amount=row["amount"], on_credit=row["kind"] == "sale" and row.get("on_credit", False),
                                      note=row.get("detail", ""), source="import")
            with self.db._tx() as c:
                c.execute("UPDATE entries SET status = 'confirmed', confirmed_at = ? WHERE id = ?", (time.time(), draft["id"]))
            created += 1
        with self.db._tx() as c:
            c.execute("UPDATE imports SET status = 'committed', committed_at = ? WHERE id = ?", (time.time(), imp["id"]))
        return {"id": imp["id"], "created": created}

    # ---------- Export and deletion ----------
    def export(self, tenant_id: str) -> dict:
        tables = {"entries": "SELECT * FROM entries WHERE tenant_id = ?", "reminders": "SELECT * FROM reminders WHERE tenant_id = ?",
                  "credit_limits": "SELECT * FROM credit_limits WHERE tenant_id = ?", "stock_adjustments": "SELECT * FROM stock_adjustments WHERE tenant_id = ?",
                  "settings": "SELECT * FROM tenant_settings WHERE tenant_id = ?"}
        return {name: self.db._all(sql, (tenant_id,)) for name, sql in tables.items()}

    def delete_tenant_data(self, tenant_id: str) -> None:
        with self.db._tx() as c:
            for table in ("entries", "reminders", "credit_limits", "stock_adjustments", "imports", "invites", "tenant_settings", "opt_outs"):
                c.execute(f"DELETE FROM {table} WHERE tenant_id = ?", (tenant_id,))


_HEADERS = {
    "date": {"date", "tarikh", "تاریخ", "day"},
    "party": {"party", "customer", "name", "naam", "نام", "supplier", "gahak", "گاہک"},
    "detail": {"detail", "details", "description", "item", "items", "note", "tafseel", "تفصیل"},
    "amount": {"amount", "total", "rakam", "رقم", "value", "price", "rs"},
    "kind": {"type", "kind", "qisam", "قسم"},
    "debit": {"debit", "udhaar", "udhar", "ادھار", "baqi"},
    "credit": {"credit", "received", "wasool", "jama", "جمع"},
}
_KIND_WORDS = {"sale": {"sale", "sold", "bikri", "بکری"}, "payment_received": {"payment", "received", "wasool", "jama", "وصول"},
               "purchase": {"purchase", "bought", "khareed", "خرید"}, "expense": {"expense", "kharcha", "خرچہ"}}
MAX_IMPORT_ROWS = 5_000


def parse_import(filename: str, content: bytes) -> tuple[list[dict], dict, list[str], str]:
    """Read a CSV ledger (Excel 'Save as CSV'), map its columns by header name in English or Urdu, and flag problems."""
    if not filename.lower().endswith((".csv", ".txt")):
        return [], {}, ["Only CSV files can be read here. In Excel use File > Save As > CSV, then upload again."], "unknown"
    text = content.decode("utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    header = [h.strip().lower() for h in next(reader, [])]
    mapping = {}
    for i, h in enumerate(header):
        for field, names in _HEADERS.items():
            if h in names and field not in mapping:
                mapping[field] = i
    issues = []
    if "amount" not in mapping and not ({"debit", "credit"} & set(mapping)):
        issues.append("No amount column found. Name it 'Amount' (or Debit/Credit).")
        return [], {k: header[v] for k, v in mapping.items()}, issues, "unknown"
    rows = []
    for n, raw in enumerate(reader, start=2):
        if n - 1 > MAX_IMPORT_ROWS:
            issues.append(f"Only the first {MAX_IMPORT_ROWS} rows were read.")
            break
        if not any(cell.strip() for cell in raw):
            continue
        get = lambda f: raw[mapping[f]].strip() if f in mapping and mapping[f] < len(raw) else ""  # noqa: E731
        def num(s):
            s = s.replace(",", "").replace("Rs", "").replace("rs", "").strip()
            try:
                return round(float(s), 2) if s else 0.0
            except ValueError:
                return None
        debit, credit, amount = num(get("debit")), num(get("credit")), num(get("amount"))
        if None in (debit, credit, amount):
            issues.append(f"Row {n}: an amount is not a number.")
            continue
        kind_text = get("kind").lower()
        kind = next((k for k, words in _KIND_WORDS.items() if kind_text in words), None)
        if debit or credit:
            kind, amount = ("sale", debit) if debit else ("payment_received", credit)
        rows.append({"row": n, "date": get("date"), "party": get("party"), "detail": get("detail"), "amount": amount or 0.0,
                     "kind": kind or "sale", "on_credit": bool(debit)})
    if not rows and not issues:
        issues.append("The file has a header but no rows.")
    kinds = {r["kind"] for r in rows}
    return rows, {k: header[v] for k, v in mapping.items()}, issues, ("ledger" if len(kinds) > 1 else next(iter(kinds), "unknown"))
