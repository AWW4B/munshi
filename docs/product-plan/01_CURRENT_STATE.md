# 01: Current state, current architecture, protected branch report

Verified by reading `main` at `4162e74` and `origin/feature/ai-usage-speech-waves` at `cbaeccf` (read through git objects; nothing checked out). Statements marked *verified* were checked in code or by running tests in this or the previous session. Statements marked *not verified* are present in code but have never been exercised against the real service.

## 1. What the repository contains

| Part | Path | Technology | Role |
|---|---|---|---|
| POS foundation | `pos/` (NexoPOS 6.3, ~3,300 files) | PHP/Laravel, SQLite | A real POS used as the reference shop database. Not Munshi code. |
| Protocol | `protocol/munshi_protocol` | Python, no deps | Query spec (`spec.py`), logical dataset catalog (`catalog.py`), WebSocket message vocabulary (`messages.py`). Shared by cloud and agent. `PROTOCOL_VERSION`, `CATALOG_VERSION`. |
| Shop connector agent | `agent/munshi_agent` | Python 3.11, aiohttp, pywin32 | Headless Windows service on the shop PC. Dials out to the cloud over WSS, authenticates with agent id + bearer token (DPAPI-protected), runs **read-only** queries against NexoPOS SQLite through fixed SQL (`datasets.py`) + compiler + an SQLite authorizer. Staged self-update with SHA-256 check and rollback. CLI only (`enroll`, `run`, `service install`). |
| Cloud backend | `cloud/munshi_cloud` | Python 3.11, aiohttp, SQLite WAL | Everything else: auth and tenancy, agent gateway (`gateway.py`), AI pipeline (`assistant.py`, `interpreter.py`, `language.py`, `llm.py`, `aiconfig.py`, `prompts/`), memory (`memory/`), speech (`speech.py`), messaging/WhatsApp (`messaging.py`, `reminders.py`), shop features (`shopapi.py`, `shopdata.py`, `reads.py`, `imports.py`, `account.py`), telemetry (`telemetry.py`), evals (`evals/`), staff console API (`adminapi.py`, `api.py /api/admin/*`), developer portal plugin (`devportal/`). Serves all web UIs as static files. |
| Shop web app (PWA) | `cloud/munshi_cloud/static/app` | Vanilla ES modules, no build step | One app, two layouts chosen by viewport: `mobile/talk.js` (voice-first phone screen) and `desktop/` (console: Today, Ask, Customers, Money, Stock, Reports, Settings, Import). Service worker and manifest exist. |
| Staff console | `static/admin` | Vanilla JS | Munshi operators (`users.role='staff'`): tenants, shops, agents, usage, messaging, quality, audit. |
| Developer portal | `devportal/` + `static/dev` | Plugin, vanilla JS | Opt-in (`MUNSHI_PLUGINS`, `MUNSHI_DEV_PORTAL=1`). Own accounts, roles, audit; requests, usage, performance, quality, evals, memory, errors, admin. |
| Tests | `*/tests`, `tests/` | pytest | 555 passed, 33 skipped on `main` (skips need live provider keys or the NexoPOS database). *Verified 13 Nov.* |

There is **no** native desktop app, **no** native mobile app, **no** public website, **no** Dockerfile, **no** CI pipeline for Munshi code (`pos/.github` belongs to NexoPOS), **no** infrastructure-as-code.

When people said "the desktop app", they meant the shop web console at `/app/` in a desktop browser. When they said "the mobile app", they meant the same PWA at phone width.

## 2. Current architecture

```
 Shop owner / staff                        Munshi operators         Developers
 (browser: /app/ phone or desktop layout)  (browser: /admin/)       (browser: /dev/, plugin)
        |  HTTPS, Bearer token (localStorage)       |                       |  Bearer (sessionStorage)
        v                                           v                       v
 +------------------------------- cloud (one aiohttp process) ---------------------------------+
 | api.py auth/tenancy  shopapi/shopdata  assistant -> interpreter -> LLM (OpenAI)              |
 | memory/ (FTS5)  speech (xAI/Azure/OpenAI)  telemetry  reminders/messaging (Meta/Twilio)      |
 | gateway.py: one WSS per shop  <---------------------------------------------+              |
 | SQLite WAL file: ~38 tables (control plane, shop ledger entries, memory, AI logs, dev portal) |
 +--------------------------------------------------------------------------------|-------------+
                                                                                  | outbound WSS from the shop PC
                                                              +-------------------+------------+
                                                              | agent (Windows service)        |
                                                              | read-only SQL on NexoPOS SQLite|
                                                              +--------------------------------+
```

### 2.1 Request flow (verified with fakes; real providers not verified)
`POST /api/ask` (or `/api/ask/voice`) → `Assistant.handle`:
1. Quota check (tenant `monthly_query_quota`).
2. Speech-to-text if audio (`speech.py`; xAI `grok-voice-transcribe-2.0` default, Azure for ps/pa, OpenAI optional).
3. Language detection (`language.py`, lexicon + script heuristics, combined with model self-report).
4. Pending confirmation handling via working memory.
5. Memory context package (`MemoryManager.build_context`, no model call, FTS5 + scoring, ~1,200-token budget).
6. Catalogue fast path (`catalogue.match`) or one interpreter call (structured JSON), producing a query spec or an entry draft.
7. Confidence gate (STT, language, interpretation, translation thresholds) → `kind:"confirm"` when uncertain.
8. Agent query through `gateway.py` → agent compiles and runs the read-only SQL.
9. Composer: figures filled by code, never by the model.
10. `Telemetry.record` writes `ai_requests` + `ai_calls`. Content is stored according to `MUNSHI_PRIVACY_LOG_CONTENT` (default `redacted`).
11. The memory supervisor (separate model call) and compaction run in the background only on triggers.

### 2.2 Memory as implemented
| Layer | Storage | Notes |
|---|---|---|
| Semantic | `memory_items(layer='semantic')` + `memory_fts` | Facts and preferences; versioned in `memory_versions`; status active/pending/superseded/deleted/rejected |
| Episodic | `memory_items(layer='episodic')` | Dated events; TTL 180 days |
| Procedural | `memory_items(layer='procedural')` | Standing instructions, always injected first |
| Thread / context | `threads`, `thread_messages`, `thread_summaries` | Conversation; compaction at min(60% of window, 8,000 tokens) |
| Working | `threads.state_json['working']` | Pending confirmation, TTL 30 min |
| Session | `session_memory` keyed by hashed session token | Language, recent topics; TTL 12 h |
| Feedback | `memory_feedback` | Thumbs and corrections feed the supervisor |

Per request, only `ai_requests.memory_used` (a list of item ids) and `context_tokens` are recorded. **The exact context text sent to the model, the session and working state at that moment, and the memory writes caused by the request are not persisted.** This is the main observability gap (see `07`).

### 2.3 Auth and tenancy as implemented
- **Shop users and staff:** `users` table, scrypt hashes, 12-character minimum, 5 failures → 15-minute lockout. Opaque token stored hashed in `sessions` (7-day TTL), sent as `Authorization: Bearer`, kept in browser storage. Roles: owner, accountant, salesman, viewer (tenant) and staff (Munshi). `session_user` refuses inactive users and suspended tenants. *Verified by tests.*
- **Tenant isolation:** every shop endpoint resolves the shop from the caller's tenant (`_shop`, `_pick_shop`). Cross-tenant tests exist in `test_security.py`. *Verified.*
- **Owner PIN:** 4 digits for sensitive changes (credit limits). *Verified.*
- **Agents:** enrollment code (24 h, single use) → agent id + random token (DPAPI on Windows). Token rotation and revocation from the staff console. *Verified by tests.*
- **Developers:** separate `dev_users`/`dev_sessions`, 8-hour sessions, IP allow-list, append-only `dev_audit`. *Verified.*
- **Rate limiting:** in-process sliding window (`RateLimiter`), so a single instance only.
- **No MFA anywhere. No password reset. No device identity for users** (any browser holding a token is accepted).

### 2.4 Where operational shop data lives today (important for U5)
`shopdata.py` keeps in the **cloud** SQLite: `entries` (sales, purchases, payments and expenses entered through Munshi), `credit_limits`, `stock_adjustments`, `imports`, `owner_pins`, `tenant_settings`, `reminders` (customer name, phone, amount), `opt_outs`, `invites`, `messages_log`. NexoPOS data itself is never copied (it is read live through the agent). **Under U5 the operational tables must move to the shop PC** (`04_DATA_ARCHITECTURE.md` section 3).

### 2.5 Configuration and secrets today
- `aiconfig.py` is the single place for models, keys (read from environment at call time), thresholds and prices. `.env.example` lists every variable; `checkconfig.py` validates.
- `logsafe.py` scrubs secrets from logs and tracebacks. *Verified.*
- Secrets are environment variables on the cloud host. There is no secrets manager, no rotation procedure, and no key for encrypting data at rest.

### 2.6 Technical debt and risks found
| # | Finding | Impact |
|---|---|---|
| T1 | Single process: in-memory rate limiter and gateway hub, one SQLite writer | Cannot run two instances; a restart drops every agent connection |
| T2 | Agent updates are verified only by a SHA-256 that the cloud announces | A compromised cloud could push code to every shop PC. Needs code signing |
| T3 | Browser bearer tokens in `localStorage`/`sessionStorage` | XSS would expose tokens. The strict CSP and no-`innerHTML` rule mitigate this today |
| T4 | Shop operational data in the cloud database | Conflicts with U5 |
| T5 | No device identity | A stolen token works from any machine (conflicts with U3) |
| T6 | Two internal web consoles (staff `/admin`, developer `/dev`) with two identity systems | Duplicated auth and audit; no MFA in either |
| T7 | `cloud/pyproject.toml` declares an `anthropic` dependency that the code does not use for the primary path | Unneeded supply-chain surface |
| T8 | gpt-4o-mini shutdown on 14 Jan 2027 | Must be migrated before then |
| T9 | Sample data can be switched on from the real app's account menu | Confusing; risk of mistaking demo figures for real ones (see `08`) |
| T10 | Fill-in sales recorded as paid; part-month figures; Punjabi/Pashto lexicons unreviewed; server STT cannot take WebM through Azure | Known limitations carried from `MUNSHI_IMPLEMENTATION_STATUS.md` |

## 3. Tests: what they actually cover
- **Cloud (most of the 555):** auth, lockout, tenant isolation, role matrix, PIN, entries draft/confirm/undo, ledgers, imports, reminders and webhooks (with scripted fakes), assistant pipeline with `FakeLLM`, memory store/manager/compaction, speech with `FakeHttp`, security headers and CSP, contract tests for the frontend data layer, developer portal (31), `.env.example` completeness.
- **Agent:** executor safety (authorizer, read-only, timeout), updater rollback.
- **Protocol:** spec validation.
- **End-to-end:** cloud + agent + NexoPOS SQLite copy (skips when the POS DB is absent).
- **Not covered:** real model, xAI, Azure or WhatsApp calls; microphone recording in real browsers; PWA offline; Firefox/Safari; screen readers; RTL rendering of new strings; load and concurrency; anything about native apps (none exist).

## 4. Protected branch report: `origin/feature/ai-usage-speech-waves` (Abdul Rehman)

Base `4162e74` (current `main`), 3 commits, 44 files, +2,047 / −50. Not merged.

**Test run (16 Nov, temporary worktree, since removed; Windows 11, Python 3.11, NexoPOS DB present):** 583 passed, 7 skipped (live OpenAI only), **19 errors, all in `agent/tests/test_discovery.py`, all from its fixture**: it creates a file named `shop data?#.sqlite`, and `?` is illegal in Windows filenames. With that name changed to `shop data#.sqlite` in a copy outside the repo, 18 of 19 pass. The last one fails because `symlink_to` needs admin rights or Developer Mode on Windows (`WinError 1314`). **No defect was found in his production code.** His tests are not yet runnable on Windows, the platform the agent targets. Fix (task M0.1b, his file, so it needs his agreement): use a Windows-legal name that still exercises URI escaping (`#`, space, `%`), and skip the symlink case when the OS refuses it (`pytest.skip` on `OSError` with winerror 1314). The "skips links" behaviour is then untested on Windows; add a junction-based case for Windows.

### 4.1 Commit 1 `191dfe0`: AI usage and speech workflow improvements
- **Groq STT:** `speech.py` `_stt_groq` (OpenAI-compatible `/audio/transcriptions`, default `whisper-large-v3-turbo`, sends `language` and a `prompt` built from shop key terms); `aiconfig.py` adds `groq` to `PROVIDER_KEY_ENV` (`GROQ_API_KEY`) and `SPEECH_PRICES["groq:stt"]=0.04`; tests in `test_speech.py`.
- **`envfile.py`:** loads a git-ignored `.env`, never overriding variables already set; wired from `__main__.py`.
- **AI usage for shop users:** `Telemetry.usage_for_plan(tenant, user, since)` (mine/shop summaries, catalogue versus model calls, tokens, cost, average time, 8 most recent requests including question text); `account.py` returns it as `ai_usage` in `GET /api/plan`; shown in Settings ("Your plan") and in Ask (recent AI activity), with Urdu strings and sample data.
- Smaller changes in `imports.py`, `interpreter.py`, `language.py`, `checkconfig.py`.

### 4.2 Commit 2 `e6315b9`: POS discovery permission gate
- Table `pos_discovery_permissions(tenant_id PK, allowed, scope='schema_only', granted_by/at, revoked_by/at, note)`.
- `GET /api/pos-discovery/permission` (any tenant role), `POST` (owner only; explicit boolean; audited `pos_discovery.grant`/`.revoke`; revoke calls `AgentHub.revoke_discovery`, which closes the shop's interactive agent sockets).
- `gateway.py`: an agent whose hello says `interactive_approval: true` is rejected (`discovery_permission_required`) unless the shop's permission is allowed. Its `datasets` (logical dataset → columns) is validated against the catalog. Each query is re-checked against the permission before and after execution, checked with `available_spec` against the mapped columns, and given a ≥75 s timeout for human approval.
- `assistant.py`: the catalogue fast path is skipped when the mapped fields cannot answer it; the interpreter receives `available_datasets`.

### 4.3 Commit 3 `cbaeccf`: consent-based POS discovery agent
- `agent/munshi_agent/local_setup.py`: setup web app bound to `127.0.0.1` (port 8765). A random token is printed in the URL fragment and required as Bearer. The Host header is checked. Every action is a **proposal** that becomes executable only after **Allow once** within **60 s**; single use; denied, expired or cancelled proposals grant nothing. A JSONL audit file records actions, timestamps, outcomes and scope hashes.
- `discovery.py`: bounded folder scan (5,000 entries, depth 6, skips hidden, dependency and secret-looking files); source inspection limited to 32 KB per file, never executed or uploaded; SQLite opened read-only with identity (inode) checks; schema metadata only; masked samples (≤3 rows) or a row count, each separately approved.
- `adapters.py`: offline mapping suggestions (aliases and table hints), `validate_mapping`, `MappedExecutor` (compiles the same spec into SQL over the mapped table/columns; same authorizer approach).
- `mapping_llm.py`: optional AI mapping suggestions. **Calls OpenAI (or a compatible URL) directly from the shop PC with an API key read from the agent's environment or an explicitly chosen `.env`.** Schema-only payload, response size limit, HTTPS-or-localhost check, result validated before use.
- `client.py`: with `adapter_path` set, the agent uses `MappedExecutor`, announces `interactive_approval` and its `datasets` in hello, refuses cloud-pushed updates, and asks `approval_callback(spec)` before every query (UI shows fields, filters and destination).
- `compiler.py` gains an optional `dataset_sql` parameter. `protocol/spec.py` gains `available_spec`.
- `docs/POS_DISCOVERY_AGENT.md`, `agent/tests/test_discovery.py` (345 lines), `setup_static/` UI.

### 4.4 Interaction with main and the developer portal
- The branch sits directly on `main`, so it merges without conflicts. It adds `ai_usage` queries to `telemetry.py` (separate from the portal's `devportal/queries.py`; no overlap).
- `usage_for_plan` returns question text to the **asking user only**, filtered by tenant and user. It respects whatever the privacy mode stored (redacted by default). After U4, stored content becomes encrypted; this function must then decrypt only the caller's own questions, or show the redacted form (task in `10`, M3.6).

### 4.5 Compatibility and security findings
| # | Finding | Risk | Resolution |
|---|---|---|---|
| B1 | New hello fields without a `PROTOCOL_VERSION` bump | An old cloud ignores `interactive_approval`/`datasets` and sends full-catalog queries. The agent still requires local approval and fails unmapped specs, so this **fails safe, but with confusing errors**. A new cloud with an old agent works (datasets `None` = full catalog). | Approved (U8): protocol 1.1 with an explicit `capabilities` list; the cloud refuses interactive agents that do not declare `approval.v1`. |
| B2 | The permission gate trusts the agent to declare itself interactive | A modified agent could omit the flag. The agent runs on the shop's own PC, so this is a choice the shop makes on its own machine; it gains no access to another tenant. | Accept, document. Device trust (U3) makes the agent's identity verifiable; tenant isolation does not depend on the flag. |
| B3 | Approval broker lives in the foreground `discover` process | If the setup screen is closed, queries cannot be approved. The Windows service (`service.py`) has no approval UI. | Move the broker into the desktop core service; UI = desktop app plus remote approval on the paired phone (U2). |
| B4 | AI key stored on the shop PC for mapping | Conflicts with "no secrets on clients" | Approved (U8): route through cloud `POST /api/agent/mapping/suggest`. Offline suggestions stay. |
| B5 | SQLite only (other engines detected but marked unsupported) | Category 3 needs MySQL, PostgreSQL, SQL Server, MongoDB | Extend the adapter interface (`04`, section 4). Keep his SQLite path as is. |
| B6 | `adapter.json` holds the database path; no credentials yet | Fine for SQLite files. Network databases need credentials. | Credentials go to the OS secret store, referenced by id from `adapter.json` (never inline). |
| B7 | Agent `.env` mapping keys and the cloud `envfile.py` | `.env` in production is a secret-handling risk | Approved (U8): load `.env` only when `MUNSHI_ENV=development`. |
| B8 | Shop users see USD provider cost and token counts | Product/UX question, not a defect | Needs your approval to change presentation (`12`, Q-A2). Feature kept. |
| B9 | Interactive agents refuse cloud-pushed updates | Correct for safety; means discovery shops never auto-update | Signed updates (T2 fix) plus a local "update available, install?" approval card. |
| B10 | Cloud waits ≥75 s for human approval; local expiry 60 s | Fine; slight mismatch | Keep; make both configurable, cloud timeout = local expiry + 15 s. |

### 4.6 Preservation contract (what must remain true after every change)
1. Allow-once remains the default mode, unchanged in behaviour: per-proposal, single-use, 60 s expiry, no reuse.
2. Schema-only discovery: no rows leave the PC except the masked, locally displayed samples; no source code leaves the PC; nothing runs at startup or on page open.
3. Mapping suggestions are always reviewed and saved only on explicit approval; no SQL from the model or the user.
4. Owner-only cloud permission gate, audited grant/revoke, revoke closes live interactive connections.
5. Groq STT, `envfile.py` (now dev-gated), `ai_usage` in `/api/plan` and its UI, Urdu strings.
6. His tests keep passing; new behaviour gets new tests rather than edited old ones (unless the assertion is about a behaviour that U8 approved changing).
