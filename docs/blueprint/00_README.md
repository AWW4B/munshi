# Munshi engineering blueprint (handover for implementation)

| | |
|---|---|
| Prepared | 13 Nov 2026 |
| Repository state assessed | `main` at `89c8281`. Working tree clean apart from this `docs/` folder. |
| Baseline | `.venv/Scripts/python -m pytest -q` gives **106 passed, 4 skipped** (the skips are live-LLM tests with no key) |
| Mode | Planning only. **No application source, frontend, schema or configuration file was changed.** |

## Reading order

| File | What it gives the implementer |
|---|---|
| `00_README.md` (this file) | Assessment summary, complete functionality inventory, Git state |
| `01_FRONTEND_CRITIQUE.md` | 28 findings with severity, cause and fix. The **only** frontend edits allowed (§E). What must stay unchanged. |
| `02_ARCHITECTURE_AND_DECISIONS.md` | Current and target architecture, 15 ADRs with alternatives, verified facts and sources |
| `03_SPECIFICATIONS.md` | Database changes, every endpoint's exact request and response, AI pipeline behaviour, configuration, jobs, developer portal, security |
| `04_TASKS.md` | 38 tasks with IDs, files, instructions, tests and acceptance criteria. Dependency graph, parallel and sequential order, checkpoints. |
| `05_TESTING_AND_EVALS.md` | Test layers, the multilingual eval suite with seed cases, the memory tests, the performance method |
| `06_EXTERNAL_SETUP.md` | The decisions only you can make (D1–D6), and every account, credential, environment variable and verification step |
| `env.example` | The complete configuration template |
| `reference_drafts/` | Untested draft modules written during planning, mapped to tasks, with their known gaps |

## 1. Repository assessment (summary; detail in `02` §1)

**Code base**
- **Stack:** Python 3.11 with aiohttp (cloud and agent), SQLite in WAL mode, a vanilla ES-module PWA with no build step, and NexoPOS 6.3 (Laravel) on the shop PC.
- **Packages:** `protocol/` (query spec and catalog), `agent/` (read-only Windows connector), `cloud/` (API, gateway, planner, store, static frontends), `pos/` (NexoPOS plus the Munshi module).
- **Auth:** scrypt passwords and hashed opaque session tokens with a 7-day TTL. Lockout after 5 failures, roles `staff`, `owner`, `accountant`, `viewer`, and a per-tenant monthly question quota.
- **AI today:** `planner.py` calls Anthropic `claude-opus-5-5` with the model name hard-coded. There is a deterministic catalogue for common questions, and answers are written by code.
- **Background workers:** none. **Third-party integrations:** none apart from Anthropic.

**Git and infrastructure**
- **Git:** branches `main` and 9 `munshi/module/*` branches, each with a worktree under `../munshi-worktrees/`, all pushed. The owner commits and pushes; implementers do not.
- **Deployment:** documented in `MUNSHI_IMPLEMENTATION_STATUS.md` §9 (a TLS reverse proxy, with `/agent/ws` forwarded as a WebSocket).

**Most important findings**
1. The frontend presents a complete product. The backend supports login, questions and staff administration only. About 25 endpoints the screens call do not exist, so those screens run on labelled sample data.
2. **The requested primary model `gpt-4o-mini` is deprecated and shuts down on 14 Jan 2027 [V].** OpenAI's named replacement is `gpt-6-luna`, which is cheaper. OpenAI's text-to-speech models also shut down in January 2027. See ADR-02 and ADR-10, decision D1.
3. **xAI does not document Urdu, Punjabi or Pashto text-to-speech [V].** xAI speech-to-text lists Urdu but not Punjabi or Pashto. Azure has `ur-PK`, `ps-AF` and `pa-IN` voices. Hence the speech routing is per language (ADR-10, D3). xAI has no speech offering named "turbo" [V].
4. Two LLM instances on every message would roughly double latency and cost for no benefit. The memory design keeps the responsibilities separate, but retrieval runs without a model and the model instances run only on triggers (ADR-09).
5. A 60% compaction threshold on a 128k to 1M-token window lets prompts grow enormous before compaction. The plan adds an absolute 8k cap, which you can override (D2).
6. Contract gaps:
   - **There is no `salesman` role** (F24).
   - **The PIN is never sent** (F23).
   - **Uploads send no file** (F3).

## 2. Functionality inventory

The status codes:
- **✅** implemented and verified by tests;
- **🟡** partial;
- **⛔** missing;
- **🔑** awaiting your credentials or action;
- **🚧** blocked by a decision.

The target task delivers the item. Unless the row says otherwise, "after" means implemented and tested.

| Area | Item | Now | Target task | After the blueprint |
|---|---|---|---|---|
| POS | NexoPOS install, Munshi module (audit chain, credit-sale seeder) | ✅ | — | unchanged |
| Agent | Enrollment, outbound WSS, read-only executor with authorizer, DPAPI token, updater with rollback, Windows service | ✅ | — | unchanged |
| Protocol | Spec validation, catalog, relative dates | ✅ | — | unchanged |
| Cloud auth | Login, sessions, lockout, tenant isolation, staff CRUD, enrollment codes, agent revoke and rotate | ✅ | — | unchanged |
| Cloud auth | `salesman` role, user phone and display name | ⛔ | BE-01, BE-02 | ✅ |
| Questions | Catalogue questions through `/api/ask` | ✅ | AI-05 (rewired) | ✅ |
| Questions | Free-form questions (planner) | 🟡 Anthropic only, hard-coded model | AI-01, AI-02, AI-04 | 🔑 OpenAI key |
| AI config | Central, provider-independent model configuration | ⛔ | AI-01 | ✅ |
| Multilingual | ur, en, pa, ps understanding; replies in the user's language and script | ⛔ (English answers only) | AI-04, AI-05 | 🔑 (catalogue + English work without a key) |
| Confidence and HITL | STT, language, interpretation and translation confidence; confirm card | ⛔ | AI-05, FE-05 | ✅ (gate logic); 🔑 (model signals) |
| Speech | Server STT (xAI, Azure) and TTS with per-language routing | ⛔ (browser only) | AI-07, FE-06 | 🔑 xAI and Azure keys |
| Memory | Semantic, episodic, procedural, session, working and thread layers; supervisor; feedback; HITL | ⛔ | AI-06, AI-05 | ✅ storage and retrieval; 🔑 supervisor model |
| Compaction | Threshold trigger, structured summary, versioning, recovery | ⛔ | AI-06 | ✅ logic and fallback; 🔑 model |
| Telemetry | Per-request and per-call log, tokens, TTFT, timings, redaction, retention | 🟡 (`query_log` only) | AI-03 | ✅ |
| Screens: Today | Live figures | 🟡 (spends quota through `/api/ask`, F2) | BE-04, FE-02 | ✅ |
| Screens: Customers | List | 🟡 bridge | BE-04 | ✅ |
| Screens: Customers | Ledger | ⛔ sample | BE-04 | ✅ |
| Screens: Customers | Credit limit with PIN | ⛔ | BE-03, FE-03 | ✅ (cloud override, D4) |
| Screens: Customers | Reminders | ⛔ | BE-06, BE-07 | 🔑 WhatsApp (saved and queued without it) |
| Screens: Money | Entries list | ⛔ sample | BE-04 | ✅ |
| Screens: Money | Record entry (say or fill in), confirm, undo | ⛔ sample | BE-03, AI-05 | ✅ fill-in; 🔑 the spoken path needs a model |
| Screens: Money | Approvals | ⛔ sample | BE-03 | ✅ |
| Screens: Stock | Low, expiring | 🟡 (quota) | BE-04 | ✅ |
| Screens: Stock | All products and batches | ⛔ sample | BE-04 | ✅ |
| Screens: Stock | Correct a count | ⛔ | BE-03 | ✅ (cloud journal, D4) |
| Screens: Reports | Sales and top products | 🟡 (quota) | BE-04 | ✅ |
| Screens: Reports | Daily bars, slow movers, insights | ⛔ sample | BE-04 | ✅ |
| Screens: Reports | Explain | ⛔ canned | BE-05 | 🔑 model |
| Screens: Add data | CSV import | ⛔ (no file sent) | BE-10, FE-01, FE-02 | ✅ (CSV; .xlsx gets "save as CSV" guidance) |
| Screens: Add data | Bill or khata scan | ⛔ | BE-10, FE-04 | 🔑 model with image input ([A] to verify) |
| Screens: Settings | Shop, alerts, reminders, briefing settings | ⛔ (saved in browser localStorage) | BE-03 | ✅ |
| Screens: Settings | PIN | ⛔ (F23) | BE-03, FE-03 | ✅ |
| Screens: Settings | Team, invites, join | ⛔ | BE-08 | ✅ (code shown); 🔑 WhatsApp delivery |
| Screens: Settings | Activity | 🟡 (question history only) | BE-08 | ✅ |
| Screens: Settings | Plan | ⛔ sample | BE-08 | ✅ |
| Screens: Settings | Connections | ⛔ sample | BE-08 | ✅ status; 🔑 templates |
| Screens: Settings | Export, delete | ⛔ | BE-09 | ✅ |
| Screens: Setup | Setup checklist | ⛔ sample | BE-04 | ✅ |
| Staff console | Tenants, shops, users, agents, usage, audit | ✅ | — | unchanged |
| Staff console | Overview extras, messaging, AI quality, billing | ⛔ sample | BE-09 | ✅ (billing prices: D6) |
| Staff console | Agent update rollout | ⛔ (environment variables only) | BE-09 | ✅ |
| WhatsApp | Provider adapters (Meta, Twilio), webhooks, opt-out, status tracking | ⛔ | BE-06 | 🔑 Meta Business setup |
| Jobs | Scheduled reminders, weekly auto-reminders, retention purge | ⛔ | BE-07 | ✅ |
| Evals | Multilingual and memory eval suite with stored history | ⛔ | T-09 | 🔑 model; native review D5 |
| Developer portal | Separate branch, auth, RBAC, monitoring, request inspection, evals, audit | ⛔ | DP-00 to DP-05 | ✅ |
| Operations | `.env.example`, `check-config`, migrations | ⛔ | T-00, AI-01, BE-01 | ✅ |
| POS write-back | Entries and stock corrections written into NexoPOS | ⛔ | — | 🚧 D4 (by design, agent is read-only) |
| Auth hardening | Cookie-based session (F11) | — | — | Documented, not scheduled |

## 3. How to execute

1. Follow `04_TASKS.md` in the order its graph gives.
2. Each task names the draft to start from, the corrections to apply, the tests to write, and how to prove it is done.
3. Stop at the **checkpoint before DP-01**: the owner commits the main-line work, then the portal branch is cut from that commit.
4. Report honestly. Anything that needs a key is "implemented, awaiting credentials" until it has run against the real provider.
