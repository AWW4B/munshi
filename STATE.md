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
- Releases: public repository `AWW4B/universal-pos-downloads` (latest v0.5.0). Website https://universalpos.duckdns.org
- Server: `ssh -i "C:\Users\allai\Documents\ssh-key-2026-11-17.key" ubuntu@137.23.39.255`; services `universapos`
  (website), `upos-cloud` (:8700), `caddy`; scripts and runbook in `deploy/`.

## Priorities
| P | Status |
|---|---|
|1 Agent|Built and released (0.3.0 to 0.5.0); gaps in `NOT_WORKING.md`|
|2 Desktop|Items 1, 3, 4, 5 released (0.2.0). Item 2 remainder committed 2026-11-29, **not released**|
|3 Security|Next: audit, then fix|
|4 Dashboards|Not started|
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

## Next
1. Priority 3. 2. Release when the owner asks. 3. Try the APK on a real phone.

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
- Per-shop isolation against a hostile client; SQL injection safety; interrupted restore.

## Flaws in the tasks, with proposed fixes
1. "Money → Sales", the "Data" tab and "Developer Console" are names from the earlier project. Taken as: Sales
   page; Manage, Backup & data; platform AI log.
2. Public forms cannot be reached from outside once data is local; they need the relay.
3. A Shop PC still seeds a platform account (`admin`) with a password nobody knows. Remove it with the rank work.
4. Existing online shops move to a PC by package download and restore (fresh-PC restore unverified).
5. Anyone can register a shop computer online (rate limited). It gets nothing until approved.
6. The assistant may not change money outside a confirmed list; new money screens are show-only for it.

## Notes
- Report speed (3.2 MB over the relay): uncompressed median 31.9 s (network limit), compressed 4.0 s.
- Old existing pytest suite does not start on Windows (`/tmp` path in `tests/conftest.py`).
- Server backups: `/home/ubuntu/universapos-before-0.2.0-20261127.tar.gz` (holds the old `DEV` shop),
  `/home/ubuntu/upos-cloud-before-0.3.0.tar.gz`. Do not deploy the current website build over the old server version.
- The earlier project is in the private repository `AWW4B/munshi-archive`.
