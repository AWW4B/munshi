# 10: Roadmap and Sonnet execution instructions

## 0. Rules for Sonnet (read first)
1. Work one task at a time, in order, on a branch `product/<module>-<task>` cut from `main`. **Do not commit, push or merge** unless the user says so for that task. The user commits under their own name, with **no AI co-author line**.
2. Never edit files listed as protected for a task. Abdul Rehman's files (`agent/munshi_agent/{local_setup,discovery,adapters,mapping_llm}.py`, `setup_static/*`, `cloud/munshi_cloud/envfile.py`, `docs/POS_DISCOVERY_AGENT.md`, `agent/tests/test_discovery.py`) may be changed **only** in the tasks marked **[U8]**, and only as described.
3. Every task ends with: the full test suite green (`python -m pytest -q`), new tests for new behaviour, `node --check` on changed JS, and a short report: what changed, what was verified, what was not.
4. Never invent model ids, API fields, or prices; look them up in official docs and cite the URL in a code comment or the task report.
5. **Stop conditions.** Stop and ask the user when: a task needs a decision in `12_OPEN_QUESTIONS.md` that is still open; an approved design does not work in practice (for example, SQLCipher cannot be frozen, or Meta requires something not described); an existing test must be changed to pass (except where the task says so); a task would touch a protected file outside an [U8] task; or a security control would have to be weakened.

## 1. Phase overview and dependencies
```
M0 Foundations ─┬─▶ M1 Internal DB, secrets, containers ─┬─▶ M2 Identity & device trust ─┬─▶ M4 Desktop app + Core + local DB
                │                                        │                              ├─▶ M6 Mobile app
                │                                        └─▶ M3 Entitlements + AI obs.  ├─▶ M7 Team console
                └─▶ M8 Website (independent)                                            └─▶ M9 WhatsApp per shop
M4 ─▶ M5 Adapters, policy broker, Abdul extensions ─▶ M10 UX pass ─▶ M11 Release
```
Priority if time is short: M0, M1, M2, M4, M5, M6 form the core product; M3 and M7 serve your developer requirement; M9 is WhatsApp; M8 is the public site; M10 and M11 are mandatory before launch.

## M0. Foundations
| Task | What | Files | Done when |
|---|---|---|---|
| M0.1 | Run Abdul's branch tests. **Done 16 Nov:** 583 passed, 19 fixture errors (Windows-illegal filename, symlink privilege); see `01` §4 | none | Done |
| M0.1b | **(Needs Abdul's agreement, his test file)** Make `test_discovery.py` Windows-runnable: legal fixture filename, skip symlink case on WinError 1314, add a junction case | `agent/tests/test_discovery.py` | All 19 pass or skip with a reason on Windows; still pass on Linux |
| M0.2 | **(Needs user approval)** User merges `feature/ai-usage-speech-waves` into `main` | none | `main` contains his 3 commits; suite green |
| M0.3 | Measure RTT from 3 Pakistani connections (PTCL, Jazz 4G, Nayatel or a fibre ISP) to candidate AWS regions (me-central-1, me-south-1, ap-south-1, eu-central-1); 100 TCP connects each, report p50/p95 | `docs/product-plan/region-latency.md` | User picks the region |
| M0.4 | GitHub Actions: lint (ruff), tests (SQLite now, Postgres after M1), gitleaks, pip-audit, `node --check` | `.github/workflows/ci.yml` | CI green on `main` |
| M0.5 | Remove the unused `anthropic` dependency if nothing imports it (grep); otherwise report | `cloud/pyproject.toml` | Suite green |
| M0.6 | Route-inventory security test skeleton (`06` §9): enumerate routes, fail on routes without an expectation entry; fill expectations for all current routes | `cloud/tests/test_route_inventory.py` | Passes; adding a route without an entry fails |

## M1. Internal database, secrets, containers
| Task | What | Files | Done when |
|---|---|---|---|
| M1.1 | `Database` facade with SQLite and PostgreSQL backends (`psycopg` 3, pool); `MUNSHI_DATABASE_URL`; SQL migration runner (`migrations/0001_*.sql`), per-dialect DDL | `cloud/munshi_cloud/db/` (new), `store.py`, `memory/store.py`, `telemetry.py`, `devportal/*`, `shopdata.py` | Whole suite passes on both backends in CI |
| M1.2 | Postgres schemas `core`, `relay`, `ai`, `mem`, `wa`, `ops`, `eval` per `04`/`07`; RLS policies; three DB roles | `cloud/munshi_cloud/db/migrations/` | RLS test: tenant A setting sees zero rows of B |
| M1.3 | FTS5 → `tsvector('simple')` + `pg_trgm` for memory search, same scoring | `memory/store.py` | Memory eval cases ≥ current pass count |
| M1.4 | `migrate-to-postgres` exporter with per-table counts and checksums; Category 2 tables skipped and reported | `cloud/munshi_cloud/tools/migrate_pg.py` | Run on a copy of the dev DB: counts match |
| M1.5 | Secrets loader: `MUNSHI_SECRETS=aws` reads Secrets Manager at start (boto3); `local` reads env. `envfile.py` **[U8]**: load only when `MUNSHI_ENV=development`; production refuses to start if a `.env` is present | `cloud/munshi_cloud/secrets.py`, `envfile.py`, `__main__.py` | Tests for all three cases; Abdul's existing env tests still pass |
| M1.6 | KMS wrapper: `generate_data_key`, `decrypt_data_key`, `sign` (ES256), with an AWS backend and a local dev backend that is refused outside development | `cloud/munshi_cloud/kms.py` | Unit tests with the local backend; contract test against moto |
| M1.7 | Redis: shared `RateLimiter` (same interface), nonce cache, relay routing (`shop_id → task id`, pub/sub request delivery, reply future) | `api.py`, `gateway.py`, `cloud/munshi_cloud/redis_state.py` | Two API processes in a test: a query from process A reaches an agent connected to B |
| M1.8 | Dockerfile (non-root, slim, healthcheck), `serve`/`worker` entry points, Terraform for staging (VPC, RDS, ElastiCache, ECS, ALB with two hosts, KMS keys, Secrets Manager, S3/CloudFront) | `cloud/Dockerfile`, `infra/` | Staging up; `/healthz` green; migrations applied by a one-off task |

## M2. Identity and device trust
| Task | What | Files | Done when |
|---|---|---|---|
| M2.1 | Device CA: KMS-signed intermediate, issuance (`x509` via `cryptography`), 30-day certs, serial tracking, renewal, revocation | `cloud/munshi_cloud/devices/ca.py` | Issue → verify chain → revoke → rejected |
| M2.2 | Device request auth middleware for `device.` routes: ALB header parsing (prod) / in-app mTLS (dev), cert lookup, `Munshi-Proof` JWS verification (ES256, `jti` in Redis), access JWT with `cnf.jkt` | `devices/auth.py` | Every 401 code in `05` §1 has a test |
| M2.3 | Users v2: refresh-token families with reuse detection, 10-minute access JWT (KMS-signed), device-bound sessions, logout-all; keep `/api/auth/*` for the web console during migration | `auth/` (new), `api.py` | Tests: rotation, reuse → family revoked, device mismatch → 401 |
| M2.4 | Desktop enrollment endpoints (`05` §2) and the one-desktop-per-shop rule with replace | `devices/api.py` | Tests incl. replace with PIN proof |
| M2.5 | Pairing endpoints (`05` §4), Android attestation verifier (chain to Google roots, challenge, package, signing digest, security level), verification words | `devices/pairing.py`, `devices/attestation.py` | Tests with recorded real attestation chains (fixtures from a physical phone) and forged ones |
| M2.6 | Owner phone verification + password recovery + recovery codes (channel per Q-C3) | `auth/recovery.py` | Tests; no user enumeration in responses |
| M2.7 | Suspicious-activity rules (`06` §4) + owner notifications | `devices/anomaly.py` | Each rule has a test |

## M3. Entitlements and AI observability
| Task | What | Files | Done when |
|---|---|---|---|
| M3.1 | Entitlement model, resolver, Redis cache, `@requires_feature`, `limits` checks (devices, questions, WhatsApp) | `cloud/munshi_cloud/entitlements.py` | Matrix tests; default plan keeps every current shop fully enabled |
| M3.2 | Observability tables (`07` §3) + `RequestRecorder` + encryption (`07` §2) | `telemetry.py`, `observability/` (new) | `07` §6 criteria 1–5 |
| M3.3 | `llm.py` cached/reasoning/audio tokens + cached-input pricing | `llm.py`, `aiconfig.py` | Fake-provider test with OpenAI usage shape |
| M3.4 | Memory events and versions from `memory/store.py` and the manager; context items with versions | `memory/*` | Byte-for-byte reconstruction test |
| M3.5 | Retention purge job for `*_ct` and partitions | `jobs.py` | Frozen-clock test |
| M3.6 | Keep Abdul's `usage_for_plan` working on the new tables (reads `query_red`, or the caller's own decrypted question per Q-A2) | `telemetry.py` | His tests pass unchanged |
| M3.7 | Overhead benchmark | `evals/bench.py` | Report: p95 overhead ≤ +5 ms |

## M4. Desktop app, Core service, local database
| Task | What | Files | Done when |
|---|---|---|---|
| M4.1 | Spike (stop condition): freeze Core with PyInstaller including SQLCipher binding, `pywin32`, `cryptography`, ODBC; run as a Windows service on a clean VM | `core/munshi_core.spec` | Report; stop if SQLCipher cannot be packaged |
| M4.2 | Rename package `munshi_agent` → `munshi_core` with an alias module; keep the CLI commands | `core/` | All agent tests pass unchanged (imports via alias) |
| M4.3 | Device identity on Windows: TPM key via CNG (ctypes to `ncrypt.dll`), DPAPI fallback, TLS-only key, enrollment client, renewal | `core/munshi_core/identity.py` | Works on a TPM VM and a no-TPM VM; key not exportable (test calls export and expects failure) |
| M4.4 | Link v1.1 client: mTLS, challenge response, capabilities (see M5.1), legacy fallback disabled once enrolled | `core/munshi_core/client.py` | Integration test with the local cloud |
| M4.5 | Local API for the shell: 127.0.0.1, per-start secret handed over by Tauri IPC (never in a URL), Host check (Abdul's pattern), endpoints the UI needs (status, approvals, setup wizard actions, local DB CRUD for Category 2) | `core/munshi_core/localapi.py` | Requests without the secret → 401; foreign Host → 403 |
| M4.6 | Category 2 local DB: SQLCipher, schema `04` §3.2, catalog views, key sealing, recovery key, ACLs | `core/munshi_core/localdb/` | Catalog specs answered by the local adapter; wrong key cannot open |
| M4.7 | Move shop features from cloud to Core: entries draft/confirm/undo, credit limits, stock adjustments, imports, reminders scheduling, owner PIN. The cloud `shopapi.py` handlers become relays to Core (same request/response shapes, so the UI changes little) | `shopapi.py`, `shopdata.py`, `core/munshi_core/shopops.py` | Existing `test_shopapi.py` behaviours pass through the relay (tests adapted to a fake Core; the user is told which tests changed and why) |
| M4.8 | One-time migration of cloud-held operational rows to the PC (`04` §3.4), with the 7-day deletion | `core/…/migrate_in.py`, cloud `ops_export` | Counts/checksums equal; rows deleted after the grace period |
| M4.9 | Local backup/restore/export/delete (`04` §3.3) | `core/munshi_core/backup.py` | Restore on a second VM with the recovery key works |
| M4.10 | Tauri shell: window, tray, autostart, close-to-tray, IPC to Core, bundling the shared UI, updater (Ed25519), CSP | `apps/desktop/` | `npx tauri build` installer installs, starts the service, survives a reboot |
| M4.11 | Core update channel: Ed25519-signed zips with pinned keys (keeps the staged rollback); interactive (discovery) shops get a local "install update?" card | `core/munshi_core/updater.py` | Unsigned/tampered zip refused; rollback test still passes |
| M4.12 | First-run wizard (`08` §2.1) and Settings split | `shared/ui/…`, desktop views | Manual QA on a clean VM |

## M5. Adapters, approval policy, Abdul's extensions
| Task | What | Files | Done when |
|---|---|---|---|
| M5.1 | **[U8]** Protocol 1.1: `PROTOCOL_VERSION="1.1"`, `capabilities` in hello, cloud rules from `05` §5; interactive without `approval.v1` → `bad_hello` | `protocol/messages.py`, `gateway.py`, `core/client.py` | Compatibility matrix test: old/new cloud × old/new agent, all fail safe |
| M5.2 | **[U8]** `PolicyBroker` wrapping Abdul's `approve_remote_query`: trusted check first, strict fallback, a second decision source (owner-signed remote decisions), all of his semantics kept | `core/munshi_core/policy.py`; `local_setup.py` only to call the broker | His `test_discovery.py` passes unchanged; new tests for trusted/strict/remote |
| M5.3 | Trusted grants: cloud endpoints (`05` §7), owner-signed grant documents, Core verification, rate and row caps, auto-suspend, audit on both sides | `relay/grants.py`, `core/policy.py` | `06` §9 grant tests |
| M5.4 | Remote approval: cloud fan-out to owner phones (FCM), signed decisions, Core verification | `relay/approvals.py`, `core/policy.py` | Forged-decision test refused |
| M5.5 | **[U8]** Mapping AI via cloud: `POST device./v1/agent/mapping/suggest` (device-authenticated; schema-only payload; uses `aiconfig` component `mapping`; same prompt and validation as Abdul's); `mapping_llm.py` calls the cloud instead of OpenAI; `load_env`/`--env-file` removed; offline suggestions unchanged | `mapping_llm.py`, cloud `relay/mapping.py` | No API key referenced in `agent/`/`core/`; his tests adapted only where they asserted the direct OpenAI call (listed in the report) |
| M5.6 | Adapter interface (`04` §4.1); Abdul's SQLite path becomes `SqliteAdapter` without behaviour change; NexoPOS fixed adapter; Munshi local adapter | `core/munshi_core/adapters/` | All existing executor/discovery tests pass |
| M5.7 | MySQL, PostgreSQL, SQL Server, MongoDB adapters + read-only proof + target validation (`04` §4.2) + Credential Manager storage | `core/munshi_core/adapters/*.py`, `credentials.py` | Integration tests against Docker containers of each engine; write attempts refused; SSRF fixtures refused |
| M5.8 | Discovery wizard extended to network databases (connection form → test → schema → mapping → save), reusing Abdul's proposal/approval flow for every step | `local_setup.py` handlers (additive), UI | Manual QA + tests |
| M5.9 | Schema drift detection (`04` §4.4) | `core/munshi_core/drift.py` | Test: drop a mapped column → dataset disabled and reported |
| M5.10 | **[U8]** Update `docs/POS_DISCOVERY_AGENT.md`: trusted mode, remote approval, cloud mapping, network engines; his original sections otherwise kept | doc | User review |

## M6. Mobile app (Android)
| Task | What | Done when |
|---|---|---|
| M6.1 | Capacitor project; shared UI; Urdu default; CSP | Runs on the emulator |
| M6.2 | Kotlin plugin `MunshiDevice`: Keystore key (StrongBox preferred), attestation chain, `sign()`, biometric gate, mTLS HTTP via OkHttp | Unit tests + physical-phone run |
| M6.3 | Pairing flow UI (`05` §4) | Pair, revoke, re-pair on two phones |
| M6.4 | Talk screen over `device.` APIs; voice capture (OGG/Opus or AAC; STT route supports it) | Ask by voice end to end |
| M6.5 | FCM approvals inbox + decision with biometric | Approve within 60 s from a locked phone |
| M6.6 | Offline/PC-offline states, update prompt on `426` | Manual QA |
| M6.7 | Play Store internal testing track | Installed by 3 testers |
| M6.8 | (Q-B4) Play Integrity check at session start | Per decision |
| M6.9 | (phase 2) Windows TPM key attestation | Later |

## M7. Team console
Merge `static/admin` and `static/dev` into `static/console`; `ops.team_users` with passkeys (`webauthn` library) or TOTP; cookie sessions + CSRF; sections Monitoring (existing portal + `07` §5), Shops & devices (list, suspend, revoke), Entitlements (overrides), WhatsApp health, Security feed, Audit, Settings. Migrate staff users and dev users; remove the two old auth paths after one release. Done when the role matrix test covers every console route and the old routes are gone.

## M8. Website
Astro site per `08` §5, EN/UR with RTL, downloads page reading a `releases.json` (version, SHA-256, signature, date), privacy and terms pages (user supplies the text), CloudFront headers (CSP, HSTS). Done when Lighthouse ≥ 95 for performance and accessibility and links have no internal hosts except "Team sign-in".

## M9. WhatsApp per shop (U7)
| Task | What | Done when |
|---|---|---|
| M9.0 | (User action) Meta business verification, app creation, Tech Provider onboarding, Embedded Signup configuration (Q-C2) | Config id issued |
| M9.1 | `wa.*` tables, encrypted tokens, Embedded Signup completion endpoint, webhook subscription, number registration | Test number connected in staging |
| M9.2 | Webhook router by `phone_number_id`, signature check (existing), dedupe by message id, worker queue | Tests from `06` §9 |
| M9.3 | Authorized senders + one-time code verification | Unknown senders never answered |
| M9.4 | Inbound voice and text → `Assistant.handle(channel="whatsapp")` → reply (text; optional voice) | End-to-end in Urdu, Punjabi, Pashto, English on the test number |
| M9.5 | Strict-mode approvals for WhatsApp queries | Answer arrives after approval on the phone |
| M9.6 | Outbound reminders via `send_reminder`; opt-outs per account | Template sent; STOP honoured |
| M9.7 | Setup and health UI in desktop Settings | Manual QA |

## M10. UX pass
M10.1 baseline usability test (`08` §8) → M10.2 apply `08` items in priority order (X1–X4, first run, approvals, Today, Settings split, mobile states) → M10.3 glossary and Urdu review by a native speaker (also Punjabi and Pashto lexicons, open item T10) → M10.4 accessibility (axe-core in CI, TalkBack) → M10.5 repeat the usability test.

## M11. Release
Production Terraform, backups and restore drill, Sentry, alerts, runbooks, code-signing certificate in CI, store listing, cut-over plan (`11` §3), security checklist sign-off (`06` §9 manual items), and migrating the primary model off gpt-4o-mini via evals (D1, before 14 Jan 2027).
