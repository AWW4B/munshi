# Follow-up tasks

Here are the next tasks for the app. It is called **Universal POS System** for now; use that name in the UI. Continue from the current codebase and what you already know about it. The feature reference at the bottom describes intended behavior.

## First: check what already exists

Many of these features may already be there (A7.2 cart and quantity management, for example). Before coding, audit the current app against this list and the feature reference. Mark each item **Present, Partial, Broken or Missing** in `STATE.md`, send me a short summary, then start Priority 1. Build and fix only the gaps, following the current app's patterns. Do not rewrite what already works.

## Rules

- **Shop business data stays only on the Shop PC:** database, backups, ledger images, reports and agent conversation text. The website and phone display it without storing it. The relay and proxy pass it through and never write it to disk or logs.
- **The server may store** data that is not PI, PII or shop business data (device and pairing records, token hashes, connection state, operational metrics), plus the minimum account identity needed for sign-in. It also acts as the relay.
- **OpenAI key:** use the one in the server env file already in use. Never place it in any client, repository, log or reply. Clients call a server proxy that checks identity and agent access and stores no content. Send only what a request needs. Use this key for LLM, STT and TTS; ask before adopting another paid service. At most 15 real API calls during development.
- **Security from the start:** whatever the priority order, every new feature enforces permissions in the backend, validates input and protects secrets.
- No git writes (commit, push, merge, rebase, reset or discarding work).
- Preserve user data, authentication, pairing and business records. Migrations must be reversible.
- No mock data or fake success. Build only what is listed here or in the feature reference.
- Target hardware: Core 2 Duo, 2 GB RAM, no GPU.
- Do not write test suites unless I ask. Build and run each module to confirm it works.
- A feature is done when its role can reach it, every control works end to end, data survives restart, errors and offline states are clear, and nothing is clipped in English or Urdu.
- Use **Ponytail** (`X:\Claude\skills\ponytail\SKILL.md`) at full level to remove dead and duplicate code without removing working behavior.
- Keep `STATE.md` current (status list, done, next step, blocked, UNVERIFIED items with reasons, API call count). Save tokens: read selectively and reuse existing code.
- If something cannot be confirmed, mark it UNVERIFIED. If you find a flaw in these tasks, tell me and propose a fix.

## Roles and ranks

| Side | Roles, highest rank first | Can create |
| --- | --- | --- |
| Business | Business Owner → Shop Owner → Manager (if present) → Cashier | Owners create lower roles, including Cashier |
| Platform | Project Owner → Developer → Tester | Project Owner creates Developers and Testers; Developer creates Testers |

- A user can only create, edit or deactivate roles below their own rank, on their own side and within their own scope.
- A Shop Owner is often the cashier too: the owner account can run checkout without a second account.
- Platform roles never see shop business data.

## Priority 1 — Agent (MVP)

**The LLM understands intent; deterministic services validate and execute.** It never calculates money, writes SQL or bypasses validation.

1. Fix why the agent fails on non-database requests. Use a closed tool registry.
2. Cover everything an authorized user can do in the app except security-sensitive actions: products, stock, customers, suppliers, payments, sales, expenses, income, reports, balances, navigation, explaining on-screen figures, and schema tables (destructive changes need approval).
3. On desktop, visibly operate the real UI. Never claim an interaction that did not happen.
4. Confirm before writing; ask about ambiguous names and missing or invalid fields; read back low-confidence speech. For sensitive actions, open the screen, explain it and let the user do the final click; the backend rejects them through the agent.
5. Keep short-term context per user, re-read business facts live, cache safe reads only, never repeat a write, and parse common commands locally.
6. Urdu, English, Punjabi and Pashto, including mixed input; reply in the user's language.
7. Voice: speech starts within the first sentence of the response (streaming STT, LLM and TTS, warm connections, stop and barge-in).
8. Gated access: states are not requested, pending, approved, denied and revoked. A Project Owner (or a Developer granted this right) approves. The backend enforces it on every agent and speech call. Build the minimum request and approval screens now.
9. **Mobile app:** copy the existing mobile app from the earlier project you know, and adapt it. Ask me for the path if you cannot find it. Text and voice commands run on the Shop PC and return results and reports to the phone from anywhere.
10. **Pairing replaces mobile login:** the desktop selects the user the phone acts as and shows a QR code. Only one pairing QR may exist per shop at any moment; a new one cancels the old one, and it dies on use, expiry or closing the screen. Enforce this on PC and server. It must work across different networks, use a short-lived single-use token and the PC's public key, store credentials securely on the phone, and support revocation from desktop or web.
11. **Connectivity:** direct or P2P where possible, otherwise an end-to-end encrypted relay with short-lived buffers. Show online, offline, connecting, reconnecting, relay unavailable, auth expired and revoked. The Shop PC must be on and online for live data.
12. **Speed:** a 3.2 MB report takes about 5 minutes. Measure, fix the bottleneck and record before and after. The relay VM (about 1 CPU, 1 GB RAM) cannot change.

## Priority 2 — Desktop app, important functions

1. Create the shop entirely inside the app. Remove the redirect to the website and the website's shop registration portal. Existing shops keep working.
2. Fix broken or missing functions in checkout, products and inventory, purchases and suppliers, customers and udhaar, money, reports and staff, including layout defects such as the half-hidden row in Money → Sales.
3. All local functions work offline; internet-only features show an offline state.
4. Simplify navigation into a few areas. Settings holds only settings; move or remove what is in the "Data" tab and tell me what it did.
5. Windows installer with the local server and database included; data survives updates. Offer the download on the website and report the minimum Windows version.

## Priority 3 — Security

Authentication and sessions, the role and rank permissions above, per-shop isolation, device revocation, secrets, SQL injection safety, log redaction, atomic posting with idempotency keys, audit trail, and local backup, export and restore.

## Priority 4 — Dashboards

Principle: **desktop** runs this shop, **mobile** checks the paired shop at a glance, **web** manages many devices, shops and the platform. Each role sees only its own cards, enforced in the backend.

| Where | Role | Shows |
| --- | --- | --- |
| Desktop | Business or Shop Owner | Today's sales and profit, expected cash, receivables, payables, low stock, agent usage and API cost, paired phones, last backup, connection status |
| Desktop | Manager, Cashier | Own shift, sales, expected drawer cash, held sales, permitted stock alerts. No profit or API cost |
| Mobile (paired PC only) | Owners | PC status, today's sales and profit, cash, receivables, payables, low stock, analytics alerts, API cost, agent button |
| Mobile (paired PC only) | Manager, Cashier | PC status, own shift and permitted alerts, agent button |
| Web | Business Owner | All own shops side by side, online status, sales and reports, users, devices, API cost per shop |
| Web | Shop Owner | One shop: summary and reports, users, devices, agent access status, API cost |
| Web | Project Owner | Platform overview, shops and devices by ID, access approvals, total API cost, developer and tester accounts, health |
| Web | Developer | Health, request logs, errors, latency, tokens, tester accounts, approvals if granted |
| Web | Tester | Limited read-only errors and latency for assigned test shops |

- Desktop and mobile dashboards show nothing about testing or development.
- Cashiers have no web dashboard.
- You may adjust the web UI slightly so it is clear that **sign in and sign up lead to the dashboard**, meant for those who manage shops, devices or the platform. Public sign up is only for Business and Shop Owners. Platform accounts are invite-only. Testers sign in with accounts created for them.
- Replace the old Developer Console and logs view with the platform dashboards. Platform views show metadata only: no query or response text, customer data or business figures.
- Business figures on web come live from the Shop PC and are not stored on the server.

## Priority 5 — Remaining features

1. Analytics exactly as in A25.
2. Schema page with graphical and AI-assisted builders (A19).
3. Setup wizard and dismissible tutorials (A17).

## Priority 6 — Urdu handwritten ledger OCR (optional)

Not compulsory; start only after everything above. Run locally on the Shop PC with a compact CPU engine, capture from mobile or batch upload on desktop, flag uncertain values, and import only after review and approval (A18).

## Priority 7 — WhatsApp integration (last)

Build A15.4 after all other work. Tell me the provider and cost before adopting it.

## Reporting

After each module, briefly: what I can click, what happens, what is not working and what is UNVERIFIED.

**Start with the audit.**

---

# Feature reference (intended behavior)

Each feature has an acceptance statement and three cases describing expected behavior. Check what exists first. A15.1 and A15.3 are built only if already present or I approve. A15.2 offline operation is required. A15.4 is built last. Where the tasks above are stricter or newer, they win.

Cross-cutting principle for all edges: Desktop, Mobile, Web and the Agent must use the same business rules and authorization model, and must never produce different financial or inventory results.

## A4. Database architecture

### 4.1 Core Database (identity and system metadata only)

May hold: usernames/auth info, password hashes, roles and permissions, account status, shop identities, device registrations, pairing metadata, platform and business account info. Business transactions, customer ledgers, inventory, sales and financial records stay in the customer-controlled Shop PC database. Audit what is actually stored today.

**Acceptance:** As a customer, I can use the app while retaining my shop's business records on my own Shop PC, without requiring those records to be permanently uploaded to Oracle Cloud.

1. Complete a local sale → the transaction is stored in the configured local business database, not the Core Database.
2. Disconnect Oracle Cloud → ordinary local business operations remain available.
3. Inspect Core Database records → only intended identity and system metadata are stored.

### 4.2 Logs Database (operational observability, privacy-aware)

Captures metadata only: API requests, response status, latency, token consumption, model usage, cache hits/misses, sanitized errors/exceptions, service health, AI intent classification and query performance metrics, other development benchmarks. Never store passwords, API secrets, query or response text, or customer or financial data.

**Acceptance:** As a developer, I can inspect actual API usage, token consumption, latency, errors, and relevant AI performance metrics through the platform dashboard.

1. Perform an AI API request → the corresponding usage and latency metrics appear in Logs.
2. Trigger a controlled error → the error and relevant diagnostic metadata are recorded.
3. Inspect logs generated during a customer transaction → sensitive credentials and unnecessary business information are not exposed.

## A5. Remote connectivity and cloud relay

### 5.1 Architecture

Shop PC is the server; mobile and authorized web clients are remote clients. Order of preference: secure direct connectivity → secure P2P → encrypted cloud relay fallback. Relay must not become a permanent business-data store, must not need plaintext access (payloads end-to-end encrypted), must use strictly expiring temporary buffers, and must minimize connection metadata. Technologies may include WebRTC, STUN, TURN, secure WebSockets or the existing alternative; inspect the current implementation before choosing or replacing anything.

**Acceptance:** As an owner, I can communicate with my online Shop PC remotely, even when direct connectivity is unavailable, without permanently storing my business data in Cloud infrastructure.

1. Establish direct connectivity → Mobile successfully sends a request and receives a response.
2. Simulate NAT restrictions → the encrypted relay successfully forwards the request and response.
3. Inspect relay storage and traffic → business payloads are not persistently stored or exposed in plaintext.

### 5.2 QR pairing

Shop PC generates a pairing QR; mobile scans it. Pairing replaces login on mobile and works when phone and PC are on different networks. Requires unique shop and device identities, cryptographically secure pairing tokens, expiration, single-use credentials, device authorization, token revocation, secure reconnect, and protection against replay and unauthorized pairing. Only one pairing QR may be valid per shop at a time. The server may store pairing data that contains no PI/PII and relay the connection.

**Acceptance:** As an owner, I can securely pair a mobile device with the correct shop by scanning a QR code and revoke that device when necessary.

1. Generate QR codes on two PCs → the pairing credentials do not grant access to the wrong shop.
2. Reuse an expired or consumed pairing token → pairing is rejected.
3. Revoke a paired device → subsequent requests from it are rejected.

### 5.3 Connection availability

Mobile must clearly show: PC online, PC offline, connecting, reconnecting, relay unavailable, authentication expired, device revoked.

**Acceptance:** As a mobile user, I can understand whether my shop PC is available and whether my request is being processed.

1. Turn off the Shop PC → Mobile displays an unavailable state.
2. Restart the Shop PC → Mobile can reconnect through the authorized mechanism.
3. Interrupt connectivity during a request → the app reports the actual outcome without falsely claiming success.

## A6. Users, roles and access

Roles, ranks and dashboards are defined in the tasks above. Derive the exact Manager permissions from the current app and write them into the permission matrix, enforced in the backend.

### 6.1 Owner

Can access business reports, sales and transactions, inventory, customers and suppliers, cash and business balances, the agent remotely, and manage permitted business settings and users, without being physically at the shop.

**Acceptance:** As an owner, I can access my shop's authorized business information remotely without having to operate the shop computer physically.

1. Sign in as Owner on web, or open an Owner-paired phone → authorized business information is available.
2. Request a report while the Shop PC is online → the current local data is returned.
3. Shut down the Shop PC → the system accurately reports that live business data is unavailable.

### 6.2 Admin / Manager

Operational users. Permissions are configurable and never automatically include every Owner privilege. May manage permitted staff, inventory, sales, purchases and other operational functions.

### 6.3 Cashier

A normal shop employee operating the POS: search and select products, create and complete sales, accept permitted payment methods, manage the cart, hold and resume sales, handle permitted customer transactions, access the agent for authorized tasks. A cashier never automatically receives owner-level access to financial reports, privileged settings, account management or security-sensitive operations.

### 6.4 Platform roles

Project Owner, Developer and Tester manage the platform according to rank. Their access is separate from business access and never includes shop business databases.

### 6.5 Account management

**Acceptance:** As an authorized account administrator, I can create, modify, deactivate, and assign roles to users according to my permissions.

1. Create a Cashier account → it can access permitted checkout functions.
2. Attempt to grant a restricted role without authorization → the operation is rejected.
3. Deactivate an account → subsequent authenticated requests are denied.

## A7. Point of sale and checkout

### 7.1 Product search and barcode scanning

**Acceptance:** As a cashier, I can find a product by name, SKU, or barcode and add the correct product to the active sale.

1. Search an exact product name → matching products appear.
2. Scan a registered barcode → the correct product is added once.
3. Search an unknown SKU or barcode → no unrelated product is added and a clear not-found message appears.

### 7.2 Cart and quantity management

**Acceptance:** As a cashier, I can add multiple products, change quantities, remove items, and see cart totals update correctly.

1. Add two products with different quantities → line totals and subtotal are correct.
2. Increase and decrease a quantity → totals recalculate correctly.
3. Remove an item → it disappears and is excluded from the total.

### 7.3 Discounts, tax and totals

**Acceptance:** As an authorized cashier, I can apply item-level and order-level discounts and configured taxes while the POS calculates the correct payable amount.

1. Apply a discount to one item → only that item is discounted.
2. Apply an order discount → the order total changes without modifying product prices.
3. Apply tax and discount together → the final amount follows the configured calculation rules.

### 7.4 Payment methods and split payments

Supported examples: cash, card, bank transfer, configured digital wallets.

**Acceptance:** As a cashier, I can record payments using configured methods, including combinations of payment methods.

1. Pay a complete sale in cash → sale is marked paid and cash received is recorded.
2. Split a PKR 1,500 sale into PKR 1,000 cash and PKR 500 digital → both tenders are recorded correctly.
3. Enter payments exceeding the payable amount → the system handles change correctly or rejects invalid payment entry.

### 7.5 Hold and resume sale

**Acceptance:** As a cashier, I can temporarily hold an unfinished cart and resume it later without losing its products or quantities.

1. Hold a multi-item cart → it is saved and removed from active checkout.
2. Resume the cart → its original items and quantities are restored.
3. Complete or cancel the held sale → it no longer appears as an active held transaction.

### 7.6 Receipts and printing

**Acceptance:** As a cashier, I can issue a receipt for a completed sale, view it again, and print it through a configured printing mechanism.

1. Complete a sale → receipt contains a unique reference, products, quantities, totals, payment and date.
2. Reopen the sale → the same receipt details are available.
3. Printing fails → the application reports the failure without duplicating the sale.

### 7.7 Sale cancellation, refunds and exchanges

**Acceptance:** As an authorized user, I can cancel eligible sales, process refunds, and exchange items while preserving the original transaction and recording the adjustment.

1. Cancel an eligible unpaid transaction → it is marked cancelled and excluded from completed sales.
2. Refund one item from a multi-item sale → refund amount and returned stock are correct.
3. Exchange an item for a higher-priced item → both movements are recorded and only the difference is charged.

## A8. Product and inventory management

### 8.1 Product and category management

**Acceptance:** As an authorized user, I can create, view, edit, deactivate and organize products into categories without losing historical sales records.

1. Create a product → it appears in product lists and search.
2. Edit its name or category → updated details appear in future transactions.
3. Deactivate a product with historical sales → it cannot be sold as active, but its history remains intact.

### 8.2 Product identifiers, details and images

**Acceptance:** As an authorized user, I can maintain product names, SKUs, barcodes, descriptions, images and other supported information.

1. Save a product with a unique SKU and barcode → both identifiers retrieve the correct product.
2. Enter a duplicate identifier → the system prevents ambiguous duplication.
3. Update an image and description → saved details appear in the product record.

### 8.3 Prices and product variants

**Acceptance:** As an authorized user, I can maintain purchase and selling prices and manage distinct sellable variants such as size, color and pack size.

1. Set purchase price PKR 80 and selling price PKR 100 → both values persist correctly.
2. Create two sizes of one product → each variant can be selected and tracked independently.
3. Change a selling price → new sales use the updated price while previous receipts retain historical prices.

### 8.4 Units of measure

**Acceptance:** As an authorized user, I can sell products in supported units such as pieces, boxes, kilograms and dozens, with configured conversions.

1. Sell two dozen where one dozen equals 12 pieces → stock decreases by 24 base units.
2. Receive three boxes where one box equals 10 pieces → stock increases by 30 base units.
3. Attempt an invalid conversion → the system rejects it without incorrect stock changes.

### 8.5 Stock deduction and adjustments

**Acceptance:** As an authorized user, I can see inventory update automatically after sales, purchases, returns and authorized manual adjustments.

1. Sell three units from stock of 10 → available stock becomes seven.
2. Receive five purchased units → stock increases only after receipt confirmation.
3. Record two damaged units → stock decreases by two and the reason is recorded.

### 8.6 Stock movement history

**Acceptance:** As an owner, I can inspect stock movement history and identify the quantity change, reason, time and responsible user.

1. Open history after a sale and purchase → both movements appear correctly.
2. Open a manual adjustment → its reason and responsible user are visible.
3. Reconcile opening stock with recorded movements → calculated closing stock matches the inventory balance.

### 8.7 Low-stock alerts and inventory valuation

**Acceptance:** As an owner, I can set reorder thresholds, view low-stock and out-of-stock products, and inspect inventory valuation using the configured costing method.

1. Set a reorder level of five and reduce stock to four → product appears in low-stock items.
2. Reduce stock to zero → product is identified as out of stock.
3. Open inventory valuation → the value matches the selected costing method and quantities.

## A9. Purchases and suppliers

### 9.1 Supplier profiles

**Acceptance:** As an authorized user, I can create and maintain supplier names, contact details, addresses and business notes.

1. Create a supplier → it becomes available during purchase creation.
2. Edit contact details → updated information appears on the profile.
3. Deactivate a supplier with historical purchases → previous records remain accessible.

### 9.2 Purchase orders

**Acceptance:** As an authorized user, I can create, edit, review and track purchase orders containing suppliers, products, quantities and expected costs.

1. Create an order with two products → total is calculated correctly.
2. Edit an unreceived order → revised quantities and totals persist.
3. Receive an order → duplicate receiving cannot increase stock twice.

### 9.3 Receiving stock and supplier invoices

**Acceptance:** As an authorized user, I can record goods actually received, compare them against the purchase order and attach or record supplier invoices.

1. Receive the full order → stock increases by the received quantity.
2. Receive fewer units than ordered → only received units enter stock.
3. Record an invoice → supplier, invoice amount and purchase reference are linked.

### 9.4 Supplier payments and balances

**Acceptance:** As an owner, I can record full or partial supplier payments and view outstanding payable balances.

1. Pay PKR 60,000 against PKR 100,000 payable → balance becomes PKR 40,000.
2. Pay the remaining PKR 40,000 → payable becomes zero.
3. Record a payment against a selected supplier → it is linked to the correct supplier and reference.

### 9.5 Purchase returns

**Acceptance:** As an authorized user, I can return purchased goods and record the corresponding inventory and supplier payable or credit adjustments.

1. Return two eligible received units → stock decreases by two.
2. Record a supplier credit → outstanding payable decreases or credit increases correctly.
3. Attempt to return more than the eligible quantity → the system blocks it or requires a controlled exception.

## A10. Customers and credit sales

### 10.1 Customer profiles and purchase history

**Acceptance:** As a cashier or owner, I can create customer profiles and view their contact information, purchases, payments and outstanding balance.

1. Create a customer with a phone number → customer becomes available at checkout.
2. Complete a customer sale → it appears in purchase history.
3. Open the customer profile → outstanding balance matches the customer ledger.

### 10.2 Credit sales (udhaar) and customer ledger

**Acceptance:** As a cashier, I can complete a sale partly or fully on credit and have the unpaid amount recorded against the selected customer.

1. Record a PKR 5,000 credit sale → balance increases by PKR 5,000 and stock decreases correctly.
2. Record PKR 2,000 payment → outstanding balance becomes PKR 3,000.
3. Open the ledger → sale and payment appear as separate dated entries with a traceable balance.

### 10.3 Customer payments, limits and discounts

**Acceptance:** As an authorized user, I can record customer payments, configure credit limits and apply eligible customer-specific discounts.

1. Record a partial payment → balance decreases by the exact amount.
2. Attempt a sale above the credit limit → system blocks it or requests an authorized override.
3. Apply a customer discount → correct discount appears in the receipt and sale record.

### 10.4 Customer returns

**Acceptance:** As an authorized user, I can process customer returns and correctly adjust refunds, customer balances and inventory according to the return condition.

1. Return a resalable item → stock increases and refund/credit adjustment is recorded.
2. Return a damaged item → it is not added to sellable stock without authorization.
3. Return an item from a credit sale → customer outstanding balance adjusts correctly.

## A11. Payments, cash and reconciliation

### 11.1 Payment method configuration

**Acceptance:** As an owner, I can configure payment methods accepted by the shop, including cash, card, bank transfer and supported digital wallets.

1. Enable or disable a payment method → checkout displays only enabled methods.
2. Record a JazzCash, Easypaisa or bank transfer payment → it is categorized correctly.
3. View payment totals → each transaction appears exactly once in its correct category.

### 11.2 Cash drawer and opening/closing balances

**Acceptance:** As a cashier, I can open a shift with starting cash, record cash movements and close the shift with an actual cash count.

1. Open a shift with PKR 10,000 → opening balance is recorded.
2. Record PKR 3,000 cash sales and PKR 500 cash expense → expected cash becomes PKR 12,500.
3. Close with PKR 12,300 counted → system reports a PKR 200 shortage.

### 11.3 Refund tracking and cash reconciliation

**Acceptance:** As an owner, I can review payments and refunds by method and compare expected cash against counted cash.

1. Refund PKR 500 in cash → cash movement and refund report both reflect PKR 500.
2. Review a shift with cash and digital sales → expected cash excludes non-cash payments.
3. Reopen a closed shift → same reconciliation figures and variance are displayed.

## A12. Expenses, income and business ledger

### 12.1 Expense recording

**Acceptance:** As an owner or authorized user, I can record expenses with amount, date, category, payment method and optional notes or evidence.

1. Record PKR 2,000 electricity expense → it appears in expenses and relevant cash/bank balance.
2. Filter by category and date → only matching entries appear.
3. Edit or reverse an incorrect expense with authorization → changes are traceable and totals update.

### 12.2 Additional income

**Acceptance:** As an owner, I can record non-sale income separately from product sales revenue.

1. Record PKR 1,000 additional income → it appears separately from product sales.
2. Filter by date → correct entries and totals appear.
3. Reverse an incorrect entry → reports and balances are corrected with an audit trail.

### 12.3 Cash flow and business balances

**Acceptance:** As an owner, I can view cash/bank inflows and outflows, customer receivables, supplier payables and recorded business balances.

1. Record a cash sale, expense and supplier payment → cash balance reflects all three.
2. Record a credit sale and supplier credit purchase → receivables and payables increase separately.
3. Compare opening balance and movements against closing balance → figures reconcile.

### 12.4 Profit and loss

**Acceptance:** As an owner, I can view revenue, cost of goods sold, gross profit, operating expenses and net profit for a selected period using clearly defined accounting rules.

1. Sell an item for PKR 100 with cost PKR 70 → gross profit is PKR 30.
2. Add PKR 10 operating expense → net profit becomes PKR 20.
3. Refund the sale → the report reflects the reversal correctly.

## A13. Reports and analytics

Deterministic reports from actual stored data only. They are not predictive analytics and not AI recommendations.

### 13.1 Sales reports

**Acceptance:** As an owner, I can view and filter daily, weekly and monthly sales totals and transaction details.

1. Complete two sales on the same day → both appear exactly once.
2. Select a date range → only matching sales are included.
3. Cancel or refund a sale → report reflects the configured net-sales treatment.

### 13.2 Product performance

**Acceptance:** As an owner, I can compare products by quantities sold, revenue and selected date range.

1. Sell more units of Product A than Product B → A ranks higher by quantity.
2. Select a period with no sales for Product C → it is correctly identified.
3. Switch ranking from quantity to revenue → ranking recalculates.

### 13.3 Inventory reports

**Acceptance:** As an owner, I can view current stock quantities, low-stock items, stock value and movement summaries.

1. Open inventory report → quantities match product stock records.
2. Filter by category → only matching products appear.
3. Compare movement summary against stock history → totals reconcile.

### 13.4 Payment reports

**Acceptance:** As an owner, I can compare sales and refunds by payment method over a selected period.

1. Record cash, card and digital payments → report categorizes totals correctly.
2. Select a date range → transactions outside the period are excluded.
3. Process a refund → the relevant payment method's net total adjusts.

### 13.5 Customer and supplier ledgers

**Acceptance:** As an owner, I can view dated transactions, payments, returns and running balances for customers and suppliers.

1. Open customer ledger → credit sales and receipts appear chronologically.
2. Open supplier ledger → purchases, returns and payments appear correctly.
3. Recalculate running balance → it matches the displayed outstanding balance.

### 13.6 Expense reports

**Acceptance:** As an owner, I can summarize expenses by category and date range and inspect underlying entries.

1. Record expenses in two categories → each category total is correct.
2. Filter by month → only that month's expenses appear.
3. Open a category total → its entries add up to the displayed amount.

## A14. Staff and operational management

### 14.1 Employee accounts and roles

**Acceptance:** As an owner, I can create staff accounts and assign roles controlling access to sales, refunds, prices, inventory, reports and settings.

1. Create a cashier → permitted checkout functions are accessible.
2. Cashier attempts a restricted setting → access is denied.
3. Owner changes a role → new permissions take effect.

### 14.2 User activity and audit logs

**Acceptance:** As an owner, I can inspect who performed important actions, what changed and when.

1. Change a product price → actor, timestamp and old/new values are recorded.
2. Process a refund → audit event links to its transaction and user.
3. Attempt an unauthorized action → it is rejected and security-relevant activity is recorded where supported.

### 14.3 Shift management

**Acceptance:** As an owner, I can see which cashier opened and closed each shift, its transactions, cash movements and closing variance.

1. Cashier opens a shift → it is linked to that cashier and opening time.
2. Cashier processes sales → transactions link to the active shift.
3. Cashier closes the shift → closing count, expected cash and variance persist.

### 14.4 Backup, export and recovery

Backups and exports stay on the Shop PC or on storage the owner chooses locally; never on the cloud.

**Acceptance:** As an owner, I can create backups, export business records in usable formats and restore data without silently losing or duplicating transactions.

1. Export sales and inventory → selected records and fields are present.
2. Restore a valid backup in a test environment → products, transactions and balances match.
3. Interrupt backup or restoration → failure is reported and last known good data is preserved.

## A15. Competitive features (15.1, 15.3 conditional; 15.2 required; 15.4 last)

### 15.1 Coupons and promotions

**Acceptance:** As an owner, I can create promotions with validity dates, eligibility rules, usage limits and discount conditions.

1. Apply a valid coupon → configured discount is applied.
2. Apply an expired or ineligible coupon → it is rejected with a clear reason.
3. Reach a usage limit → further use is prevented.

### 15.2 Offline operation and synchronization (REQUIRED, not optional)

The desktop app must work fully without internet because the Shop PC is the authoritative local server. With no internet, every local POS function (sell, hold/resume, credit and payments, stock, purchases, reports, receipts, shifts, backups) keeps working with mouse and keyboard only. Only internet-dependent features (agent and its API calls, voice, remote Mobile/Web access, cloud logging) stop, and they must show a clear offline state and fail safely without breaking the POS or corrupting data. Queued-sync behavior matters only where it already exists or multi-branch is approved. Mobile and remote web clients may be unavailable if the Shop PC or connectivity is unavailable. Where queued or synchronized operations exist, they must avoid duplication and conflicts.

**Acceptance:** As a cashier, I can continue permitted local checkout operations during an internet outage, and the system safely handles any queued remote operations when connectivity returns.

1. Disconnect internet and complete a cash sale → sale is saved locally and remains visible.
2. Restore connectivity → eligible queued operations synchronize once without duplication.
3. Create conflicting edits on supported devices → a defined conflict policy is applied without silent overwriting.

### 15.3 Multi-branch management

**Acceptance:** As an owner, I can manage multiple branches, assign users and inventory to each branch, transfer stock and compare branch performance.

1. Record a sale at Branch A → only Branch A stock and reports change.
2. Transfer 10 units from Branch A to Branch B → source and destination stock change according to the confirmed transfer workflow.
3. View consolidated reports → branch totals add up correctly without double counting.

### 15.4 WhatsApp integration

**Acceptance:** As an authorized user, I can send receipts, payment reminders, customer statements and order confirmations to verified WhatsApp numbers through a configured integration.

1. Send a receipt → correct receipt reaches the selected customer.
2. Send a balance reminder → message reflects the current outstanding amount.
3. Provider becomes unavailable → message is marked pending or failed and can be retried without duplicating a transaction.

## A16. AI agent and intelligence

**Core philosophy:** the agent lets ordinary shopkeepers use natural language instead of complicated screens. The AI understands what the user wants; deterministic application code decides how the operation is validated and executed. The agent is never the business logic engine. 

### 16.1 Intent identification and query construction

Requirements: identify intent; extract product, customer, supplier, date and amount references; resolve ambiguous entities; identify missing information; construct structured queries or action requests; validate the proposed operation before execution; ask for clarification whenever necessary.

**Acceptance:** As a user, I can ask a question or give an instruction in natural language, and the agent identifies my intent, extracts relevant entities and filters, and constructs the correct validated query or action request.

1. Ask “How much did I sell yesterday on credit?” → agent identifies the sales report, yesterday's date range and credit payment filter.
2. Ask “Find Ali's unpaid balance” when multiple customers are named Ali → agent asks which Ali.
3. Provide an invalid date or unknown product → agent requests correction instead of executing an incorrect query.

### 16.2 Action execution through approved POS tools

The agent can perform almost all ordinary operations an authorized user can perform in the desktop app: add or update products, search inventory, record stock adjustments, create customer records, record customer payments, create sales, access reports, retrieve customer and supplier balances, navigate modules, and other supported non-sensitive operations. All operations use the same deterministic business services as the normal UI. The LLM never performs financial calculations, never modifies database records directly, and never bypasses backend validation.

**Acceptance:** As an authorized user, I can describe an ordinary POS task and have the agent perform the supported operation using the same business rules and permissions as the normal application.

1. Ask “Record PKR 2,000 received from customer Ali” → agent resolves the customer, prepares the payment, obtains required confirmation and records it once.
2. Ask “Add three units of cooking oil to stock” → agent resolves the product and executes the approved stock adjustment.
3. Request an unauthorized or unsupported action → execution is rejected and business records remain unchanged.

### 16.3 Visible desktop interaction

For UI-oriented tasks the agent interacts with the actual frontend so the user can follow it: opening the required screen, navigating to a module, selecting an existing record, filling supported fields, clicking the appropriate controls, showing progress. It never fakes a visual interaction or claims to have clicked something it did not. For efficiency it may use approved application tools for data operations instead of clicking every control, but the visible UI must stay synchronized with the operation.

**Acceptance:** As a user, I can observe the agent navigating and interacting with the application when performing UI-oriented tasks, while receiving accurate feedback about what it is doing.

1. Ask the agent to open a sales report → the actual report screen opens.
2. Ask it to complete a supported non-sensitive workflow → visible application state and actual backend results agree.
3. Request a sensitive action → agent guides the user without performing the final action.

### 16.4 Understanding reports and explaining information

The agent explains information already displayed (what a sales graph represents, gross versus net sales, why a customer balance shows PKR 5,000, what a report's date range means, an inventory table), using the actual displayed values and their definitions. It does not invent explanations or give unsolicited recommendations.

**Acceptance:** As a user, I can ask the agent to explain a report, graph, table or business figure and receive an understandable explanation based on the actual displayed information.

1. Ask what a sales graph represents → agent explains its axes, period and metric.
2. Ask why a customer has an outstanding balance → agent retrieves and explains the relevant ledger entries.
3. Ask about an unavailable or ambiguous figure → agent identifies the missing information rather than inventing an explanation.

### 16.5 Sensitive and security-related actions

The agent never independently executes sensitive operations: changing critical security settings, granting privileged permissions, deleting important accounts, revoking privileged access, destructive database operations, changing critical authentication settings. It explains the operation and guides the user through the real interface; the authorized user performs the final action.

**Acceptance:** As an authorized user, I can receive step-by-step guidance for sensitive operations, while retaining control over the final action.

1. Ask the agent to delete an important account → agent explains the process and requires the user to perform the final action.
2. Ask the agent to grant privileged access → it cannot execute the operation directly.
3. Attempt the same operation through an unauthorized API request → backend rejects it.

### 16.6 Lightweight local intelligence and model selection

Target hardware: Intel Core 2 Duo, about 2 GB RAM, no dedicated GPU. Preferred order: (1) deterministic parsing and rules for straightforward operations, (2) compact CPU-friendly models only where they give measurable value, (3) configured external AI API for complex language understanding, (4) safe fallback and clarification when confidence is insufficient. Call the AI only when real intelligence is needed. Do not introduce large local LLMs, heavy embedding models, vector databases, continuous background inference, unnecessary agent frameworks, or multiple model calls for one straightforward operation.

**Acceptance:** As a shop owner, I can use AI-assisted interactions on modest hardware without making ordinary POS operations slow or requiring a powerful GPU.

1. Execute common supported intents on minimum hardware → local processing remains within agreed resource and latency limits.
2. Disable the internet → core POS operations remain functional.
3. Submit an unsupported local intent → agent requests clarification or uses an approved API fallback without inventing a result.

### 16.7 Agent memory and context management

Maintain short-term conversation context; retain selected entities and pending tasks; do not re-ask what is established; refresh live business information from the database; discard stale context; separate different users' contexts; never treat conversation memory as the source of truth for business data. Example: “Show Ali's balance.” then “What about his last five payments?” resolves “his” to the same Ali.

**Acceptance:** As a user, I can continue a multi-step request without repeatedly providing the same context, while the agent retrieves current business facts when required.

1. Ask for Ali's balance, then his last five payments → agent uses the same resolved customer.
2. Update Ali's balance through the POS → the next agent response reflects the updated database value.
3. Sign out or switch users → previous user's private context is not exposed.

### 16.8 Caching and API cost optimization

Cache reusable intent classifications, safe validated query plans and appropriate read-only results. Cache keys include user, permission, date range, filters and data version. Invalidate stale results when underlying records change. Never cache completed write operations as reusable actions. Use idempotency identifiers to prevent duplicate operations. Prefer lightweight local caching over another server. Measure API usage and cache effectiveness.

**Acceptance:** As an owner, I can repeatedly use AI-assisted queries with reduced unnecessary API consumption, while receiving updated results whenever relevant business data changes.

1. Repeat an eligible read-only query with unchanged data → a valid cached result is reused.
2. Record a new sale and repeat a related query → stale results are invalidated or refreshed.
3. Retry a write operation after a timeout → the transaction is not executed twice.

### 16.9 Language and clarification

Support Urdu, English, Punjabi and Pashto, including mixed-language input, and respond naturally in the language the user used. Low-confidence recognition triggers clarification.

**Acceptance:** As a shopkeeper, I can communicate with the agent in my preferred supported language and receive a response in the same language.

1. Ask the same question in Urdu and English → both return the same underlying business figures.
2. Use an unclear product name → agent asks which product is intended.
3. Submit speech that cannot be reliably interpreted → agent asks for clarification instead of executing an assumed action.

## A17. First-time setup and onboarding

### 17.1 Initial setup wizard

Runs entirely inside the desktop app, including shop creation, with no redirect to a website. Guides initial business details, owner account, default or custom database, required settings and any necessary initial configuration. Do not repeat setup for installations that completed it. Success criteria: setup launches when required; completed steps are retained; errors are understandable; incomplete setup is never falsely marked successful; restarting setup does not erase completed work.

**Acceptance:** As a first-time user, I can configure the app and initialize my business without manually editing configuration files or requiring technical knowledge.

1. Launch a fresh installation → setup wizard appears and can be completed.
2. Interrupt setup midway → restarting resumes or safely restarts the appropriate step.
3. Provide invalid database settings → setup reports the issue and does not mark initialization complete.

### 17.2 Interactive tutorials and onboarding

Contextual visual guidance: highlight navigation, explain the POS screen, show where inventory is managed, explain reports and common controls, show how to reach the agent. Hints are dismissible, clearly described, contextually placed, non-interrupting, and can be revisited.

**Acceptance:** As a first-time user, I can understand the major application sections through interactive guidance and dismiss or revisit tutorials when needed.

1. Open the app for the first time → initial guidance is available.
2. Dismiss a tutorial → it does not repeatedly interrupt normal use.
3. Reopen contextual guidance → it corresponds to the actual screen and controls.

## A18. Urdu handwritten ledger OCR

For shopkeepers with historical paper records. Capture: mobile camera photographs handwritten Urdu ledgers for processing. Extraction attempts: customer names, dates, amounts, debit and credit entries, transaction descriptions, running balances where identifiable, other relevant structured information, mapped to the configured business schema. Review before import: OCR never blindly inserts uncertain financial records; the user can view extracted data, correct text, amounts and dates, resolve uncertain customer identities, select records to import, and approve the final import. Import: approved records are inserted through the same validated application services and business rules as ordinary POS operations, with duplicate-import prevention and traceability to the source image where configured.

**Acceptance:** As a shop owner, I can photograph my handwritten Urdu ledger using my mobile, have the app extract its information into structured records, correct any recognition errors, and import the approved information into my business database.

Success criteria: images process within supported limits; extracted information is structured; uncertain values are identified; user corrections are preserved; financial records require approval before final import; duplicate imports are prevented; imported records trace to their source.

1. Photograph a handwritten Urdu ledger → system extracts structured customer and transaction information.
2. Submit unclear handwriting or an ambiguous amount → system flags the uncertain field for correction.
3. Correct and approve the extracted entries → database records match the final reviewed information without duplication.

## A19. Custom database schema builder

The app must not be permanently restricted to its default schema. Two ways to configure a supported custom structure:

**19.1 Graphical builder:** create tables, add and remove fields, choose supported data types, define required and optional fields, establish relationships, configure constraints, review the resulting schema, without excessive screens.

**19.2 AI-assisted builder:** the user describes the structure conversationally (for example “I want to maintain customers, their purchases, outstanding balances and payment history”). The agent understands the requirement, proposes tables, defines fields, identifies relationships, explains the structure, validates compatibility, presents it for approval, and applies the approved schema through deterministic database services. The AI never independently executes destructive schema changes.

**Acceptance:** As a shop owner, I can create a supported custom database structure through either a graphical interface or conversational AI assistance, review the proposed structure, and apply it after approval.

1. Create a customer table through the graphical builder → the table and fields are created correctly.
2. Describe a customer-ledger requirement to the agent → it proposes appropriate tables and relationships for review.
3. Attempt an invalid or destructive schema modification → it is rejected or requires the appropriate explicit approval.

## A20. User experience and simplification

The goal is not to reduce functionality but to reduce the effort to reach it: simple navigation, clear terminology, consistent layouts, appropriate grouping, fewer clicks, easy product and customer search, understandable forms, helpful error messages, consistent loading and success states, confirmation for destructive operations, proper Urdu and English text rendering, correct LTR/RTL handling, no broken layout when switching languages, accessible contextual help.

**Acceptance:** As a shopkeeper with basic computer skills, I can complete common tasks using clear labels, understandable errors and minimal unnecessary steps without losing access to advanced functionality.

1. Submit a required form with missing fields → the POS identifies the missing information.
2. Enter an invalid quantity or amount → the system explains the issue and prevents invalid posting.
3. Complete a standard sale → no unrelated setup or administrative screen is required.

## A21. Data consistency and transaction integrity

Every financial and inventory balance traces to underlying transactions: consistent transaction references, atomic operations where required, correct inventory movements, correct payment and ledger updates, duplicate-operation prevention, safe rollback, auditability, reliable recovery after interruption.

**Acceptance:** As an owner, I can trace financial and inventory balances to their underlying transactions, and the system prevents duplicate, partial or inconsistent postings.

1. Complete a sale → sale, payment, stock movement and ledger effects are correctly linked.
2. Retry a submitted transaction after a timeout → it is not posted twice.
3. Interrupt a transaction during processing → it either completes consistently or rolls back without mismatched balances.

## A22. Security and access control

Enforced across Desktop, Mobile, Web, Cloud, databases and AI tools: secure authentication, password hashing, session management, role-based authorization, per-shop data isolation, device authentication, secure pairing and revocation, encrypted communication, secure API access, SQL injection protection, secrets management, sensitive log redaction, backend-enforced permissions, audit trails.

**Acceptance:** As an owner, I can protect my business data through authenticated accounts, controlled device access and role-based permissions.

1. Open a protected screen without authentication → access is denied.
2. Cashier requests an owner-only report → access is denied unless explicitly authorized.
3. Log out or revoke a device → its previous credentials cannot continue accessing protected functions.

## A23. Performance and reliability

Target to benchmark, not to assume: Core 2 Duo CPU, 2 GB RAM, no dedicated GPU. Lightweight services, efficient queries, controlled memory, appropriate caching, no unnecessary background processes, responsive local POS, graceful AI fallback, reliable reconnection, database recovery, error reporting.

**Acceptance:** As a cashier, I can search products and complete normal transactions reliably on supported low-resource hardware, even when optional AI or remote services are unavailable.

1. Search a normal-sized product catalogue → results appear within the agreed performance target.
2. Complete repeated sales under expected workload → no transactions or stock movements are lost.
3. Restart after a completed sale or unexpected application shutdown → persisted transactions and balances remain consistent.

## A24. Scope boundaries (do not introduce)

- Demand forecasting, reorder suggestions and margin insights are IN scope, but only as the local, statistical, owner-facing features specified in A25. Nothing beyond A25 is added.
- Still excluded: LLM-generated insights or narratives, any ML or insight call to a cloud service or external API, business-strategy advice, product recommendations to customers, and orders placed automatically without the owner's action. The agent may explain an A25 result when asked, using the stored figures, and never invents analysis.
- Deterministic, user-configured alerts (low stock, out of stock, overdue balance, operational notifications) remain allowed and must stay rule-based.
- Do not build any feature that is not described in this specification.

**Final acceptance reminder:** a shopkeeper installs the app, completes guided setup and runs a working POS without technical knowledge; the Shop PC holds the authoritative data; the Owner reaches authorized information remotely while the Shop PC is online; cloud handles only identity, connection establishment, encrypted relay, the OpenAI proxy and metadata logging; the agent turns natural language into validated deterministic actions; Urdu, English, Punjabi and Pashto work; handwritten Urdu ledgers become reviewed, imported records; default or custom schemas work; everything stays secure, reliable and usable on modest hardware.

## A25. Advanced analytics (local, statistical, owner-facing)

These replace the old exclusions of forecasting, reorder suggestions and insights. They are deliberately simple: classical statistics that run on the Shop PC (Core 2 Duo, 2 GB RAM), not deep learning, not an LLM, not an API.

**Design rules for all of A25**

- Computed entirely locally. Results leave the Shop PC only to be displayed to authorized remote users over the encrypted connection, and are not stored elsewhere. No external model call, ever.
- Models: use the simplest method that backtests well. For forecasting: moving average and exponential smoothing with optional day-of-week seasonality, and Croston/SBA-style handling for slow, intermittent sellers. Choose per product by holdout backtest (for example WAPE/MAE) and fall back to a plain average when nothing beats it. Prefer the standard library or one small, benchmarked dependency; do not add heavy ML frameworks.
- Computation: on-demand for a single product, plus a low-priority idle/nightly batch for the rest. Results are stored with the data version they were computed from, shown instantly, and recomputed when relevant data changes. No continuous background inference. Measure time and peak RAM on the minimum-spec profile and record the numbers in `STATE.md`.
- Honesty: every result shows its data window, method, key inputs and assumptions. If history is too short or too sparse, say so and mark the result limited or rule-based. Never show false precision. Minimum-history thresholds are configurable and documented.
- Access: owner-facing. Visible to Owner by default; Managers only if the permission matrix grants it, enforced in the backend. Reachable on Desktop and through the Owner's remote Mobile/Web access using the compressed transport from Priority 1.
- Numbers come from the stored computations, never from an LLM. If the agent explains a result when asked, it reads the stored figures and method and adds no extra analysis. The wording is generated from the computed facts, not invented.
- Suggestions are advisory. Nothing is ordered, priced or changed automatically; the owner acts through the normal screens (for example creating a draft purchase order from a suggestion is fine, placing it is the owner's action).

### A25.1 Demand forecasting

**Acceptance:** As an owner, I can view demand estimates for products based on historical sales and understand the period and assumptions used.

1. Generate a forecast for a product with sales history → a forecast and covered period are displayed.
2. Select a product with insufficient history → the system identifies the limitation instead of presenting false precision.
3. Compare forecast with actual sales after the period → forecast and actual values can be reviewed together.

Implementation notes: forecasts are stored as snapshots (product, period, method, inputs, values) so test 3 can compare them with actual sales later. Show method and a plain-language accuracy indicator (the backtest error). Handle returns, cancellations, stock-outs (zero sales while out of stock must not be read as zero demand) and unit conversions correctly.

### A25.2 Smart purchasing and restock recommendations

**Acceptance:** As an owner, I can receive suggested reorder quantities based on stock levels, sales velocity, lead time, and configured safety stock.

1. Product is below its reorder point → a suggested reorder quantity is shown with its inputs.
2. Increase supplier lead time or safety stock → recommendation updates accordingly.
3. Product has no reliable sales history → recommendation is marked as limited or rule-based.

Implementation notes: reorder point = expected demand over lead time plus safety stock; suggested quantity = target cover minus (on hand plus already on order). Safety stock is either configured by the owner or derived from demand variability and a configured service level. Show every input (stock, on-order, velocity, lead time, safety stock, target cover) next to the result. Lead time is a per-supplier or per-product setting that the owner can edit.

### A25.3 Profit and margin insights

**Acceptance:** As an owner, I can identify products with low, negative, or changing margins using recorded cost and selling-price data.

1. Selling price falls below recorded cost → product is flagged as negative-margin.
2. Update purchase cost → margin insight uses the configured costing method.
3. Filter by period or category → only matching products are included.

Implementation notes: this is deterministic arithmetic, not a model. Margin uses the configured costing method and the recorded cost history. Flag negative, low (owner-configurable threshold) and changing (margin movement across periods, shown with the periods compared). Must reconcile with the profit-and-loss and inventory valuation figures.
