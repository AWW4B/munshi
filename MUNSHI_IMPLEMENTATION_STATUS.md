# Munshi — Implementation Status

Last updated: 2026-11-12. **No commits, pushes or pull requests were made.** Everything below is uncommitted work in the local working trees.

## 1. Product direction

The pasted brief and the two attached documents describe different products. The owner chose (2026-11-12): **build the brief** — a POS on the shop PC, a Windows connector agent, a cloud backend and a phone PWA — and carry over the documents' rules that apply to it:

- numbers only from query results (FR-AO-05, NFR-01)
- source rows with every answer (FR-QI-03)
- vetted catalogue queries first, constrained fallback second (FR-QI-01/02)
- roles and an append-only audit trail (FR-IA-02/04)
- khata, ageing, stock and expiry (FR-BC-01..06)

The WhatsApp gateway, server-side Urdu ASR/TTS, OCR and scheduled reminders are deferred. They need Meta, ASR and TTS credentials that were not available; see §8.

## 2. Architecture

```
Phone PWA ──HTTPS──► Munshi cloud (aiohttp, one service)
                       │  auth + tenancy + rate limits + quotas + audit
                       │  catalogue matcher ──► (no match) Claude planner → JSON spec
                       │  validate_spec (allowlist)              [never SQL]
                       ▼
                     Agent gateway ◄══ outbound WSS ══ Shop PC: Munshi agent (Windows service)
                                                          │ validate_spec again
                                                          │ compile → parameterised SELECT over fixed dataset SQL
                                                          ▼
                                                   NexoPOS SQLite DB (opened read-only,
                                                   query_only, authorizer, timeout, row cap)
```

### Differences from the supplied diagram

| Supplied design | Built | Why |
|---|---|---|
| Central PostgreSQL ledger + read replica holds all shop data | The shop's own POS database stays the source of truth; the cloud stores no business data | The brief puts the POS on the shop PC. A cloud replica would add sync, conflict handling, storage cost and a larger breach surface for no v1 benefit. Live queries run through the agent. |
| Nine services, Redis, Kafka/Redis Streams, Kubernetes | One cloud service (modular packages) + one agent | Pilot scale is tens of shops. Module boundaries are code packages, not network hops. |
| Text-to-SQL fallback validated by a SQL checker | The LLM emits a **structured spec**, never SQL. The agent compiles it from an allowlist. | Validating arbitrary SQL is fragile. With a spec, there is no SQL from the network to parse, and the agent re-validates it. |
| Tenant isolation by PostgreSQL row-level security | Isolation by **routing**: each agent authenticates as one shop, and a user can only reach their tenant's shops | Each shop's data lives in its own database on its own PC. A wrong WHERE clause cannot leak another tenant's rows. |
| Grounding guard re-checks numbers in LLM wording | Answers are worded by code from result rows; the LLM never words numbers | Removes the failure mode instead of detecting it. |

### Data synchronisation decision (§8.1 of the brief)

| Option | Freshness | Works offline | Cloud cost | Verdict |
|---|---|---|---|---|
| Direct read-only queries through the agent | Live | No (shop PC must be online) | Minimal | **Chosen for v1** |
| Periodic full sync to a cloud DB | Stale by interval | Yes | Storage + compute per shop | Rejected for v1 |
| Incremental CDC sync | Near-live | Yes | Highest complexity | Not justified yet |
| Hybrid | Live + fallback | Partly | Medium | Revisit if pilots show frequent PC downtime |

When the PC is off, the phone gets a clear "your shop computer is offline" message. A replica is only worth building if pilot data shows owners need answers while the PC is off.

### Database compatibility (§8.2)

The NexoPOS setup code supports SQLite and MySQL only (`app/Services/SetupService.php`); its Windows bundle uses SQLite. The agent targets **SQLite only**. A MySQL dialect would mean a second `datasets.py` and a different read-only mechanism (a SELECT-only DB user). That is deferred until a MySQL customer exists.

## 3. Repository audit and foundation choice

Source-level audits of shallow clones, read 2026-11-12. Nothing from the clones was executed except the chosen foundation.

| | NexoPOS 6.3 | Open Source POS 3.4 | InvoicePlane 1.7 | ERPNext 17-dev |
|---|---|---|---|---|
| Stack | PHP 8.2 / Laravel 12 / Vue 3 | PHP 8.2 / CodeIgniter 4 | PHP / CodeIgniter 3 | Python 3.14 / Frappe |
| DB | SQLite, MySQL | MySQL/MariaDB | MySQL (MyISAM, so transactions are no-ops) | MariaDB (Postgres/SQLite experimental) |
| Windows shop PC | Yes (SQLite) | WAMP only | WAMP only | No native support; needs WSL/Docker plus ~6 services |
| Customer credit | credit limit, owed amount, unpaid/partial orders | none | invoice balances only | full, but tied to double-entry GL |
| Batches/expiry | expiry on purchase lines only | none | none | full (FEFO) |
| Extensibility | module system, events, hooks | fork only | fork only | separate Frappe apps |
| API | REST (Sanctum) | none | none | REST/RPC |
| Tests | ~300 feature tests | ~470 DB tests | none | ~8,200 |
| Licence | **GPL-3.0** (composer.json wrongly says MIT) | MIT **+ mandatory unmodifiable opensourcepos.org footer** | MIT + trademark; bundles GPL-2.0 mPDF | **GPL-3.0** (Frappe MIT) |

Weights, scored against Munshi's needs:

| Weight | Dimension |
|---|---|
| 20% | functional fit |
| 15% | Windows/SQLite deployability |
| 15% | extensibility without forking |
| 15% | licensing |
| 10% each | code quality, schema clarity for the agent, security |
| 5% | developer experience |

**Selected: NexoPOS.**

- It is the only candidate that runs natively on a Windows shop PC with SQLite.
- It already models credit sales and amounts owed.
- Its module system lets Munshi add features without editing core.

**Licence consequence:** the POS, including `modules/Munshi`, is GPL-3.0. Customers must receive its source; selling installation and support is still allowed.

**What stays proprietary:** the agent, the cloud and the PWA. They are separate programs that read the database or talk over the network, and import no NexoPOS code. *Have counsel confirm this line before commercial release.*

**Borrowed as patterns, not code:**

- ERPNext: immutable ledger thinking, ageing buckets as SUM(CASE…) over a party sub-ledger, credit-limit check.
- InvoicePlane: derived balances recomputed from source rows.
- OSPOS: append-only inventory history.

## 4. Repository layout and modules

| Path | Module | Branch (worktree) | Status |
|---|---|---|---|
| `pos/` | NexoPOS 6.3.0 fork (upstream commit `ba93509`, 2026-11-06) | `munshi/module/pos-core` | Done: installed on SQLite, demo data, serves |
| `pos/modules/Munshi/` | Audit trail (hash-chained), audit verifier, credit-sale seeder | `munshi/module/pos-core` | Done, 4 PHPUnit tests |
| `protocol/` | Dataset allowlist + query spec validator (shared) | `munshi/module/sql-security` | Done |
| `agent/` | Compiler, sandboxed executor, WSS client, DPAPI secrets, staged updater, Windows service, CLI | `munshi/module/windows-agent` | Done (service registration not run: needs admin) |
| `cloud/munshi_cloud/{store,security,api}.py` | Auth, sessions, lockout, roles, tenants, quotas, audit | `munshi/module/auth-multitenancy` | Done |
| `cloud/munshi_cloud/gateway.py` | Agent gateway | `munshi/module/agent-gateway` | Done |
| `cloud/munshi_cloud/{catalogue,numbers,planner,answers}.py` | AI query layer | `munshi/module/ai-query` | Done (live LLM call not run: no API key) |
| `cloud/munshi_cloud/static/app/`, `static/common/` | Phone PWA (browser speech in/out where supported) + shared JS | `munshi/module/mobile-frontend` | Done, verified in browser |
| `cloud/munshi_cloud/static/admin/` + admin API | Systoso dashboard: tenants, shops, users, enrollment, agents, usage, audit | `munshi/module/admin-dashboard` | Done, verified in browser |
| `tests/`, `pyproject.toml`, `conftest.py` | End-to-end and live tests | `munshi/module/testing-deployment` | Done |

Not created as branches, because nothing was built for them in v1: `synchronization` (no replica, see §2) and `billing-monitoring`. Usage quotas, usage reporting and agent health are inside the cloud modules; there is no payment collection.

Each module branch is a git worktree under `../munshi-worktrees/<module>`, branched from `main` at `d7986da`, with that module's files copied in as **uncommitted** changes. The branch → files mapping is in the table above; every new file belongs to exactly one module.

**The integrated, tested system is this `main` working tree.** The module worktrees are isolated slices for review and history; a slice on its own does not run, because the cloud modules import each other and everything imports `protocol/`. Suggested commit order, if you commit per module:

1. `sql-security`
2. `windows-agent`
3. `auth-multitenancy`, `agent-gateway`, `ai-query`
4. `mobile-frontend`, `admin-dashboard`
5. `testing-deployment`
6. `pos-core`

After editing a file in `main`, refresh the slices with the copy script (`make_worktrees.sh`, kept in the session scratchpad) or by copying that file into its worktree.

## 4a. `/simplify` review (run after integration)

Four reviewers looked at reuse, simplification, efficiency and altitude. Applied:

- **Units:** catalog columns carry units (`pkr`/`count`/`days`), and `validate_spec` returns `output_types`. The server and phone format values from those types instead of guessing from column names. This also fixes counts shown as rupees and 0/1 booleans.
- **Validator:** `validate_spec` now raises only `SpecError` for any input (unhashable values included). The agent replies to every request, so the cloud never waits out a timeout.
- **Single sources:** relative dates, version parsing and WebSocket message names/limits now live in `munshi_protocol`, and the planner prompt is built from the protocol constants.
- **Compiler:** returns a `CompiledQuery` carrying `limit`; the executor no longer reads the limit back from the parameter list.
- **Matcher:** uses whole words, and takes the amount next to its comparison phrase, so "top 5 … more than 50k" means 50,000. A catalogue query missing its amount asks for it instead of returning everything.
- **Gateway:** one request helper that always cleans up pending requests; no database write on every query; a failed token rotation returns 504 instead of 500.
- **Store:**
  - The tenant listing takes 3 queries instead of N+1.
  - WAL with `synchronous=NORMAL`.
  - One month-start helper.
  - A tenant-scoped agent lookup.
  - Dead code removed.
- **API:**
  - scrypt runs off the event loop.
  - Logging for each question goes through one helper.
  - The password policy is defined once (12 characters) and served to the admin UI.
  - The rate limiter evicts idle keys.
  - The planner's system prompt is marked for prompt caching.
- **Frontend:** shared `static/common/common.js`. Admin polls only agent status, skips polling while the tab is hidden, and no longer wipes half-typed forms. The phone app prepends new history locally.
- **POS module:** one `orderSnapshot()` shared by the order listeners. It works with the plain object NexoPOS passes on deletion, and a test covers that case.
- **Tests:** shared fakes and helpers live in the root `conftest.py`. The update test serves packages from a separate download server instead of mutating a running router.

Not applied, as deliberate trade-offs:

- An async store or aiosqlite, and a per-tenant in-memory quota counter. These are not needed for a single-instance pilot; they belong with the PostgreSQL move in §7.
- Index-friendly rewrites of the `sales`/`customer_balances` dataset SQL. Correct today and within the 5 s timeout; revisit with real shop data volumes.
- Replacing the six small POS listener classes with one subscriber. NexoPOS's guidance is to rely on listener discovery rather than manual registration.

## 5. Security measures

- **Query path:**
  - The LLM never writes SQL.
  - Specs are allowlist-validated in the cloud and again in the agent.
  - All values are bound parameters.
  - Identifiers come only from the catalog.
  - Row limits of ≤ 500 and truncation are flagged.
- **Shop-side enforcement, independent of the cloud:**
  - The SQLite file is opened `mode=ro`.
  - `PRAGMA query_only`.
  - An authorizer allows only SELECT, reads of 13 listed tables and a short function list.
  - Password, token and email columns are denied even to reviewed SQL.
  - A 5 s progress-handler timeout and at most 2 concurrent queries.
- **Agent identity:**
  - Enrollment uses a one-time 24 h code.
  - A 256-bit token is stored DPAPI-encrypted (machine scope); the cloud keeps only its SHA-256.
  - Rotation is two-phase (old token valid until the agent acks).
  - Revocation closes the socket and refuses reconnects.
  - Protocol and catalog version gate; minimum agent version gate.
- **Users:**
  - scrypt password hashes.
  - Opaque session tokens (hashed at rest, 7-day expiry, revocable).
  - 5-failure lockout and a per-IP login rate limit.
  - Constant-work login for unknown usernames.
  - Role checks on every endpoint (staff vs owner/accountant/viewer).
  - Tenant suspension kills sessions and disconnects agents.
- **Web:**
  - Strict CSP (no inline script), `nosniff`, `frame-ancestors 'none'`, `no-referrer`.
  - `no-store` on API responses; HSTS when served over TLS.
  - 64 KB body cap.
  - All dynamic text is rendered with `textContent`.
- **Audit:**
  - The cloud `audit_log` is append-only, enforced by triggers.
  - Every question is logged with route, spec, status and model.
  - POS-side `munshi_audit_log` is SHA-256 hash-chained; `php artisan munshi:audit-verify` detects edits and deletions.
- **No secrets in source.** Local dev credentials are generated into `.dev/credentials.txt`, which is git-ignored.

## 6. Tests executed (actual results)

| Suite | Command | Result |
|---|---|---|
| Protocol, agent, cloud unit + end-to-end | `.venv/Scripts/python -m pytest -q` | **96 passed, 4 skipped** (the 4 live-LLM tests need `ANTHROPIC_API_KEY`) |
| NexoPOS Munshi module | `php artisan test --compact modules/Munshi/Tests` | **4 passed**; Pint clean |
| Manual, after `/simplify` | Restarted cloud and agent; phone app "Top products" shows sales value in Rs and quantity as a count (units from the catalog); admin page loads roles and the password policy from the API | Pass |
| Manual, browser | phone PWA login → "Udhaar ageing" and a Roman-Urdu question answered from the live NexoPOS DB via the running agent; 375 px layout has no page-level horizontal scroll | Pass |
| Manual, browser | admin dashboard shows tenant, live agent (online, v1.0.0), usage and audit | Pass |
| Manual | NexoPOS `/sign-in` served by `php artisan serve` | 200 |

The end-to-end tests run the real aiohttp cloud and the real agent over WebSocket against a copy of the installed NexoPOS database. Against the brief's §13 list:

| # | Brief item | Result |
|---|---|---|
| 1 | Local POS install | Done, scripted below |
| 2 | Agent auto-start | Service code written; registration needs admin, **not run** |
| 3 | Authenticated outbound connection | Tested |
| 4 | Phone login | Tested (API + browser) |
| 5 | Question reaches the cloud | Tested |
| 6 | Structured query generated | Tested with a stubbed Claude client; live call **not run** (no `ANTHROPIC_API_KEY`) |
| 7 | Query validated | Tested |
| 8 | Routed to the correct agent | Tested |
| 9 | Read-only execution | Tested; writes, `sqlite_master`, secret columns, ATTACH and `load_extension` are all refused |
| 10 | Results returned | Tested |
| 11 | Results displayed | Browser |
| 12 | Tenant isolation | Tested |
| 13 | Unauthorized queries rejected | Tested in cloud and agent |
| 14 | Disconnect and reconnect | Tested |
| 15 | Update stage, checksum, downgrade refusal, rollback; version gate | Tested |

## 7. Known issues and limitations

- **Live Claude call not run.** Set `ANTHROPIC_API_KEY` and run `python -m pytest tests/test_live_llm.py -m live_llm`. The planner uses `claude-opus-5-5` at effort `low`, with server-side refusal fallbacks (`fallbacks: "default"`) enabled.
- **Windows service not registered here** (shell not elevated). Steps in §9.
- **Update packages are verified by a SHA-256 announced over the authenticated TLS channel, not by a code signature.** Add Authenticode or Ed25519 signing before wide rollout.
- **Cloud store is SQLite with one connection; the rate limiter is in-process.** Fine for a single instance. Moving to PostgreSQL and a shared limiter is required before running several cloud instances. `store.py` is the only module to replace.
- **Browser speech uses the phone's built-in recognisers and voices.** Urdu quality varies by device. Server-side Urdu ASR/TTS and WhatsApp are deferred.
- **Not built in v1:**
  - pharmacy batch numbers (NexoPOS has expiry per purchase line, which the `expiring_stock` dataset uses);
  - Excel import (NexoPOS has CSV export only);
  - voice data entry with read-back (all v1 phone features are read-only by design);
  - reminders and briefings.
- **The cloud must be served behind TLS** (reverse proxy) in production; the agent then uses `wss://` automatically.

## 8. Requirements traceability (summary)

| Requirement | Status |
|---|---|
| FR-QI-01 catalogue queries | Done (13 vetted queries) |
| FR-QI-02 constrained fallback | Done (structured spec) |
| FR-QI-03 answer + summary + source rows | Done |
| FR-QI-04/05 spoken explanation / charts | Partial: browser TTS of summary; no chart images |
| FR-AO-02/04 entity resolution, clarifying question | Partial: `contains` filters + planner "clarify" action |
| FR-AO-03 multi-turn context | Done (last 3 questions, 30 min) |
| FR-AO-05 no unsourced numbers | Done (code-worded answers) |
| FR-VP-03 spoken numbers | Done (lakh, hazaar, dhai, sawa, dedh…) |
| FR-BC-01/02/04/05 | Via NexoPOS + datasets: balances, ageing 0-30/31-60/60+, low stock, credit-limit flag |
| FR-BC-03 immutable ledger | Partial: NexoPOS mutates orders; the Munshi hash-chained audit log records every order and payment-status change |
| FR-BC-06 batches/expiry | Partial: expiry per purchase line; no batch numbers/FEFO |
| FR-IA-02 roles | owner/accountant/viewer + staff |
| FR-IA-04 audit | Done |
| FR-IA-05 export/delete | Not built |
| FR-CG-*, FR-VP-01/02/04 server ASR/TTS, FR-NS-*, FR-DI-* | Deferred (credentials / out of brief scope) |

## 9. Run, build and deploy

Development (from the repository root, Git Bash):

```bash
python -m venv .venv && .venv/Scripts/python -m pip install aiohttp anthropic pywin32 pytest pytest-aiohttp
```
```bash
.venv/Scripts/python -m pytest -q
```
```bash
PYTHONPATH="protocol;agent;cloud" MUNSHI_DB_PATH=.dev/cloud.sqlite .venv/Scripts/python -m munshi_cloud create-staff --username ops
```
```bash
PYTHONPATH="protocol;agent;cloud" MUNSHI_DB_PATH=.dev/cloud.sqlite .venv/Scripts/python -m munshi_cloud serve
```

Open `http://127.0.0.1:8080/admin/`, create a tenant, shop, owner and enrollment code, then:

```bash
MUNSHI_AGENT_HOME=.dev/agent PYTHONPATH="protocol;agent" .venv/Scripts/python -m munshi_agent enroll --cloud http://127.0.0.1:8080 --code XXXX-XXXX-XXXX --db pos/database/database.sqlite
```
```bash
MUNSHI_AGENT_HOME=.dev/agent PYTHONPATH="protocol;agent" .venv/Scripts/python -m munshi_agent run
```

The phone app is at `http://127.0.0.1:8080/app/`.

POS (needs PHP 8.3 with curl, fileinfo, gd, intl, mbstring, openssl, pdo_sqlite, sqlite3, zip, bcmath, sodium):

```bash
cd pos && php composer.phar install --no-dev && php artisan ns:setup --store_name="Shop Name" --admin_username=admin --admin_email=admin@example.com --admin_password=CHANGE-ME --language=en
```
```bash
cd pos && php artisan modules:enable Munshi && php artisan modules:migrate Munshi && php artisan serve --port=8000
```

Shop PC install (elevated PowerShell):

1. Install the POS as above.
2. Install the agent package:
   ```bash
   pip install ./protocol ./agent
   ```
3. Enroll it:
   ```bash
   python -m munshi_agent enroll --cloud https://<cloud-host> --code <code> --db <path\to\database.sqlite>
   ```
4. Register and start the service:
   ```bash
   python -m munshi_agent service install && python -m munshi_agent service start
   ```
   pywin32 needs its post-install step once:
   ```bash
   python Scripts/pywin32_postinstall.py -install
   ```

Cloud deploy: `pip install ./protocol ./cloud`, set `MUNSHI_DB_PATH`, `MUNSHI_HOST`, `MUNSHI_PORT`, `ANTHROPIC_API_KEY`, and optionally `MUNSHI_MIN_AGENT_VERSION` and `MUNSHI_AGENT_UPDATE_{VERSION,URL,SHA256}`. Run `python -m munshi_cloud serve` behind a TLS reverse proxy (nginx or Caddy) that forwards `/agent/ws` as a WebSocket.

Agent update package: zip the `munshi_agent/` and `munshi_protocol/` folders, publish it over HTTPS, and set the three `MUNSHI_AGENT_UPDATE_*` variables. Connected agents below that version stage it, restart under the service supervisor, and roll back automatically if the new version fails to authenticate twice.

## 10. Frontend (design system, experiences, and the backend contract)

Plain JavaScript modules and CSS, no build step and no dependencies, served from `cloud/munshi_cloud/static/`. Backend code, API contracts, databases and business logic were not changed.

### Look and feel

- "Hisaab, drawn to scale": ink on paper, actions in ink. Colour carries meaning and never stands alone: green is money in, blue is money out, terracotta is money owed (older debt is drawn denser), amber needs attention. Figures are drawn to one scale per view (Measure, Spine) and statuses are a glyph plus a word (Stamp).
- Fonts are bundled (OFL, in `static/common/fonts`): Source Sans 3 for English and every figure (tabular digits), Noto Nastaliq Urdu for Urdu reading text, Noto Naskh Arabic for compact Urdu (table cells, stamps, captions).
- Light and dark themes follow the device or the user's choice. Every text and background pair meets WCAG AA in both (checked by a test).
- Motion is limited to 120–220 ms ease-out: press feedback, menus, dialogs, and drawings that grow once when a page opens. Nothing animates on keyboard or high-frequency actions. `prefers-reduced-motion` keeps short fades and removes movement.
- English and Urdu (right-to-left, logical CSS properties throughout). All 535 interface strings have an Urdu translation in `common/strings-ur.js`. **A native Urdu speaker should review the wording.**

### Structure

| Path | What it is |
|---|---|
| `static/common/` | `tokens.css`, `base.css`, `components.css`, `lib.js` (DOM helper, dialogs, menus, tabs, formatters), `icons.js` (one 1.6 px stroke family), `i18n.js`, `voice.js`, `api.js`, `data.js` (data layer), `samples.js`, `answer.js` |
| `static/app/` | Sign-in and the shop app entry (`main.js`). After sign-in it picks the experience by width: under 720 px the mobile one, otherwise the desktop one |
| `static/app/mobile/` | The mobile experience: one screen to talk to Munshi. Mic in the thumb zone, type and photo as the two side actions, answers with source records, read-back and Yes / Change / No for entries |
| `static/app/desktop/` | The desktop console: Today, Ask, Customers, Money, Stock, Reports, Settings (shop, team, reminders and alerts, connections, privacy, plan, activity), Add menu (New entry, Import a file, Scan a bill) |
| `static/admin/` | The staff console: Overview, Customers, Shop computers, Usage and billing, Messaging, AI quality, Audit log |

### How unbuilt features are shown

Every screen is complete today. `common/data.js` tries, in order: the real endpoint, a bridge over the existing `/api/ask` catalogue queries (live shop data), then sample data. Sample data is used only when an endpoint answers 404/405/501 and is always tagged **Preview**. Changes made against unbuilt endpoints say "Preview only: nothing was saved." Set `CONFIG.allowSample = false` in `data.js` to ship without any sample data. When a backend endpoint starts answering, its screen goes live with no frontend change.

Live today: Today, Customers (ageing), Stock (low and expiring), Reports (sales and best sellers), Ask, activity (your questions), shop computer status, and all staff-console customer, shop, user, agent, usage and audit functions. Everything else is Preview until its endpoint exists.

The Today, Customers, Stock and Reports screens fill themselves by asking the catalogue questions on the owner's behalf (cached for 10 minutes, hidden from "Recent questions"). They count against the monthly question quota. A dedicated summary endpoint would remove that cost.

### Endpoints the screens expect

All JSON, authenticated, scoped to the signed-in tenant. The exact shapes are documented at the top of `common/data.js` and `admin/data.js`.

| Area | Endpoints |
|---|---|
| Customers and reminders | `GET /api/customers`, `GET /api/customers/{id}`, `POST /api/customers/{id}/credit-limit`, `GET\|POST /api/reminders` |
| Entries | `GET /api/entries?kind=`, `POST /api/entries/draft` (text or fields), `POST /api/entries/{id}/confirm`, `POST /api/entries/{id}/undo`, `GET /api/approvals`, `POST /api/approvals/{id}` |
| Stock and reports | `GET /api/stock`, `POST /api/stock/adjust`, `GET /api/reports`, `GET /api/explain` |
| Add data | `POST /api/import/preview`, `POST /api/import/commit`, `POST /api/scan` |
| Account | `GET\|POST /api/settings`, `GET /api/team`, `POST /api/team/invite`, `GET /api/activity`, `GET /api/plan`, `GET /api/connections`, `GET /api/setup`, `POST /api/data/export`, `POST /api/data/delete` |
| Staff | `GET /api/admin/overview`, `/messaging`, `/quality`, `/billing`, `POST /api/admin/agents/rollout` |
| Ask | `POST /api/ask` may also return `{ kind: "draft", draft }` when a spoken sentence is an entry, not a question |

### Tested

- `tests/test_frontend_assets.py` (10 checks): every import and asset resolves, the HTML is CSP-safe, no markup is ever built from data (`innerHTML` is only used for our own static icons), every interface string has an Urdu translation with matching placeholders, colour tokens meet WCAG AA, reduced-motion rules exist, and the server serves the frontend. The whole suite: 106 passed, 4 skipped (live Claude).
- In the in-app browser (Chromium): sign-in, mobile asking, records, typed voice-entry draft and menu sheet (375 px, light and dark, English and Urdu); every desktop route and tab (23) and every staff route (7) loaded with no script errors; Ask table, chart and Explain; customer drawer, reminder dialog, PIN-gated credit limit; New entry (say and fill-in) through review and confirm; import summary; dark mode; right-to-left on desktop and mobile.

### Not tested, so do not assume it works

- The microphone and spoken replies (the browser's speech API was not exercised); real Urdu recognition quality.
- A real phone, Safari, Firefox, and a tablet-sized viewport; installing the PWA; offline behaviour of the service worker.
- `prefers-reduced-motion` in a live browser (the CSS rules exist and are tested for presence only).
- Keyboard-only and screen-reader walkthroughs beyond focus styles, labels and landmarks being present.
- The NexoPOS point-of-sale screens themselves (the cashier UI at `pos/`) were not restyled. They are upstream's own Vue application; theming them needs NexoPOS's own build.

## 11. Integration phase (13 Nov 2026): AI, memory, speech, messaging and the missing endpoints

Full report: `docs/IMPLEMENTATION_REPORT.md`. Plan, decisions and setup checklist: `docs/blueprint/` (start at `00_README.md`).

**State:** 549 tests pass, 7 are skipped (live-provider tests; they need `OPENAI_API_KEY`). Offline evaluation: 72 of 72 deterministic cases pass; 45 cases that need a model are skipped, not counted as passes. Nothing that talks to OpenAI, xAI, Azure or WhatsApp has been run against the real service (no credentials); each is tested against scripted fakes of its documented request shape.

**What exists now**
- `aiconfig.py` is the only place that names a model, provider, key or threshold. `llm.py` (OpenAI, Anthropic), `speech.py` (xAI, Azure, per-language routing), `messaging.py` (Meta WhatsApp Cloud API, Twilio), all behind interfaces.
- `assistant.py` is the conversation pipeline behind `/api/ask`: language, memory context, interpretation (one model call), the confirmation gate, lookup or entry draft, answer wording with every figure written by code, request log.
- `memory/` implements semantic, episodic, procedural, thread, session and working memory, a supervising agent, a feedback loop and human-in-the-loop controls, and a compaction engine (triggered at the smaller of 60% of the context window and 8,000 tokens).
- `shopapi.py`, `reads.py`, `reminders.py`, `account.py`, `adminapi.py`, `imports.py`, `jobs.py` provide the endpoints the screens already called, replacing the sample data.
- `evals/` holds the evaluation cases, runner and benchmark. `telemetry.py` records every request and every model or speech call.

**Run**
```
python -m munshi_cloud check-config          # what is configured; verifies each configured provider; never prints a key
python -m munshi_cloud eval --mode offline   # deterministic cases, no model
python -m munshi_cloud eval --mode live      # needs the primary model's key; run once per candidate model
python -m munshi_cloud bench                 # measured latency and overheads
```
Copy `.env.example` to `.env`; it lists every setting. `.env` is git-ignored.

**Measured (in process, no network):** memory retrieval p95 5.4 ms; pipeline overhead for a catalogue question p95 2.9 ms. Model, speech and compaction latencies are not measured (no keys).

**Not done:** the developer monitoring portal (separate branch, waits for the main-line work to be committed); POS write-back (decision D4); recording retention; cookie sessions.

## 12. Developer monitoring portal (13 Nov 2026), branch `munshi/module/developer-portal`

A separate, opt-in plugin (`MUNSHI_PLUGINS=munshi_cloud.devportal`, `MUNSHI_DEV_PORTAL=1`) with its own accounts, sessions, audit log and UI at `/dev/`: request logs, token usage and cost, latency percentiles, errors, quality (confidence, confirmations, corrections, memory effectiveness), evaluation history and runs, compaction history, live feed. Roles `dev_viewer < dev_analyst < dev_admin`; text redacted for analysts; raw text only for admins with a recorded reason; append-only audit; IP allow-list.

- Full description, security design, API and deployment: `docs/DEVELOPER_PORTAL.md`.
- Tests: 31 in `cloud/tests/test_devportal.py` (opt-in, login/lockout, token isolation both ways, role matrix, audit immutability, redaction, reveal, KPI/usage/performance/error/quality numbers, filters and SQL safety, settings persistence, developer management, evaluation trigger, SSE). Full suite on the branch: 555 passed, 33 skipped (live-provider and NexoPOS-database tests).
- Verified in the embedded browser against a seeded database: sign-in and wrong-password message, all nine pages, request drawer, reveal (too-short reason rejected, valid reason shown and audited), viewer role gating and redirect, live feed receiving a request inserted while open.
- Main-line files touched: `app.py` (plugin loader), `__main__.py` (`create-developer`), `evals/runner.py` (persist runs; case count fix), `pyproject.toml` (**packaging fix also needed on main**), `tests/test_frontend_assets.py`.
- Not merged into `main`; awaiting review.

## 13. Prototype to product, first build phase (16-17 Nov 2026), branch `product/m0-foundations`

Built and tested (tests run on SQLite and on PostgreSQL 16): see `docs/SELF_HOSTING.md` for how to use it.

| Area | What exists | Plan task |
|---|---|---|
| Foundations | CI workflow, route-inventory security test (every route must declare its access rule), unused dependency removed | M0.4-M0.6 |
| Database | One SQL dialect, two engines (`db/`), PostgreSQL via `MUNSHI_DATABASE_URL`, the whole suite green on both; `migrate-to-postgres` copies a SQLite deployment across and verifies every table | M1.1, M1.4 |
| Secrets and keys | Secret-store loader, production refuses a `.env`, key service (local dev + AWS KMS call shapes), field encryption bound to its row | M1.5, M1.6 |
| Scaling | Shared rate limits and cross-process shop relay over Redis (tested against fakes only) | M1.7 |
| Self-hosting | `setup` and `doctor` commands, Dockerfile and compose (not run), guide | requirement |
| Shop-owned database | Encrypted local database, sealed key + recovery key, **user-defined tables**, backup/restore/export/delete, local API | M4.6, M4.9 (library only) |
| Device trust | Per-request signed proofs, desktop enrolment, phone pairing, per-device revocation, device-bound sessions, operator override | M2.2-M2.4 |
| Entitlements | Features and limits per tenant/shop/device with reasons and expiry; enforced on ask and voice; operator API | M3.1 |
| Observability | Per request: context by memory layer with item versions, prompts and replies, tool calls, memory changes with before/after, cached and reasoning tokens, encrypted raw text, portal drawer | M3.2-M3.4 |

Known gaps and deviations (also listed in `docs/product-plan/12_OPEN_QUESTIONS.md` where they need a decision):
- Device proofs are signed JWS requests (ES256); X.509 certificates and mTLS at the load balancer are not built, and Android/TPM key attestation is an interface only (`MUNSHI_DEVICE_ATTESTATION=required` refuses unattested keys).
- A replayed proof is rejected and logged, not auto-suspended (auto-suspension would let anyone who captured a proof lock a shop out).
- A phone cannot revoke or suspend the shop's desktop; only a new desktop enrolment (owner) or Munshi support can replace it.
- Memory items stay readable in their own tables (retrieval needs them); only the observability copies are encrypted.
- `log_content` still defaults to `redacted` in `aiconfig.py`; set `MUNSHI_PRIVACY_LOG_CONTENT=full` to keep encrypted raw text (decision U4 asked for this as the default; changing a privacy default is left for you to confirm).
- Not built: Desktop and Mobile apps, WhatsApp per shop, row-level security and multi-schema layout (M1.2), memory search tuning for PostgreSQL (M1.3; basic full-text search works), AWS infrastructure code (M1.8), team console merge, website, adapters for MySQL/PostgreSQL/SQL Server/MongoDB, the policy broker and standing grants (they extend the unmerged POS-discovery branch).
