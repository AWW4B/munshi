# 03: Target architecture and technology decisions

> Hostnames below use `munshi.pk` as a **placeholder**. The real domain is open question Q-B3. AWS is the chosen cloud (rationale in §3); the region is chosen by measured latency from Pakistani ISPs (task M0.3), not assumed.

## 1. Shape of the product

```
                         PUBLIC INTERNET
 Website (static)  ──────  munshi.pk / www        downloads: signed installer, APK, docs
 Team console (browser) ── console.munshi.pk     IP allow-list + passkey/TOTP; devs + Munshi ops
                                 │
                  ┌──────────────┴───────────────────────── MUNSHI CLOUD (AWS, one region) ─────────────────────┐
 Phones (app) ──mTLS──▶ device.munshi.pk ─┐                                                                      │
 Desktop core ──mTLS WSS──▶ device.munshi.pk ─┤  ALB (TLS / mTLS verify)  ──▶ API service (aiohttp, N tasks)    │
 Meta webhooks ──TLS──▶ api.munshi.pk ───────┘                         │   auth, devices, entitlements, relay,   │
                                                                       │   assistant/AI, WhatsApp, telemetry     │
                                                                       ├─▶ Worker service (same image): memory   │
                                                                       │   supervisor, compaction, WhatsApp media,│
                                                                       │   retention purge, alerts               │
                                                                       ├─▶ PostgreSQL (RDS): Munshi internal DB  │
                                                                       ├─▶ Redis/Valkey: rate limits, nonces,    │
                                                                       │   relay routing, approval fan-out       │
                                                                       ├─▶ KMS: data keys, Device CA signing key │
                                                                       └─▶ Secrets Manager: provider keys        │
                  └──────────────────────────────────────────────────────────────────────────────────────────┘
                                 ▲ outbound only from the shop
 SHOP PC ─────────────────────────┼───────────────────────────────────────────────────────────────────────────
  Munshi Desktop (Tauri 2 window, WebView2)  ⇄ IPC ⇄  Munshi Core (Windows service, Python)
                                                        - device identity (TPM key), cloud link
                                                        - approval broker: Strict / Trusted
                                                        - data adapters: NexoPOS · Munshi local DB · SQLite ·
                                                          MySQL · PostgreSQL · SQL Server · MongoDB (local or online)
                                                        - customer DB credentials (DPAPI/Credential Manager)
                                                        - Munshi local DB (Category 2, encrypted SQLite)
                                                        - local backup/restore to customer-chosen destination
```

Trust boundaries: (1) the internet ↔ ALB; (2) ALB ↔ services (private subnets only); (3) services ↔ data stores (IAM, security groups); (4) the cloud ↔ shop PC (device certificate + proof of possession, and the shop's own approval policy); (5) the shop PC ↔ the customer database (credentials and adapters only on the PC); (6) the cloud ↔ AI providers (keys only in the cloud).

## 2. Component responsibilities

| Component | Owns | Never does |
|---|---|---|
| Website | Marketing, docs, downloads, privacy policy, "Team sign-in" link | Call internal APIs; embed internal data |
| Team console | Developer portal (existing) + staff console (merged), tenant/device/entitlement admin | Show raw content without admin role + reason; show secrets |
| API service | Users, sessions, devices, certificates, entitlements, relay of queries to the shop core, AI orchestration, WhatsApp, telemetry writes | Connect to customer databases; store customer DB credentials; store operational shop records |
| Worker | Background AI jobs, media fetch, purges, alerting | Serve HTTP |
| PostgreSQL | Munshi internal data (Category 1) | Hold shop operational records |
| Redis | Ephemeral: rate-limit counters, replay nonces, relay routing, pending-approval fan-out | Durable data |
| Munshi Core (shop PC) | Device identity, all data access, credentials, approvals, local DB, backups | Accept inbound connections from the internet; expose secrets to the UI or cloud |
| Munshi Desktop (shell) | UI for owner and staff on the PC; approval cards; setup wizard; status | Hold keys or credentials (asks Core) |
| Munshi Mobile | UI, voice capture, approvals for the owner, device key in Keystore | Talk to the shop PC directly; hold shop data beyond a short cache |

## 3. Technology decisions (one choice each)

### 3.0 Cloud provider: **AWS**
One provider supplies every primitive this design needs: managed PostgreSQL (RDS), an L7 load balancer with **mTLS verify mode** (ALB), **KMS asymmetric keys** (to sign device certificates without a private CA product), Secrets Manager, managed Redis-compatible cache, containers without servers (ECS Fargate), and S3 + CloudFront for the site and downloads. Rejected: a VPS plus self-run Postgres, Caddy and Vault (cheapest, but you would operate backups, patching, the CA and secrets yourself); Supabase or Neon plus Fly/Render (good DX, but no mTLS-verifying load balancer or KMS-signed CA, so the device-trust layer would need custom infrastructure). Cost is the main disadvantage; open question Q-B2 asks for the monthly budget, and the minimal footprint is listed in `11` §4.

### 3.1 Munshi internal database: **PostgreSQL 16+ on AWS RDS**
- *Problem:* durable, multi-instance, relational control plane plus large append-mostly AI logs.
- *Why it fits:* the data has foreign keys (tenant → shop → user/device/grant), transactions, append-only audit (triggers port directly), row-level security for tenant isolation, JSONB for traces and snapshots, `tsvector` + `pg_trgm` to replace FTS5, declarative monthly partitioning for `ai_*` tables. `store.py` was written so that only it needs replacing.
- *Rejected:* MongoDB Atlas (you agreed: isolation and integrity only in code, audit immutability harder, full rewrite). Two databases (operational burden without a need).
- *Costs (order of magnitude, verify at provisioning):* smallest burstable instance tens of USD per month; Multi-AZ doubles it.
- *Migration:* section 2 of `04`.

### 3.2 Desktop app: **Tauri 2 shell + Python "Munshi Core" Windows service**
- *Problem:* a real installable Windows app that stays running as the shop server, starts with Windows, and reuses the existing UI and Python agent.
- *Why:* Tauri uses the WebView2 runtime that ships with Windows 10/11, so the installer is small (tens of MB instead of Electron's ~100 MB+). Its updater verifies Ed25519 signatures. The existing vanilla-JS console runs in it unchanged. Rust code is limited to window, tray, IPC and autostart glue. The heavy logic stays in the tested Python agent code (including Abdul's discovery and adapters), frozen with PyInstaller and run as a Windows service so it keeps serving when the window is closed or no one is logged in.
- *Rejected:* Electron (bundles Chromium, larger download for shop PCs, Node main process duplicates Python logic); rewriting the agent in Rust or .NET (throws away tested code and Abdul's work); PySide/Qt (would need a new UI).
- *Disadvantages accepted:* two runtimes (Rust shell, Python core), a Rust toolchain for builds, and WebView2 differences from Chrome (small; the UI already avoids exotic APIs).

### 3.3 Mobile app: **Capacitor (Android first) wrapping the existing mobile UI, plus one native Kotlin plugin**
- *Why:* reuses `talk.js` and the common library. Capacitor gives native packaging, permissions (microphone, notifications) and Play Store distribution. The security-critical parts (hardware key, attestation, mTLS, biometric gate) go into a small native plugin, where they belong.
- *Rejected:* React Native or Flutter (a full UI rewrite with no product gain); the plain PWA (no hardware-backed keys, no mTLS client certificates, unreliable background notifications).
- *iOS:* deferred (`12`, Q-B1). Nothing in the design is Android-only except the plugin implementation.

### 3.4 Device trust: **Munshi Device CA (key in AWS KMS) + hardware-backed device keys + mTLS at the load balancer + signed request proofs**
Details in `06` §4. KMS asymmetric keys can sign certificates without the private key ever leaving KMS, at a small fraction of the cost of a managed private CA.

### 3.5 Load balancer / "proxy": **AWS Application Load Balancer**, two hostnames
- `device.munshi.pk`: mTLS **verify** mode with the Device CA trust store. It forwards the verified client certificate to the API in a header that only the ALB can set (the services have no public address).
- `api.munshi.pk`: ordinary TLS for the team console, the website's few API calls, and Meta webhooks.
- *Your "proxy server" requirement, precisely:* the **API service** is the trusted backend that holds no long-lived secrets in code, fetches provider keys from **Secrets Manager** at start, and is the only thing that talks to the database and to OpenAI/xAI/Groq/Azure/Meta. The **ALB** is the reverse proxy (TLS, mTLS, routing). There is no separate API-gateway product; it would add cost without a function we need.

### 3.6 Public website: **Astro, static output, on S3 + CloudFront**
Static means no server attack surface. Astro has built-in i18n routing (English/Urdu, RTL via `dir`), Markdown docs, and ships no JavaScript by default. Downloads are served from the same CloudFront distribution with checksums and signatures published next to them.

### 3.7 Secrets: **AWS Secrets Manager + KMS envelope encryption**
Provider keys, Meta app secret, DB password and the Redis auth token live in Secrets Manager. The task role reads them at start. Rotation is a documented runbook per secret: rotate, deploy, verify, revoke old. Application data keys (observability content, WhatsApp tokens) are KMS-wrapped data keys. In local development, `.env` is loaded by `envfile.py` only when `MUNSHI_ENV=development` (U8).

### 3.8 Ephemeral state: **Redis-compatible (ElastiCache Valkey/Redis)**
Shared rate limits, replay-nonce cache, routing table "shop → API task holding its socket", and pub/sub to deliver a relay request to that task. This removes T1 and allows two or more API tasks.

### 3.9 Push to phones: **Firebase Cloud Messaging (data-only, no content)**
Used only to wake the app for a pending approval or a finished background answer. The payload carries an opaque id; details are fetched over mTLS.

### 3.10 Category 2 local database: **SQLite (WAL) encrypted with SQLCipher**, key sealed by DPAPI (machine) and, where present, the TPM
Embedded, zero-administration, already the engine of NexoPOS and of Abdul's adapter path, and easy to copy for backup and restore. Rejected: embedded PostgreSQL (a service to administer on every shop PC) and DuckDB (analytics engine, weak concurrent writes). SQLCipher licensing: the community edition is BSD-style; confirm the Python binding's packaging for Windows at M4.1 (stop condition if it cannot be frozen cleanly).

### 3.11 Category 3 adapters (in Munshi Core): **one adapter interface, engines:** SQLite (Abdul's, kept), MySQL/MariaDB (`PyMySQL`), PostgreSQL (`psycopg` 3), SQL Server (`pyodbc` + Microsoft ODBC Driver 18), MongoDB (`pymongo`). Pure-Python or official drivers only. MS Access (`.mdb/.accdb`), Firebird and Oracle are listed as "detected, not supported yet".

### 3.12 AI providers: keep `aiconfig.py`
Primary: OpenAI `gpt-4o-mini` → migrate before 14 Jan 2027 after running the eval suite on candidates. STT: xAI, Groq (Abdul), Azure (ps/pa), OpenAI. TTS: xAI (en), Azure (ur/ps/pa). Remove the unused `anthropic` dependency unless a provider adapter is added.

### 3.13 Errors and monitoring: **Sentry** (cloud, desktop shell, core, mobile) with PII scrubbing; **CloudWatch** logs and metrics; uptime checks on `/healthz`
Source maps are uploaded to Sentry only and never served publicly.

### 3.14 CI/CD: **GitHub Actions**
Lint, tests, secret scan (gitleaks), dependency audit (`pip-audit`, `npm audit` for the site and apps), container build, deploy to staging on `main`, manual promotion to production. The Windows build runs on a `windows-latest` runner and signs with the code-signing certificate. Android builds sign with the upload key.

## 4. Communication flows (who dials whom)

| From → To | Transport | Auth | On failure |
|---|---|---|---|
| Core → cloud | WSS to `device.`, initiated by Core | mTLS device cert + signed challenge at hello (protocol 1.1) | Exponential backoff with jitter (existing); UI shows "Offline since…"; queued phone requests fail fast with "Shop PC offline" |
| Mobile → cloud | HTTPS to `device.` | mTLS + per-request proof + user access token | Retry idempotent GETs; never retry writes without an idempotency key |
| Cloud → Core | Over the existing WSS (request/response with `request_id`) | Already authenticated socket | `AgentUnavailable` → user-facing "PC offline"; approval timeout → "Not approved in time" |
| Cloud → phone | FCM data message | n/a (no content) | Phone polls pending approvals on open |
| Meta → cloud | HTTPS webhook to `api.` | `X-Hub-Signature-256` with app secret | 200 quickly; processing on the worker; Meta retries on non-200 |
| Cloud → Meta / AI providers | HTTPS | Keys from Secrets Manager | Retries with backoff (existing `llm.py`); circuit breaker per provider |
| Desktop shell ↔ Core | Tauri IPC → local HTTP on 127.0.0.1 with a per-start secret passed by IPC (never in a URL) | Secret + Host check (Abdul's pattern) | Shell shows "Munshi Core not running" with Restart |
| Core ↔ customer DB | Native driver (local or online) | Customer credentials from the OS store | Clear errors; never retries writes (none allowed) |

## 5. Versioning and compatibility
- **Protocol:** `PROTOCOL_VERSION` becomes `1.1`, and hello carries `capabilities: ["approval.v1", "datasets.v1", "trusted_grant.v1", "device_cert.v1", "local_db.v1"]`. The cloud accepts `1.0` agents (legacy token auth) until the cut-over date in `11` §3, and rejects interactive agents lacking `approval.v1`.
- **API:** routes stay `/api/...` for the web console; new device endpoints are `/v1/...` on `device.`; breaking changes get `/v2`.
- **Apps:** each request carries `X-Munshi-Client: desktop/1.4.2` (or similar). The cloud keeps a minimum supported version per client and returns `426` with an update link below it.
- **Database:** forward-only numbered migrations (port the existing `MIGRATIONS` style to Alembic-free SQL files run by a small runner), each reversible by a documented down-script where possible.
