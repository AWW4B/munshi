# UniversaPOS 🏪

**A local-first, multi-business Point of Sale + no-code Business Builder.**

UniversaPOS is a self-hosted web application for running one or many shops.
Out of the box it gives you a full POS (products, inventory, sales, receipts,
expenses, customers/suppliers, reports). On top of that, a **Business
Builder** lets an owner create custom lists ("Customers", "Rentals",
"Gym Members"… anything) with their own fields, permissions, workflows and
shareable public forms — without writing code.

- **Backend:** Python + FastAPI + SQLite (zero-config; MySQL/PostgreSQL optional)
- **Frontend:** React 18 + Vite single-page app (served by the backend in production)
- **Auth:** session tokens (Bearer), owner / staff roles
- **Local-first:** all data in one folder, works fully offline on your machine

---

## ✨ Features

### Core POS
| Feature | What you get |
|---|---|
| **Products & inventory** | SKUs, cost/sale price, stock quantities, low-stock alerts, stock adjustments |
| **Point of Sale** | Fast cart checkout, per-line discounts, printed/saved receipts, `allow_partial` sales that keep a balance |
| **Sales management** | Sale history, **full or partial returns** (restocks automatically, creates `RET-…` refund receipt), **partial payments** — record payments over time and pay the balance later |
| **People** | Customers & suppliers, per-person ledgers |
| **Expenses** | Categorised expense tracking with summaries |
| **Reports** | Sales summaries, profit, stock levels, expenses, and an **Outstanding balances** report (who still owes what) |
| **Recycle bin** | Deleted/archived tables, fields and records are restorable; archived lists are purged automatically after a retention period (default 30 days, with a safety backup first) |
| **Audit log** | Every create/update/delete is recorded, including per-record history views |

### Business Builder (no-code)
| Feature | What you get |
|---|---|
| **Custom lists** | Create any table with a visual designer: text, number, currency, date, dropdown, checkbox, phone, email, file… |
| **Calculated fields** | Spreadsheet-style formulas, e.g. `price * qty * (1 - discount/100)` and conditionals: `if(status = 'paid', 0, total - paid)` |
| **Relations** | Link lists together — single links, **users** links, and **many-to-many** (`relation_multi`) multi-selects |
| **Business templates** | One-click starter templates for Retail, Restaurant, Pharmacy, Workshop, Services, School, Farm and Wholesale |
| **Field-level permissions** | Per role: who can *see* and who can *edit* each field (hidden fields are blanked in API responses) |
| **Status workflows** | Turn a dropdown into a workflow: define allowed transitions and which roles must approve them |
| **Public forms** | Share a link (`/public/<list>`) so anyone can submit into a list — protected by a honeypot, 10 submissions/min rate limit, optional expiry date, optional approval step (submissions wait in the archive until approved) |
| **Import / Export** | Excel (.xlsx) and CSV import with column **mapping preview** and **duplicate detection** (skip or cancel); export any list to CSV/Excel |
| **Record history** | Every record page shows its full change history from the audit log |

### Multi-shop & administration
| Feature | What you get |
|---|---|
| **Multi-tenant** | Multiple businesses in one installation; every row is scoped by `business_id` and isolation is regression-tested |
| **Roles & users** | Owner vs staff (cashier) roles; owners manage users, roles and permissions |
| **External POS connections** | Read-only connections to *another* shop's database (SQLite file, MySQL or PostgreSQL): test the connection, discover its schema, approve specific tables, browse rows. Strictly read-only — nothing is ever written to the external database |
| **Demo data** | One click seeds a realistic sample shop (only works on an empty business) |
| **Business package export/restore** | Download the entire business (database + uploaded files + settings) as one zip and restore it on another machine |
| **Backups & uploads** | Automatic backup directory; file/image uploads stored under the data folder |
| **Database choice** | SQLite by default; MySQL 8+/MariaDB or PostgreSQL via environment variables |

> Excluded by product decision: the AI assistant (Phase 9).

---

## 🚀 Quick start

Requirements: **Python 3.10+** and **Node.js 18+** (only needed to build the frontend).

```bash
cd universapos

# 1. Backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. Frontend (first time, or after frontend changes)
cd frontend
npm install
npm run build                      # outputs frontend/dist
cd ..

# 3. Run everything (backend + built frontend)
python run.py                      # → http://127.0.0.1:8600
```

**First login:** `admin` / `admin123` — the owner account seeded on first run.
Change it right away in the Users page.

The database and all files are created automatically in `data/`
(`data/universapos.db`, `data/files/`, `data/backups/`). Delete that folder for
a factory reset.

> **AI Assistant:** the built-in AI (Operations → AI Assistant) reads its
> OpenAI key from `.env` in this folder (`OPENAI_API_KEY=sk-…`, loaded
> automatically) or one saved by the Owner on the AI Assistant page. Secrets
> in `.env` are git-ignored. Beyond text Q&A it supports **voice questions**
> (🎙 mic → `POST /api/ai/transcribe`) and **spoken answers**
> (🔊 → `POST /api/ai/tts`), and exposes `GET /api/ai/analytics` (Owner only)
> with token usage, estimated USD cost, latency and cache stats — the audit
> trail is appended to `data/ai_analytics.jsonl`. Shop owners see only their
> own tenant's usage; the platform super admin sees every tenant's cost
> (also on the Super Admin page).

## Multi-tenancy (cloud mode)

- **Self-registration:** shops sign themselves up at `/signup`
  (`POST /api/auth/signup`, cloud mode only) — creates the business plus its
  Owner user and signs them straight in.
- **Per-shop usernames:** usernames are unique per business, not globally
  (unique index on `users(business_id, username)`). If the same username
  exists in several shops, login returns 409 with the shop list and the UI
  shows a picker; login also accepts an explicit `business_id`.
- **Super Admin:** the seeded `admin` account is the platform super admin.
  The `/super` page shows every tenant (users, products, sales, AI cost),
  can onboard a shop + Owner in one step, and deactivate tenants — a
  deactivated shop's sessions are killed and logins refused.

### Development mode (hot reload)

```bash
# terminal 1 — backend on :8600
source .venv/bin/activate && python run.py

# terminal 2 — frontend dev server on :5173 (proxies /api to :8600)
cd frontend && npm run dev
```

Open **http://localhost:5173**; edits to React code reload instantly.

### Optional: MySQL / PostgreSQL instead of SQLite

```bash
pip install pymysql          # or: pip install psycopg2-binary

export POS_DB=mysql          # or postgres
export POS_DB_HOST=127.0.0.1
export POS_DB_PORT=3306      # 5432 for postgres
export POS_DB_USER=root
export POS_DB_PASSWORD=secret
export POS_DB_NAME=universapos

python run.py                # tables and migrations are created automatically
```

### Optional: custom data directory

```bash
export POS_DATA_DIR=/var/lib/universapos   # default: ./data
```

## 🧭 User guide — how to use it

### 1. First run
1. Sign in as `admin / admin123`.
2. **Settings → Load demo data** to explore with a sample shop (only possible while the business is empty), or start clean.
3. Read the guide below — daily selling first, then the Builder for custom lists.

### 2. Daily selling (POS)
1. **POS page** → click products to add them to the cart, adjust quantities/discounts.
2. At checkout, tick **Allow partial payment** if the customer won't pay in full — the sale is saved with `status = partial`.
3. **Sales page** → open a sale to:
   - **Record a payment** (pays down the balance),
   - **Return items** — enter return quantities per line (partial returns are fine); stock is restocked and a refund receipt `RET-…` is created.
4. **Reports → Outstanding** shows every sale with an unpaid balance.

### 3. Managing stock
- **Products** page: add/edit products, set `min_stock` to get low-stock warnings.
- Use stock adjustments for deliveries, damage, corrections — every change is audited.

### 4. Building your own lists (the Builder)
1. **Builder → New list** — name it, then either pick an **industry template** (pre-made fields) or start blank.
2. **Designer page** — add fields with the field editor:
   - *Type*: text, number, currency, date, dropdown, checkbox, relation, `relation_multi`, users, calculated…
   - *Calculated*: write a formula, e.g. `if(status = 'overdue', amount * 1.05, amount)` — test it right in the designer.
   - *Dropdown as workflow*: add `workflow.transitions` (e.g. `pending→approved, approved→delivered`) and tick the roles allowed to approve. Transitions that skip the map are rejected.
   - *Field permissions*: tick per role who can **view** / **edit** each field. Non-viewers see blanks; non-editors get a 403 on write.
3. **Records page** — your list behaves like the built-in pages: search, sort, add/edit (validated), archive/restore, import (CSV/Excel with column mapping + duplicate handling) and export.
4. **Record detail** — shows the record, its relations, and its full **history** of changes.

### 5. Sharing a public form
1. In the list **Designer → Public form** card: enable it, choose which fields appear, whether submissions require approval, and an optional expiry date.
2. Share the link shown there: `http://your-host:8600/public/<list-name>` — no login needed.
3. Submissions land in the list directly (or in the recycle bin awaiting approval if you enabled approval). Bots are caught by a hidden honeypot field; submissions are rate-limited to 10/minute.

### 6. Connecting another shop (External POS)
1. **External POS → Connect database**: point at a SQLite file path, or MySQL/PostgreSQL credentials of the *other* system.
2. Press **Test**, then **Discover tables** to read its schema.
3. **Approve** only the tables you want visible, then **Browse** rows — always read-only. Useful for looking up a customer or product that lives in a second location's system.

### 7. Owners: users, backups, migration
- **Users page**: add staff, assign roles, deactivate accounts.
- **Settings page**: download a **business package** (zip with database + files + settings) and **restore** it on another machine — a complete migration path.
- **Recycle bin**: restore anything archived or deleted by mistake; lists archived longer than the retention window are purged permanently (a backup is taken first).

## 🏗 Architecture — how the app works

```
┌──────────────────────────────────────────────────────────────┐
│  Browser (React SPA — frontend/src)                          │
│  pages/ → api/client.js (fetch + Bearer token) → endpoints.js│
└───────────────▲──────────────────────────┬───────────────────┘
                │ JSON over HTTP           │ /api/…
┌───────────────┴──────────────────────────▼───────────────────┐
│  FastAPI app (app/main.py)  — port 8600                      │
│                                                              │
│  routers/          one file per domain:                      │
│    auth · catalog(products) · people · sales · inventory ·   │
│    expenses · misc · builder · records · cfields · uploads · │
│    reports · templates · public · ext · setup                │
│    deps.py → current_user / owner_only / biz_id guards       │
│                                                              │
│  builder.py   dynamic-table engine: DDL generator, formula    │
│               evaluator, permissions, validation, archiving   │
│  audit.py     audit trail for every mutation                 │
│  security.py  password hashing + session tokens              │
│  templates.py / templates_data.py   industry starter packs   │
│                                                              │
│  db.py         connection wrapper + SQL translator           │
└───────────────┬──────────────────────────────────────────────┘
                │  SQLite (default) / MySQL / PostgreSQL
        data/universapos.db · data/files/ · data/backups/
```

### Layer by layer

**1. Database layer (`app/db.py`)**
All SQL is written SQLite-style (`?` placeholders, `INSERT OR IGNORE`,
`AUTOINCREMENT`). A small translator rewrites it per backend, so the same
code runs on SQLite, MySQL and PostgreSQL. The schema is versioned through a
`schema_migrations` table; migrations run automatically on startup.

**2. Fixed core vs dynamic layer**
The core tables (businesses, users, roles, products, sales, sale_items,
payments, expenses, customers, suppliers, audit, sessions, uploads,
`ext_connections`, `bb_tables`…) are **fixed** — the app itself owns them.
Everything the Builder creates lives in separate generated tables named
`cx_<table>` with columns per field, so custom data can never corrupt the
core schema. Extension fields on core entities use `cf_*` tables.

**3. Multi-tenancy**
Every business-owned row carries a `business_id`. Request handlers resolve
the caller's business via `biz_id(user)` and always filter by it — tenant
isolation is covered by a dedicated 43-check regression suite.

**4. Auth & permissions (`app/security.py`, `routers/deps.py`)**
Login returns a session token; the SPA stores it and sends
`Authorization: Bearer …`. Two dependency guards protect endpoints:
`current_user` (any signed-in user) and `owner_only` (owner role). Roles hold
a JSON permission blob (builder, backups, users…). Field-level permissions
are enforced inside the records router: values a role cannot *view* are
blanked before serialization, and writes touching fields the role cannot
*edit* are rejected with 403.

**5. The Builder engine (`app/builder.py`)**
The heart of the no-code layer:
- generates/alters `cx_*` tables from field definitions (with archiving so
  nothing is ever silently destroyed),
- validates values per field type (including relation targets and
  many-to-many id lists),
- evaluates **calculated fields** in a sandboxed expression evaluator —
  arithmetic, field references, and `if(cond, a, b)` with comparisons; no
  attribute access, imports or calls are possible,
- enforces **status workflows** (transition map + approval roles) when a
  workflow dropdown changes value,
- exposes restore/purge with retention and pre-purge backups.

**6. Frontend (`frontend/src`)**
React 18 + React Router 6, built by Vite.
- `api/client.js` — fetch wrapper, token store, error handling
- `api/endpoints.js` — every backend endpoint in one module
- `pages/` — POS, Sales, Products, Reports, Builder, Records, Admin…
- `components/` — layout, tables, modals, toasts
In development Vite serves :5173 and proxies `/api` to :8600; in production
`npm run build` emits `dist/`, which FastAPI serves directly (with a history
fallback so deep links like `/records/12` survive refresh).

**7. Startup sequence (`app/main.py`)**
`init_db()` → apply migrations → purge expired archived lists (with backup)
→ mount routers → serve the SPA. The `BuilderError` handler converts builder
validation problems into clean HTTP 400s.

### API overview (all under `/api`)

| Group | Highlights |
|---|---|
| `/api/auth` | login, logout, me |
| `/api/products`, `/api/sales`, `/api/customers`, `/api/suppliers`, `/api/expenses` | core POS CRUD; `POST /api/sales/{id}/return`, `POST /api/sales/{id}/payments` |
| `/api/reports` | summaries, profit, stock, expenses, `outstanding` |
| `/api/builder` | lists (tables), fields, restore table/field |
| `/api/records/{table}` | generic CRUD + search + `history`, import/export, workflow transitions |
| `/api/templates` | industry templates, apply to a new list |
| `/api/public/{tname}` | **no auth** — public form config + submit |
| `/api/ext` | external connections: create/test/discover/approve/browse (read-only) |
| `/api/setup` | status, demo data, business package download/restore |
| Interactive docs | `http://127.0.0.1:8600/docs` (Swagger UI) |

## 📁 Project structure

```
universapos/
├── run.py                  # start the whole app: python run.py → :8600
├── requirements.txt        # fastapi, uvicorn, python-multipart
├── FEATURE_AUDIT.md        # detailed feature status & test log
├── data/                   # created at runtime (db, files, backups)
├── app/
│   ├── main.py             # FastAPI app, startup, SPA serving
│   ├── db.py               # connections, SQL translation, migrations
│   ├── builder.py          # dynamic-table engine + formulas + workflows
│   ├── security.py         # password hashing, session tokens
│   ├── audit.py            # audit trail
│   ├── templates.py        # template application logic
│   ├── templates_data.py   # 8 industry template definitions
│   ├── backup.py           # backup helpers
│   └── routers/            # auth, catalog, people, sales, inventory,
│                           # expenses, misc, builder, records, cfields,
│                           # uploads, reports, templates, public, ext, setup
└── frontend/
    ├── package.json        # react, react-dom, react-router-dom, vite
    ├── vite.config.js      # dev proxy /api → :8600
    └── src/
        ├── app/router.jsx  # routes (incl. /public/:tname)
        ├── api/            # client.js (fetch+token), endpoints.js
        ├── components/     # layout, ui, feedback
        ├── hooks/          # useResource, useToast, useConfirm…
        └── pages/          # pos, sales, records, builder, reports, admin
```

## ⚙️ Configuration reference

| Variable | Default | Purpose |
|---|---|---|
| `POS_DATA_DIR` | `./data` | Where the database, uploads and backups live |
| `POS_DB` | `sqlite` | `sqlite` \| `mysql` \| `postgres` |
| `POS_DB_HOST` | `127.0.0.1` | Database host (mysql/postgres) |
| `POS_DB_PORT` | `3306` / `5432` | Database port |
| `POS_DB_USER` | `root` / `postgres` | Database user |
| `POS_DB_PASSWORD` | *(empty)* | Database password |
| `POS_DB_NAME` | `universapos` | Database name |

## ✅ Testing

The project is covered by live end-to-end suites that spin up a server on a
fresh database and assert real HTTP behaviour (138 checks, all passing):

| Suite | Checks | Covers |
|---|---|---|
| `munshi_b1_test.py` | 27 | returns, partial payments, outstanding report, restore endpoints, `relation_multi`, record history |
| `munshi_b2_test.py` | 17 | business templates, Excel import/export, column mapping, duplicate detection |
| `munshi_b3_test.py` | 31 | field permissions, workflows, public forms, external POS, demo data, package export/restore |
| multi-tenant suite | 43 | tenant isolation, roles, permissions |
| local-mode suite | 20 | single-business behaviour |

Run the frontend build any time to catch UI errors: `cd frontend && npm run build`.
Interactive API docs live at `/docs` while the server runs.

## 🔒 Security

Full details and status per control: **[SECURITY.md](SECURITY.md)**.

Implemented in the app:

- **Sessions:** opaque server-side tokens delivered as **HttpOnly, SameSite=Lax**
  cookies (`Secure` automatically on HTTPS). No tokens in `localStorage` or
  URLs; 7-day expiry with sliding renewal; logout and password change revoke
  sessions. Bearer tokens still work for scripts/integrations.
- **Passwords:** PBKDF2-SHA256 with 600,000 iterations (legacy hashes verify
  and upgrade), 8-character minimum, constant-time comparison.
- **Login lockout:** 5 failed attempts per username+IP in 15 minutes ⇒ 429
  with a 5-minute lockout.
- **HTTP headers:** CSP (`default-src 'self'`, `frame-ancestors 'none'`),
  `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, HSTS on HTTPS,
  `Cache-Control: no-store` on API responses, 25 MB body limit (413),
  per-request `X-Request-ID`, generic error responses with a reference ID.
- **Uploads:** extension allowlist, 10 MB cap, magic-byte content validation
  (renamed executables rejected), UUID filenames, owner-scoped downloads.
- **Data isolation:** every row is scoped by `business_id` from the
  authenticated session; RBAC (owner/manager/cashier) enforced server-side
  on every endpoint; parameterized SQL everywhere; full audit log.
- **External POS connections** are read-only by construction (`mode=ro`,
  readonly sessions, table allowlist, row caps, timeouts).

Deployment-time responsibilities (operator checklist in SECURITY.md):
HTTPS termination, admin MFA, encrypted/offsite backups, dependency
scanning (`pip-audit`, `npm audit`), optional ClamAV for uploads, and
log shipping/monitoring.

## 🩺 Troubleshooting

| Problem | Fix |
|---|---|
| Page is blank / 404 on refresh after deployment | You skipped `npm run build` — FastAPI serves `frontend/dist` |
| `npm run dev` has no data | Backend isn't running on :8600 (start `python run.py` first) |
| Forgot the owner password | Stop the app, delete `data/` for a factory reset, or restore a business package |
| MySQL/Postgres connection fails | Check `POS_DB_*` variables; the driver (`pymysql` / `psycopg2-binary`) must be pip-installed |
| Public form says "closed" | The form's expiry date passed, or the list/form was disabled in the designer |
| External table browse fails | The table wasn't **approved**, or credentials/path are wrong — press **Test** |
| Port 8600 busy | Change the port in `run.py` (and the Vite proxy target for dev mode) |

## 📄 License

Private project — all rights reserved.



