# Production Security — UniversaPOS (Munshi)

Status of the security measures requested for production, as implemented in
this codebase. Everything except the explicitly deferred items below is
**implemented and tested**. AI-related controls are described in `PERMISSIONS.md` and the root `STATE.md`.

## 1. Frontend security — implemented

| Measure | Implementation |
|---|---|
| No secrets in frontend code | No API keys, DB passwords or tokens exist in the bundle; build is verified clean. |
| No `VITE_*` public secrets | None used; the app has no public secret variables. |
| Tokens in HttpOnly cookies | Session token is set by `POST /api/auth/login` as an **HttpOnly, SameSite=Lax** cookie (`munshi_session`); `Secure` is added automatically on HTTPS. |
| No tokens in localStorage | Removed entirely — the SPA never sees the token (`frontend/src/api/client.js`, `context/AuthContext.jsx`). |
| CSP | `Content-Security-Policy` sent on every response (`app/main.py`): `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'`. |
| Clickjacking | `X-Frame-Options: DENY` + CSP `frame-ancestors 'none'`. |
| XSS | React escapes all user text; no `dangerouslySetInnerHTML` anywhere. |
| Tokens in URLs | **Removed.** Query-string `?token=` auth is rejected; files/images authenticate via cookie (`RecordFormDialog.jsx`, `RecordDetailPage.jsx`, `SettingsPage.jsx`). |
| File uploads | Extension allowlist + 10 MB cap + **magic-byte verification** (content must match declared type) + server-generated UUID filenames + strict name regex on download (`app/routers/uploads.py`). |
| Route-level permission checks | UI hides/blocks by role **for usability only** — every endpoint re-checks server-side. |
| Session lifecycle | Logout deletes the session server-side and clears the cookie; sessions expire after 7 days with sliding renewal; password change revokes all sessions of that user. |
| Internal error details | Unhandled errors return a generic message + short reference ID; tracebacks are logged server-side only. |

## 2. Backend security — implemented

**Authentication**
- Passwords hashed with PBKDF2-SHA256, **600,000 iterations** for new hashes
  (legacy 200k hashes verify transparently; re-hash on next password change).
  Constant-time comparison (`app/security.py`). Argon2id/bcrypt are a drop-in
  swap of `hash_password`/`verify_password` if a native wheel is acceptable.
- Strong passwords: minimum 8 characters enforced on create and change.
- Login rate limiting / progressive lockout: 5 failures within 15 min per
  username+IP ⇒ 5-minute lockout with HTTP 429 (`app/security.py`,
  `app/routers/auth.py`).
- Sessions are opaque 256-bit random tokens stored server-side; short-lived
  (7 days) with sliding renewal; destroyed on logout and on password change.
- Bearer-token auth is retained **only** for API clients/tests; browsers use

**Authorization**
- RBAC (owner/superadmin/manager/cashier) checked in every protected dependency.
- Object-level authorization and tenant isolation on every query — all data
  carries `business_id`, derived **only** from the authenticated session,
  never from the request body. Cross-tenant access is explicitly tested
  (multi-tenant suite: 43 checks — product/customer/sale/report/dashboard/
  builder isolation all verified).

**API security**
- Strict request schemas via FastAPI + explicit validation; unknown table
  PATCH keys rejected (BuilderError 400).
- Request body limit: 413 above 25 MB (middleware in `app/main.py`).
- Pagination and result caps on list endpoints; external POS queries capped
  at 200 rows.
- All SQL is parameterized; no user input is ever concatenated into SQL.
- Generic client errors; detailed errors logged privately with
  `X-Request-ID` correlation IDs on every response.
- Uploads: MIME/extension allowlist, content sniffing, size cap, UUID names,
  storage outside any executable path, served only to authenticated users.
- Path traversal: filenames validated by strict regex; builder identifiers
  validated and mapped to internal names.

**HTTP security (all responses, `app/main.py`)**
`Content-Security-Policy`, `X-Frame-Options: DENY`,
`X-Content-Type-Options: nosniff`, `Referrer-Policy:
strict-origin-when-cross-origin`, `Strict-Transport-Security` (when HTTPS),
`Cache-Control: no-store` on `/api/*`, request-size limit, request IDs.

**Secrets**
- No `.env` file exists; configuration is environment-based
  (`POS_DATA_DIR`, port). No secrets printed to logs; no DB credentials are
  ever sent to the browser. External POS connection passwords are base64
  obfuscated today — encryption at rest is a known gap (deferred, below).

**Logging & monitoring**
- Audit log covers: logins (via sessions), permission failures (403s),
  schema changes (who/what recorded), imports/exports, uploads, record
  create/modify/archive, and administrative actions.
- Never logged: passwords (failed-login records store only username+IP+time),
  tokens, connection credentials, card data (not collected).

## 3. Database security — implemented / documented

- SQLite in single-process mode; every connection is per-operation.
- External POS connections are **read-only by construction**: SQLite opens
  with `mode=ro` URI, PostgreSQL uses a `readonly` session, MySQL expects a
  read-only DB user; plus table allowlist (per-table approval), safe
  identifier quoting, 200-row cap, 5 s connect timeout, and audit of
  discovery/queries (`app/routers/ext.py`).
- Schema changes go through the metadata-driven builder (no arbitrary DDL
  from users): names validated, reserved names blocked, duplicate fields
  blocked, formulas are sandboxed evaluators (no `eval`), field-level
  permissions, archive-before-purge with retention period, all changes
  audited.
- Import validation: mapping by field names, duplicate detection (including
  existing-DB rows), row/size limits, per-row error reporting.
- Backups land in `DATA_DIR/backups/` — keep this directory out of any
  web-served path (the app serves only `/api/*` and the SPA bundle).

## 4. Multi-tenant isolation — implemented & tested

Every table carries `business_id`; every query filters by the business of
the authenticated user (never a client-supplied tenant id). Verified by the
dedicated multi-tenant suite: cross-business reads, IDOR-style fetches,
writes, reports, dashboards, builder tables and user listings all rejected
(43/43 PASS).

## 5. Deferred / deployment-level items

These cannot be finished in application code alone and are the operator's
checklist when deploying:

1. **HTTPS termination** (reverse proxy) — cookie `Secure` flag and HSTS
   activate automatically once `request.url.scheme == "https"`.
2. **Admin MFA** — needs a TOTP/WebAuthn dependency choice; login lockout
   already limits credential stuffing meanwhile.
3. **Encrypt external DB passwords at rest** — currently base64-obfuscated
   in the local DB; use an OS keyring or Fernet key from the environment.
4. **Encrypted/offsite backups + restore drill** — backups are plain SQLite
   files in `DATA_DIR/backups/`; schedule `backup` + encrypt + test-restore.
5. **Firewall / private network for DB ports** — N/A for embedded SQLite;
   applies to external POS DB hosts.
6. **Dependency scanning** — run `pip-audit` and `npm audit --omit=dev` in
   CI; no vulnerable packages were knowingly introduced.
7. **Malware scanning of uploads** — magic-byte + type checks are in place;
   hook ClamAV here if threat model requires it.
8. **Centralized monitoring/alerting** — logs (with request IDs) are ready
   to ship to any collector.

## Verification

- Regression suites after these changes: b1 27/27, b2 17/17, b3 31/31,
  multi-tenant 43/43, local 20/20 — **138/138 PASS**.
- Full user journey: **103/103 PASS**.
- Security smoke test (`/tmp/sec_test.py`): CSP/XFO/nosniff/Referrer-Policy/
  Request-ID present; login sets HttpOnly+SameSite cookie; query-token auth
  rejected; 5 bad logins ⇒ 429 lockout; 26 MB body ⇒ 413; renamed-exe upload
  rejected by magic bytes; `npm run build` clean.
