# Universal POS System: state

Updated 2026-12-01. Branch `main`. **OpenAI calls used: 25 of 35** (10 more allowed 2026-12-01 for the schema builder, none used). Ask before any more calls to the real model.
Source of truth for the work: `TASKS.md` (never edit). Not working: `NOT_WORKING.md`.

## Start here (read this, not the whole project)
- Rules in force beyond `TASKS.md`: commit or push only when the owner asks; use Ponytail; keep this file short.
- Server `universapos/app/`: routes in `routers/`, rules in `services/`, schema and migrations `db.py` (latest 14),
  sign-in and sessions `security.py`, gates `routers/deps.py`, assistant `agent_*.py` + `app_map.py`, phones
  `phones.py`, request guards `main.py`. Screens `universapos/frontend/src/` (`pages/`, `api/endpoints.js`,
  `app/router.desktop.jsx`, menu in `components/layout/AppLayout.jsx`). Online service `cloud/service.py`.
- Run from `universapos/`: `.venv/Scripts/python shop_server.py` (`POS_DATA_DIR`, `POS_PORT`, `POS_LOCAL=1`);
  `.venv/Scripts/python -m app.check_map`; `-m app.agent_tools`; `cd frontend && npm run build:desktop`.
- Installer: `bash universapos/build-server.sh`, then `cd desktop-app && npx tauri build` (stop the running app first).
  New version: raise it in `desktop-app/src-tauri/tauri.conf.json` and `app_map.APP_VERSION`.
- Modules: commit on `main`, then `python tools/modules.py sync`; never `git merge` a module branch.
- Releases: public repository `AWW4B/universal-pos-downloads` (latest v1.0.0; older versions keep notes, not files). Website https://tezkhata.duckdns.org (the old munshipos address was switched off after 1.0.0)
- Server: `ssh -i "C:\Users\allai\Documents\ssh-key-2026-11-17.key" ubuntu@137.23.39.255`; services `universapos`
  (website), `upos-cloud` (:8700), `caddy`; scripts and runbook in `deploy/`.

## Priorities
| P | Status |
|---|---|
|1 Agent|Built and released (0.3.0 to 0.5.0); gaps in `NOT_WORKING.md`|
|2 Desktop|Items 1, 3, 4, 5 released (0.2.0). Item 2 remainder committed 2026-11-29, released in 0.6.0|
|3 Security|Audited and fixed 2026-11-29, released and deployed in 0.6.0; rest in `NOT_WORKING.md`|
|4 Dashboards|Desktop, phone and platform released in 0.6.0; read-only owner web dashboard built 2026-12-01, unreleased|
|5 Analytics, schema, wizard|Built and clicked through 2026-12-01, released in 0.7.0; schema builder untried with the real model|
|6 Ledger, 7 WhatsApp|Built and clicked through 2026-12-01, released in 0.7.0; no handwriting reader, no real WhatsApp send|

## Done
- Agent: closed tool list, confirm then operate on screen, app knowledge only from `app_map.py`, screen
  explanations, business approval and rank grants, English text with Urdu speech, free local listening.
- Phones: one-QR pairing, relay through the online service, Android app.
- Desktop: shop creation in the app, offline use, six menu areas, installer, local-time records (undo:
  `python -m app.localtime utc`), supplier payments, purchase orders and returns, split payment, discounts, held
  sales, categories, credit limit, other income, cash drawer and shifts, cash flow, payment methods.
- Last check (2026-11-29): 48 money acceptance figures against the server; new screens clicked through in headless
  Edge against the server run from source, owner and cashier; assistant sale, purchase and expense saved.

- Security (2026-11-29): only ranks below your own can be created, edited or switched off; a Shop PC has no
  platform account and refuses an old one; platform accounts cannot open any shop's data (the "enter a shop" feature
  was removed) and the platform AI log has no question text; platform accounts are managed by rank on the platform
  page; expense, stock change and sale return save once; purchases, recycle bin and external databases are closed to
  roles that should not see them; CSV export; safety copy stays listed after a restore. Who may do what:
  `universapos/PERMISSIONS.md`.
- Checked: 171 requests from a second shop saw and changed nothing of the first; 27 rule checks; restore
  interrupted and damaged-file cases kept the data; staff, export, return, cashier and platform pages clicked in Edge.

- Dashboards (2026-11-29): one source, `services/dashboard.py` (staff: own shift, sales, drawer, held sales, low
  stock; Owner adds profit, drawer cash, debts, phones, backup, online service, assistant cost); platform page by
  role (`/cloud/v1/platform/dashboard`; testers limited to assigned shops, dev_settings `upos_tester:<id>`).
- Checked: each role clicked on desktop, phone screen (375 px, in Edge) and platform page with a local online
  service and a fake model provider.

## Priority 5 (2026-12-01)
- Decisions taken: weighted average cost, analytics for the Owner only, custom structure = own lists, defaults lead
  7 / safety 3 / cover 14 days, history 8 weeks, low margin 10% (editable under Analytics, Rules).
- Analytics `services/analytics.py` (standard library); snapshots in `analytics_forecasts` (migration 11, additive).
  Measured here: 505 products and 20,000 sale lines, 3.6 s to compute with memory tracing on, 15 MB; 0.07 s stored.
- Setup wizard `/setup` (shops with data are not asked), screen tips with Help button (dismissal kept on the
  computer), described lists `schema_ai.py` (`/api/builder/propose`, `/apply`).
- Checked: 18 analytics and 15 setup and builder rule checks; clicked in Edge: wizard, tips, analytics, phone advice,
  describe, change and create with a local service and a stand-in model.

## Priorities 6 and 7 (2026-12-01)
- Paper ledger: `routers/ledger.py`, `services/ledger_read.py`; pictures in `<data>/ledger`; import writes udhaar
  entries with the paper's date, no cash movement; once per customer, date, amount and type. Phone may only upload.
- WhatsApp: `routers/whatsapp.py`, `services/whatsapp.py`; Meta Cloud API direct from the shop; token sealed with
  Windows DPAPI; templates and statuses pending/sent/failed/unsure; assistant may not send. Migration 12.
- Cost told to the owner: Meta bills the shop's account; about USD 0.015 per message in Pakistan as reported by news
  sites for October 2026 on, not confirmed on Meta's rate card.
- Checked: 31 rule checks with a stand-in for Meta; setup, send, refuse and retry, supplier order, ledger upload,
  typing and import, phone upload clicked in Edge.

## Web screens (2026-12-01, released in 0.7.0)
Website `/signin` leads to the platform dashboard (`/cloud/platform`, restyled, section links) and to the server
console `/admin` (shops, AI agents, AI activity: account details and use only; no shop figures or question text).
Fixed: the server administrator could not save settings (broke with the 2026-11-29 platform-data rule). Clicked in
Edge against the server in shared mode and a local online service; live server untried.

## Assistant language (2026-12-01, released in 0.7.0)
Owner's newer instruction replaces "reply in the user's language": replies in Roman Urdu unless the person chooses
English (assistant, Voice, Written replies); speech stays Urdu, now asked in everyday words (`cloud/service.py`,
needs deploying). Analytics confirmed: standard-library statistics, no model or network call.
Checked: 168 assistant requests over every screen and job with no model; guides, confirm, page explanation and the
English choice clicked in Edge. Unverified: real-model data answers in Roman Urdu; how the spoken Urdu sounds.

## Release tool (2026-12-01)
`tools/release.py`; `CHANGELOG.md`; website Download and Docs read `frontend/src/data/site.json` (guide generated from
the app map). Checked: self-check, `plan`, site data and both pages. First real run released 0.7.0 on 2026-12-01 (live pages, download checksums
and services verified). Server backup `~/before-0.7.0.tar.gz`. 
0.7.0 installed 2026-12-01 on this PC: new shop, wizard, sale, purchase average cost, drawer, all 29 screens,
backup, export, restart kept data (server 74 MB, app 37 MB). APK 0.7.0 installed and opened on the Android 17
emulator (first screen only). Not tested: upgrade over a real shop, phone pairing with 0.7.0, a real phone.

## Phone connection (2026-12-01, released in 0.7.1; this PC still has 0.7.0 installed)
Fix: a computer that paired a phone while offline now registers with the online service by itself later
(`phones._relay_key`). Emulator, debug APK, local online service: same network offline (pair, reopen), automatic
registration, other network through relay, relay down message, back offline: all passed. Real phone, real Wi-Fi,
mobile data and the Windows firewall are untested.

## Hardening and agent work (2026-12-01, `TASKS_2.md`). Released and deployed in 0.8.0.
- Plain-word knowledge: `app_map.py` `ABOUT` (every screen), `CONCEPTS` (common words), `NOTES` (what each job
  changes), Roman Urdu in `roman_text.py`; the map check fails if a screen or job has none. Asked through the
  assistant with no model: 28 screens, 62 word questions, 70 jobs. Urdu wording not checked by another speaker.
- Live checks after release: coded and plain paths answer, oversized sign-in refused, `/owner` shows its message for
  an unknown shop, website pages without errors, database at migration 14 and sound, no server errors, services
  active (website 58 MB, online service 46 MB). Data copy before release: `~/data-before-0.8.0.tar.gz` on the server.
- Limits: username 64, password 128, request bodies 1 MB (sign-in 8 KB, online service 16 KB). Strangers get no
  shop names, API description or account state.
- Coded paths: screens ask `/q/<12 characters>/…` (`app/pathcodes.py`, `vite.config.js`); plain paths still work.
- Roles: `business_owner` above `owner`; the earliest owner of each shop is promoted at start (undo: set back to
  `owner`). `role_of()` answers "owner" for both, `rank_of()` the real rank.
- Recovery code (hash only, settings key `owner_recovery_token`), own password, `/api/auth/recover`.
- Assistant: `agent_memory.py` (migration 13) keeps each answered question's query (asked again = no model call,
  works offline) and recent turns for "aur kal?" follow-ups; plain figure questions skip the intent call; fixed part
  of prompts first, `prompt_cache_key`, cached tokens logged and priced; kept connections (shop and online service);
  speech cached in memory (6 MB); approval checked in the background. Based on arXiv 2601.06007 (cache: fixed content
  first, dynamic last) and 2611.12122 (fewer calls, smaller context).
- Transactions: `db.tx` starts `BEGIN IMMEDIATE`; `@atomic` on multi-write routes. 200 sales from 24 tills at once:
  150 saved, 50 refused for stock, no errors, 4.9 s here.
- Memory and start: server 59 MB private here after that load; a startup password hash removed (about 0.4 s);
  free-listening model released after 15 idle minutes.
- Owner web dashboard: `web_dashboard.py`, `/api/web-dashboard`, online `/cloud/v1/owner/{shop}`, website `/owner`.
- Online ledger reader: `/api/ledger/pages/{id}/read-online`, model `gpt-4.1-mini` (falls back to `gpt-4o-mini`).
- Smaller: void records money handed back and voids its returns; damaged returns; return and exchange; product
  description and customer discount (migration 14); product ranking; cashier sees own expenses.
- A desktop app older than 0.8.0 does not answer the web dashboard.
- Checked (scratchpad scripts, all passed, one known false positive in `urdu_check`): permissions, isolation, roles,
  coded paths, memory (stand-in model), recovery, online reader (local service, stand-in provider), concurrency,
  money, restore, analytics, schema, ledger and WhatsApp; clicked in Edge: recovery code, passwords, web dashboard
  at 390 px, coded-path screens, discount, damaged return and exchange, ranking, roles.

## Desktop and phone redesign (2026-12-02, from the owner's redesign doc; web paused). Uncommitted, not released.
- Doc: claude.ai/artifact/Ey7aJM6Z5REgLQj2WsHHBe (tabs Overview, Desktop app, Web, Mobile app). Owner approved the six
  sample screens and asked to apply the critique. Web waits for app images and clips.
- Look: `frontend/src/styles/shop.css` replaces the old ledger theme (removed from `global.css`); everything is under
  `html[data-shop-ui]` or `.login-screen`, so the website is untouched. Shared parts: `lib/format.js` (day-first dates, money
  minus sign), `lib/status.js` (one stock and payment reading), `components/ui/{DateInput,RangeChips,RowMenu,Bars}.jsx`.
- Menu in `components/layout/AppLayout.jsx` (`AREAS`; Settings has a side list; `more:` paths belong to an area without a tab).
  Assistant is a right panel opened from the top bar. Tips show once per screen, then under Help.
- Server: `services/dashboard.py` (`LOW`, usual day, owed suppliers, waiting orders, 30-day profit), `routers/coreutil.py`
  (`only=owed|low`, owed first, `summary`), `routers/sales.py` (list totals and amount due), `inventory.py` (receipt number
  in stock history), `export.py` (other income), `builder.py` (record count), `ai.py` (`reply` in status).
- Assistant: map and Roman Urdu follow the new names; `agent_help._VIA` says how to reach screens without a tab;
  `agent_screens.py` presses the new buttons; `check_map` reads the Settings side list and `more:` paths.
- Phone: `app/mobile/` and `mobile-app/www/`; the dark band stays because the Android app shows white status icons.
- Checked 2026-12-02 (scratchpad `redesign_ui.js`, Edge): 66 steps passed, no console or server errors: every screen and
  report tab, sale with discount (Rs. 27), hold and resume, payments, drawer, expenses, orders, designer, user menu, narrow
  window, ten typed assistant commands carried out on the new screens, 70 job guides, cashier, phone (owner and cashier).
  All earlier server checks passed again.
- Added 2026-12-02 on the owner's word: Inter shipped as a font file (`frontend/src/assets/fonts`, `app/mobile/fonts`,
  `mobile-app/www/fonts`, SIL OFL licence beside them); the assistant on every screen (`.dock-cta`, hint per page from
  `lib/suggest.js`; `AssistantDock.jsx`); one permanent chat per person (`agent_chat.py`, migration 15: `chats`,
  `chat_messages`, `chat_archive` gzip logs, `chat_memory` rolling summary). Limit 200 messages, 20 carried over, 20 told word
  for word, summary refreshed in the background at 30 older messages and at each rotation. Summary writer chosen under Voice:
  online model (default, stage "summary"), small Qwen2.5-1.5B on this PC (`summary_local.py`, llama.cpp b12903 + 1.1 GB
  GGUF, pinned fingerprints, needs AVX2) or free rules; each falls back to the next. Context goes to the model only for
  questions of 8 words or fewer, and last in the prompt, so caching of the fixed part is kept. Checks: `chat_check.py`
  (rotation, paging, summary, context, settings) and the click-through; the local model, the online summary and the
  download were NOT run (no real model call, no 1.1 GB download).
- Not done or not verified: translucent sidebar (solid
  tint used); phone pull to refresh (tap "Updated"); effect line in the assistant's confirm card; cost shown before online
  reading; QR first on the web dashboard card; compact product list for hundreds of products; installed app and APK not
  rebuilt; a real phone; Urdu wording by another speaker. Web items in the doc (header, home, download, docs, support,
  sign-in, public form title, consoles) are untouched; the public form title is still white on white.

## Next
1. Install 0.8.0 on this PC (it still has 0.7.0) and try it on a real shop and phone.
2. Real-model checks (schema builder, Roman Urdu data answers, cache hit rate, ledger handwriting): need permission
for a test shop on the live service and more calls. 3. Real WhatsApp account.

## Blocked / deadlines
- `gpt-4o-mini-tts` stops 2027-01-06, `gpt-4o-mini` 2027-01-14, `gpt-4o-mini-transcribe` 2027-02-26. The OpenAI
  project does not allow the newer speech models; the service switches by itself once it does (untested).
- The release APK is signed with this PC's development key; create a real signing key before a wider release.

## UNVERIFIED (reason: not available here, or no calls left)
- WhatsApp with a real account (templates, language codes, API version v23.0); Tesseract reading; ledger photo from
  the Android app.
- Schema builder with the real model (quality, Urdu and Roman Urdu requests); analytics speed on a Core 2 Duo;
  forecast usefulness on real shop data; averaging on a real shop's existing costs after upgrade.
- Android on a real phone: QR scan with the camera, same Wi-Fi, mobile data, speech; result tables on the phone.
- Windows firewall prompt; installer on another PC; minimum Windows version (1809+ is from component requirements).
- Installed desktop app and installer with the 2026-11-29 changes; migration 10 on a real shop's database.
- 0.8.0 installer and APK not installed or opened; the web dashboard with a real shop through the live server; `gpt-4.1-mini` allowed for this OpenAI project; whether the model
  service accepts `prompt_cache_key` through the proxy (standard parameter, not sent to the real service yet).
- Core 2 Duo / 2 GB speed (measured here: server 49 MB, app with web view 368 MB, online service 50 MB).
- Unplugged-network run; printing on paper; platform sign-in on the live server.
- Real microphone with the current speech setup; spoken Urdu numbers; Punjabi and Pashto speech and wording;
  free listening download inside the app and on another PC.
- SQL injection: identifiers are allow-listed or sanitised where checked (custom lists, relations, sorting);
  no automated attack run. External-database browsing and the AI query engine were not re-audited.
- Restore cut off by a real power failure (simulated only); the platform page on the live server (Oracle SQL of
  the new queries untried); the phone dashboard on a real phone.

## Flaws in the tasks, with proposed fixes
1. "Money → Sales", the "Data" tab and "Developer Console" are names from the earlier project. Taken as: Sales
   page; Manage, Backup & data; platform AI log.
2. Public forms cannot be reached from outside once data is local; they need the relay.
3. Settled 2026-12-01: Business Owner rank and a recovery code at shop creation.
4. Existing online shops move to a PC by package download and restore (fresh-PC restore unverified).
5. Anyone can register a shop computer online (rate limited). It gets nothing until approved.
6. The assistant may not change money outside a confirmed list; new money screens are show-only for it.

## Notes
- Report speed (3.2 MB over the relay): uncompressed median 31.9 s (network limit), compressed 4.0 s.
- Old existing pytest suite does not start on Windows (`/tmp` path in `tests/conftest.py`).
- Server backups: `/home/ubuntu/universapos-before-0.2.0-20261127.tar.gz` (holds the old `DEV` shop),
  `/home/ubuntu/upos-cloud-before-0.3.0.tar.gz`. Do not deploy the current website build over the old server version.
- The earlier project is in the private repository `AWW4B/munshi-archive`.

## Website redesign deployed (2026-12-02)
- New website (header, home with real pictures and a short clip, download, docs, support, sign-in, owner, public form, AI Agent, platform page) is live on https://munshipos.duckdns.org. Desktop and phone were NOT released: 0.8.0 installers are unchanged online.
- Heavy parts are kept on the visitor's device: `/assets` and `/media` are cached for a year, and `public/sw.js` keeps them (never `/api`, `/q`, `/cloud`, `/app`).
- Test builds only: desktop installed on this PC (0.8.0 build of the redesign), APK at `mobile-app/android/app/build/outputs/apk/release/app-release.apk`.
- Not verified: installed desktop app and APK clicked by hand, real phone, Qwen small model download, online summary (no real model calls).
- Server backup before deploy: `~/before-web-redesign.tar.gz` on the VM.

## Website second pass (2026-12-02, after owner feedback)
- One `/signin` (SignInPage): role buttons (Shop owner, Platform team, Server admin) then ID and password. Shop owner = shop ID + private-link key kept in this browser (the web dashboard has no password by design); Platform team posts to `/cloud/v1/platform/login` then opens `/cloud/platform`; Server admin uses the app login to `/admin`.
- Support form posts to `/cloud/v1/support`; messages are lines in `support.jsonl` in the service's StateDirectory (`/var/lib/upos-cloud`, added to `deploy/upos-cloud.service`) because the app cannot create tables. They show as items in the platform page's "needs you". Needs a cloud-install run to take effect.
- Home: voice scene (VoiceDemo, coded animation, not a video), pinned Everywhere scene (computer, phone, web), dark scenes open from an inset card (`data-reveal`), `.rise` fades, light/dark theme toggle (localStorage `upos_site_theme`). Pictures are recaptured at 2x: normal 1500 px and `-big` 2560 px (loaded only when opened). The "web" picture in the pinned scene is the Reports screen in a browser frame, not the real owner dashboard.
- Desktop: sign out asks first; signup lost the optional name; the dead "Already have a shop? Download the app" link is gone on desktop.
- Owner account sync (2026-12-02): `app/accounts.py` pushes the Business Owner's username, shop name and password hash to the online service (`/cloud/v1/accounts/register|login`, stored in dev_settings key `owner:<name>`, no new table); a new computer with no shop signs in by asking the service, then `auth._adopt` creates an empty shop with that owner. Existing owners register at their next sign-in. Staff accounts do not sync (they come back with a backup restore). The first-launch import button and its route were removed; the demo file imports through Settings, Data, Restore package. NOT DEPLOYED: the online service on the server still lacks these routes.
## Assistant fixes after owner testing (2026-12-02)
- Why it felt dumb: free wording is understood by the online model, and `model_command` threw away any product or customer name that was not a literal piece of the request (so Urdu script and spellings never reached `prepare`) and any number said in words. Now a name is kept when it is in the request, is a real record of this shop (`_find`), or the request is Urdu script (the model writes it in English letters); numbers may be said in Urdu/Roman words (`spoken_values`); the prompt carries up to 120 of the shop's own product names (privacy: product names, not customers, go to the model with the question), lists staff/password changes as `guide`, and says "unknown" only for things unrelated to the shop.
- Offline patterns added for Roman Urdu sales (`_COMMANDS`, `_sale_line`), Urdu greetings, Urdu staff words (`user_add`). A sold line with no number is 1.
- `pos-ai` `describe()` drops id columns and leads with the name; the prompt rule says never return ids.
- Voice: phone `#voice` status strip + red pulsing mic; desktop `.ai-state`, Ctrl+K / Ctrl+M / Esc (AppLayout), input focus after each answer.
- Web dashboard: key = PBKDF2(password, username) made on the shop computer (turn-on asks the password) and in the browser at sign-in; no link or QR. `accounts.push` also sends the shop id. Redeploy the online service for it to work live.
- Cleanup: dead CSS removed (global.css -10 KB), stale Roman Urdu entries removed (43), `FEATURE_AUDIT.md` and `TESTING_LOG.md` (2026-11-22, pre-redesign) deleted, test temp paths fixed. UNVERIFIED: the prompt changes with the real model (no real calls made); the 7 old pytest tests fail for reasons that predate this work (Linux paths, schema setup, credit rule); click-through 66/70 (4 steps clash with the bigger demo data, e.g. two suppliers called Metro).

## Tez Khata 1.0.0 (2026-12-02)
- Renamed from Universal POS System; logo in `frontend/src/assets/brand`, `brand/`, app icons made from its T. Only `tezkhata.duckdns.org` is served (`deploy/web-address.sh`); apps older than 1.0 cannot reach the online service. Downloads are `TezKhata-setup.exe` and `TezKhata.apk`. The unfinished hero video is on branch `wip/hero-video` of the other checkout.
