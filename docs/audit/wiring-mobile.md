# Wiring audit: mobile edge

Read-only static audit. Paths are relative to the worktree root. Server handlers are under `cloud/munshi_cloud/` (registration line in `*.py`, definition named after the colon). Nothing was run; these are code-level findings.

Route lists: `docs/audit/routes-hub.txt` (shop computer) and `docs/audit/routes-cloud.txt` (cloud). "hub+cloud" means the path is in both lists.

Status: **Wired** = control has a handler and the path is in a route list. **Dead** = no handler, no-op, or unreachable. **Disconnected** = calls a path missing from both route lists, or a missing Java method. **Unclear** = cannot decide from code (reason given).

---

## 1. Launcher and pairing (`apps/mobile/www/index.html`, `launcher.js`, Java bridge)

| Control (visible label) | Handler (file:line) | API call (METHOD /path, via which method) | Route exists? (hub/cloud/NO) | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Scan the code on the computer (pairing QR) | launcher.js:77-86 | Bridge `ShopLink.scan`, then `ShopLink.pair`; Java HTTPS: GET /v1/hub/hello, POST /v1/pairing/claim | GET /v1/hub/hello: NO (code: hub/server.py:501). POST /v1/pairing/claim: hub+cloud | hub/server.py:hello; devices/api.py:pairing_claim | Creates phone key, sends claim, stores pending state | Disconnected (hello/certificate not in route lists; see note A) |
| Scan the quick-login code (`/app/#/q/...`) | launcher.js:82, login.js:120-131 | Navigates to scanned URL; then POST /api/auth/link/claim (login.js:124) | hub+cloud | quicklogin.py:claim | Signs phone in as the computer's user | Unclear (QR built from the computer's own origin, settings.js:182; launcher accepts only the CLOUD origin, launcher.js:82; see note C) |
| Cancel (pending screen) | launcher.js:89 | Bridge `ShopLink.forget`; no HTTP | n/a | n/a | Clears local pairing only; computer keeps the pending phone | Unclear (server-side pending request is never withdrawn; see note D) |
| Open the shop (`#open`) | launcher.js:90, 60-75 | Bridge `ShopLink.open` -> Java GET /v1/hub/hello, then loads https://addr/app/ | GET /v1/hub/hello: NO (code: hub/server.py:501) | hub/server.py:hello; hub GET /app/ (app.py:184) | Finds computer (Wi-Fi, saved addresses, UDP discovery, relay) and loads shop app | Disconnected (note A) |
| Try again (offline screen) | launcher.js:91 | Same as "Open the shop" | NO (hello) | hub/server.py:hello | Retries open | Disconnected (note A) |
| Disconnect this phone | launcher.js:92-97 | Bridge `ShopLink.forget`; confirm() first | n/a | n/a | Clears local key and pin; server device stays until owner removes it (text says so) | Wired |
| Log in (`#login`) | launcher.js:99 | Navigates to CLOUD/app/; no bridge call | GET /app/: hub+cloud | app.py:_page("app") | Opens cloud sign-in page | Unclear (cloud page always starts desktop shell; main.js:45-46; see note E) |
| (auto) poll while pending, every 2 s | launcher.js:23, 37-49; Bridge `ShopLink.poll` | Java HTTPS: GET /v1/pairing/{pairing_id} (signed), then POST /v1/hub/certificate | GET /v1/pairing/{id}: hub+cloud. POST /v1/hub/certificate: NO (code: hub/server.py:502) | devices/api.py:pairing_status; hub/server.py:certificate | Waits for owner Allow, then stores certificate | Disconnected (certificate path missing from list; note A) |
| (auto) relay tunnel when off Wi-Fi (inside Open) | ShopLink.java:320-324, RelayTunnel.java:65 | WebSocket wss://.../v1/relay/phone/{hub_id} | cloud | relay.py:phone | Bytes relayed to the computer (TLS stays end to end) | Wired |
| Bridge `info` (called at launcher.js:9, 47, 103) | ShopLinkPlugin.java:47 | Plugin method exists | n/a | n/a | Reads local state | Wired |
| Bridge `scan` (launcher.js:80) | ShopLinkPlugin.java:52-70 | Plugin method exists (Activity result "scanned") | n/a | n/a | Opens camera scanner | Wired |
| Bridge `pair` (launcher.js:54) | ShopLinkPlugin.java:74-82 | Plugin method exists | n/a | n/a | Starts pairing on worker thread | Wired |
| Bridge `poll` (launcher.js:39) | ShopLinkPlugin.java:85-89 | Plugin method exists | n/a | n/a | Polls approval | Wired |
| Bridge `open` (launcher.js:63) | ShopLinkPlugin.java:93-105 | Plugin method exists | n/a | n/a | Loads shop URL in WebView | Wired |
| Bridge `forget` (launcher.js:89, 94) | ShopLinkPlugin.java:108-112 | Plugin method exists | n/a | n/a | Clears prefs and key | Wired |

Bridge `addresses` (ShopLinkPlugin.java:115) exists but launcher.js never calls it.

## 2. Login (`cloud/munshi_cloud/static/app/login.js`, shared by phone and desktop)

| Control (visible label) | Handler (file:line) | API call (METHOD /path, via which method) | Route exists? (hub/cloud/NO) | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Log in (submit) | login.js:43-56 -> common/api.js:163 | POST /api/auth/login (api.post) | hub+cloud | api.py:login | Saves session token, enters app | Wired |
| Language toggle (اردو / English) | login.js:34 | None (localStorage via i18n.js:18-20) | n/a | n/a | Switches language | Wired |

On the phone "Create a new shop account" is not rendered (login.js:60 is gated by `canRegister`, which is false for mobile, client.js:20). Not a phone control.

## 3. Shell and automatic calls (`app/main.js`)

| Control (visible label) | Handler (file:line) | API call (METHOD /path, via which method) | Route exists? (hub/cloud/NO) | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| (auto) boot, after splash | main.js:53-63 | GET /api/me (api.get) | hub+cloud | api.py:me | Loads account and role; picks mobile or desktop shell | Wired |
| (auto) change hints | main.js:50, api.js:110-150 | GET /api/events (SSE, fetch) | hub+cloud | sync.py:events | Refreshes open screen after other-device change | Wired |

## 4. Talk screen (`app/mobile/talk.js`)

| Control (visible label) | Handler (file:line) | API call (METHOD /path, via which method) | Route exists? (hub/cloud/NO) | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Shop status button ("Shop online/offline") | talk.js:21 | None (toast only) | n/a | n/a | Shows toast | Wired |
| Menu (icon) | talk.js:32, 330 | None (opens sheet) | n/a | n/a | Opens menu sheet | Wired |
| Customers chip | talk.js:59, 283-295 | GET /api/customers (data.customers, common/data.js:117) | hub | shopapi.py:get_customers (OWNER only) | Lists customers | Wired (non-owner roles get an error; note F) |
| Record chip | talk.js:60, 266 | None (opens entry sheet) | n/a | n/a | Opens entry sheet | Wired |
| Waiting chip (owner, when count > 0) | talk.js:61, 310-327 | GET /api/approvals (data.approvals) | hub | shopapi.py:list_approvals | Opens waiting list | Wired |
| Mic (tap to speak) | talk.js:28, 239-262 | Recording: POST /api/ask/voice (multipart "audio", data.askVoice); else Web Speech then POST /api/ask | hub | api.py:ask_voice; api.py:ask | Sends question; speaks answer | Wired |
| Type question, Send / Enter | talk.js:27, 230-231, 222-228 | POST /api/ask (data.ask, common/data.js:65-69) | hub+cloud | api.py:ask | Sends question, shows answer | Wired |
| Done speaking (stop) | talk.js:261 | None (session.stop) | n/a | n/a | Ends recording | Wired |
| Cancel listening (x) | talk.js:260 | None (session.abort) | n/a | n/a | Cancels listening | Wired |
| Show records (answer card) | talk.js:109, 95-101 | None (opens records sheet) | n/a | n/a | Shows rows | Wired |
| Confirm card "Haan, yehi" | talk.js:118-121 | POST /api/ask with confirm_token (data.confirmAsk, data.js:71-74) | hub+cloud | api.py:ask | Runs the confirmed question | Wired |
| Confirm card "Badlein" | talk.js:122 | None (re-fills input) | n/a | n/a | Edits question | Wired |
| Draft card "Haan, yehi" | talk.js:176-181 | POST /api/entries/{id}/confirm (data.confirmDraft) | hub | shopapi.py:confirm_entry | Saves entry (or sends to owner) | Wired |
| Draft card "Badlein" | talk.js:182 | None (re-fills input) | n/a | n/a | Edits entry | Wired |
| Draft card "Undo" | talk.js:171-175 | POST /api/entries/{id}/undo (data.undoEntry) | hub | shopapi.py:undo_entry | Reverses saved entry | Wired |
| Problem card "Try again" | talk.js:92 | Repeats the failed call | as failed call | as failed call | Retries | Wired |
| Action card (stock: set/add) | talk.js:147 -> common/agentphone.js:44-53 | GET /api/stock, POST /api/stock/adjust (data.js:129-130) | hub | shopapi.py:get_stock; shopapi.py:adjust_stock | Changes stock count | Wired |
| Action card (records: create table, add/edit/delete row, columns, archive/restore) | talk.js:147 -> agentphone.js:28-126 | GET /api/records; GET /api/records/tables/{id}; POST /api/records/tables; POST .../rows/query; POST .../rows; POST .../rows/{row_id}; POST .../rows/{row_id}/delete; POST .../change; POST .../archive; POST .../restore | hub (all) | records.py: list_tables, get_table, create_table, query_rows, add_row, edit_row, delete_row, change_table, archive_table, restore_table | Changes Records tables | Wired |
| (auto) status poll, on open and every 25 s | talk.js:47-55 | GET /api/status (data.status, data.js:60-62) | hub | shopapi.py:get_status | Updates online dot and waiting count | Wired |
| (auto) screen snapshot before each question | talk.js:76-78 | POST /api/ask/screen | hub+cloud | api.py:ask_screen | Sends what is on screen with the question | Wired |
| (auto) spoken answer | voice.js:169 (called from talk.js:110, 123, 142, 152) | POST /api/speech/synthesize (fetch) | hub+cloud | api.py:speech_synthesize | Plays answer audio | Wired |

Khata scan has no control on the talk screen (see section 7).

## 5. Sheets opened from talk

### 5a. Records sheet (talk.js:95-101)

| Control (visible label) | Handler (file:line) | API call (METHOD /path, via which method) | Route exists? (hub/cloud/NO) | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Close (sheet close) | lib.js openDialog (not in scope) | None | n/a | n/a | Closes sheet | Unclear (close handler is in lib.js, not reviewed) |

### 5b. Entry sheet (talk.js:266-280)

| Control (visible label) | Handler (file:line) | API call (METHOD /path, via which method) | Route exists? (hub/cloud/NO) | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Sale / Payment / Expense / Purchase | talk.js:270 | None | n/a | n/a | Sets entry kind | Wired |
| Paid now / On credit (udhaar) | talk.js:271 | None | n/a | n/a | Sets credit flag (sale only) | Wired |
| Check the entry | talk.js:272-278 -> data.draftEntry (data.js:101-104) | POST /api/entries/draft with {fields} (api.post) | hub | shopapi.py:draft_entry (fields branch, line 219) | Creates draft, shows draft card | Wired |

### 5c. Customers and ledger sheet (talk.js:283-307)

| Control (visible label) | Handler (file:line) | API call (METHOD /path, via which method) | Route exists? (hub/cloud/NO) | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Search customers (input) | talk.js:285, 293 | None (local filter) | n/a | n/a | Filters list | Wired |
| Customer row | talk.js:291, 297-307 | GET /api/customers/{id} (data.customerLedger, data.js:118) | hub | shopapi.py:get_ledger | Shows last 8 ledger lines | Wired |
| Back ("Customers") | talk.js:299 | GET /api/customers (via openCustomers) | hub | shopapi.py:get_customers | Returns to list | Wired |

### 5d. Waiting for you sheet (talk.js:310-327)

| Control (visible label) | Handler (file:line) | API call (METHOD /path, via which method) | Route exists? (hub/cloud/NO) | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Approve | talk.js:318-322 -> data.decide (data.js:126) | POST /api/approvals/{id} {decision:"approve"} | hub | shopapi.py:decide_approval | Confirms entry | Wired |
| Deny | talk.js:318-322 | POST /api/approvals/{id} {decision:"reject"} | hub | shopapi.py:decide_approval (accepts "reject", line 316) | Rejects entry | Wired |

### 5e. Menu sheet (talk.js:330-335)

| Control (visible label) | Handler (file:line) | API call (METHOD /path, via which method) | Route exists? (hub/cloud/NO) | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Language (اردو / English) | talk.js:332 | None (setLang, localStorage; ctx.restart) | n/a | n/a | Switches language, restarts screen | Wired |
| Appearance (Auto / Light / Dark) | talk.js:333 | None (setTheme, localStorage) | n/a | n/a | Changes theme | Wired |
| Log out | talk.js:334 -> main.js:26-32 | POST /api/auth/logout (api.logout, api.js:172-175) | hub+cloud | api.py:logout | Ends session, shows login | Wired |

### 5f. Khata scan sheet (apps/mobile/... -> mobile/khata.js; scanner desktop/views/khata.js)

`openKhataScan` (mobile/khata.js:8) has **no caller** anywhere in `cloud/munshi_cloud/static`. No phone control opens this sheet, so every control below is unreachable on the phone. The same scanner is wired on the desktop page (out of scope).

| Control (visible label) | Handler (file:line) | API call (METHOD /path, via which method) | Route exists? (hub/cloud/NO) | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Open the khata sheet | mobile/khata.js:8 | None | n/a | n/a | Would open sheet | Dead (no caller) |
| Take a photo | desktop/views/khata.js:46 | POST /api/khata/pages (api.upload) | hub | khataapi.py:upload_page | Uploads page | Dead (unreachable) |
| Choose from gallery | desktop/views/khata.js:47 | POST /api/khata/pages (api.upload) | hub | khataapi.py:upload_page | Uploads pages | Dead (unreachable) |
| Remove failed upload (x) | desktop/views/khata.js:128 | None (local) | n/a | n/a | Removes local entry | Dead (unreachable) |
| Open a read page (card) | desktop/views/khata.js:155 | GET /api/khata/pages/{id}?image=1 | hub | khataapi.py:get_page | Shows table to check | Dead (unreachable) |
| Remove page (trash) / Done with this page | desktop/views/khata.js:145, 392 | POST /api/khata/pages/{id}/delete | hub | khataapi.py:delete_page | Deletes page | Dead (unreachable) |
| Read with Munshi AI | desktop/views/khata.js:212 | POST /api/khata/pages/{id}/cloud | hub | khataapi.py:read_with_ai | Sends page image to AI reader | Dead (unreachable) |
| Make the table / Start empty table / Add row / Add column / Undo / Delete row | desktop/views/khata.js:242-306 | None (local) | n/a | n/a | Edits table in memory | Dead (unreachable) |
| Tell Munshi: Fix it | desktop/views/khata.js:352 | POST /api/khata/fix | hub | khataapi.py:fix_table | Proposes cell edits | Dead (unreachable) |
| Tell Munshi: mic | desktop/views/khata.js:337 | POST /api/khata/transcribe (upload) | hub | khataapi.py:transcribe | Transcribes speech | Dead (unreachable) |
| Save | desktop/views/khata.js:440 | POST /api/khata/save | hub | khataapi.py:_save_handler | Saves Records table | Dead (unreachable) |
| Open the table (after save) | desktop/views/khata.js:391 | None (client route change) | n/a | n/a | Navigates to records | Dead (unreachable) |

---

## 6. Counts

Wired 44 / Dead 12 / Disconnected 4 / Unclear 4 (total 64 rows; bridge rows count as controls).

Dead 12 are all the khata-scan rows (section 5f). Disconnected 4 are launcher rows that depend on `/v1/hub/hello` or `/v1/hub/certificate` (section 1). Unclear 4: quick-login QR, Cancel (pending), Log in, records sheet close.

## 7. Mobile states shown to the user

Seven states were requested. "PC online" and "PC offline" are counted separately.

| State | Where it is shown (file:line) | Code present? |
|---|---|---|
| PC online | talk.js:40 ("Shop online"); launcher.js:64 ("On the shop Wi-Fi" / "Over the internet"); talk.js:207 (sets online after a good answer) | Yes |
| PC offline | talk.js:40 ("Shop offline"); talk.js:42 (banner "Your shop computer is offline"); talk.js:90 (set offline from error); launcher.js:68 ("Cannot reach your shop computer." / "Shop computer is off or offline."); index.html:45-52 (offline panel); friendlyError answer.js:45-47 | Yes |
| Connecting | launcher.js:52 ("Connecting…"); launcher.js:61 ("Finding the shop computer…"); talk.js:202 ("Checking your shop records…"); login.js:121 ("Logging you in…") | Yes |
| Reconnecting | No user-visible text anywhere. Silent retry on network failure: api.js:46-59 (700 ms, 2 s); event stream reconnect with backoff: api.js:110-150 (reconnected hint at api.js:122 is not shown) | Logic only, no visible state |
| Relay unavailable | No text for "relay". Relay close code 4404 gives "hub_offline" (ShopLink.java:324) -> "Shop computer is off or offline." (launcher.js:68). Other relay closes (4429, 4503, 4504 in relay.py) and tunnel failures (RelayTunnel.java:89) become generic "offline" -> "Cannot reach your shop computer." (launcher.js:68) | Folded into offline; no distinct state |
| Auth expired | api.js:62-65, 85, 98 clear token and fire munshi:unauthorized; main.js:73 calls showLogin() with no message. Login screen shows nothing. (The dev console has "Your session ended. Log in again." at dev/main.js:51, not in the app.) | Redirect only, no message |
| Device revoked | ShopLink.java:288-290 ("The shop computer did not allow this phone."); ShopLink.java:335-337 ("This phone was removed from the shop. Connect it again."); ShopLink.java:339 ("This phone is paused. Ask the shop owner."); shown via launcher.js:46, 73 | Yes |

**Which states have no code at all:** none of the seven is missing all code. Two have no user-visible text: **reconnecting** (retry logic only, api.js:46-59, 110-150) and **auth expired** (silent redirect, main.js:73). **Relay unavailable** has no text of its own; it is folded into the generic offline message. Strictly, "no code at all" applies to none of them; "no visible state" applies to reconnecting, auth expired, and relay unavailable.

---

## Notes

- **A. Route lists are stale.** `POST /v1/hub/certificate` and `GET /v1/hub/hello` are registered at `cloud/munshi_cloud/hub/server.py:501-502` and listed in `_PAIRING_PATHS` (server.py:58), but are absent from `docs/audit/routes-hub.txt`. The launcher calls both (ShopLink.java:241, 293, 331). They are marked Disconnected by the rule above; the wire is probably fine at runtime, so the list should be regenerated. This affects Scan-to-pair, Open, Try again, and the approval poll.
- **B. Khata scan sheet is unreachable.** `openKhataScan` (mobile/khata.js:8) has no caller. Either add a phone entry point or delete the sheet and its CSS.
- **C. Quick-login QR origin.** settings.js:182 builds the QR from `location.origin`. The launcher only accepts `${CLOUD}/app/#/q/` (launcher.js:82). A QR made by a computer opened on its own address is rejected as "That is not a Munshi code." (launcher.js:85).
- **D. Cancel while pending is local only.** launcher.js:89 forgets the key on the phone. The computer's pending device is not withdrawn (no call to a reject route).
- **E. Log in lands on the desktop shell.** launcher.js:99 opens CLOUD/app/. On the cloud server `server_role` is "cloud" (api.py:186), so main.js:45-46 always loads the desktop shell, never talk.js.
- **F. Customers chip is shown to every role,** but `get_customers` is OWNER only (shopapi.py:366). Non-owners get an error in the sheet (talk.js:294).
- **G. Not verified in this audit:** UDP discovery on port 47844 (ShopLink.java:355) against a hub listener; lib.js `openDialog` close handler; `apps/mobile/www/app.css` contents. The Android `assets/public/launcher.js` copy is byte-identical to `apps/mobile/www/launcher.js`.
- **H. shopstate.js** labels ("Shop computer connected/offline") are not imported by talk.js; the phone's own strings (talk.js:40-42) are used instead.
