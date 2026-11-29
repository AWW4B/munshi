# Universal POS System: state

Updated 2026-11-29. Branch `main`. **OpenAI calls used: 25 / 25.** Ask before any more calls to the real model.
Source of truth for the work: `TASKS.md` (never edit). Not working: `NOT_WORKING.md`.

## Start here (read this, not the whole project)
- Rules in force beyond `TASKS.md`: commit or push only when the owner asks; use Ponytail; keep this file short.
- Server `universapos/app/`: routes in `routers/`, rules in `services/`, schema and migrations `db.py` (latest 10),
  sign-in and sessions `security.py`, gates `routers/deps.py`, assistant `agent_*.py` + `app_map.py`, phones
  `phones.py`, request guards `main.py`. Screens `universapos/frontend/src/` (`pages/`, `api/endpoints.js`,
  `app/router.desktop.jsx`, menu in `components/layout/AppLayout.jsx`). Online service `cloud/service.py`.
- Run from `universapos/`: `.venv/Scripts/python shop_server.py` (`POS_DATA_DIR`, `POS_PORT`, `POS_LOCAL=1`);
  `.venv/Scripts/python -m app.check_map`; `-m app.agent_tools`; `cd frontend && npm run build:desktop`.
- Installer: `bash universapos/build-server.sh`, then `cd desktop-app && npx tauri build` (stop the running app first).
  New version: raise it in `desktop-app/src-tauri/tauri.conf.json` and `app_map.APP_VERSION`.
- Modules: commit on `main`, then `python tools/modules.py sync`; never `git merge` a module branch.
- Releases: public repository `AWW4B/universal-pos-downloads` (latest v0.6.0). Website https://universalpos.duckdns.org
- Server: `ssh -i "C:\Users\allai\Documents\ssh-key-2026-11-17.key" ubuntu@137.23.39.255`; services `universapos`
  (website), `upos-cloud` (:8700), `caddy`; scripts and runbook in `deploy/`.

## Priorities
| P | Status |
|---|---|
|1 Agent|Built and released (0.3.0 to 0.5.0); gaps in `NOT_WORKING.md`|
|2 Desktop|Items 1, 3, 4, 5 released (0.2.0). Item 2 remainder committed 2026-11-29, released in 0.6.0|
|3 Security|Audited and fixed 2026-11-29, released and deployed in 0.6.0; rest in `NOT_WORKING.md`|
|4 Dashboards|Desktop, phone and platform done 2026-11-29, released and deployed in 0.6.0; owner web dashboards not started|
|5 Analytics, schema, wizard|Not started|
|6 Ledger OCR (optional), 7 WhatsApp|Not started|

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

## Decision needed: owner web dashboards
The tasks want live shop figures on the web, but A5 wants the relay unable to read them, while the page that
would decrypt them is served by that same server. Proposed: owner account made on the website and linked with a
one-time code from the Shop PC; browser and PC encrypt end to end (P-256 + AES-GCM), the server only forwards and
stores account name, password hash and link. Limit to state plainly: it protects stored and logged data, not against
a server that serves altered pages. Accounts go in the existing `dev_settings` table (no structure change).

## Next (paused 2026-11-29 at the owner's weekly usage limit; resume on "continue")
1. Priority 5, not started: A25 analytics, A17 setup wizard and tutorials, A19 schema builder.
2. Owner web dashboards after the decision above. 3. Try the APK on a real phone.

Released 2026-11-29: 0.6.0 pushed, website and `cloud/` deployed (server backup `~/before-0.6.0.tar.gz`, service
files), installer and APK in the downloads repository. Checked live: health, site, platform page, new route refuses
without sign-in. Packaged server started and signed up a shop; **installer and 0.6.0 APK not installed or run**.
APK build needs `ANDROID_HOME="X:/IDES/Andriod temp"` and `JAVA_HOME="C:/Users/allai/.jdks/jbr-21.0.11"`.

## Blocked / deadlines
- `gpt-4o-mini-tts` stops 2027-01-06, `gpt-4o-mini` 2027-01-14, `gpt-4o-mini-transcribe` 2027-02-26. The OpenAI
  project does not allow the newer speech models; the service switches by itself once it does (untested).
- The release APK is signed with this PC's development key; create a real signing key before a wider release.

## UNVERIFIED (reason: not available here, or no calls left)
- Android on a real phone: QR scan with the camera, same Wi-Fi, mobile data, speech; result tables on the phone.
- Windows firewall prompt; installer on another PC; minimum Windows version (1809+ is from component requirements).
- Installed desktop app and installer with the 2026-11-29 changes; migration 10 on a real shop's database.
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
3. "Only below your own rank" leaves no one able to manage the shop's single Owner; a forgotten Owner password
   has no recovery in the app. Proposed: a recovery code printed at shop creation.
4. Existing online shops move to a PC by package download and restore (fresh-PC restore unverified).
5. Anyone can register a shop computer online (rate limited). It gets nothing until approved.
6. The assistant may not change money outside a confirmed list; new money screens are show-only for it.

## Notes
- Report speed (3.2 MB over the relay): uncompressed median 31.9 s (network limit), compressed 4.0 s.
- Old existing pytest suite does not start on Windows (`/tmp` path in `tests/conftest.py`).
- Server backups: `/home/ubuntu/universapos-before-0.2.0-20261127.tar.gz` (holds the old `DEV` shop),
  `/home/ubuntu/upos-cloud-before-0.3.0.tar.gz`. Do not deploy the current website build over the old server version.
- The earlier project is in the private repository `AWW4B/munshi-archive`.
