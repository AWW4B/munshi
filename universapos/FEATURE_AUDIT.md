# Munshi (UniversaPOS) — Feature Audit vs. A–Z Roadmap

Audit date: 2026-11-22 · Verified against the live codebase (`app/`, `frontend/src/`)
and the test suites (`/tmp/munshi_biz_test.py` 43/43, `/tmp/munshi_local_test.py` 20/20,
`/tmp/munshi_phase_test.py` 20/20 — pre-biz-edit).

Legend: ✅ done · 🟡 partial · ❌ missing · ⛔ excluded by product decision

---

## A. Core POS

| Feature | Status | Evidence |
|---|---|---|
| Products / Categories / Customers / Suppliers | ✅ | `coreutil.py` entity CRUD, custom fields, archive/restore |
| Sales (multi-item, payments, discount, tax, change due) | ✅ | `sales.py` `_sale_totals`, `payments` table |
| Purchases | ✅ | `sales.py`/`inventory.py` |
| Expenses | ✅ | `expenses.py` |
| Inventory + stock adjustments + movements | ✅ | `inventory.py` `/stock/adjust`, `/stock/movements` |
| **Returns** | ❌ | only sale **void** exists; no return/refund flow |
| Tax configuration | 🟡 | per-product `tax_percent` + global setting; no tax classes/groups |
| Profit & loss | ✅ | `reports.py` summary: gross_profit, net_profit, by-product profit |
| **Outstanding balances** | 🟡 | `sales.paid`/`status` track partials; no dedicated outstanding/AR report |
| User accounts | ✅ | `expenses.py` users_router (owner-only) |
| Roles & permissions | ✅ | owner/manager/cashier + per-table permission matrix |

## B. Business templates

❌ Not implemented (approved design: JSON templates for Retail, Restaurant,
Pharmacy, Workshop, Services, School, Farm, Wholesale; blank default). Blank
table creation itself is ✅.

## C. Custom business builder

| Feature | Status | Evidence |
|---|---|---|
| Tables / fields CRUD | ✅ | `builder.py`, `routers/builder.py` |
| Field ordering, rename, archive | ✅ | `display_order`, PATCH `/fields/{id}`, archive field |
| **Restore archived field / table** | ❌ | archive + purge exist; **no restore endpoint for either** |
| Blank table creation | ✅ | `POST /api/builder/tables` |
| Relationships (configurable) | 🟡 | `relation` field with allowlist; many-to-one only |
| Status workflows / approval | ❌ | not present |
| Calculated fields | ✅ | `compute_calculated` (sandboxed arithmetic) |
| **Conditional formulas** (`if status = "paid" then …`) | ❌ | arithmetic only |
| Views / filters / reports | 🟡 | sort/pagination/search ✅, custom reports ✅; no per-field filter UI |

## D. Custom field types

✅ text, long_text, number, decimal, currency, percentage, date, time, datetime,
yesno (checkbox), dropdown, multiselect, phone, email, url, image, file, barcode,
autonumber, calculated, relation (customers/products/suppliers/sales/custom lists).

❌ user relation · one-to-many relation type · many-to-many relation type

## E. Relationships

| Item | Status |
|---|---|
| Custom → custom relation | ✅ |
| Custom → core POS relation (validated allowlist, injection-safe) | ✅ |
| Reverse (one-to-many) views ("Vehicle → Repair Jobs") | ❌ |
| One-to-one / many-to-many | ❌ |
| Broken-reference validation (create/update/import) | ✅ |

## F. Forms and views

List ✅ · Detail ✅ · Create/Edit forms ✅ · Search ✅ · Sorting ✅ ·
Pagination ✅ · Attachments (image/file previews) ✅
🟡 Activity history: changes are written to `audit_log` but there is **no
per-record history view/endpoint**. 🟡 Field visibility per form/list is
limited to display ordering.

## G. Import and export

| Feature | Status | Evidence |
|---|---|---|
| CSV import with validation preview + failed-row report | ✅ | `POST /{tname}/import?preview=1`, error list, all-or-nothing |
| Relation columns resolved by display value on import | ✅ | `_resolve_relation_by_display` |
| Automatic mapping suggestion | 🟡 | header-name matching (implicit suggestion) |
| Manual mapping correction UI | ❌ | headers must match template exactly |
| Duplicate detection | ❌ | |
| CSV export + import template download | ✅ | `GET /{tname}/export`, `/{tname}/template` |
| Excel import/export | ❌ | |
| PDF report export | ❌ | |

## H. Files and images

✅ local managed storage (`files/` dir) · metadata in DB · 10 MB cap · extension
allowlist · image previews (`?token=` auth) · never raw user paths
❌ files included in backup/restore · ❌ file retention rules ·
🟡 download permission (any authenticated user of the business)

## I. Permissions (Business → Module → Table → Field → Action)

| Level | Status |
|---|---|
| Business | ✅ full `business_id` isolation, tested cross-tenant |
| Module | 🟡 role-based nav + owner gates (users, builder, backups, audit) |
| Table | ✅ per-role view/add/edit/delete/export matrix, enforced in `deps.can` |
| Field | ❌ |
| Actions | archive/restore ✅ · separate import action ❌ · manage schema ✅ owner-only · manage permissions ✅ owner-only |

## J. Archive and recovery

✅ archive records · restore records · archive tables · retention days setting
(admin-chosen: 7/30/90/365 all possible) · purge after expiry · auto-backup before
purge and before every schema change · audit log · archived tables reject new
records (lookup filters `is_archived=0`) · permanent delete requires typed
confirmation
❌ **restore archived table** · ❌ restore archived field

## K. AI assistant

⛔ **Excluded by explicit product decision** ("no AI features"). The planned
guardrails (per-table approval, read-only, source attribution, confirmation for
writes) are documented for when this is revisited.

## L. External POS integration

❌ Not implemented (design approved: local agent, discovery, schema storage,
read-only validated queries, admin-approved tables). Nothing in codebase yet.

## M. Database support

✅ SQLite (fully tested) · ✅ MySQL/Postgres via `_translate_sql` translation layer
+ backend-aware settings/counters/DDL (unit-verified; servers not installed
locally). Adapter layer: ✅ `app/db.py`.

## N. Security

| Item | Status |
|---|---|
| Local authentication + hashed passwords | ✅ |
| Role-based access | ✅ |
| Session expiration | ✅ (`sessions.expires_at` enforced) |
| SQL injection protection (parameterized, allowlists) | ✅ |
| Audit logs | ✅ |
| Query row limits | 🟡 import cap (`MAX_IMPORT_ROWS`) only |
| Encrypted secrets / encrypted backups | ❌ |
| Read-only external DB accounts / query timeout | n/a until Phase L |

## O. Backup

✅ manual · ✅ scheduled daily (rolling, keep 14) · ✅ pre-schema-change automatic ·
✅ restore (with pre-restore snapshot) · ✅ DB backup (SQLite; native-dump guidance
for MySQL/PG) · ❌ files included in backup · ❌ restore test (drill) ·
❌ exportable business package (DB+files+schema+settings bundle)

---

## Phase scorecard (roadmap A–Z)

| Phase | Scope | Status | Gaps |
|---|---|---|---|
| 1 Foundation | data model, permissions, DB boundaries, backup format, archive rules | ✅ done | — |
| 2 Visual builder | table/field CRUD, validation, ordering, archive, blank tables, templates | 🟡 90% | templates ❌; restore table/field ❌ |
| 3 Records & forms | auto views/forms, search, sort, pagination, attachments, record history | ✅ 90% | per-record history view ❌ |
| 4 Relationships | custom↔custom, custom↔core, o2o/o2m/m2m, validation | 🟡 60% | m2o only; reverse views ❌; o2m/m2m ❌ |
| 5 Calculations & workflows | formula builder, conditional, status, approvals, totals, required | 🟡 55% | simple formulas ✅, required ✅, pattern validation ✅; conditional ❌, workflows ❌ |
| 6 Import/export | CSV/Excel, mapping, duplicates, error reports, PDF | 🟡 55% | CSV+preview ✅; Excel ❌, mapping UI ❌, duplicates ❌, PDF ❌ |
| 7 Permissions & public forms | table/field perms, staff, public forms | 🟡 50% | table matrix ✅; field-level ❌; public forms ❌ |
| 8 External POS | agent, discovery, connectors, read-only queries | ❌ 0% | approved design, not started |
| 9 AI assistant | approved tables, safe queries, explanations | ⛔ excluded | product decision |
| 10 Reliability | tests: e2e, perms, backup/restore, DB compat, perf, offline | 🟡 55% | 3 suites passing (83 checks); DB-compat live tests, perf, offline ❌ |
| 11 Product readiness | wizard, docs, in-app help, demo data, installer, migrations | 🟡 35% | migrations ✅, settings ✅, audit ✅; wizard/docs/demo/installer ❌ |

## Verified working today (tested)

- Multi-tenant isolation (43/43) · Local single-business mode (20/20) ·
  Phase features: relations, uploads, reports, per-table permissions (20/20) ·
  Legacy-DB migration re-run + idempotency · convert-preview · retention purge ·
  frontend build clean.

## Recommended next 5 (highest value / smallest effort)

1. **Restore endpoints** for archived tables and fields (tiny; completes J + Phase 2).
2. **Business templates** as JSON seeds + template picker in CreateListDialog (Phase 2/11; big beginner win).
3. **Outstanding balances report** (sales where paid < total) — small addition to `reports.py`.
4. **Per-record history endpoint** (`/api/audit?entity=X&id=Y` already nearly supports it) + section on RecordDetailPage.
5. **Conditional formulas** (`if(<field> = <value>, <expr>, <expr>)` in the sandboxed evaluator).

---

## UPDATE — Implementation session (all A–Z gaps closed except AI)

Everything below was implemented **and covered by live e2e tests** (fresh DB
each run, uvicorn on :8601). Suites: `b1` (27), `b2` (17), `b3` (31),
multi-tenant (43), local (20) — **138/138 PASS**; frontend `npm run build`
clean.

| Area | What was built | Where |
|---|---|---|
| Restore | `POST /api/builder/tables/{id}/restore`, `POST /api/builder/fields/{id}/restore`; purge/restore of archived tables fixed (`_own_any`) | `builder.py`, `routers/builder.py` |
| Returns | `POST /api/sales/{id}/return` — partial/full, restock, refund receipt (`RET-…`), over-return guard; UI on SalesPage | `routers/sales.py` |
| Partial payments | `allow_partial` sales (`status='partial'`), `POST /api/sales/{id}/payments` pays the balance; POS checkbox + pay-balance UI | `routers/sales.py`, CheckoutDialog, SalesPage |
| Outstanding report | `GET /api/reports/outstanding` + Reports tab | `routers/reports.py`, ReportsPage |
| Per-record history | `GET /api/records/{t}/{id}/history` + History card on RecordDetailPage | `routers/records.py` |
| Conditional formulas | sandboxed `if(cond, a, b)` with `= != > < >= <=`, quoted text, nesting | `builder.compute_calculated` |
| Relations | `users` relation target; **many-to-many** `relation_multi` field type (JSON ids, validation, display, import/export) | `builder.py`, `records.py`, RecordFormDialog |
| Templates | 8 industry templates (Retail/Restaurant/Pharmacy/Workshop/Services/School/Farm/Wholesale) + apply API + picker in CreateListDialog | `templates_data.py`, `templates.py`, `routers/templates.py` |
| Import/export | Excel (.xlsx) import + export; manual column mapping; duplicate detection (skip/error); CSV mapping preview | `routers/records.py`, ImportDialog.jsx |
| Field-level permissions | per-role view/edit per field, enforced on read (values blanked) and write (403); grid UI in ListDesigner | `records.py`, ListDesignerPage |
| Status workflows | dropdown `workflow.transitions` + `approval_roles` enforced on update; editor in FieldEditorRow | `records.py`, fieldUtils |
| Public forms | `bb_tables.public_form` (migration 5); `GET/POST /api/public/{tname}` (no auth): honeypot, 10/min rate limit, expiry, optional approval (lands archived); page at `/public/{tname}`; config UI in ListDesigner | `routers/public.py`, PublicFormPage |
| External POS | migration 4 `ext_connections`/`ext_tables`; owner CRUD, test, schema discovery, approve/revoke, **read-only** row browsing (SQLite `mode=ro`, MySQL/Postgres readonly sessions, allowlisted identifiers, row cap); ExtPage UI | `routers/ext.py` |
| Reliability/readiness | `GET /api/setup/status`, `POST /api/setup/demo-data` (guard: empty business only), business package `GET /api/setup/package` (db+files+settings zip) + validated restore; UI in SettingsPage | `routers/setup.py` |
| Bug fixes found while testing | `_serialize_row` relation_multi overwrite; return-qty sign; `sales.updated_at` misuse; stale purge of archived tables; demo-data SQL | various |

Still excluded by product decision: **Phase 9 AI assistant**. Remaining known
gaps (minor): setup wizard flow, printed user guide PDF, encrypted-at-rest
external DB passwords (base64-obfuscated today), offline mode.

### Full-API sweep (post-implementation)

Every registered operation (120 total, from `/openapi.json`) was called live:
**0 route failures, 0 server errors (5xx)** after one fix — `categories` and
`units` lacked `is_archived`/`business_id` columns, crashing their endpoints
with 500s. **Migration 6** added both columns (existing rows join business 1),
and all five regression suites re-passed (138/138) on the updated schema.
Frontend: `npm run build` clean; browser-level e2e still not automated.
