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
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, shop_id TEXT, user_id TEXT NOT NULL, customer_key TEXT NOT NULL, customer_name TEXT NOT NULL,
    phone TEXT, amount REAL, message TEXT NOT NULL, language TEXT, channel TEXT NOT NULL DEFAULT 'whatsapp',
    status TEXT NOT NULL, send_at REAL NOT NULL, sent_at REAL, provider_id TEXT, error TEXT, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS reminders_due ON reminders(status, send_at);
CREATE TABLE IF NOT EXISTS job_state (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS opt_outs (tenant_id TEXT NOT NULL, phone TEXT NOT NULL, created_at REAL NOT NULL, PRIMARY KEY (tenant_id, phone));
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
    """A stable id for a POS customer until the agent exposes POS ids: the name as the POS spells it (whitespace collapsed, case kept,
    because the ledger query matches it exactly) plus the last ten digits of the phone (finding F10)."""
    base = " ".join((name or "").split())
    return f"{base}|{''.join(ch for ch in (phone or '') if ch.isdigit())[-10:]}"


# Team invitations belong to the account, not to the shop's books, so the shared cloud server keeps them while the
# shop-data tables above exist only on a shop computer (hub mode).
ACCOUNT_SCHEMA = """
CREATE TABLE IF NOT EXISTS invites (
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, phone TEXT NOT NULL, role TEXT NOT NULL, code_hash TEXT NOT NULL, status TEXT NOT NULL,
    invited_by TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL);
"""


class ShopData:
    def __init__(self, store, role: str = "hub"):
        self.db = store
        self.role = role
        store.extend(ACCOUNT_SCHEMA)
        if role != "cloud":          # the shop's books never exist in the shared cloud database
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
                     heard="", language=None, confidence=None, request_id=None, created_at=None) -> dict:
        lines = [l for l in (lines or []) if l.get("product")]
        line_total = sum(float(l.get("quantity") or 0) * float(l.get("price") or 0) for l in lines)
        total = round(line_total or float(amount or 0), 2)
        entry = {"id": _id("ent"), "tenant_id": tenant_id, "shop_id": shop_id, "user_id": user_id, "kind": kind, "party": (party or "")[:120],
                 "lines_json": json.dumps(lines, ensure_ascii=False), "total": total, "paid": 0 if on_credit else total, "on_credit": int(bool(on_credit)),
                 "note": (note or "")[:300], "status": "draft", "source": source, "heard": (heard or "")[:500], "language": language,
                 "confidence": confidence, "request_id": request_id, "created_at": created_at or time.time()}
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
        with self.db._tx() as c:      # only a draft moves: two devices confirming the same entry at once save it once
            c.execute("UPDATE entries SET status = ?, confirmed_at = ? WHERE id = ? AND status = 'draft'", (status, time.time(), entry_id))
        return self.entry(tenant_id, entry_id)

    def set_status(self, tenant_id: str, entry_id: str, status: str, by: str | None = None, allowed_from=("draft", "confirmed")) -> dict | None:
        entry = self.entry(tenant_id, entry_id)
        if entry is None or entry["status"] not in allowed_from:
            return None
        with self.db._tx() as c:      # the status is checked again inside the write, so a concurrent decision cannot be overwritten
            changed = c.execute("UPDATE entries SET status = ?, decided_by = COALESCE(?, decided_by), decided_at = ? WHERE id = ? AND status IN (%s)" % ",".join("?" * len(allowed_from)),
                                (status, by, time.time(), entry_id, *allowed_from)).rowcount
        return self.entry(tenant_id, entry_id) if changed else None

    def entries(self, tenant_id: str, kinds: tuple[str, ...], limit: int = 100) -> list[dict]:
        rows = self.db._all(
            f"""SELECT e.*, u.username FROM entries e LEFT JOIN users u ON u.id = e.user_id WHERE e.tenant_id = ? AND e.kind IN ({','.join('?' * len(kinds))})
                AND e.status IN ('confirmed','awaiting_approval','undone','rejected') ORDER BY e.created_at DESC LIMIT ?""", (tenant_id, *kinds, limit))
        for r in rows:
            r["lines"] = json.loads(r.pop("lines_json"))
        return rows

    def entries_for_party(self, tenant_id: str, party: str) -> list[dict]:
        """Confirmed sales and payments recorded in Munshi for one customer (shown in their ledger)."""
        wanted = " ".join(party.split()).lower()        # spacing and case are matched the way the customer list groups names
        rows = [r for r in self.db._all("SELECT * FROM entries WHERE tenant_id = ? AND status = 'confirmed' AND kind IN ('sale','payment_received') "
                                        "AND party IS NOT NULL ORDER BY created_at", (tenant_id,)) if " ".join(r["party"].split()).lower() == wanted]
        for r in rows:
            r["lines"] = json.loads(r.pop("lines_json"))
        return rows

    def party_entries(self, tenant_id: str) -> list[dict]:
        """Every confirmed sale and payment received that names a customer: the source for customers when there is no POS."""
        return self.db._all("SELECT id, kind, party, total, paid, created_at, confirmed_at FROM entries WHERE tenant_id = ? AND status = 'confirmed' "
                            "AND kind IN ('sale','payment_received') AND party IS NOT NULL AND trim(party) != '' ORDER BY created_at", (tenant_id,))

    def entries_between(self, tenant_id: str, start: float, end: float) -> list[dict]:
        """Confirmed entries of every kind confirmed in [start, end)."""
        return self.db._all("SELECT id, user_id, kind, party, total, paid, note, created_at, confirmed_at FROM entries WHERE tenant_id = ? AND status = 'confirmed' "
                            "AND COALESCE(confirmed_at, created_at) >= ? AND COALESCE(confirmed_at, created_at) < ? ORDER BY COALESCE(confirmed_at, created_at)",
                            (tenant_id, start, end))

    def pending_adjustments(self, tenant_id: str) -> dict[str, float]:
        rows = self.db._all("SELECT product, SUM(change) AS n FROM stock_adjustments WHERE tenant_id = ? AND pos_sync = 'pending' GROUP BY product", (tenant_id,))
        return {r["product"]: r["n"] for r in rows}

    def undo(self, tenant_id: str, entry_id: str, window_s: float) -> str:
        """'ok' | 'missing' | 'state' (not confirmed) | 'late' (outside the undo window)."""
        entry = self.entry(tenant_id, entry_id)
        if entry is None:
            return "missing"
        if entry["status"] != "confirmed":
            return "state"
        if time.time() - (entry["confirmed_at"] or 0) > window_s:
            return "late"
        with self.db._tx() as c:
            changed = c.execute("UPDATE entries SET status = 'undone', decided_at = ? WHERE id = ? AND status = 'confirmed'", (time.time(), entry_id)).rowcount
        return "ok" if changed else "state"

    def owner_id(self, tenant_id: str) -> str | None:
        row = self.db._one("SELECT id FROM users WHERE tenant_id = ? AND role = 'owner' AND active = 1 ORDER BY created_at LIMIT 1", (tenant_id,))
        return row["id"] if row else None

    def setup_flags(self, tenant_id: str) -> dict:
        users = self.db._one("SELECT COUNT(*) AS n FROM users WHERE tenant_id = ? AND active = 1", (tenant_id,))["n"]
        invites = self.db._one("SELECT COUNT(*) AS n FROM invites WHERE tenant_id = ? AND status = 'pending'", (tenant_id,))["n"]
        imports = self.db._one("SELECT COUNT(*) AS n FROM imports WHERE tenant_id = ? AND status = 'committed'", (tenant_id,))["n"]
        return {"team": users > 1 or invites > 0, "import": imports > 0}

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
    def add_reminder(self, *, tenant_id, user_id, key, name, phone, amount, message, language, send_at, status, shop_id=None) -> dict:
        r = {"id": _id("rem"), "tenant_id": tenant_id, "shop_id": shop_id, "user_id": user_id, "customer_key": key, "customer_name": name, "phone": phone,
             "amount": amount, "message": message[:1000], "language": language, "status": status, "send_at": send_at, "created_at": time.time()}
        cols = list(r)
        with self.db._tx() as c:
            c.execute(f"INSERT INTO reminders ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [r[k] for k in cols])
        return r

    def reminders(self, tenant_id: str, limit: int = 100) -> list[dict]:
        return self.db._all("SELECT * FROM reminders WHERE tenant_id = ? ORDER BY created_at DESC LIMIT ?", (tenant_id, limit))

    def due_reminders(self, now: float, include_waiting: bool = False) -> list[dict]:
        statuses = "('scheduled','waiting_setup')" if include_waiting else "('scheduled')"
        return self.db._all(f"SELECT * FROM reminders WHERE status IN {statuses} AND send_at <= ? ORDER BY send_at LIMIT 50", (now,))

    def expire_waiting(self, older_than: float) -> int:
        """Reminders queued while WhatsApp was not set up are not blasted out weeks later: they expire."""
        with self.db._tx() as c:
            return c.execute("UPDATE reminders SET status = 'failed', error = 'WhatsApp was not set up in time' WHERE status = 'waiting_setup' AND created_at < ?", (older_than,)).rowcount

    def reminders_since(self, tenant_id: str, customer_key: str, since: float) -> int:
        row = self.db._one("SELECT COUNT(*) AS n FROM reminders WHERE tenant_id = ? AND customer_key = ? AND created_at >= ? "
                           "AND status IN ('scheduled','sent','delivered','read','waiting_setup')", (tenant_id, customer_key, since))
        return row["n"]

    def reminder_stats(self, since: float) -> dict:
        rows = self.db._all("SELECT status, COUNT(*) AS n FROM reminders WHERE created_at >= ? GROUP BY status", (since,))
        return {r["status"]: r["n"] for r in rows}

    def reminder_failures(self, since: float, limit: int = 20) -> list[dict]:
        return self.db._all("SELECT r.created_at, r.error, COALESCE(s.name, t.name) AS shop FROM reminders r JOIN tenants t ON t.id = r.tenant_id "
                            "LEFT JOIN shops s ON s.id = r.shop_id WHERE r.status = 'failed' AND r.created_at >= ? ORDER BY r.created_at DESC LIMIT ?", (since, limit))

    def sent_by_template(self, since: float) -> int:
        return self.db._one("SELECT COUNT(*) AS n FROM reminders WHERE created_at >= ? AND status IN ('sent','delivered','read')", (since,))["n"]

    def get_state(self, key: str) -> str | None:
        row = self.db._one("SELECT value FROM job_state WHERE key = ?", (key,))
        return row["value"] if row else None

    def set_state(self, key: str, value: str) -> None:
        with self.db._tx() as c:
            c.execute("INSERT OR REPLACE INTO job_state VALUES (?,?,?)", (key, value, time.time()))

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

    def supersede_invites(self, tenant_id: str, phone: str) -> None:
        with self.db._tx() as c:
            c.execute("UPDATE invites SET status = 'replaced' WHERE tenant_id = ? AND phone = ? AND status = 'pending'", (tenant_id, phone))

    def find_invite(self, code_hash: str) -> dict | None:
        return self.db._one("SELECT * FROM invites WHERE code_hash = ? AND status = 'pending' AND expires_at > ?", (code_hash, time.time()))

    def use_invite(self, invite_id: str) -> None:
        with self.db._tx() as c:
            c.execute("UPDATE invites SET status = 'used' WHERE id = ?", (invite_id,))

    def batch_entries(self, tenant_id: str, batch_id: str) -> list[dict]:
        """Draft entries created together from one photo (they share the batch id as request_id)."""
        rows = self.db._all("SELECT * FROM entries WHERE tenant_id = ? AND request_id = ? AND source = 'scan' AND status = 'draft' ORDER BY created_at, id", (tenant_id, batch_id))
        for r in rows:
            r["lines"] = json.loads(r.pop("lines_json"))
        return rows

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
        """Read a CSV and keep what was understood, ready for the owner to approve. Nothing is saved as an entry yet."""
        parsed = parse_import(filename, content)
        imp = {"id": _id("imp"), "tenant_id": tenant_id, "user_id": user_id, "filename": filename[:120], "kind": parsed["kind"], "mapping_json": json.dumps(parsed["mapping"]),
               "rows_json": json.dumps(parsed["rows"], ensure_ascii=False), "issues_json": json.dumps(parsed["issues"]), "status": "staged", "created_at": time.time()}
        cols = list(imp)
        with self.db._tx() as c:
            c.execute("UPDATE imports SET status = 'replaced' WHERE tenant_id = ? AND status = 'staged'", (tenant_id,))
            c.execute(f"INSERT INTO imports ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [imp[k] for k in cols])
        return {"id": imp["id"], "file": filename, "found": parsed["found"], "mapping": parsed["mapping"], "issues": parsed["issues"]}

    def commit_import(self, tenant_id: str, import_id: str | None, user_id: str) -> dict | None:
        """Turn the staged rows into confirmed journal entries, dated as in the file (future or unreadable dates become today)."""
        q = "SELECT * FROM imports WHERE tenant_id = ? AND status = 'staged'" + (" AND id = ?" if import_id else "") + " ORDER BY created_at DESC LIMIT 1"
        imp = self.db._one(q, (tenant_id, import_id) if import_id else (tenant_id,))
        if imp is None:
            return None
        now, created = time.time(), 0
        for row in json.loads(imp["rows_json"]):
            ts = row.get("ts")
            when = ts if ts and ts <= now + 86400 else now
            draft = self.create_draft(tenant_id=tenant_id, shop_id=None, user_id=user_id, kind=row["kind"], party=row.get("party", ""), lines=[], amount=row["amount"],
                                      on_credit=row["kind"] == "sale" and row.get("on_credit", False), note=row.get("detail", ""), source="import", created_at=when)
            with self.db._tx() as c:
                c.execute("UPDATE entries SET status = 'confirmed', confirmed_at = ? WHERE id = ?", (when, draft["id"]))
            created += 1
        with self.db._tx() as c:
            c.execute("UPDATE imports SET status = 'committed', committed_at = ? WHERE id = ?", (now, imp["id"]))
        return {"id": imp["id"], "created": created, "file": imp["filename"]}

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
    "party": {"party", "party name", "customer", "name", "naam", "نام", "supplier", "gahak", "گاہک"},
    "detail": {"detail", "details", "description", "item", "items", "product", "products", "note", "tafseel", "تفصیل"},
    "amount": {"amount", "total", "rakam", "رقم", "value", "price", "rs"},
    "kind": {"type", "kind", "qisam", "قسم"},
    "debit": {"debit", "udhaar", "udhar", "ادھار", "baqi"},
    "credit": {"credit", "received", "wasool", "jama", "جمع"},
}
_TARGETS = {"date": "Date", "party": "Customer", "detail": "Product", "amount": "Amount", "kind": "Type", "debit": "Amount owed (debit)", "credit": "Payment received (credit)"}
_ITEM_HEADERS = {"item", "items", "product", "products"}
_KIND_WORDS = {"sale": {"sale", "sold", "bikri", "بکری"}, "payment_received": {"payment", "received", "wasool", "jama", "وصول"},
               "purchase": {"purchase", "bought", "khareed", "خرید"}, "expense": {"expense", "kharcha", "خرچہ"}}
MAX_IMPORT_ROWS = 5_000
_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y")


class UnreadableImport(ValueError):
    """The file cannot be used at all (as opposed to having a few bad rows). The message is shown to the owner."""


def _parse_date(text: str) -> float | None:
    """Day-first, as written in Pakistan (05/11/2026 is 5 November). None when it cannot be read."""
    text = text.strip()
    if not text:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return time.mktime(time.strptime(text, fmt))
        except ValueError:
            continue
    try:
        from datetime import datetime
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def _number(text: str) -> float | None:
    text = text.replace(",", "").replace("Rs", "").replace("rs", "").replace("PKR", "").strip()
    if not text:
        return 0.0
    try:
        value = round(float(text), 2)
    except ValueError:
        return None
    return value if value == value and abs(value) < 1e12 else None


def parse_import(filename: str, content: bytes) -> dict:
    """Read a CSV ledger (in Excel: Save As, CSV), match columns by header name in English or Urdu, and report problems.

    Returns {rows, mapping, issues, found, kind} where mapping and issues are exactly the shapes the import screen shows.
    Raises UnreadableImport when the file cannot be used at all."""
    if not filename.lower().endswith((".csv", ".txt")):
        raise UnreadableImport("Only CSV files can be read. In Excel use File, Save As, CSV, then choose that file.")
    text = content.decode("utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    header = [h.strip().lower() for h in next(reader, [])]
    column = {}
    for i, name in enumerate(header):
        for field, names in _HEADERS.items():
            if name in names and field not in column:
                column[field] = i
    if "amount" not in column and not ({"debit", "credit"} & set(column)):
        raise UnreadableImport("No amount column was found. Name one column Amount (or Debit and Credit) and try again.")

    rows, bad_amount, skipped, future, bad_date = [], [], 0, 0, 0
    now = time.time()
    samples: dict[str, str] = {}
    for n, raw in enumerate(reader, start=2):
        if len(rows) + skipped + len(bad_amount) >= MAX_IMPORT_ROWS:
            break
        if not any(cell.strip() for cell in raw):
            continue
        get = lambda f: raw[column[f]].strip() if f in column and column[f] < len(raw) else ""  # noqa: E731
        for field in column:
            samples.setdefault(field, get(field))
            if not samples[field]:
                samples[field] = get(field)
        debit, credit, amount = _number(get("debit")), _number(get("credit")), _number(get("amount"))
        if None in (debit, credit, amount):
            bad_amount.append(n)
            continue
        kind_text = get("kind").lower()
        kind = next((k for k, words in _KIND_WORDS.items() if kind_text in words), None)
        if debit or credit:
            kind, amount = ("sale", debit) if debit else ("payment_received", credit)
        if not amount or amount < 0:
            skipped += 1
            continue
        ts = _parse_date(get("date")) if "date" in column else None
        if "date" in column and get("date") and ts is None:
            bad_date += 1
        elif ts and ts > now + 86400:
            future += 1
        rows.append({"row": n, "ts": ts, "date": get("date"), "party": get("party")[:120], "detail": get("detail")[:300], "amount": amount, "kind": kind or "sale", "on_credit": bool(debit)})
    if not rows:
        raise UnreadableImport("The file has no rows with an amount.")

    issues = []
    seen: dict[tuple, int] = {}
    for r in rows:
        key = (r["date"], r["party"].lower(), r["amount"], r["detail"].lower())
        seen[key] = seen.get(key, 0) + 1
    duplicated = [k for k, v in seen.items() if v > 1]
    if duplicated:
        issues.append({"id": "dup", "kind": "Possible duplicates", "count": len(duplicated),
                       "text": f'"{duplicated[0][1].title() or "A row"}" appears more than once with the same date and amount. Both will be saved unless you fix the file.'})
    if future:
        issues.append({"id": "future", "kind": "Needs a decision", "count": future, "text": f"{future} rows are dated in the future. Today's date will be used for them."})
    if bad_date:
        issues.append({"id": "date", "kind": "Needs a decision", "count": bad_date, "text": f"{bad_date} rows have a date that could not be read. Today's date will be used for them."})
    if bad_amount:
        shown = ", ".join(str(n) for n in bad_amount[:3]) + ("..." if len(bad_amount) > 3 else "")
        issues.append({"id": "amount", "kind": "Needs a decision", "count": len(bad_amount), "text": f"An amount is not a number in row {shown}. Those rows will be skipped."})
    if skipped:
        issues.append({"id": "empty", "kind": "Needs a decision", "count": skipped, "text": f"{skipped} rows have no amount, or a negative one, and will be skipped."})
    mapping = [{"source": header[i], "target": _TARGETS[field], "sample": samples.get(field, ""), "confidence": "high"} for field, i in column.items()]
    parties = {r["party"].lower() for r in rows if r["party"]}
    products = {r["detail"].lower() for r in rows if r["detail"]} if any(header[column[f]] in _ITEM_HEADERS for f in ("detail",) if f in column) else set()
    kinds = {r["kind"] for r in rows}
    return {"rows": rows, "mapping": mapping, "issues": issues, "kind": "ledger" if len(kinds) > 1 else next(iter(kinds)),
            "found": {"customers": len(parties), "products": len(products), "sales": sum(1 for r in rows if r["kind"] == "sale")}}
