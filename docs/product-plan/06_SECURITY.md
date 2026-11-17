# 06: Security architecture

## 1. Assets and threat model
| Asset | Threats | Primary controls |
|---|---|---|
| Customer business data (on the shop PC) | Remote query without consent, cross-shop access, exfiltration through AI | Core is the only executor; strict/trusted policy enforced on the PC; tenant-bound device certs; read-only adapters; row and rate caps |
| Customer DB credentials | Theft from config, logs, cloud, model prompts | Only in Windows Credential Manager on the PC; never serialized elsewhere; scrubbed from logs |
| AI request content (U4) | DB leak, insider browsing | KMS envelope encryption; analysts see redacted; admin decrypt needs reason + audit; 30-day retention |
| Provider keys, Meta tokens, DB password | Leak through code, logs, clients | Secrets Manager / KMS; never sent to clients; gitleaks in CI; log scrubber |
| Device identity | Impersonation by copying URL/QR/ids/tokens | Hardware key + certificate + mTLS + per-request proof + owner approval at enrollment |
| Team console | Credential stuffing, phishing, privilege escalation | IP allow-list, passkeys (WebAuthn) or TOTP mandatory, role matrix, append-only audit |
| Update channel | Malicious update to shop PCs | Authenticode + Tauri updater Ed25519 signatures; Core zips Ed25519-signed with a pinned key (fixes T2) |

Attackers considered: an internet attacker; another Munshi customer (horizontal); a shop employee exceeding role (vertical); a person with a copied link, QR, token or device id; a stolen or lost phone; a compromised cloud component (limits blast radius: it cannot forge owner approvals or read customer DB credentials); a malicious schema name trying prompt injection (Abdul's "schema names are untrusted data" rule extended to all prompts).

## 2. Identity types (each validated independently)
1. **User** (owner, accountant, salesman, viewer): password + optional TOTP; owners must have a verified phone.
2. **Device** (desktop, mobile): hardware key + Munshi-issued certificate.
3. **Team member** (developers, Munshi ops): separate identity on `console.`, passkey or TOTP required.
4. **Channel identity** (WhatsApp sender): WhatsApp's authenticated sender id + the shop's authorized-sender list.

A device request is authorized only if **both** the device (active, belongs to the shop) and the user (active, role permits, session bound to that device) pass. The desktop Core link is device-only and can do device-scoped things only (serve queries the cloud relays on behalf of an authenticated user or sender, report health); it cannot call user endpoints.

## 3. User and team authentication
- **Passwords:** scrypt (existing), minimum 12 characters (existing); add a breached-password check against a bundled top-100k list (offline, no external call).
- **Owner phone verification and recovery:** OTP to the owner's phone. The channel is SMS via a provider, or WhatsApp authentication templates via **Munshi's own** WABA (open question Q-C3). 6 digits, 10 min, 5 attempts. Recovery: forgot password → OTP to the verified phone **plus** one of: a 10-code recovery sheet given at signup, or confirmation from an active paired device. Staff passwords are reset by the owner (owner PIN required).
- **Owner MFA:** TOTP optional for owners in phase 1; required for sensitive owner actions (enabling a trusted grant, replacing the desktop, deleting data, connecting WhatsApp) via the **owner PIN on a paired device**, which is device-bound and so acts as a second factor.
- **Team console:** WebAuthn passkeys (preferred) or TOTP; no SMS. Sessions are cookie-based (`__Host-` prefix, `Secure`, `HttpOnly`, `SameSite=Strict`), 8 hours absolute, 30 minutes idle. CSRF: same-site cookies plus a double-submit token on every POST. Merge staff users into `ops.team_users`; migration invites existing staff to enrol a passkey on first login.
- **Revocation:** user deactivation, password change, device revoke and "log out everywhere" revoke sessions and refresh families immediately; access JWTs are at most 10 minutes and include `sid`, which is checked against a Redis revocation set.
- **JWT signing:** ES256 key in KMS (sign via the KMS API, cached public key for verification); `kid` rotation every 90 days with overlap.

## 4. Device trust (U3), layer by layer
| Layer | Desktop (Windows) | Mobile (Android) |
|---|---|---|
| Key generation | P-256 in TPM 2.0 through CNG "Microsoft Platform Crypto Provider" (non-exportable). No TPM → software key sealed by DPAPI machine scope, `key_protection='software'`, shown to the owner as "Lower protection: this PC has no TPM" | Android Keystore, StrongBox if available, else TEE; `setUserAuthenticationRequired(true, 300s)`; non-exportable |
| Attestation | Records TPM presence and key properties (NCrypt export policy, provider). Full TPM key attestation with an AIK is **phase 2** (complex; tracked as M6.9) | Key Attestation certificate chain verified against Google roots; checks attestation challenge, package name, signing-cert digest, security level, verified boot state. Play Integrity verdict as an extra signal (open question Q-B4) |
| Certificate | X.509 from the Munshi Device CA (KMS asymmetric key; CA cert kept offline-signed by a root that is generated once and stored in two sealed places). 30-day validity, auto-renew with the same key | same |
| Transport | **mTLS** on `device.`. Practical constraint: Python's TLS stack cannot use a TPM-resident key, so Core uses a **second, TLS-only key** (software, DPAPI-sealed, certified in the same enrollment) for the TLS handshake, and the **TPM key** for the challenge at link start and for every request proof. Both certificates are tied to the same device record; either one revoked = device revoked | mTLS with the same Keystore key via an OkHttp `KeyManager` (Keystore keys can be used for TLS client auth) |
| Proof of possession | Signed `challenge_response` at link start (TPM key); signed `Munshi-Proof` on HTTPS calls | `Munshi-Proof` signed per request (Keystore key, biometric-gated) |
| Server checks | ALB chain check → app: cert serial active, device active, key thumbprint match, proof valid and fresh, `jti` unused, user session bound to this device | same |

**Why copying things does not work:** URL, shop id, device id and QR are public-ish identifiers. The pairing code is single use within 5 minutes and must be approved by the owner on the desktop after comparing words. Tokens are useless without proofs from the hardware key. Certificates are useless without the private key. Device fingerprinting (model, OS, IP) is used only as an **anomaly signal**, never as authentication.

**Suspicious-activity detection (auto-suspend the device or grant):**
- A proof replay or an invalid signature after successful enrollment → suspend the device, notify the owner.
- Refresh-token reuse → revoke the session family, notify.
- The same device certificate seen from two IP prefixes within 5 minutes (two concurrent links) → suspend.
- Under a trusted grant: rate above `max_queries_per_hour`, a spec outside the grant, or more than 3 denied specs in 10 minutes → suspend the grant (back to strict), notify the owner.
- Attestation degrades (bootloader unlocked) at renewal → mark `untrusted`; owner decides.
All of these write `core.audit_log` entries and an alert to the team console "security" feed.

## 5. POS access policy enforcement (U2 + Abdul's model)
Core is the **policy enforcement point**; the cloud is a convenience copy.
```
on query(spec, channel, user_id, device_id) at Core:
  compiled = adapter.compile(spec, mapping)          # rejects unmapped fields (Abdul)
  if local_settings.discovery_mode and cloud permission revoked (Abdul's gate): refuse
  if mode == 'trusted':
      g = grant (verified owner signature, not expired, status active)
      if g and spec.dataset in g.datasets and spec.fields ⊆ g.datasets[ds] and channel in g.channels
            and rate(g) < g.max_queries_per_hour and spec.limit <= g.max_rows:
           run; audit(local + cloud) with path='trusted_grant'; return
      else: count anomaly (may suspend); fall through to strict
  strict: create approval (Abdul's proposal object: single use, 60 s, scope hash of the exact compiled query)
      show on desktop UI (Abdul's card) and request remote approval (cloud → owner phones)
      accept the first decision that is: from the local UI token holder, or an owner-device-signed decision whose
        signature verifies against owner device keys Core knows, matching the scope hash, before expiry
      allowed → run once; anything else → 'not_approved'
```
Backward compatibility with Abdul's code: his `LocalSetup.approve_remote_query` remains the strict path. A new `PolicyBroker` wraps it and adds (a) the trusted check before it and (b) a second decision source (remote signed decisions). His proposal objects, expiry, single use, scope hashing and audit file are reused, not replaced. His doc gains a "Trusted mode" section; the sentence about no automatic approval mode is reworded to "no automatic approval unless the owner enables a time-limited trusted grant".

**Writes:** Category 2 writes (Munshi's own local DB) follow the app's existing rules (drafts, confirm, undo, owner PIN for sensitive changes). Category 3 is read-only, always. NexoPOS write-back remains decision D4 (not in scope).

## 6. Secrets and keys
| Secret | Store | Rotation |
|---|---|---|
| OpenAI/xAI/Groq/Azure keys | Secrets Manager | 90 days or on suspicion; runbook in `11` §7 |
| Meta app secret, Embedded Signup config | Secrets Manager | on suspicion |
| Per-shop WABA tokens | `wa.accounts` encrypted with a KMS data key | refreshed or replaced when Meta invalidates; disconnect deletes |
| DB passwords (`munshi_app`, `munshi_console`, `munshi_migrator`) | Secrets Manager with RDS rotation | 30 days |
| Observability content key | KMS CMK `munshi/ai-content` (envelope; data key per month) | yearly automatic CMK rotation |
| Device CA signing key | KMS asymmetric `munshi/device-ca` | yearly: new intermediate, overlap 60 days |
| JWT signing | KMS asymmetric `munshi/jwt` | 90 days with overlap |
| Release signing (Tauri updater, Core zips) | Ed25519 private keys in the CI secret store, usable only from tagged release jobs with a required reviewer | yearly; public keys pinned in apps, with the next key pre-pinned |
| Code-signing certificate (Authenticode) | CI secret / cloud signing service | per certificate validity |
| Customer DB credentials | Windows Credential Manager on the shop PC only | by the shop through the wizard |

Local development: `.env` is loaded only when `MUNSHI_ENV=development` (U8). If `MUNSHI_ENV` is `production` and a `.env` file is present in the working directory, startup fails with a clear message. The agent's `--env-file` for mapping AI is removed with U8 (the mapping goes through the cloud).

## 7. Web and API guardrails
- **Response allow-lists:** every handler returns a serializer that lists fields explicitly (no `SELECT *` rows passed through). Tests assert that response keys ⊆ allowed keys for every route (route-inventory test).
- **Errors:** `json_errors` middleware (existing) returns a generic message plus a correlation id; stack traces only in logs (scrubbed).
- **Headers (existing, extend):** CSP `default-src 'self'` with no inline code; `frame-ancestors 'none'`; HSTS on all hosts; `Cross-Origin-Opener-Policy: same-origin`; `Permissions-Policy` with `microphone=(self)` only on app pages.
- **CORS:** none on `device.` (apps are not browsers); `api.` allows only the website origin for its form endpoints; the console is same-origin.
- **CSRF:** cookie-based console only (see §3); device APIs use non-cookie auth.
- **SSRF:** the cloud fetches only fixed provider hosts (OpenAI, xAI, Groq, Azure, `graph.facebook.com`, Meta media CDN hosts returned by the Graph API) through an egress allow-list in the HTTP client wrapper. On the PC: `04` §4.2.
- **Injection:** specs compiled from the catalog only (existing); Mongo operator allow-list; prompts treat user, schema and memory text as data (delimited, never as instructions).
- **XSS:** no `innerHTML` outside `lib.js` (existing test); Tauri CSP; Capacitor CSP.
- **Source maps and debug endpoints:** none shipped; `/healthz` returns `{status, version}` only; the dev portal plugin is not loaded on `api.`.
- **Logs:** the existing `ScrubbingFormatter` everywhere (cloud, Core); Sentry `before_send` scrubbing; phone numbers and CNICs redacted.

## 8. The explicit scenarios you asked about
1. **"My friend's link in my browser":** a link only names a page or resource. Every API call is authorized by the session, the device, the role and **resource ownership** (the shop is derived from the caller, never from a URL parameter alone; `_shop()` already does this). Test: user A requests user B's resource ids → 404.
2. **"Admin URL without credentials":** console pages are static shells with no data. Every `/v1/ops/*` and `/api/dev/*` call needs a console session with MFA and the right role; without one → 401 and redirect to sign-in. The console host is unreachable outside the IP allow-list (404). Test: every console route without a session → 401; with a shop user's token → 401 (separate identity); with `dev_viewer` on an admin route → 403.

## 9. Security test plan (all automated unless noted)
| Test | How | Pass criterion |
|---|---|---|
| Route inventory | Enumerate the aiohttp router; for every route assert expected auth and role/feature by calling it as anonymous, wrong tenant, each role, a revoked device, an expired cert | 100% of routes have an expectation entry; any new route without one fails CI |
| IDOR / cross-shop | Two tenants with fixtures; swap every id in every route | 404 everywhere, zero data |
| Vertical escalation | viewer/salesman calling owner endpoints | 403 |
| Device impersonation | Reuse another device's cert with a different key; replay a proof; reuse a pairing code; claim with a non-attested key; copy the access token to a new device | All rejected with the specific 401 code |
| Desktop link | Connect without a cert, with a revoked cert, with a valid cert but wrong TPM signature, two concurrent links | Rejected; second link suspends the device |
| Grant enforcement (Core) | Specs inside and outside the grant, expired, over rate, after revoke | Only in-scope run; anomalies suspend |
| Remote approval forgery | Cloud test double sends a decision not signed by an owner device | Core refuses |
| Rate limits | Burst each limited route | 429 with `Retry-After` at the configured threshold |
| Secret leakage | gitleaks on repo and build artifacts; a response scanner in integration tests for key-shaped strings; log capture assertions | Zero findings |
| WhatsApp webhook | Bad signature, unknown phone number id, unauthorized sender, replayed message id | 401 / ignored / ignored / deduplicated |
| DB isolation | RLS on: query `ai.requests` with the tenant setting for A, expect zero rows of B; console role cannot write `ai.*` | Enforced by Postgres |
| BYO adapter safety | Write attempts, DDL, `$where`, link-local/metadata host targets, DNS rebinding fixture | All refused |
| Dependency audit | `pip-audit`, `npm audit` (site/apps), `cargo audit` (Tauri) in CI | No high/critical without a documented exception |
| Manual (per release) | OWASP ASVS L2 checklist pass on auth, session and access control; Android app tested on a rooted emulator to confirm attestation rejects | Signed checklist in the release notes |
