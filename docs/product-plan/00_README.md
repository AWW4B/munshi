# Munshi: prototype to product plan

Status: planning document, 16 Nov 2026. Nothing in the code has been changed. This folder is untracked and not committed.
Author role: architecture and product decisions (Opus). Executor: Sonnet, following `10_ROADMAP_AND_SONNET_TASKS.md`.

## How to read this

| File | Deliverable(s) |
|---|---|
| `01_CURRENT_STATE.md` | 1 current-state report, 2 current architecture, 4 protected-branch report |
| `02_GAP_ANALYSIS.md` | 3 requirement-by-requirement gap analysis |
| `03_TARGET_ARCHITECTURE.md` | 5 target architecture, 6 technology decisions |
| `04_DATA_ARCHITECTURE.md` | 7 database design (the three database categories) |
| `05_API_AND_PROTOCOLS.md` | 8 API contracts, device and agent protocols, WhatsApp flows |
| `06_SECURITY.md` | 9 security architecture, threat model, device trust, security tests |
| `07_AI_MEMORY_OBSERVABILITY.md` | 10 AI execution tracing and the memory observability database |
| `08_UX_AUDIT.md` | 11 UX and UI audit with specific changes |
| `09_DEV_ENVIRONMENT.md` | 12 IDEs, SDKs, emulators, debugging, build and packaging |
| `10_ROADMAP_AND_SONNET_TASKS.md` | 13 roadmap, 14 Sonnet execution instructions |
| `11_TESTING_MIGRATION_DEPLOYMENT.md` | 15 testing and acceptance, 16 migration, deployment, release |
| `12_OPEN_QUESTIONS.md` | 17 decisions still needed from you |

## Decisions already taken with you (16 Nov 2026)

| # | Decision | Source |
|---|---|---|
| U1 | **Cloud relay topology.** The desktop is the shop's data server; phones and WhatsApp reach it through the authenticated cloud over the desktop's outbound connection. No LAN mode. | Your answer |
| U2 | **Two approval modes for POS access, both owner-controlled.** Strict (Abdul's Allow-once, now also answerable on the owner's paired phone) and Trusted (a time-limited, read-only, field-scoped, revocable, audited standing grant that auto-suspends on anomalies). | Your answer |
| U3 | **Layered device trust.** Hardware-backed device keys, device certificates, mutual TLS, per-request proof of possession, owner-approved enrollment, independent user and device authentication, per-device revocation. | Your answer |
| U4 | **Observability stores full content, encrypted**, with redacted views for analysts and audited decryption for admins. | Your answer |
| U5 | **Three database categories.** (1) Munshi internal database: managed PostgreSQL, ours. (2) Munshi-provided shop database: always on the shop PC, never hosted or backed up by Munshi. (3) Customer's existing database (local or online): reached only through the desktop agent. | Your answers |
| U6 | **All database adapters and all customer database credentials live on the desktop agent.** The cloud never connects to a customer database or holds its credentials. | Your answer |
| U7 | **WhatsApp: each shop connects its own WhatsApp Business account now** (Meta Embedded Signup). | Your answer |
| U8 | Approved changes to Abdul Rehman's branch: standing grant beside Allow-once; mapping AI routed through the cloud; protocol version plus capability negotiation; `.env` loading only in development. | Your answer |
| D1 | Primary model `gpt-4o-mini` now, switch later (config only). OpenAI lists its shutdown as 14 Jan 2027, so the switch must be done before then. | Earlier decision |

## Principles Sonnet must follow everywhere

1. The current code is the starting point. Extend; do not rewrite modules that work unless a task says so.
2. Abdul Rehman's features are preserved (see `01_CURRENT_STATE.md` section 4). Changes to them are limited to the four approved in U8 plus anything listed as "needs approval" in `12_OPEN_QUESTIONS.md`.
3. Every protected operation is authorized on the server, for both the user and the device. The UI hiding something is never the control.
4. No secret reaches a client, a log line, an AI model, or the developer portal.
5. Customer operational data never lands in the Munshi internal database. The only exceptions are the AI request records you asked for (U4), which are encrypted and retained for a limited time.
6. Stop and ask (see `10_ROADMAP_AND_SONNET_TASKS.md` section "Stop conditions") rather than guess.
