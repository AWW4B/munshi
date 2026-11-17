# 05: API contracts, protocols and integration flows

Conventions: JSON; errors `{"error": "<human message>", "code": "<machine_code>"}`. Status codes: 400 validation, 401 not authenticated (user or device), 403 authenticated but not allowed (role, entitlement, grant), 404 not found **or** not yours (never reveal existence across tenants), 409 conflict, 423 locked, 426 client too old, 429 rate limited (`Retry-After`), 501 not configured, 503 dependency unavailable (shop PC offline uses code `shop_offline`). Every mutating device request carries `Idempotency-Key` (UUID), and the server stores responses for 24 h.

Hosts: `device.` (mTLS required; desktop core and mobile app), `api.` (TLS; webhooks, website forms, team console API), `console.` (team console static files).

## 1. Device authentication primitives (all `device.` routes)
Every request on `device.` passes three independent checks before the handler runs (`06` §4):
1. **mTLS:** the ALB verified the chain against the Device CA. The API re-reads the forwarded certificate, looks up `serial` in `core.device_certificates` (status `active`, inside validity), and loads the device (status `active`, its shop's tenant active).
2. **Proof of possession:** header `Munshi-Proof: <compact JWS>` signed by the device's hardware key, with claims `{htm, htu, iat, jti, ath, bh}` (method, URL, issued-at within ±60 s, unique id stored in Redis for 120 s, SHA-256 of the access token, SHA-256 of the body). The key must match the certificate's key **and** `core.devices.key_thumbprint`.
3. **User access token** (except the device-only endpoints marked *D*): `Authorization: Bearer <access JWT, 10 min>`, with claims `sub` user, `did` device, `cnf.jkt` device key thumbprint, `sid` session. It is valid only together with the same device's proof.

`401` with `code` `device_unknown | device_revoked | cert_expired | proof_invalid | replay | user_session_expired` tells the client exactly what to repair.

## 2. Desktop enrollment (first install)
| Step | Call | Rules |
|---|---|---|
| 1 | Owner signs in inside the desktop app → `POST api./v1/auth/login {username, password}` (TLS only; the device has no certificate yet) | Lockout as today. Returns `enrollment_ticket` (5 min, single use, bound to user + a fresh nonce). For a new owner account, phone verification (OTP) first |
| 2 | Core generates a P-256 key in the TPM (Microsoft Platform Crypto Provider); fallback: software key sealed by DPAPI, flagged `software` | No key export path in code |
| 3 | `POST api./v1/devices/enroll` *D* `{ticket, kind:"desktop", csr_pem, platform, app_version, key_protection, tpm_attestation?, nonce_signature}` | Ticket valid; signature over the nonce verifies with the CSR key; the user is the owner of the shop; entitlement `desktop` allowed; if the shop already has an active desktop → 409 `desktop_exists`, unless the body has `replace:true` and a fresh owner PIN/OTP proof, in which case the old desktop is revoked |
| 4 | Response `{device_id, certificate_pem (30 days), ca_chain, shop_id, renew_after}` | Desktop status `active` immediately (the owner is present and authenticated); audit `device.enroll` |
| 5 | Core opens WSS to `device./v1/link` with mTLS (§5) | |

Certificate renewal: `POST device./v1/devices/renew` *D* with a CSR for the **same** key, from 7 days before expiry. Expired more than 30 days ago → re-enroll.

## 3. Owner and user sessions on devices
- `POST device./v1/auth/session {username, password, totp?}` → `{access_token, refresh_token}`. The refresh token is opaque, bound to the device, and rotates on every use (a reused refresh token revokes the whole family and is audited as a token-theft signal).
- **Desktop:** the user session is long-lived (refresh 90 days, sliding). The desktop app locks to a **PIN screen** after inactivity instead of logging out, so the shop server never stops serving (requirement: no repeated logins). Core's link uses only the **device** identity, so it keeps serving phones and WhatsApp even when no user is signed in on the PC.
- **Mobile:** refresh 30 days; app unlock by device biometric/PIN via `BiometricPrompt`, which is also required to use the device key (Keystore `setUserAuthenticationRequired`, 5-minute validity), so a stolen unlocked-then-locked phone cannot sign proofs.
- `POST device./v1/auth/logout`, `POST device./v1/auth/logout-all` (owner: all sessions of a user).

## 4. Mobile pairing (unique to one desktop)
```
Owner on desktop: Devices → "Add a phone"
  Desktop → POST device./v1/pairing/start {label?}  (owner session + desktop device)
     checks: entitlement mobile devices active < limits.max_mobile_devices else 403 device_limit
     returns {pairing_id, code (8 chars, base32), expires_at (5 min)}
  Desktop shows a QR = munshi://pair?p=<pairing_id>&c=<code>&h=<SHA-256 of the desktop device cert>
Phone app: scan QR (or type the code)
  Phone generates a P-256 key in Android Keystore (StrongBox if available), with an attestation challenge = SHA-256(pairing_id|code)
  Phone → POST api./v1/pairing/claim {pairing_id, code, csr_pem, attestation_chain[], platform, app_version}
     checks: code hash matches, not expired, attempts < 5 (each failure increments; 5 → pairing burned);
             attestation chain verifies to a Google root; the challenge matches; app package and signing-cert digest match ours;
             key is hardware-backed (TEE/StrongBox) else device marked key_protection='software' (allowed only if entitlement allows);
             creates core.devices(status='pending')
     returns {device_id, status:'pending', verification_words: 3 words derived from the device key}
  Desktop receives a pairing.pending event over its link → shows "Approve this phone? <model> · words: <3 words>"
     Owner compares the words on both screens, then Approve (requires owner PIN) or Reject
  Desktop → POST device./v1/pairing/{pairing_id}/decision {approve:true, pin_proof}
     → certificate issued, device 'active', audit device.pair
  Phone polls GET api./v1/pairing/{pairing_id} (signed with its new key) → receives certificate + CA chain → switches to device. (mTLS)
  The phone then signs in a user (owner or staff) → user session bound to this device
```
Why a copied QR, URL or device id does not work: the code is single use and short-lived; the desktop owner must approve a specific key while comparing words; after that, every request needs the private key, which cannot leave that phone's hardware.

Device management: `GET device./v1/devices` (owner), `POST device./v1/devices/{id}/revoke {reason}` (owner; or team console `ops_admin`), `POST .../suspend`, `POST .../resume`. Revoke takes effect on the next request (no cache longer than 30 s) and kills the device's sessions and pending approvals. Replacing a phone = revoke the old one + pair the new one. Lost desktop = owner signs in on the new PC with password + OTP → enrollment with `replace:true`.

## 5. Core ↔ cloud link (protocol 1.1)
`GET device./v1/link` (WebSocket over mTLS).
```json
{"type":"hello","protocol":"1.1","agent_version":"2.0.0","catalog_version":2,
 "capabilities":["approval.v1","datasets.v1","trusted_grant.v1","device_cert.v1","local_db.v1"],
 "data_mode":"byo","engine":"mysql","interactive_approval":true,
 "datasets":{"customer_balances":["customer_name","balance_due"]},
 "grant":{"id":"…","scope_hash":"…","expires_at":"…"} }
```
Server → `{"type":"challenge","nonce":"…"}`; Core → `{"type":"challenge_response","sig":"<JWS over nonce|tls_cert_serial|ts>"}`; Server → `hello_ok` or `hello_rejected{reason}`.

Rejection rules (in order): unknown/revoked device → `revoked`; protocol major ≠ 1 → `incompatible_protocol`; agent below the minimum version → `upgrade_required`; `interactive_approval` true but the cloud permission (Abdul's table) not allowed → `discovery_permission_required`; `interactive_approval` true without `approval.v1` → `bad_hello`; `datasets` fails catalog validation → `bad_hello` (Abdul's check). **Legacy 1.0 agents** (token auth on `/agent/ws`) remain accepted until the cut-over date and are labelled "legacy" in the console.

Messages added: `approval_request`/`approval_result` (cloud asks Core to obtain an approval in strict mode; Core may answer from the local UI or forward to the owner's phone via the cloud), `grant_update` (owner changed mode or grant: Core verifies the owner signature before applying), `entitlements` (snapshot pushed on change), `pairing_pending`, `ops_export` (one-time Category 2 migration, §3.4 of `04`), `send_reminder` (Core → cloud: send a WhatsApp template; the cloud does not store the reminder list).

## 6. Relay of a question (phone, WhatsApp, or desktop chat)
```
client → POST device./v1/ask {text | audio_ref, thread_id?, language_hint?}       (user + device checks)
 cloud: entitlement ask (and voice/whatsapp) → quota → Assistant pipeline → spec
 cloud: shop link up?  no → 503 shop_offline ("Your shop PC is off or offline since 14:02")
 cloud: available_spec(spec, link.datasets)? no → answer "needs fields not mapped" (Abdul's message)
 cloud → Core: query{request_id, spec, channel, user_id, device_id, requested_at}
 Core decision (06 §5):
   mode == trusted and grant active and grant covers spec fields, channel and rate → run
   else strict → approval_request:
       desktop UI open → card on the PC
       and push to the owner's paired phones (FCM data message → app fetches GET device./v1/approvals/{id})
       first valid decision wins; expiry 60 s (Abdul) → result 'not_approved'
 Core → cloud: result{rows, row_count, truncated, approval_path} | error
 cloud → composer → response to the client; telemetry + approval record
```
Phone approval endpoint: `POST device./v1/approvals/{id}/decision {allow}`. It requires the owner role, a paired device of that shop, a biometric-unlocked key (enforced by the Keystore), and the approval still pending. The cloud forwards the signed decision to Core, and **Core verifies the owner device's signature itself** (it keeps the owner devices' public keys), so a compromised cloud cannot forge approvals.

## 7. Trusted grant management
`GET device./v1/access` → mode, grant, mapped fields. `POST device./v1/access/grant {datasets, channels, expires_in_days (1–90), max_queries_per_hour, max_rows}` (owner only, from a paired device, requires PIN) produces a grant document. The owner's device **signs** it. The cloud stores it and pushes `grant_update` to Core. Core checks the signature against the owner's device key and the scope against the current mapping, then activates it. `POST device./v1/access/revoke` (one tap; also on the desktop) → immediate on both sides. `POST device./v1/access/mode {mode}` switches strict/trusted (trusted needs an active grant).

## 8. Entitlements
`GET device./v1/entitlements` → `{features:{…}, limits:{…}, notices:[…]}`, also pushed to Core over the link. Server enforcement: decorator `@requires_feature("whatsapp")` on handlers, plus `limits` checks in the relevant flows. Denied → `403 {"code":"feature_disabled","feature":"whatsapp","message":"WhatsApp is turned off for this shop. Contact Munshi support."}`. Team console: `POST api./v1/ops/tenants/{id}/overrides`, `DELETE …/{override_id}` (`ops_admin`; audited). The "they should keep access until billing exists" policy = the default plan `pilot` enables everything; overrides are the only way to restrict.

## 9. WhatsApp: each shop's own WABA (U7)
### 9.1 Setup (desktop app → Settings → WhatsApp)
1. Prerequisites screen: a Facebook Business account, a phone number not registered on the WhatsApp app (or eligible for coexistence; see `12` Q-C2), and the owner present.
2. "Connect WhatsApp" opens Meta **Embedded Signup** (Facebook Login for Business with Munshi's configuration id) in the system browser. The completion page on `api.` receives `code`, `waba_id` and `phone_number_id`.
3. The cloud exchanges `code` for a business integration token (server-side, app secret in Secrets Manager), encrypts it with a KMS data key into `wa.accounts.business_token_ct`, subscribes Munshi's app to the WABA's webhooks, registers the number with a 6-digit PIN that the cloud generates and stores encrypted, and verifies by fetching the phone number status.
4. Authorized senders: the owner adds staff (existing users with verified phones) to "Who can ask Munshi on WhatsApp". Each sender proves the number by replying to a one-time code sent by the shop's WABA.
5. The health panel shows status, last webhook received, the last 20 events (no bodies), errors with plain explanations, plus "Send test message" and "Disconnect" (unsubscribes, deletes the token, marks disconnected; audited).

### 9.2 Inbound voice or text from an authorized sender
```
Meta → POST api./webhooks/whatsapp  (verify X-Hub-Signature-256 over the raw body; else 401)
  → enqueue to worker, return 200 immediately
worker: account = wa.accounts by metadata.phone_number_id  (unknown → drop + metric)
  sender authorized for this account?  no → ignore (do not reply; these are the shop's customers) + count
  entitlement whatsapp and monthly limit ok?  no → reply once per day "WhatsApp questions are paused for this shop."
  message type audio → GET media URL with the shop's token → download (≤16 MB, audio/ogg|mpeg|mp4|amr) in memory, never stored
     → speech.transcribe (provider route by language hint: Urdu default; Groq/xAI/Azure per aiconfig)
  text → as is
  Assistant.handle(channel="whatsapp", user=sender's user, device=None, shop) → same pipeline, same confidence gate
     confirm needed → reply "Did you mean: … ? Reply 1 for yes, 2 to change" (working memory holds it; 30 min)
  reply language = detected language (ur/pa/ps/en; Roman Urdu stays Roman Urdu)
  send text reply (inside the 24-hour customer-service window, so no template is needed)
  if the incoming message was a voice note and the shop setting "reply with voice" is on → TTS → upload media → send audio
  record wa.message_log (no body) + ai.* (encrypted body per U4)
```
WhatsApp is a **channel without a device key**. Its trust rests on WhatsApp's own sender authentication, the authorized-sender list, and the shop's access mode. Data access from WhatsApp in **strict** mode triggers an approval request to the owner's phone or PC exactly like any other query. Writes from WhatsApp are open question Q-C1 (default: drafts only, confirmed in the app).

### 9.3 Outbound reminders
Core decides who gets a reminder (local DB) and calls `send_reminder {to_phone, template, variables}` over the link. The cloud checks the opt-out hash, sends with the shop's token, and logs status with the phone hashed. The cloud keeps no reminder list.

## 10. Rate limits (Redis, per key, sliding window)
| Key | Limit |
|---|---|
| Login per IP / per username | 10/min / 5 failures → 15 min lock (existing) |
| Pairing claim per pairing id / per IP | 5 total / 20 per hour |
| `/v1/ask` per user / per shop | 20/min / 120/min |
| Approvals decisions per device | 30/min |
| WhatsApp inbound per sender | 10/min, then a polite "slow down" once |
| Team console login per IP | 5/min |
| Trusted grant queries | `max_queries_per_hour` from the grant (Core and cloud both enforce) |
