# UniversaPOS — Full User-Journey Testing Log

_Run date: 2026-11-22 06:01 · fresh database · every step below was executed live against the running app._


## Phase 0 — First contact: app loads, sign-in

| # | Step | Result | Details |
|---|---|---|---|
|   1 | App page loads in browser (SPA served) | ✅ PASS | HTTP 200, 446 bytes |
|   2 | Wrong password is rejected | ✅ PASS | 401 |
|   3 | Owner signs in with seeded admin / admin123 | ✅ PASS | role=owner |
|   4 | Session recognised (GET /api/auth/me) | ✅ PASS | {'id': 1, 'username': 'admin', 'display_name': 'Owner', 'role': 'owner'} |

## Phase 1 — Owner sets up the shop (Settings + demo data)

| # | Step | Result | Details |
|---|---|---|---|
|   5 | Shop name & currency saved in Settings | ✅ PASS | 200 |
|   6 | Settings persist after save | ✅ PASS | Rehman Store |
|   7 | Setup status says first-run (empty shop) | ✅ PASS | {'first_run': True, 'products': 0, 'sales': 0, 'custom_lists': 0} |
|   8 | One-click demo data loads | ✅ PASS | 200 |
|   9 | Demo created 5 products | ✅ PASS | 5 |
|  10 | Demo data refuses to load twice (guard) | ✅ PASS | 400 |

## Phase 2 — Catalog: categories, units, products, stock

| # | Step | Result | Details |
|---|---|---|---|
|  11 | Create category | ✅ PASS | {'id': 1, 'name': 'Groceries', 'parent_id': None, 'business_id': 1, 'is_archived': 0, 'created_at': '2026-11-2 |
|  12 | Create unit (kg) | ✅ PASS | {'id': 4, 'name': 'Kilogram', 'short': 'kg', 'business_id': 1, 'is_archived': 0, 'created_at': '2026-11-22 01: |
|  13 | Categories list works (was broken before today's fix) | ✅ PASS | 1 |
|  14 | Units list works (was broken before today's fix) | ✅ PASS | 4 |
|  15 | Create product with category/unit/tax/barcode | ✅ PASS | {'id': 6, 'sku': 'RICE-5', 'barcode': '1234567890', 'name': 'Basmati Rice 5kg', 'category_id': 1, 'unit_id': 4 |
|  16 | Create second product | ✅ PASS | {'id': 7, 'sku': 'OIL-3', 'barcode': '9876543210', 'name': 'Sunflower Oil 3L', 'category_id': None, 'unit_id': |
|  17 | Barcode lookup finds product at POS | ✅ PASS | Basmati Rice 5kg |
|  18 | Edit product price | ✅ PASS | 1690.0 |
|  19 | Stock adjustment (+10 delivery) | ✅ PASS | 200 |
|  20 | Stock movement history records it | ✅ PASS | 14 |
|  21 | Dashboard loads with live totals | ✅ PASS | ['sales_today', 'count_today', 'expenses_today', 'sales_month', 'low_stock'] |

## Phase 3 — People: customers & suppliers

| # | Step | Result | Details |
|---|---|---|---|
|  22 | Create customer | ✅ PASS | {'id': 4, 'name': 'Ahmed Traders', 'phone': '0300-1112223', 'email': 'ahmed@example.com', 'address': 'Bazaar R |
|  23 | Create supplier | ✅ PASS | {'id': 1, 'name': 'Wholesale Depot', 'phone': '042-5556667', 'email': '', 'address': '', 'balance': 0.0, 'is_a |
|  24 | Customer search by name | ✅ PASS | 2 |

## Phase 4 — Selling: POS sales, partial payments, returns, voids

| # | Step | Result | Details |
|---|---|---|---|
|  25 | Cash sale completes with change due | ✅ PASS | total=3549.0 change=1451.0 |
|  26 | Receipt number generated (INV-…) | ✅ PASS | INV-000014 |
|  27 | Card sale for customer with line discount | ✅ PASS | 3310.0 |
|  28 | Stock reduced automatically after sale (40 → 38) | ✅ PASS | 38.0 |
|  29 | Underpaid sale refused without allow_partial | ✅ PASS | 400 |
|  30 | Partial sale saved with status 'partial' | ✅ PASS | total=8872.5 paid=2000.0 |
|  31 | Balance payment accepted | ✅ PASS | 200 |
|  32 | Sale status flips to 'completed' after balance paid | ✅ PASS | completed |
|  33 | Second partial sale created (customer owes rest) | ✅ PASS | 2240.0 |
|  34 | Partial return (1 of 5) accepted with refund receipt | ✅ PASS | RET-000018 |
|  35 | Returned item restocked (38 → 34) | ✅ PASS | 34.0 |
|  36 | Cannot return more than was sold (guard) | ✅ PASS | 400 |
|  37 | Void sale accepted | ✅ PASS | 200 |
|  38 | Voided sale restocks items | ✅ PASS | 43.0 |
|  39 | Outstanding report lists the unpaid sale | ✅ PASS | 1 |
|  40 | Sales report loads | ✅ PASS | 200 |
|  41 | Sales-by-product report loads | ✅ PASS | 200 |
|  42 | Summary report (revenue/profit) loads | ✅ PASS | 200 |
|  43 | Stock report loads | ✅ PASS | 200 |

## Phase 5 — Expenses

| # | Step | Result | Details |
|---|---|---|---|
|  44 | Record an expense | ✅ PASS | 200 |
|  45 | Negative expense rejected | ✅ PASS | 400 |
|  46 | Expense report shows totals | ✅ PASS | 200 |

## Phase 6 — Business Builder: create a custom list with formulas

| # | Step | Result | Details |
|---|---|---|---|
|  47 | Custom list 'Gym Members' created with 6 fields | ✅ PASS | cx_gym_members |
|  48 | Add a member record | ✅ PASS | 200 |
|  49 | Calculated field computed (3000 × 12 = 36000) | ✅ PASS | 36000.0 |
|  50 | Required field enforced | ✅ PASS | 400 |
|  51 | Invalid dropdown choice rejected | ✅ PASS | 400 |
|  52 | Edit member record | ✅ PASS | 200 |
|  53 | Formula recalculated after edit (3500 × 12 = 42000) | ✅ PASS | 42000.0 |
|  54 | Search inside custom list | ✅ PASS | 1 |
|  55 | Record history shows the earlier changes | ✅ PASS | 200 |
|  56 | Export list to CSV | ✅ PASS | 200 |
|  57 | Export list to Excel | ✅ PASS | 200 |
|  58 | Import preview shows 3 rows with 1 duplicate | ✅ PASS | 1 |
|  59 | Import skips duplicate, adds 2 new members | ✅ PASS | {'ok': True, 'imported': 2, 'skipped_dups': 1} |
|  60 | List now holds 3 members | ✅ PASS | 3 |
|  61 | Import from Excel (.xlsx) file | ✅ PASS | {'ok': True, 'imported': 1, 'skipped_dups': 0} |

## Phase 7 — Industry templates (one-click lists)

| # | Step | Result | Details |
|---|---|---|---|
|  62 | 8 industry templates offered | ✅ PASS | 8 |
|  63 | Retail template applied (3 lists created) | ✅ PASS | ['Stock Orders', 'Price Changes', 'Cash Ups'] |
|  64 | Re-apply safely skips existing lists | ✅ PASS | {'created': [], 'skipped': ['Stock Orders', 'Price Changes', 'Cash Ups']} |

## Phase 8 — Public form: share a signup link (no login)

| # | Step | Result | Details |
|---|---|---|---|
|  65 | Owner enables public form with approval | ✅ PASS | 200 |
|  66 | Form config loads WITHOUT any login | ✅ PASS | 200 |
|  67 | Visitor submits the form successfully | ✅ PASS | 200 |
|  68 | Submission waits for approval (lands archived) | ✅ PASS | {'ok': True, 'message': 'Shukriya! See you at the gym.', 'pending_approval': True} |
|  69 | Bot filling the hidden honeypot is silently dropped | ✅ PASS | status=200, record_created=False |
|  70 | Required field enforced on public form | ✅ PASS | 400 |
|  71 | Owner can see pending submission (archived) | ✅ PASS | 1 |
|  72 | Owner approves (restores) the submission | ✅ PASS | 200 |

## Phase 9 — External POS: read another shop's database

| # | Step | Result | Details |
|---|---|---|---|
|  73 | Register external SQLite database | ✅ PASS | 200 |
|  74 | Test connection succeeds | ✅ PASS | {'ok': True} |
|  75 | Discover tables in the external DB | ✅ PASS | 200 |
|  76 | Old shop's 'old_customers' table found | ✅ PASS | {'items': [{'id': 1, 'table_name': 'old_customers', 'row_count': 1, 'approved': 0, 'schema_json': '[{"name": " |
|  77 | Approve table for browsing | ✅ PASS | 200 |
|  78 | Browse external rows (read-only data visible) | ✅ PASS | 200 |

## Phase 10 — Staff user, field permissions & approval workflow

| # | Step | Result | Details |
|---|---|---|---|
|  79 | Owner creates staff account | ✅ PASS | 200 |
|  80 | Staff signs in with own account | ✅ PASS | 200 |
|  81 | Staff blocked from owner-only pages (users) | ✅ PASS | 403 |
|  82 | Staff blocked from backups | ✅ PASS | 403 |
|  83 | Staff cannot create builder lists (no builder permission) | ✅ PASS | 403 |
|  84 | Owner hides 'Monthly Fee' from cashier role | ✅ PASS | 200 |
|  85 | Staff sees the record but fee value is blanked | ✅ PASS | None |
|  86 | Owner still sees the fee value | ✅ PASS | 3500.0 |
|  87 | Staff blocked from editing restricted field (403) | ✅ PASS | 403 |
|  88 | Staff blocked from editing records by default (cashier edit=False) | ✅ PASS | 403 |
|  89 | Staff creates a leave request (Pending) | ✅ PASS | 200 |
|  90 | Staff CANNOT approve (approval role = owner) | ✅ PASS | 403 |
|  91 | Owner approves the request | ✅ PASS | 200 |
|  92 | Workflow blocks going backwards (no transition) | ✅ PASS | 403 |

## Phase 11 — Recycle bin & audit trail

| # | Step | Result | Details |
|---|---|---|---|
|  93 | Archive a product (soft delete) | ✅ PASS | 200 |
|  94 | Archived product hidden from normal list | ✅ PASS | 6 |
|  95 | Archived product appears in Recycle Bin | ✅ PASS | 200 |
|  96 | Restore product from Recycle Bin | ✅ PASS | 200 |
|  97 | Audit trail recorded today's actions | ✅ PASS | 50 entries |
|  98 | Global search finds product | ✅ PASS | 200 |

## Phase 12 — Backup & full business package

| # | Step | Result | Details |
|---|---|---|---|
|  99 | Create a database backup | ✅ PASS | 200 |
| 100 | Backup listed with filename | ✅ PASS | 200 |
| 101 | Business package downloads as a valid zip | ✅ PASS | 14236 bytes |

## Phase 13 — Sign out

| # | Step | Result | Details |
|---|---|---|---|
| 102 | Owner signs out | ✅ PASS | 200 |
| 103 | Old session token rejected after logout | ✅ PASS | 401 |

---

## Final result

- **Steps executed:** 103
- **Passed:** 103 · **Failed:** 0 · **Success rate: 100.0%**
- **Verdict:** ✅ **READY FOR USE** — every user feature works end-to-end.

_Tested via the same HTTP API the web interface uses (the UI is a thin layer over these exact endpoints). The app page, login and public form were additionally verified as anonymous browser-style requests._
