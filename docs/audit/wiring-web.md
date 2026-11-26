# Web edge wiring audit

Static read of the web edge served by the cloud server. Nothing was clicked or run. Routes checked against `docs/audit/routes-cloud.txt` (150 lines). Python handlers found by grep on `add_get` / `add_post` / `add_delete` registrations. Line numbers are from the files as they are in this worktree.

Scope:
- Public site: `cloud/munshi_cloud/static/site/**` (en and ur pages are the same wiring with `/ur/` prefixes, checked).
- Staff console (the "Developer Console" in the question): `cloud/munshi_cloud/static/admin/**`.
- Owner web on the cloud: `cloud/munshi_cloud/static/app/**` as a cloud session (`server_role === "cloud"`). Only the Settings page is reachable there.
- Developer portal: `cloud/munshi_cloud/static/dev/**`. Not served (see the dev section).

Status key: Wired = handler and route exist. Dead = no handler or no-op, or not reachable on the cloud. Disconnected = path not in `routes-cloud.txt`, or the page is not mounted. Unclear = depends on something not checkable from the repo.

---

## 1. Public site (static/site)

Site server: `cloud/munshi_cloud/site.py` (`_page` line 30, `download` line 50, `releases` line 60, routes at lines 64-80). Support form: `cloud/munshi_cloud/support.py` (`submit` line 81, route line 151). Client script: `static/site/assets/site.js`.

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path) | Route on cloud? (yes/NO) | Server handler (file:function) | Side effect (one short phrase) | Status |
|---|---|---|---|---|---|---|
| Logo "Munshi" (every page) | static/site/en/*.html:20 | GET / | yes | site.py:_page | Opens home | Wired |
| Nav "Download" | static/site/en/*.html:21 | GET /download | yes | site.py:_page | Opens download page | Wired |
| Nav "Help" | static/site/en/*.html:21 | GET /help | yes | site.py:_page | Opens help | Wired |
| Language switch (اردو / English) | static/site/en/*.html:22 | GET /ur/, /ur/download, /ur/help, /ur/privacy, /ur/terms | yes | site.py:_page | Opens Urdu twin page | Wired |
| "Login" button | static/site/en/*.html:22 | GET /admin/ | yes | app.py:185 (static admin) | Opens staff console sign-in | Wired |
| Home hero "Download" | static/site/en/index.html:32 | GET /download | yes | site.py:_page | Opens download page | Wired |
| Home hero "How it works" | static/site/en/index.html:32 | #how (anchor exists) | n/a | none | Scrolls to section | Wired |
| Home POS tile link | static/site/en/index.html:91 | GET /help#pos | yes | site.py:_page | Opens help at POS | Wired |
| Home closing "Download" | static/site/en/index.html:125 | GET /download | yes | site.py:_page | Opens download page | Wired |
| Home closing "Ask for help" | static/site/en/index.html:125 | GET /help#contact | yes | site.py:_page | Opens help contact | Wired |
| Footer links (Download, Help, Help contact, Privacy, Terms) | static/site/en/index.html:131-132 (same on other pages) | GET /download, /help, /help#contact, /privacy, /terms | yes | site.py:_page | Navigates | Wired |
| Windows "Download" (link built from releases.json) | static/site/assets/site.js:36-74 | GET /downloads/Munshi-Setup-0.1.0.exe | yes (route) | site.py:download | Serves installer only if MUNSHI_DOWNLOADS_DIR is set and file exists | Unclear (depends on deploy env and file on disk, not in repo) |
| Android "Download" (link built from releases.json) | static/site/assets/site.js:36-74 | GET /downloads/Munshi-0.1.0.apk | yes (route) | site.py:download | Serves APK only if MUNSHI_DOWNLOADS_DIR is set and file exists | Unclear (same as above) |
| "Ask for a build" x2 (download cards) | static/site/en/download.html:33, 46 | GET /help#contact | yes | site.py:_page | Opens help contact | Wired |
| Release facts: version, date, SHA-256, notes | static/site/assets/site.js:36-74 | GET /site/releases.json | yes | site.py:releases | Fills facts from manifest | Wired |
| Help TOC links (#pos, #records, #team, #trouble, #contact) | static/site/en/help.html:27 | in-page anchors (ids exist) | n/a | none | Scrolls | Wired |
| Help links to /download#install and #pair | static/site/en/help.html:27 | GET /download#install, /download#pair | yes | site.py:_page | Opens download anchor | Wired |
| Support form "Send" (submit) | static/site/en/help.html:32-38; static/site/assets/site.js:6-29 | POST /api/support | yes | support.py:submit (81) | Stores message in support_requests, returns reference | Wired |
| Support topic select (question, problem, billing, other) | static/site/en/help.html:35 | POST /api/support (field `topic`) | yes | support.py:_submit (TOPICS line 29) | Sets topic; unknown topic refused | Wired |
| Privacy and Terms pages: links and language switch | static/site/en/privacy.html:22-30, terms.html:22-30 | GET /privacy, /terms, /help#contact, /ur/privacy, /ur/terms | yes | site.py:_page | Navigates | Wired |

Site counts: Wired 18 / Unclear 2. Honeypot field `website` (help.html:37) is hidden and not a control.

---

## 2. Staff console (static/admin, the "Developer Console")

Shell: `static/admin/main.js` (routes and sign-in), `static/admin/console.js` (sign-in form line 14, shell line 42, error "Try again" line 84). Views: `static/admin/views/*.js`. Server handlers: `cloud/munshi_cloud/api.py`, `adminapi.py`, `accessapi.py`, `support.py`, `devices/api.py`.

### 2.1 Sign-in and shell

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path) | Route on cloud? (yes/NO) | Server handler (file:function) | Side effect (one short phrase) | Status |
|---|---|---|---|---|---|---|
| "Log in" (form submit) | static/admin/console.js:19-23; static/admin/main.js:23 | POST /api/auth/login | yes | api.py:113 login | Starts session; non-staff roles refused | Wired |
| Sidebar nav (Overview, Shops, AI requests, AI metrics, AI access, Support, Audit) | static/admin/console.js:52; main.js:9-16 | none (hash route, loads views/*.js) | n/a | none | Switches view | Wired |
| Account menu: Light / Dark / System theme | static/admin/console.js:48 | none | n/a | none | Sets theme on this device | Wired |
| Account menu: "Log out" | static/admin/main.js:26-28, 49 | POST /api/auth/logout | yes | api.py:174 logout | Ends session | Wired |
| "Try again" (any view that failed to load) | static/admin/console.js:84 | re-runs the view's GET | yes | see each view | Reloads the view | Wired |

### 2.2 Overview (views/overview.js)

No interactive controls. Page only loads: GET /api/admin/overview (adminapi.py:205 overview), GET /api/admin/usage (api.py:453 usage), GET /api/admin/billing (adminapi.py:257 billing), GET /api/admin/quality (adminapi.py:234 quality). Bar chart, KPI tiles and tables are read-only. Status: n/a.

### 2.3 Shops (views/shops.js)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path) | Route on cloud? (yes/NO) | Server handler (file:function) | Side effect (one short phrase) | Status |
|---|---|---|---|---|---|---|
| Customer list (load) | shops.js:14-15 | GET /api/admin/tenants; GET /api/admin/usage | yes; yes | api.py:355 list_tenants; api.py:453 usage | Lists customers with plan and usage | Wired |
| "New shop" (header button) | shops.js:11, 23 | none (opens dialog) | n/a | none | Opens create dialog | Wired |
| "Create customer" (dialog) | shops.js:27-29 | POST /api/admin/tenants | yes | api.py:360 create_tenant | Creates customer | Wired |
| "Cancel" (dialog) | shops.js:33 | none | n/a | none | Closes dialog | Wired |
| Customer row (click or Enter) opens drawer | shops.js:19, 37-41 | GET /api/admin/tenants; GET /api/admin/agents; GET /api/admin/tenants/{id}/devices; GET /api/admin/tenants/{id}/entitlements | yes (all four) | api.py:355; api.py:433 list_agents; devices/api.py:215 staff_devices; devices/api.py:222 staff_entitlements | Loads customer detail | Wired |
| "Suspend" / "Reactivate" (drawer, confirm on suspend) | shops.js:56-58 | POST /api/admin/tenants/{id}/status | yes | api.py:372 set_tenant_status | Suspends or reactivates customer | Wired |
| "Enrollment code" (per shop) | shops.js:63-64 | POST /api/admin/shops/{id}/enrollment-code | yes | api.py:422 enrollment_code | Issues one-time shop computer code | Wired |
| "Copy" (enrollment code) | shops.js:64 | none (clipboard) | n/a | none | Copies code | Wired |
| "Add shop" (form) | shops.js:66 | POST /api/admin/tenants/{id}/shops | yes | api.py:385 create_shop | Adds shop | Wired |
| "Disable" / "Enable" (person) | shops.js:70 | POST /api/admin/users/{id}/active | yes | api.py:411 set_user_active | Toggles login | Wired |
| "Add person" (form) | shops.js:71 | POST /api/admin/tenants/{id}/users | yes | api.py:396 create_user | Creates login for customer | Wired |
| "Revoke" (shop computer, confirm) | shops.js:77 | POST /api/admin/agents/{id}/revoke | yes | api.py:443 revoke_agent | Refuses computer; must re-enroll | Wired |
| "Resume" / "Suspend" (phone or device) | shops.js:82 | POST /api/admin/devices/{id}/resume or /suspend | yes | devices/api.py:200 _staff_manage | Changes device status | Wired |
| "Revoke" (phone or device, confirm) | shops.js:83 | POST /api/admin/devices/{id}/revoke | yes | devices/api.py:200 _staff_manage | Signs device out for good | Wired |
| "Remove" (feature override) | shops.js:87 | POST /api/admin/tenants/{id}/entitlements/{override_id}/delete | yes | devices/api.py:246 staff_clear_entitlement | Removes override | Wired |
| "Add override" (form) | shops.js:88 | POST /api/admin/tenants/{id}/entitlements | yes | devices/api.py:231 staff_set_entitlement | Sets allow or deny for a feature | Wired |

### 2.4 AI requests (views/ai.js)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path) | Route on cloud? (yes/NO) | Server handler (file:function) | Side effect (one short phrase) | Status |
|---|---|---|---|---|---|---|
| Shop, Status, Channel selects; From, To dates (on change) | ai.js:27-45 | GET /api/admin/ai/requests?shop=&status=&channel=&from=&to= | yes | adminapi.py:106 ai_request_list | Filters list | Wired |
| "Search" with text box | ai.js:14, 33, 39 | GET /api/admin/ai/requests?q= | yes | adminapi.py:106 ai_request_list | Text match on question and reply | Wired |
| "Newer" / "Older" (pager) | ai.js:52-54 | GET /api/admin/ai/requests?page= | yes | adminapi.py:106 ai_request_list | Pages list | Wired |
| Row click (open request drawer) | ai.js:61, 66-70 | GET /api/admin/ai/requests/{id} | yes | adminapi.py:151 ai_request_detail | Shows full question and reply text | Wired |

### 2.5 AI metrics (views/metrics.js)

No interactive controls. Loads GET /api/admin/ai/metrics (adminapi.py:171 ai_metrics). Charts and tables are read-only. Status: n/a.

### 2.6 AI access (views/access.js)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path) | Route on cloud? (yes/NO) | Server handler (file:function) | Side effect (one short phrase) | Status |
|---|---|---|---|---|---|---|
| "Approve" (admin only) | access.js:33 | POST /api/admin/access-requests/{id}/approve | yes | accessapi.py:203 approve | Turns AI on for customer | Wired |
| "Deny" (admin only) and dialog "Deny" with optional reply | access.js:21-25, 33 | POST /api/admin/access-requests/{id}/deny | yes | accessapi.py:208 deny | Denies request with reply | Wired |
| "Revoke" (admin only, confirm) | access.js:36-38 | POST /api/admin/access/{tenant_id}/revoke | yes | accessapi.py:213 revoke | Turns AI off for customer | Wired |

Waiting, approved and decided lists load from GET /api/admin/access-requests (accessapi.py:179 list_requests).

### 2.7 Support (views/support.js)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path) | Route on cloud? (yes/NO) | Server handler (file:function) | Side effect (one short phrase) | Status |
|---|---|---|---|---|---|---|
| Status tabs: Open / In progress / Closed | support.js:15-16 | GET /api/admin/support?status= | yes | support.py:113 list_requests | Filters messages | Wired |
| "Save" (status select and internal note) | support.js:18-21 | POST /api/admin/support/{id} | yes | support.py:126 update_request | Saves status and note, audited | Wired |
| WhatsApp reminders panel (read-only) | support.js:30-34 | GET /api/admin/messaging | yes | adminapi.py:218 messaging | Empty on cloud (no reminder data held there) | Wired |

### 2.8 Audit (views/audit.js)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path) | Route on cloud? (yes/NO) | Server handler (file:function) | Side effect (one short phrase) | Status |
|---|---|---|---|---|---|---|
| "Staff actions" / "AI requests" tabs | audit.js:16, 19-22 | GET /api/admin/audit; or GET /api/admin/requests?status=all | yes; yes | api.py:458 audit_log; adminapi.py:37 ai_requests | Switches list | Wired |
| "All" / "Problems only" (AI requests tab) | audit.js:22-23 | GET /api/admin/requests?status=problems | yes | adminapi.py:37 ai_requests | Filters to failed requests | Wired |

Staff console counts: Wired 33 (sign-in and shell 5, Shops 16, AI requests 4, AI access 3, Support 3, Audit 2) / Dead 0 / Disconnected 0 / Unclear 0.

---

## 3. Owner web on the cloud (static/app, cloud session)

Shell: `static/app/desktop/shell.js` (cloud branch line 93-100; redirect of every non-settings route to settings lines 215-217). Settings: `static/app/desktop/views/settings.js` (`CLOUD_SECTIONS` line 20). Login and phone claim: `static/app/login.js`. Logout: `static/app/main.js:26-28`.

Cloud settings tabs are only "Team & phones" and "Plan & activity". Phones, Approval limit, Owner PIN and Reminders are not rendered on cloud (settings.js:108-112, 185). The Shop tab is not in CLOUD_SECTIONS.

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path) | Route on cloud? (yes/NO) | Server handler (file:function) | Side effect (one short phrase) | Status |
|---|---|---|---|---|---|---|
| "Log in" (form) | static/app/login.js:43-48 | POST /api/auth/login | yes | api.py:113 login | Starts owner session | Wired |
| Language switch (English / اردو) on login page | static/app/login.js:34 | none | n/a | none | Changes language | Wired |
| Phone QR link (/app/#/q/<code>) on open | static/app/login.js:119-125 | POST /api/auth/link/claim | yes | quicklogin.py:72 claim | Signs phone in once | Wired |
| "Create a new shop account" (login page) | static/app/login.js:60-63; common/client.js:20 | POST /api/auth/signup | yes (api.py:138) | api.py:138 signup | Not rendered on cloud (desktop only) | Dead |
| "Account & Settings" nav | static/app/desktop/shell.js:99-100 | none (hash #/settings) | n/a | none | Opens settings | Wired |
| Any other page (Today, Ask, Customers, Money, Stock, Records, Khata, Data setup, Import, palette, Add menu) | static/app/desktop/shell.js:215-217 | none | n/a | none | Redirected to settings | Dead (unreachable on cloud) |
| Status bar language button | static/app/desktop/shell.js:171-176 | none | n/a | none | Changes language | Wired |
| User menu: Light / Dark / System theme | static/app/desktop/shell.js:~88-90 | none | n/a | none | Sets theme on this device | Wired |
| User menu: "Log out" | static/app/desktop/shell.js:91 -> static/app/main.js:26-28 | POST /api/auth/logout | yes | api.py:174 logout | Ends session | Wired |
| Settings tabs "Team & phones", "Plan & activity" | static/app/desktop/views/settings.js:37, 20 | none (hash) | n/a | none | Switches tab | Wired |
| People table (Team tab load) | settings.js:92 | GET /api/team | yes | account.py:47 list_team | Lists people | Wired |
| Invite: Role select, Mobile number, "Invite" (owner only) | settings.js:119-130, 124 | POST /api/team/invite | yes | account.py:58 invite | Sends invite or shows code | Wired |
| Plan load (Plan tab) | settings.js:289 | GET /api/plan | yes | account.py:189 get_plan | Shows plan and usage | Wired |
| "Generate link code" (owner, cloud connections block) | settings.js:210-212 | POST /api/shop/agent-code | yes | agentproxy.py:303 agent_code | Makes one-time shop computer link code | Wired |
| "Show QR code" and "New code" (phone login dialog) | settings.js:180, 232, 45 | POST /api/auth/link/start | yes | quicklogin.py:52 start | Makes 5-minute phone login code | Wired |
| Activity log load and filter tabs (Everything, Questions, Entries, Security) | settings.js:321-325 | GET /api/activity | yes | account.py:159 activity | Lists activity (filters are client-side) | Wired |
| "Export" (activity CSV) | settings.js:326 | none (client CSV download) | n/a | none | Downloads CSV | Wired |
| "Your data" block: Bring in a file, Download everything, Back up now, Delete all my data | settings.js:265-282 (only inside shop(), line 84) | POST /api/data/export; GET /api/records/backup; POST /api/data/delete | Not rendered on cloud; backup route NO | account.py:212, 230 exist but no cloud UI; records.py:274 backup not on cloud | Not shown on cloud (Shop tab not in CLOUD_SECTIONS) | Dead |

Notes:
- On cloud, `connections()` returns before calling `GET /api/connections` (settings.js:55-85), so `account.py:201 connections` is not called from this UI.
- "Back up now" would call `GET /api/records/backup`, which is absent from `routes-cloud.txt`. It is also not rendered on cloud, so it is listed as Dead above and not counted again as Disconnected.

Owner web counts: Wired 15 / Dead 3 / Disconnected 0 / Unclear 0.

---

## 4. Developer portal (static/dev): not served

`cloud/munshi_cloud/devportal/__init__.py` defines `setup(app)` (line 23) that registers `/dev/` and `/api/dev/*`. Nothing in `cloud/` calls `setup`; the only import of the package at runtime is `DevAuth` in `__main__.py:183`. `routes-cloud.txt` has no `/dev/` or `/api/dev/*` line. The portal is therefore not served on the cloud. The controls below are listed so the gap is visible if it is ever mounted.

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path) | Route on cloud? (yes/NO) | Server handler (file:function) | Side effect (one short phrase) | Status |
|---|---|---|---|---|---|---|
| Sign in | static/dev/main.js:22 | POST /api/dev/auth/login | NO | devportal/__init__.py:40 | Would start dev session | Disconnected |
| Sign out | static/dev/main.js:35 | POST /api/dev/auth/logout | NO | devportal/__init__.py:41 | Would end dev session | Disconnected |
| Requests list, filters, open request, reveal raw text (with reason) | static/dev/views/requests.js:19, 61, 86 | GET /api/dev/requests; GET /api/dev/requests/{id}?reveal=1&reason= | NO | devportal/__init__.py:45-46; devportal/api.py request handlers | Would show redacted text; reveal decrypts (audited) | Disconnected |
| Settings save (log content, retention) | static/dev/views/admin.js:34 | POST /api/dev/settings | NO | devportal/__init__.py:57 | Would change logging | Disconnected |
| Add developer; enable or disable developer | static/dev/views/admin.js:19, 24 | POST /api/dev/users; POST /api/dev/users/{id}/active | NO | devportal/__init__.py:60-61 | Would change dev accounts | Disconnected |
| Run evaluation | static/dev/views/quality.js:34 | POST /api/dev/evals/run | NO | devportal/__init__.py:53 | Would start eval run | Disconnected |

Dev portal counts: Disconnected 6.

---

## 5. Does the Developer Console expose customer business data?

Yes, through the staff console (static/admin, served at /admin/). Staff and admin roles only (`@requires("staff", "admin")`).

- GET /api/admin/ai/requests (adminapi.py:106, `ai_request_list`): returns, for every shop, the question and reply text (first 140 characters, `_short`) with shop and customer names, plus a search over question and reply text (adminapi.py:130). Questions are owner business questions and can contain sales, stock and customer names.
- GET /api/admin/ai/requests/{request_id} (adminapi.py:151, `ai_request_detail`): returns the full question (`query`), speech transcript, reply (`output`) and interpretation. Used by the request drawer (ai.js:70).
- Contradiction to note: commit acfdbf4 is described as an AI requests page with "never the questions", and `audit.js:1` says the Audit page never shows the owner's question or answer. The list and detail endpoints above do return question and reply text. The Audit page's own list (GET /api/admin/requests, adminapi.py:37) does not, so the claim holds only for that endpoint.

Checked and not business records:
- GET /api/admin/requests (adminapi.py:37): no question or reply text.
- GET /api/admin/messaging (adminapi.py:218): empty on cloud (`cloud` flag), so no shop reminder rows.
- GET /api/admin/tenants (api.py:355), /usage (api.py:453), /billing, /overview, /quality, /ai/metrics: customer names, plan, counts and costs only.
- GET /api/admin/tenants/{id}/devices (devices/api.py:215) and /entitlements: device labels and feature overrides.
- GET /api/admin/access-requests (accessapi.py:179): owner notes (free text, short) and decision replies.
- GET /api/admin/support (support.py:113): messages sent through the public contact form, with name and contact details. This is personal data from website visitors, not shop records.
- GET /api/admin/audit (api.py:458): staff actions only.

Not present on cloud: stock, sales, customers, entries, khata and records tables. Those routes (`/api/records`, `/api/entries`, `/api/stock`, `/api/customers`) are not in `routes-cloud.txt`.

Developer portal (not mounted): its request list (devportal/queries.py request_list) returns question and reply text cut to 160 characters, redacted. The reveal path (`?reveal=1`, dev_admin plus a reason of 8+ characters, audited) decrypts the full text (devportal/api.py request_one). It is only a risk if `setup()` is ever wired into the cloud app.

---

## Counts

Wired 66 / Dead 3 / Disconnected 6 / Unclear 2

(Site 18 / 2 Unclear; Staff console 33; Owner web 15 / 3 Dead; Dev portal 6 Disconnected.)
