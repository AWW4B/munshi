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
