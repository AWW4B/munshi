# Desktop edge: control wiring audit

Read-only audit of the desktop console. Nothing was run in a browser; each row is from reading the handler, the data.js/api.js call it makes, and the server handler it reaches.

**Path bases.** Desktop files: `cloud/munshi_cloud/static/app/desktop/` (`views/x.js` is `views/x.js` under that). Shared client: `cloud/munshi_cloud/static/common/`. Server handlers: `cloud/munshi_cloud/` (e.g. `shopapi.py:get_daybook`).

**Status meaning.** `Wired`: the control calls a route in `routes-hub.txt` and the handler does the work. Client-only controls (no server call) are also `Wired` and say so in the side-effect cell. `Dead`: no effect at all. `Disconnected`: calls a path not in `routes-hub.txt`, or a data.js method that does not exist. `Unclear`: reason in brackets.

**Asterisk (\*).** The server handler exists in code, but its route is missing from `routes-hub.txt`. This is the main reason for the Disconnected rows (see Notes).

---

## 1. Shell: sidebar, alert strip, status bar, user menu (`shell.js`)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| "+ Add" button (opens menu) | shell.js:71-73 | none (opens menu) | n/a | n/a | none | Wired |
| Add menu: "New sale, payment or expense" | shell.js:74 | none; opens entry.js dialog (section 2) | n/a | n/a | none until Save | Wired |
| Add menu: "Bring in a file" | shell.js:75 | none; go("import") to records.js import | n/a | n/a | none | Wired |
| Add menu: "Scan a bill" | shell.js:76 | none; go("khata") | n/a | n/a | none | Wired |
| "Ask or go to" button in sidebar | shell.js:114 | none; opens palette | n/a | n/a | none | Wired |
| Sidebar nav: Today, Ask, Customers, Money, Stock, Records, Khata scan, Data setup | shell.js:67 (href) | page load of the view (see its section) | n/a | n/a | none | Wired |
| Footer "Settings" link | shell.js:117 | none; route to settings.js | n/a | n/a | none | Wired |
| User menu button (name, role) | shell.js:78-81 | none; opens menu | n/a | n/a | none | Wired |
| User menu: Language (اردو / English) | shell.js:83-84 | none (client setLang) | n/a | n/a | UI language on this computer | Wired |
| User menu: Appearance (Same / Light / Dark) | shell.js:86-88 | none (client setTheme) | n/a | n/a | theme on this computer | Wired |
| User menu: Log out | shell.js:90 -> main.js:26 | POST /api/auth/logout (api.logout) | yes | api.py:logout | ends session token | Wired |
| Server light (dot in sidebar, not a button) | shell.js:43 (data.serverCheck) | GET /api/server/check (data.serverCheck) | NO | hub/pos.py:server_check\* | none (read) | Disconnected |
| Status bar language toggle | shell.js:183 (cloud: shell.js:175) | none (client setLang) | n/a | n/a | UI language on this computer | Wired |
| Status bar "Ask or go to" | shell.js:184 | none; opens palette | n/a | n/a | none | Wired |
| Alert "Connect POS" / "Check POS" | shell.js:147, 150 | none; go("settings/data") -> settings.js:33 redirect to Data setup | n/a | n/a | none | Wired |
| Alert "Check again" (shop computer offline) | shell.js:150 | GET /api/status (data.status) | yes | shopapi.py:get_status | none (read) | Wired |
| Alert "Review" / "See them" (entries waiting) | shell.js:154 | none; go("money/approvals") | n/a | n/a | none | Wired |
| Alert "Allow or deny" (phones waiting) | shell.js:158 | none; go("settings/team") | n/a | n/a | none | Wired |
| Alert "Check again" (status could not be read) | shell.js:160 | GET /api/status (data.status) | yes | shopapi.py:get_status | none (read) | Wired |
| "Refresh" on "Something changed on another device" | shell.js:262 | none directly; re-renders page (view's own GETs) | yes | (view's handler) | none | Wired |
| "Skip to content" link | shell.js:276 | none (focus only) | n/a | n/a | none | Wired |
| Cloud sidebar: "Account & Settings" | shell.js:100 | none; route to settings | n/a | n/a | none | Wired |

---

## 2. "+ Add" entry dialog (`entry.js`)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Type buttons: Sale, Purchase, Payment received, Payment made, Expense | entry.js:62 | none (client state) | n/a | n/a | none | Wired |
| Type button "Stock change" | entry.js:17, 62 | POST /api/entries/draft {fields.type:"stock"} (data.draftEntry) | yes | shopapi.py:draft_entry (_draft_from_fields) | none; server answers 422 "use Stock page" | Unclear (dialog offers a type the server refuses) |
| Mode tabs: "Say or type" / "Fill in" | entry.js:63 | none | n/a | n/a | none | Wired |
| Speak (mic) | entry.js:35-39 | none (browser speech, client) | n/a | n/a | none | Wired |
| "Say it" textarea + Review (say mode) | entry.js:72-77 | POST /api/entries/draft {text} (data.draftEntry) | yes | shopapi.py:draft_entry -> assistant.draft_from_text | draft only (not saved); opens a chat thread | Wired |
| Customer / Supplier field (suggestions list) | entry.js:45, 53 | GET /api/customers (data.customers, on open) | yes | shopapi.py:get_customers | none (read) | Wired |
| Fill-in fields: item, quantity, unit, price, amount, what for, paid-by select | entry.js:54-57 | none (client state) | n/a | n/a | none | Wired |
| Review (fill mode) | entry.js:72-77 | POST /api/entries/draft {fields} (data.draftEntry) | yes | shopapi.py:draft_entry -> shopdata.create_draft | draft only (not saved) | Wired |
| Cancel | entry.js:71 | none (closes dialog) | n/a | n/a | none | Wired |
| Review screen: Change | entry.js:122 | none (back to compose) | n/a | n/a | none | Wired |
| Review screen: Read it back | entry.js:120 | none (speech, client) | n/a | n/a | none | Wired |
| Review screen: Save | entry.js:123-125 | POST /api/entries/{id}/confirm (data.confirmDraft) | yes | shopapi.py:confirm_entry -> shopdata.confirm + _mirror | entry confirmed; written to Records entries | Wired |
| Toast "Undo" after Save | entry.js:128 | POST /api/entries/{id}/undo (data.undoEntry) | yes | shopapi.py:undo_entry -> shopdata.undo + _mirror | reverts entry within undo window | Wired |

---

## 3. Command palette "Ask or go to" (`palette.js`)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Search box (filters screens, customers, "Ask Munshi") | palette.js:146, 155-170 | GET /api/customers (data.customers, on open, palette.js:191) | yes | shopapi.py:get_customers | none (read) | Wired |
| Arrow keys and Enter | palette.js:173-184 | none; choose() then go(...) | n/a | n/a | none | Wired |
| Result row (click or pointer) | palette.js:167 | none; go(screen / customers/{id} / ask?q=) | n/a | n/a | none; target page loads | Wired |
| Backdrop click closes | palette.js:185 | none | n/a | n/a | none | Wired |
| Ctrl+K and "/" shortcut | palette.js:195-203 | none | n/a | n/a | none | Wired |

---

## 4. Phones panel inside Settings > Team (`phones.js`)

These calls go to the shop computer's own listener under `/local/...`. That path prefix is not in `routes-hub.txt`, but `hub/server.py` registers every one of them.

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Phone name input | phones.js:27 | none | n/a | n/a | none | Wired |
| "Add a phone" | phones.js:32, 46-50 | POST /local/pairing (phones.js local()) | NO | hub/server.py:local_pairing_start\* | creates a 5-minute pairing code | Disconnected |
| Pairing "New code" | phones.js:75 | POST /local/pairing | NO | hub/server.py:local_pairing_start\* | new pairing code | Disconnected |
| Pairing "Cancel" | phones.js:76 | none | n/a | n/a | clears code on screen | Wired |
| Waiting phone: "Allow" | phones.js:81-89, 97 | POST /local/pairing/{id}/decision {approve:true} | NO | hub/server.py:local_pairing_decision\* | phone allowed | Disconnected |
| Waiting phone: "Deny" | phones.js:98 | POST /local/pairing/{id}/decision {approve:false} | NO | hub/server.py:local_pairing_decision\* | phone denied | Disconnected |
| Phone menu: Rename (and dialog Save) | phones.js:115-121, 134 | POST /local/devices/{id}/rename {label} | NO | hub/server.py:_local_manage("rename")\* | phone name changed | Disconnected |
| Phone menu: Resume | phones.js:135 | POST /local/devices/{id}/resume | NO | hub/server.py:_local_manage("active")\* | phone access restored | Disconnected |
| Phone menu: Pause | phones.js:136 | POST /local/devices/{id}/suspend | NO | hub/server.py:_local_manage("suspended")\* | phone access paused | Disconnected |
| Phone menu: Remove (and dialog Remove) | phones.js:123-127, 137 | POST /local/devices/{id}/revoke | NO | hub/server.py:_local_manage("revoked")\* | phone access revoked | Disconnected |
| Remove dialog "Keep it" | phones.js:125 | none | n/a | n/a | none | Wired |

---

## 5. Today (`views/daybook.js`)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Tabs: Day / This month / Last month | daybook.js:38 | GET /api/daybook (Day) or GET /api/reports?period= (months), on load | yes | shopapi.py:get_daybook / get_reports | none (read) | Wired |
| Previous day | daybook.js:41 | GET /api/daybook?date= (data.daybook) | yes | shopapi.py:get_daybook | none (read) | Wired |
| Date picker (onchange) | daybook.js:42 | GET /api/daybook?date= (data.daybook) | yes | shopapi.py:get_daybook | none (read) | Wired |
| Next day | daybook.js:43 | GET /api/daybook?date= (data.daybook) | yes | shopapi.py:get_daybook | none (read) | Wired |
| "Today" link (day nav) | daybook.js:44 | GET /api/daybook (data.daybook) | yes | shopapi.py:get_daybook | none (read) | Wired |
| "New sale, payment or expense" (page) | daybook.js:29 | none; opens entry.js dialog | n/a | n/a | none | Wired |
| Ask bar input (Enter) | daybook.js:245-247 | none; go("ask?q=") then POST /api/ask on the Ask page | yes | api.py:ask | question logged | Wired |
| Ask bar "Ask" | daybook.js:255 | none; go("ask?q=") then POST /api/ask | yes | api.py:ask | question logged | Wired |
| Ask bar mic | daybook.js:249-254 | none here; sends text to Ask page (POST /api/ask) | yes | api.py:ask | question logged | Wired |
| "Needs your attention" rows | daybook.js:119 | none; go(route) | n/a | n/a | none | Wired |
| "Set up" buttons (setup steps) | daybook.js:126 | none; go(step route) | n/a | n/a | none | Wired |
| "See who owes you" | daybook.js:238 | none; go("customers") | n/a | n/a | none | Wired |
| "Worth a look" insight rows | daybook.js:144 | none; go(insight route) | n/a | n/a | none | Wired |
| Sales "Say it simply" | daybook.js:155-160, 178 | POST /api/explain {topic:"sales"} (data.explain) | yes | shopapi.py:explain | AI call; no record change (501 if AI off) | Wired |
| Best sellers "Say it simply" | daybook.js:220 | POST /api/explain {topic:"products"} (data.explain) | yes | shopapi.py:explain | AI call; no record change | Wired |
| Best sellers "Download" | daybook.js:221 | none (client CSV) | n/a | n/a | downloads CSV | Wired |
| Sortable table headers (slow movers, day entries, sales by day) | table.js:44 | none | n/a | n/a | none | Wired |

---

## 6. Ask (`views/ask.js`)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Question box (Enter) | ask.js:38, 102 -> submit() | POST /api/ask/screen (ctx.api.post, ask.js:34), then POST /api/ask (data.ask) | yes | api.py:ask_screen, api.py:ask | question logged; chat thread updated | Wired |
| "Ask" button | ask.js:101 | same as above | yes | api.py:ask | question logged; chat thread updated | Wired |
| Mic (recorded audio) | ask.js:96-100, 72-75 | POST /api/ask/voice (data.askVoice) | yes | api.py:ask_voice | question logged; speech logged | Wired |
| Mic (browser speech fallback) | ask.js:76-87 | POST /api/ask (data.ask) | yes | api.py:ask | question logged | Wired |
| "New chat" | ask.js:22, 132-137 | GET /api/conversations (refresh list) (data.chats) | yes | api.py:conversations | local reset; read | Wired |
| Recent chat (open) | ask.js:121, 152-171 | GET /api/conversations/{id} (data.chat) | yes | api.py:conversation | none (read) | Wired |
| Chat delete (trash) | ask.js:123-127 | DELETE /api/conversations/{id} (data.deleteChat) | yes | api.py:delete_conversation | deletes whole chat | Wired |
| Exchange delete (trash) | ask.js:142-146, 181-187 | DELETE /api/conversations/{id}/messages/{mid} (data.deleteMessage) | yes | api.py:delete_message | deletes question and answer | Wired |
| Answer "Listen" | ask.js:243 | none (client speech) | n/a | n/a | none | Wired |
| Answer "Explain" | ask.js:244-249 | POST /api/explain {topic:"rows"} (data.explain) | yes | shopapi.py:explain | AI call; no record change | Wired |
| Answer "Download" (CSV) | ask.js:250 | none (client CSV) | n/a | n/a | downloads CSV | Wired |
| "Show N records" toggle | ask.js:233 | none | n/a | n/a | none | Wired |
| "Show all N" / "Show fewer" | ask.js:237 | none | n/a | n/a | none | Wired |
| Draft card "Confirm" / "Yes" | ask.js:282-285 | POST /api/entries/{id}/confirm (data.confirmDraft); or on-screen: opens entry.js autopilot then confirm | yes | shopapi.py:confirm_entry | entry confirmed; written to Records | Wired |
| Draft card "Change" | ask.js:286 | none (refills question box) | n/a | n/a | none | Wired |
| Draft card "Cancel" | ask.js:287 | none | n/a | n/a | none | Wired |
| Draft card "Read it back" | ask.js:288 | none (speech) | n/a | n/a | none | Wired |
| Confirm card "Yes" ("Did you mean ...?") | ask.js:325-329 | POST /api/ask {confirm_token, confirm:true} (data.confirmAsk) | yes | api.py:ask | runs the confirmed question | Wired |
| Confirm card "Change" | ask.js:330 | none | n/a | n/a | none | Wired |
| Confirm card "Read it back" | ask.js:331 | none (speech) | n/a | n/a | none | Wired |
| Error block "Try again" | ask.js:336, 378, 419 | re-sends POST /api/ask or /api/ask/voice | yes | api.py:ask / ask_voice | question logged | Wired |
| Action card (screen steps run by Munshi) | ask.js:297-310; screen.js | none (client automation of the page) | n/a | n/a | clicks and types on screen | Wired |
| Screen automation "I did it, continue" / "Stop" | screen.js:208-209, 248 | none (client) | n/a | n/a | none | Wired |

---

## 7. Customers (`views/customers.js`)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| "Export" (CSV) | customers.js:24 | none (client CSV of loaded list) | n/a | n/a | downloads CSV | Wired |
| Tabs: Customers / Reminders | customers.js:21 | GET /api/reminders (Reminders tab, on load) | yes | reminders.py:list_reminders | none (read) | Wired |
| Search box | customers.js:76, 106 | none (local filter) | n/a | n/a | none | Wired |
| Filters: Owing / Over 60 days / Over limit / Everyone | customers.js:78-80 | none (local filter) | n/a | n/a | none | Wired |
| Density "Compact" toggle | table.js:98; customers.js:102 | none | n/a | n/a | none | Wired |
| Customer row (click or Enter) | customers.js:89 | GET /api/customers/{id} (data.customerLedger) | yes | shopapi.py:get_ledger | none (read) | Wired |
| Detail close (x) and Esc | customers.js:143, 37 | none; go("customers") | n/a | n/a | none | Wired |
| "Send reminder" (opens dialog) | customers.js:148, 195-199 | GET /api/settings (data.settings, for template) | yes | shopapi.py:get_settings | none (read) | Wired |
| Reminder dialog: When (Now / Tomorrow 10 am) | customers.js:205 | none | n/a | n/a | none | Wired |
| Reminder dialog "Send reminder" | customers.js:208 | POST /api/reminders {customer_id, message, send_at} (data.sendReminder) | yes | reminders.py:create_reminder | reminder row; WhatsApp send if configured | Wired |
| Reminder dialog "Cancel" | customers.js:207 | none | n/a | n/a | none | Wired |
| "Record payment" | customers.js:149 | none; opens entry.js (payment) | n/a | n/a | none until Save | Wired |
| "Set a limit" / "Change limit" (owner) | customers.js:153, 172-179 | none; askPin, then dialog | n/a | n/a | none | Wired |
| Credit limit dialog "Save" | customers.js:181-190 | POST /api/customers/{id}/credit-limit {limit, pin} (data.setCreditLimit) | yes | shopapi.py:set_credit_limit | credit limit saved; audit row | Wired |
| Credit limit dialog "Cancel" | customers.js:180 | none | n/a | n/a | none | Wired |
| "Record a sale" (empty state) | customers.js:63 | none; opens entry.js (sale) | n/a | n/a | none | Wired |
| Reminders tab: "Settings" link | customers.js:226 | none; href #/settings/reminders -> settings.js LEGACY -> Plan tab | n/a | n/a | none | Wired |
| Sortable table headers | table.js:44 | none | n/a | n/a | none | Wired |

---

## 8. Money (`views/money.js`)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| "New sale, payment or expense" | money.js:37 | none; opens entry.js dialog | n/a | n/a | none until Save | Wired |
| Tabs: Sales / Purchases / Payments / Expenses | money.js:33-34, 43 | GET /api/entries?kind= (data.entries) | yes | shopapi.py:list_entries | none (read) | Wired |
| Tab: "Waiting for approval" | money.js:34, 92-93 | GET /api/approvals (data.approvals) | yes | shopapi.py:list_approvals | none (read) | Wired |
| Entry row (click or Enter) opens drawer | money.js:61, 74-76 | none | n/a | n/a | none | Wired |
| Drawer "Undo" | money.js:85 | POST /api/entries/{id}/undo (data.undoEntry) | yes | shopapi.py:undo_entry | entry undone; activity kept | Wired |
| Approval "Approve" | money.js:110 | POST /api/approvals/{id} {decision:"approve"} (data.decide) | yes | shopapi.py:decide_approval -> _mirror | entry confirmed; written to Records | Wired |
| Approval "Reject" | money.js:111 | POST /api/approvals/{id} {decision:"reject"} (data.decide) | yes | shopapi.py:decide_approval -> _mirror | entry rejected | Wired |
| "Settings" link (approval limit) | money.js:96 | none; href #/settings/team | n/a | n/a | none | Wired |
| Sortable table headers | table.js:44 | none | n/a | n/a | none | Wired |

---

## 9. Stock (`views/stock.js`)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Tabs: Running low / Expiring / All products | stock.js:19, 22 | GET /api/stock (data.stock) | yes | shopapi.py:get_stock | none (read) | Wired |
| "Set up" (empty state, owner) | stock.js:25 | none; go("settings/connections") | n/a | n/a | none | Wired |
| Product row in Running low / Expiring (click) | stock.js:47, 67 | none; opens product drawer | n/a | n/a | none | Wired |
| All products: search box | stock.js:81, 98 | none (local filter) | n/a | n/a | none | Wired |
| All products: row (click or Enter) | stock.js:86 | none; opens product drawer | n/a | n/a | none | Wired |
| Drawer "Correct the stock count" | stock.js:121, 126-131 | none; opens adjust dialog | n/a | n/a | none | Wired |
| Adjust dialog "Save" | stock.js:134-141 | POST /api/stock/adjust {product_id, change, reason} (data.adjustStock) | yes | shopapi.py:adjust_stock | stock_adjustments row (pos_sync pending) | Wired |
| Adjust dialog "Cancel" | stock.js:133 | none | n/a | n/a | none | Wired |
| Drawer "Record a purchase" | stock.js:122 | none; opens entry.js (purchase) | n/a | n/a | none until Save | Wired |
| Sortable table headers | table.js:44 | none | n/a | n/a | none | Wired |

---

## 10. Records (`views/records.js`)

Records calls go through the raw client (`ctx.api`), not data.js. Paths are checked against `routes-hub.txt`; all are present.

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| "Bring in a file" (list page) | records.js:53 | none; go("records/import") | n/a | n/a | none | Wired |
| "New table" (list page) | records.js:54 | none; go("records/new") | n/a | n/a | none | Wired |
| Table card | records.js:66 | GET /api/records/tables/{id} (api.get) | yes | records.py:get_table | none (read) | Wired |
| "Download a backup" (owner) | records.js:71, 117-125 | GET /api/records/backup (fetch) | yes | records.py:backup | downloads backup file | Wired |
| "Archived tables" disclosure | records.js:79-93 | GET /api/records?archived=1 (api.get) | yes | records.py:list_tables | none (read) | Wired |
| Archived table "Restore" | records.js:88 | POST /api/records/tables/{id}/restore | yes | records.py:restore_table | table back on list | Wired |
| Archived table "Delete for good" | records.js:90, 97-110 | askPin, then POST /api/records/tables/{id}/delete {typed, pin} | yes | records.py:delete_table | table and all rows deleted | Wired |
| Delete dialog "Keep it" | records.js:113 | none | n/a | n/a | none | Wired |
| New table: "Back to records" | records.js:199 | none; go("records") | n/a | n/a | none | Wired |
| New table: How (Describe it / From a file / Add columns by hand) | records.js:249 | none | n/a | n/a | none | Wired |
| New table: "Suggest columns" | records.js:217-229 | POST /api/records/design {conversation} | yes | records.py:design | AI reply only; no write | Wired |
| New table: CSV file picker | records.js:233-244 | POST /api/records/from-file {csv, filename} | yes | records.py:propose_from_file | proposal only; no write | Wired |
| New table: column list (name, kind, options, remove, "Add a column") | records.js:134-148 | none (client list) | n/a | n/a | none | Wired |
| New table: "Create table" | records.js:255-265 | POST /api/records/tables; then if a file was read, POST /api/records/tables/{id}/import (dry run, then real) | yes | records.py:create_table, import_rows | table created, rows imported | Wired |
| Import: mode (A CSV file / photo of a bill) | records.js:294 | none; choose() | n/a | n/a | none | Wired |
| Import: choose or drop file | records.js:302-314 | POST /api/import/preview (CSV) or POST /api/scan (photo) | yes | imports.py:import_preview / scan_page | CSV: staged import, nothing saved. Photo: draft entries | Wired |
| Import: "Choose a different file" / "Try another photo" | records.js:336, 353 | none; choose() | n/a | n/a | none | Wired |
| Import: "Looks right, continue" | records.js:337 | POST /api/import/commit {id} | yes | imports.py:import_commit -> shopdata.commit_import | confirmed entries created | Wired |
| Import (photo): line checkboxes | records.js:349 | none (local total) | n/a | n/a | none | Wired |
| Import (photo): "Save these lines" | records.js:354 | POST /api/entries/{draft_id}/confirm {keep} (data.confirmScan) | yes | shopapi.py:confirm_entry (batch) | kept drafts confirmed | Wired |
| Import: "Read this to me" | records.js:330 | none (speech) | n/a | n/a | none | Wired |
| Import done: "See customers" / "Back to Today" | records.js:360 | none; go(...) | n/a | n/a | none | Wired |
| Import: "Back to records" | records.js:296 | none; go("records") | n/a | n/a | none | Wired |
| Table page: "All records" link | records.js:407 | none; go("records") | n/a | n/a | none | Wired |
| Table page: "Add a row" | records.js:393 | none; opens row dialog | n/a | n/a | none | Wired |
| Row dialog "Add" | records.js:459, 469 | POST /api/records/tables/{id}/rows {values} | yes | records.py:add_row | row inserted | Wired |
| Row dialog "Save changes" | records.js:459, 468 | POST /api/records/tables/{id}/rows/{row_id} {values} | yes | records.py:edit_row | row updated | Wired |
| Row dialog "Delete" (owner or accountant) | records.js:475-478 | POST /api/records/tables/{id}/rows/{row_id}/delete | yes | records.py:delete_row | row deleted | Wired |
| Table row (click or Enter) | records.js:432 | none; opens row dialog | n/a | n/a | none | Wired |
| Table search box | records.js:389-390, 415-417 | POST /api/records/tables/{id}/rows/query | yes | records.py:query_rows | none (read) | Wired |
| "Show more" | records.js:387, 413 | POST /api/records/tables/{id}/rows/query (offset) | yes | records.py:query_rows | none (read) | Wired |
| More menu / banner: "Improve with Munshi" | records.js:396, 409, 483-501 | POST /api/records/design {conversation, table_id} | yes | records.py:design | AI reply only; no write | Wired |
| Improve dialog: answer box Send | records.js:163-164 | POST /api/records/design | yes | records.py:design | AI reply only | Wired |
| Improve dialog: "Apply" | records.js:493-498 | POST /api/records/tables/{id}/change (add_column / rename_column) | yes | records.py:change_table | columns added or renamed | Wired |
| More menu: "Change columns" -> "Save" | records.js:397, 514-522 | POST /api/records/tables/{id}/change (rename_column, add_column) | yes | records.py:change_table | columns renamed or added | Wired |
| Change columns: "Hide" (confirmed) | records.js:507-510 | POST /api/records/tables/{id}/change {action:"hide_column"} | yes | records.py:change_table (archive_column) | column hidden; values kept | Wired |
| More menu: "Bring rows from a file" -> "Bring in" | records.js:398, 527-544 | POST /api/records/tables/{id}/import (dry_run, then real) | yes | records.py:import_rows | rows imported | Wired |
| More menu: "Download as CSV" | records.js:399, 546-551 | GET /api/records/tables/{id}/export (fetch) | yes | records.py:export_rows | downloads CSV | Wired |
| More menu: "Archive this table" (owner) | records.js:400, 553-556 | POST /api/records/tables/{id}/archive | yes | records.py:archive_table | table archived; rows kept | Wired |

---

## 11. Khata scan (`views/khata.js`)

Desktop variant only. The phone-only buttons ("Take a photo", "Choose from gallery") are in `khata.js:44-48` and are not on the desktop. Khata calls use the raw client (`api`), and every path is in `routes-hub.txt`.

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| "Choose photos, or drop them here" (file input) | khata.js:41, 51-52 | POST /api/khata/pages (multipart, per photo) | yes | khataapi.py:upload_page | photo queued for reading | Wired |
| Drop photos on the zone | khata.js:56 | POST /api/khata/pages (per photo) | yes | khataapi.py:upload_page | photo queued for reading | Wired |
| Failed upload: "Remove" | khata.js:128 | none (local list) | n/a | n/a | none | Wired |
| Page card (done) opens the page | khata.js:135, 150-167 | GET /api/khata/pages/{id}?image=1 | yes | khataapi.py:get_page | none (read) | Wired |
| Page "Remove this page" (trash) | khata.js:137, 144-148 | POST /api/khata/pages/{id}/delete | yes | khataapi.py:delete_page | page removed | Wired |
| "Read with Munshi AI" | khata.js:204, 208-221 | POST /api/khata/pages/{id}/cloud | yes | khataapi.py:read_with_ai | sends photo to cloud AI; replaces reading (409 if shop computer not linked) | Wired |
| "Make the table" | khata.js:238, 242-254 | none (local) | n/a | n/a | none | Wired |
| "Start an empty table" | khata.js:239, 256-261 | none (local) | n/a | n/a | none | Wired |
| Line piece selects (Ignore / Name / Amount / Date / Other) | khata.js:229 | none (local) | n/a | n/a | none | Wired |
| Grid: Undo | khata.js:293 | none (local) | n/a | n/a | none | Wired |
| Grid: Add row | khata.js:294 | none (local) | n/a | n/a | none | Wired |
| Grid: Add column | khata.js:295 | none (local) | n/a | n/a | none | Wired |
| Grid: "Delete the last row" | khata.js:299, 303-306 | none (local) | n/a | n/a | none | Wired |
| Column name, column type, delete column | khata.js:269-271 | none (local) | n/a | n/a | none | Wired |
| Row "Include" / "Leave this row out" | khata.js:275-276 | none (local) | n/a | n/a | none | Wired |
| Cell edits (change) | khata.js:283-285 | none (local) | n/a | n/a | none | Wired |
| "Tell Munshi" text box + "Fix it" (Enter too) | khata.js:320-324, 347-359 | POST /api/khata/fix {instruction, columns, rows} | yes | khataapi.py:fix_table | AI proposal; no write until Keep (503 if AI off) | Wired |
| "Tell Munshi" mic | khata.js:323, 328-345 | POST /api/khata/transcribe (recording), or browser speech, then POST /api/khata/fix | yes | khataapi.py:transcribe | speech text only; nothing stored | Wired |
| Proposal "Keep the changes" | khata.js:379 | none (local) | n/a | n/a | none | Wired |
| Proposal "Undo the changes" | khata.js:380 | none (local) | n/a | n/a | none | Wired |
| Save target chips: "A new table" / "Add to a table I have" | khata.js:402-403, 405-412 | GET /api/records (existing tables, when "Add to a table" chosen) | yes | records.py:list_tables | none (read) | Wired |
| Table picker select | khata.js:412, 415-424 | none (local mapping) | n/a | n/a | none | Wired |
| Column mapping selects | khata.js:417-421 | none (local) | n/a | n/a | none | Wired |
| New table name input | khata.js:396 | none (sent with Save as title) | n/a | n/a | none | Wired |
| Save | khata.js:433-450 | POST /api/khata/save {columns, rows, title or table_id + map} | yes | khataapi.py:_save_handler.save | Records table created, or rows added to one | Wired |
| "Open the table" (after save) | khata.js:391 | none; go("records/{id}") | n/a | n/a | none | Wired |
| "Done with this page" (after save) | khata.js:392 | POST /api/khata/pages/{id}/delete | yes | khataapi.py:delete_page | page removed | Wired |

---

## 12. Data setup (`views/datasetup.js`, owner-only controls)

All POS calls use `data.js` methods that call `/api/pos/...` and `/api/server/...`. Those paths are not in `routes-hub.txt`, though `hub/pos.py` registers them. Non-owners see the same page without the buttons.

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| "Unlink computer" (confirm) | datasetup.js:48-53 | DELETE /api/pos/link (data.posUnlink) | NO | hub/pos.py:link\* | shop computer unlinked from cloud (audit) | Disconnected |
| Link code input | datasetup.js:58 | none | n/a | n/a | none | Wired |
| "Link computer" | datasetup.js:62-72 | POST /api/pos/link {code} (data.posLink) | NO | hub/pos.py:link\* | links shop computer to cloud account | Disconnected |
| "Disconnect this POS" (confirm) | datasetup.js:106-111 | POST /api/pos/source {kind:"shop"} (data.posSource) | NO | hub/pos.py:source\* | back to Munshi's own records (audit) | Disconnected |
| "Use Munshi's own records" | datasetup.js:112-116 | POST /api/pos/source {kind:"shop"} (data.posSource) | NO | hub/pos.py:source\* | same as above | Disconnected |
| "Look for a POS on this computer" | datasetup.js:117, 86-89 | GET /api/pos/candidates (data.posCandidates) | NO | hub/pos.py:candidates\* | scans for POS database files (read) | Disconnected |
| "Use this file" (per candidate) | datasetup.js:93-95 | POST /api/pos/source {kind:"file", path} (data.posSource) | NO | hub/pos.py:source\* | POS database source set (audit) | Disconnected |
| Custom path input + "Connect file" | datasetup.js:121-128 | POST /api/pos/source {kind:"file", path} (data.posSource) | NO | hub/pos.py:source\* | POS database source set (audit) | Disconnected |
| Field source column inputs | datasetup.js:155-166 | none until Confirm | n/a | n/a | none | Wired |
| "Confirm Mapping" | datasetup.js:213-217 | POST /api/pos/mapping {edits} (data.confirmPosMapping) | NO | hub/pos.py:mapping\* | mapping confirmed (audit) | Disconnected |
| Allowed-tables checkboxes | datasetup.js:231-233 | none until Save | n/a | n/a | none | Wired |
| "Save Allowed Tables" | datasetup.js:245-249 | POST /api/pos/tables {tables} (data.posTables) | NO | hub/pos.py:tables\* | tables the AI may read | Disconnected |
| Glossary textarea + "Save Glossary" | datasetup.js:256, 260-263 | POST /api/pos/glossary {text} (data.posGlossary) | NO | hub/pos.py:glossary\* | glossary text saved | Disconnected |
| Question and SQL boxes + "Submit Example" | datasetup.js:270-284 | POST /api/pos/feedback {question, sql} (data.posFeedback) | NO | hub/pos.py:feedback\* | verified example saved | Disconnected |

---

## 13. Settings (`views/settings.js`)

| Control (visible label or what it is) | Handler (file:line) | API call (METHOD /path, via which data.js method) | Route on hub? | Server handler (file:function) | Side effect | Status |
|---|---|---|---|---|---|---|
| Tabs: Shop / Team & phones / Plan & activity (links) | settings.js:37 | GET /api/settings (Shop, Team) on load | yes | shopapi.py:get_settings | none (read) | Wired |
| Shop name + "Save" | settings.js:49, 70 | POST /api/settings {shopName, city} (data.saveSettings) | yes | shopapi.py:save_settings -> shopdata.save_settings | tenant settings saved | Wired |
| City field (saved with the same Save) | settings.js:50, 70 | POST /api/settings {city} | yes | shopapi.py:save_settings | saved; no server code reads city | Unclear (saved, nothing reads it) |
| Screen: Language (اردو / English) | settings.js:72 | none (client setLang) | n/a | n/a | UI language on this computer | Wired |
| Screen: Appearance | settings.js:73 | none (client setTheme) | n/a | n/a | theme on this computer | Wired |
| Units: remove chips, add unit, "Save" | settings.js:54, 56-57, 75-76 | POST /api/settings {units} (data.saveSettings) | yes | shopapi.py:save_settings | saved; no server code reads units | Unclear (saved, nothing reads units) |
| Nicknames: remove, add, "Save" | settings.js:63, 66-67, 79-83 | POST /api/settings {nicknames} (data.saveSettings) | yes | shopapi.py:save_settings | nicknames used by assistant.py:556 | Wired |
| Your data: "Bring in a file" link | settings.js:268 | none; href #/import | n/a | n/a | none | Wired |
| Your data: "Download" (export) | settings.js:269 | POST /api/data/export (data.exportData) | yes | account.py:export_data | none (read); audit row; file download | Wired |
| Your data: "Back up now" (owner) | settings.js:270, 256-263 | GET /api/records/backup (fetch) | yes | records.py:backup | downloads backup file | Wired |
| Your data: "Delete all my data" (owner) | settings.js:271, 275-283 | askPin, then POST /api/data/delete {pin} (data.deleteData) | yes | account.py:delete_data | deletes this shop's cloud data | Wired |
| Delete dialog "Keep my data" | settings.js:281 | none | n/a | n/a | none | Wired |
| Team: people table (sort) | settings.js:92-98 | GET /api/team (data.team) | yes | account.py:list_team | none (read) | Wired |
| Invite: role select, phone, "Invite" (owner) | settings.js:119-130 | POST /api/team/invite {role, phone} (data.invite) | yes | account.py:invite | team invite row; WhatsApp invite or one-time code | Wired |
| Invite code dialog "Done" | settings.js:129 | none | n/a | n/a | none | Wired |
| Approval limit and minutes to undo + "Save" (owner) | settings.js:89-90, 107-111 | POST /api/settings {approvalLimit, undoMinutes} (data.saveSettings) | yes | shopapi.py:save_settings | used by approvals and undo | Wired |
| Owner PIN: "Set a PIN" / "Change PIN" | settings.js:113, 133-148 | POST /api/pin {pin, current_pin} (data.setPin) | yes | shopapi.py:set_pin | owner PIN hash saved | Wired |
| PIN dialog "Cancel" | settings.js:139 | none | n/a | n/a | none | Wired |
| Reminders: template, quiet from/to, weekly switch, "Save" | settings.js:153-163 | POST /api/settings {reminders:{...}} (data.saveSettings) | yes | shopapi.py:save_settings; read by reminders.py and jobs.py | reminder settings saved | Wired |
| Connections: "Reply with a voice note" switch | settings.js:249 | POST /api/settings {replyWithVoice} (data.saveSettings) | yes | shopapi.py:save_settings | saved; no code reads replyWithVoice (speech follows the client) | Dead (saved, nothing reads it) |
| Connections: "Language you speak" select | settings.js:250 | POST /api/settings {voiceLanguage} (data.saveSettings) | yes | shopapi.py:save_settings | saved; no code reads voiceLanguage | Dead (saved, nothing reads it) |
| Activity log: filter (Everything / Questions / Entries / Security) | settings.js:325 | none (local filter of loaded GET /api/activity) | n/a | n/a | none | Wired |
| Activity log: "Export" (CSV) | settings.js:326 | none (client CSV) | n/a | n/a | downloads CSV | Wired |
| Activity log: sortable table headers | table.js:44 | none | n/a | n/a | none | Wired |
| Cloud only: "Generate link code" | settings.js:210-226 | POST /api/shop/agent-code (data.createAgentCode) | NO | agentproxy.py:agent_code | one-time shop computer link code | Disconnected (cloud mode only) |
| Cloud only: "Show QR code" and "New code" (quick login) | settings.js:180, 195, 232 | POST /api/auth/link/start (data.createLoginLink) | yes | quicklogin.py:start | one-time phone login code (5 min) | Wired |
| Quick login dialog "Done" | settings.js:196 | none | n/a | n/a | none | Wired |

Phones (section 4) appear inside the Team tab of this page.

---

## Backend-only

Routes in `routes-hub.txt` under `/api/` that no desktop, mobile or common JS file references. Searched across `cloud/munshi_cloud/static/**` (strings, template literals by stable prefix).

**No JS reference anywhere under static/** (truly backend-only):**
- GET /api/setup (shopapi.py:get_setup). The same steps are already in GET /api/today.
- GET /api/admin/staff, POST /api/admin/staff, POST /api/admin/staff/{user_id}/active (adminapi.py:list_staff, create_staff, set_staff_active). No admin view calls them.

**Referenced only by the staff console (`static/admin/`) or the public site (`static/site/`), not by desktop, mobile or common:**
- Staff console: GET /api/admin/agents, /api/admin/ai/metrics, /api/admin/ai/requests, /api/admin/ai/requests/{request_id}, /api/admin/audit, /api/admin/billing, /api/admin/messaging, /api/admin/overview, /api/admin/quality, /api/admin/requests, /api/admin/support, /api/admin/tenants, /api/admin/tenants/{tenant_id}/devices, /api/admin/tenants/{tenant_id}/entitlements, /api/admin/usage; POST /api/admin/agents/{agent_id}/revoke, /api/admin/devices/{device_id}/resume, /revoke, /suspend, /api/admin/shops/{shop_id}/enrollment-code, /api/admin/support/{request_id}, /api/admin/tenants, /api/admin/tenants/{tenant_id}/entitlements, /api/admin/tenants/{tenant_id}/entitlements/{override_id}/delete, /api/admin/tenants/{tenant_id}/shops, /api/admin/tenants/{tenant_id}/status, /api/admin/tenants/{tenant_id}/users, /api/admin/users/{user_id}/active.
- Public site: POST /api/support and OPTIONS /api/support.

**Referenced only by common/data.js, with no desktop control** (kept out of the list above by the rule, noted for completeness): POST /api/feedback, GET /api/history, GET /api/ai-access, POST /api/ai-access/request.

---

## Notes

- **Routes missing from routes-hub.txt.** The following are registered in code but absent from `routes-hub.txt`: all `/local/...` routes (`hub/server.py`), all `/api/pos/...` routes and `/api/server/check` (`hub/pos.py`), `/api/incidents` (`hub/pos.py`), and `/api/shop/agent-code` (`agentproxy.py`, cloud only). Under the stated rule, every control that calls them is Disconnected. If `routes-hub.txt` is stale rather than the server being wrong, the Disconnected rows flip to Wired: the phones section (8 rows, plus Rename save), the Data setup POS rows (11), the server light, and the cloud link-code button. The code paths look correct; the list is the thing to check.
- **Not counted.** Background polling: shell.js:191 (GET /api/status every 30 s), shell.js:43 (GET /api/server/check), phones.js:146-168 (GET /local/status, /local/pairing/pending, /local/devices), datasetup.js:23-24 (page-load GET /api/pos/link and /api/pos/mapping), customers.js:196 and others. These are loads, not controls.
- **Two settings are shown but do nothing.** settings.js:1-2 says "settings nothing reads are not shown", yet the reply-with-voice switch and language-you-speak select (settings.js:249-250) save values that no server code reads. The desktop speech path follows the client language, not these settings. Marked Dead.
- **Two more save but nothing reads them.** `city` and `units` (settings.js:50, 54-76) are saved by POST /api/settings. Grep of `cloud/munshi_cloud` finds no reader for either. Marked Unclear.
- **Entry dialog offers a refused type.** entry.js:17 lists "Stock change" as an entry type; shopapi.py:_draft_from_fields returns 422 for `type:"stock"`, pointing to the Stock page. Marked Unclear.
- **Files being edited by another coder.** khata.js: read as it is now. Only dead code found: khata.js:464 (`if (first && !compact) { }`) is an empty branch, not a control. datasetup.js and settings.js: as above; no other problems found in the controls.
- **Desktop-only controls not in data.js.** Records, Khata and parts of Settings call `ctx.api` directly. Each path was checked against `routes-hub.txt` and is present.
- **Mobile khata.** khata.js is shared with the phone's full-screen sheet. Phone-only buttons (khata.js:44-48) were not counted.

## Counts

Wired 209 / Dead 2 / Disconnected 21 / Unclear 3 (235 control rows; Backend-only list not counted)
