# 02: Gap analysis

Status key: **Done** (works and is tested), **Partial**, **Missing**, **Unsafe** (exists but conflicts with a security requirement), **Investigate**.

| Area | Requirement | Status | Evidence / what exists | What is needed | Plan ref |
|---|---|---|---|---|---|
| Website | Public product site, features, docs, downloads | Missing | `/` redirects to the app | Static site with downloads (installer, APK), docs, privacy, support | 03 §3.6, M8 |
| Website | Optional developer-only login, no internal info public | Partial | Dev portal exists as an opt-in plugin at `/dev/`, IP allow-list | Separate host `console.` with passkey/TOTP MFA; no link to internal pages from the public site other than a plain "Team sign-in" | 06 §3, M7 |
| Dev portal | Benchmarks, analytics, tokens, users, provider usage | Done (metrics) | `devportal/` 31 tests | Merge staff console in, add tenant/device/entitlement admin | M7 |
| Dev portal | Per-request query, response, tokens split (input/output/cached), cost, time, catalogue vs model | Partial | `ai_requests`/`ai_calls`; no cached tokens; text redacted by default | Encrypted full content (U4), cached/reasoning token columns, per-stage timings | 07 |
| Dev portal | Memory per prompt (semantic, procedural, context, working, session, episodic) as a database | Missing | Only memory item ids per request | `ai_context_snapshots`, `ai_memory_events`, prompt snapshots, tool calls | 07 §3 |
| Data | Online managed internal database | Missing | SQLite file | Managed PostgreSQL, migration tooling, RLS | 04 §2, M1 |
| Data | Category 2: Munshi-provided shop DB, local only, customer-owned | Missing | Operational tables are in the cloud (Unsafe under U5) | Local encrypted SQLite on the shop PC via the desktop core; move `entries` etc. | 04 §3, M4 |
| Data | Category 3: BYO DB (MySQL, PostgreSQL, SQL Server, MongoDB, SQLite; local or online) | Partial | Abdul's SQLite discovery + mapping; NexoPOS fixed adapter | Adapter interface + engines, credential store, SSRF/target validation | 04 §4, M5 |
| Secrets | Keys only on trusted servers; "proxy" | Partial | Keys only in cloud env, never sent to clients. **Unsafe:** Abdul's mapping AI key on the shop PC | Secrets manager, KMS envelope keys, rotation runbook; mapping via cloud | 06 §6, M1/M5 |
| Desktop | Native desktop app = shop server for phones and WhatsApp | Missing | Headless Python agent + web console | Tauri 2 app + desktop core service (evolved agent) | 03 §3.2, M4 |
| Desktop | No repeated logins; reliable start/stop/recovery | Partial | Agent Windows service with backoff, staged updates | Device identity independent of user session; auto-start; health UI | 06 §4, M4 |
| Desktop | Device limit, multiple phones per desktop | Missing | none | Entitlement `max_mobile_devices`, enrollment flow | 05 §4, M3 |
| Entitlements | Devs revoke features per shop/device; billing later | Partial | `tenants.status`, `plan`, `monthly_query_quota` | `entitlements` model + enforcement + console UI; no payments | 04 §2.6, M3 |
| Mobile | Native app paired uniquely to one desktop | Missing | PWA talk screen | Capacitor Android app, hardware-backed key, pairing via desktop QR + owner approval | 05 §4, M6 |
| Mobile | Copied URL/QR/device id must not grant access | Missing (no device auth at all) | Bearer token works anywhere | U3 layered trust | 06 §4 |
| WhatsApp | Setup interface for the shop's own WABA | Missing | One platform-wide number from env vars, outbound templates only | Meta Embedded Signup, per-shop WABA records, token storage, health | 05 §6, M9 |
| WhatsApp | Voice note → STT → answer in same language → reply | Missing | Webhook handles receipts and STOP only | Inbound pipeline reusing `Assistant.handle(channel="whatsapp")` | 05 §6, M9 |
| Language | Urdu default, reply in the user's language, confirm when unsure | Partial | Server default `ur`; client defaults to English unless browser is Urdu | Client default `ur` for new users | 08, M10 |
| Security | Leak prevention, CSP, headers, rate limits, IDOR, CSRF, SSRF | Partial | CSP, headers, tenant scoping, JSON errors, log scrubbing, in-process rate limiter | Shared rate limiter (Redis), response schema allow-lists, secret scanning in CI, SSRF guards on the agent, source maps not shipped | 06 |
| Auth | MFA, password reset, account recovery, token rotation | Missing | none | Owner phone OTP (WhatsApp or SMS) + recovery codes; passkeys/TOTP for internal staff | 06 §3 |
| Auth | Direct URL to admin page without credentials | Done (server) | Every `/api/admin` and `/api/dev` route checks role; pages are static shells that render nothing without a token | Add explicit tests for every route (route-inventory test) | 06 §8 |
| Ops | CI/CD, monitoring, backup, DR | Missing | none | GitHub Actions, containers, managed DB backups/PITR, Sentry, uptime checks | 11 |
| UX | Friendly desktop and mobile experience | Investigate | QA feedback unspecific | Heuristic audit (08) + 5-user moderated test before and after | 08 |
| Dev env | Proper tools to view desktop and mobile apps | Missing (no native apps) | Browser at a port only | Tauri dev window, Android Studio emulator, Chrome remote debugging | 09 |

## Conflicts found between requirements and existing code (resolved with you)
1. Abdul's "no automatic approval" versus unattended WhatsApp and phone queries → resolved by U2 (two modes).
2. Cloud-held shop ledger versus "customer data never in Munshi's database" → resolved by U5 (move to the PC).
3. Agent-side AI key versus "secrets only on trusted servers" → resolved by U8 (route through cloud).
4. "Desktop is the server" versus internet-reachable phones → resolved by U1 (cloud relay).

## Remaining conflicts that need your decision
See `12_OPEN_QUESTIONS.md`: what WhatsApp may do (reads only vs writes), browser access to the shop app after native apps exist, and shop users seeing USD cost (Abdul's feature).
