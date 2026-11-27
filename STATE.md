# Universal POS System: state

Updated 2026-11-26. Branch `claude/universapos-work-7e8afe`. **OpenAI calls used: 25 / 25** (live checks). Ask before any more testing against the real model.
files except `.env`, both Oracle databases) may be reused, overwritten or removed. The new online service
reuses the databases' existing tables (no structure change); Munshi still runs and can now be removed.
Server guide: `docs/ORACLE_SERVER.md` (in the Munshi checkout). No git writes for these tasks.

## Status of this file
Audit by reading code, plus the app click-through done earlier the same day. **P** Present, **Pa** Partial,
**B** Broken, **M** Missing. "P" means the path exists and was not re-tested against the new acceptance cases.

## Priority 1: agent
| # | Item | Status | Note |
|---|---|---|---|
|1|Non-database requests, tool registry|P|`app/agent_tools.py`; replies in `agent_words.py`, screen steps in `agent_screens.py`|
|2|Cover app actions|Pa|Navigation, expense, stock, customer, supplier, payment, product, price, sale (cash/udhaar), purchase, new list, balances, payment history, explaining report figures, data questions. Not covered: editing other records, custom-list records, adding fields. Income and supplier payments do not exist in the app yet|
|3|Operate the real UI|P|After confirming, the app opens the screen, fills the form and presses its buttons (`lib/operator.js`), with a Stop button; success only when the screen accepts it. All ten actions clicked through|
|3a|Assistant on every screen|P|"Speak" and "Ask assistant" buttons on all 18 shop screens (not on the platform console). The panel steps aside while it works. Voice from the panel untested with the real service|
|3b|Explain the current screen|Pa|`agent_page.py`: page purpose, chart (high/low), figure boxes, coloured labels, tables, buttons; only what that role sees; no model. English wording only|
|3c|Several stock changes at once|P|One confirmation, performed one by one on screen; refuses all if any is invalid; reports what finished if it stops part-way|
|4|Confirm writes, clarify, sensitive actions|P|Confirm/cancel, missing values, ambiguous names; sensitive or destructive requests only open the screen; the server refuses them while the assistant drives (`X-Agent-Action`). Low-confidence speech is read back (not triggered in testing)|
|5|Context, cache, no repeat writes, local parsing|P|Pending request, last product and customer per user (5 min); history kept in memory until sign-out; query cache; local parsing. Context is not sent to the model|
|6|Urdu, English, Punjabi, Pashto|Pa|All five detected and answered with fixed wording; a Pashto command verified live. Punjabi and Pashto wording needs a native speaker; Punjabi reply not re-verified after the fix; speech in those languages untested. The action summary inside replies stays English|
|7|Streaming voice, barge-in|Pa|Microphone to command to spoken reply verified with a simulated microphone. Replies are spoken sentence by sentence and stop when the mic is pressed (interrupt untested). Speech recognition and model are not streamed, so the 'first sentence' target is not met|
|8|Gated access states|P|Approved once per business (main shop plus joined shops, one bill with a per-shop split; main shop can switch a shop off). Inside a shop: Owner gives Managers, Managers give Cashiers; removal cascades. Approval and grant are needed for every use, typed commands included; offline uses the last answer. Released 0.3.0 and checked on the live service|
|9|Mobile app|Pa|`mobile-app/` (Android, adapted from the earlier app); phone screen served by the Shop PC (`app/mobile/`). Run on an emulator (Android 17): role summary for owner and cashier, low stock, typed commands with confirm and cancel saved on the PC, microphone permission and recording (refused correctly without AI access), back button. Not run on a real phone; speech to text from the phone unverified; result tables unverified (need AI access)|
|10|QR pairing|Pa|Desktop "Phones" screen (checked in the release app): choose the user, one QR per shop, single use, 3 minutes, dies on close; list and remove. Emulator: typed pairing, wrong check code refused, pairing through the relay, used code refused, removal. Camera opens; **reading a real QR with the camera is unverified**. Revoking from the web is missing (owners have no web account yet)|
|11|Direct/relay connectivity|Pa|Direct on the network, otherwise relay (`/cloud/v1/relay`, live) carrying the phone-to-PC TLS unread, one 64 KB frame buffered. No P2P. Seen on the emulator: reconnecting, computer off, relay fallback, phone offline, relay unavailable, paused, revoked, automatic reconnect|
|12|Report transfer speed|Pa|3.2 MB through the live relay, this PC's slow link, 5 runs: uncompressed median 31.9 s (6.9–62.7; matches a plain copy to the server, 9–61 s, so the network is the limit). Compressed (report-like rows, 296 KB): median 4.0 s. Fixed three causes of cut-off transfers (early close on PC and relay, ping timeouts). The earlier "5 minutes" was not reproduced; no report in this app is that large yet|

## Priority 2: desktop
| # | Item | Status | Note |
|---|---|---|---|
|1|Shop creation in app; remove web registration|P|Website has no sign-up page or links; a non-local server refuses sign-up (`POS_WEB_SIGNUP=1` re-allows). Deployed 2026-11-27|
|2|Fix functions (by area below)|Pa|Done: past sales search, dates, pages, once-only balance payment; checkout loads every product; expense filter, correct, reverse; staff edit, new password, switch off; cashier dashboard no longer asks for refused reports. Rest open (see Features)|
|3|Offline|P|Whole click-through done with the online service unreachable; assistant shows Offline, Phones says Wi-Fi only. Unplugged-network run unverified|
|4|Simpler navigation, Settings only settings|P|Six areas (Home, Sell, Stock, Customers, Money, Manage) with tabs. Demo data and business package moved to Manage, Backup & data|
|5|Installer with local server and database|Pa|23 MB installer on GitHub (`AWW4B/universal-pos-downloads` v0.2.0), linked from the live website; silent install, launch and uninstall checked. Windows 10 1809+ or 11, 64-bit (from component requirements; only run on this Windows 11 PC).|

## Features
| Ref | Feature | Status | Gap |
|---|---|---|---|
|A7.1|Search, barcode|P|All products loaded; 120 tiles drawn at once|
|A7.2|Cart|P||
|A7.3|Discounts, tax|Pa|No line-discount UI (API has it)|
|A7.4|Payments, split|Pa|API splits; UI takes one method|
|A7.5|Hold/resume|M||
|A7.6|Receipts|P|Paper print unverified|
|A7.7|Void, return, exchange|Pa|No exchange. Voiding a part-paid sale clears its udhaar but does not record the money handed back|
|A8.1|Products, categories|Pa|No category screen|
|A8.2|Identifiers, details, images|Pa|No description or image|
|A8.3|Prices, variants|Pa|No variants|
|A8.4|Units, conversions|M|Unit names only, no screen|
|A8.5|Stock changes|P||
|A8.6|Movement history|Pa|Recent list only|
|A8.7|Low stock, valuation|Pa|Cost-price valuation only|
|A9.1|Suppliers|P||
|A9.2|Purchase orders|M||
|A9.3|Receiving, invoices|Pa|Direct stock-in with a reference|
|A9.4|Supplier payments, payables|M|`supplier_ledger` table unused|
|A9.5|Purchase returns|M||
|A10.1|Customer profile, history|P|Ledger window lists the last 100 purchases|
|A10.2|Udhaar, ledger|P|Unpaid balance needs a customer; ledger with running balance; "credit" is never money. Old part-paid sales are carried over at start (entry type `opening`). Earlier sales wrongly saved as paid by "credit" are left as they are|
|A10.3|Payments, limits, discounts|Pa|Customer payments settle oldest sales first, once per key. No credit limit or customer discount|
|A10.4|Customer returns|Pa|A return reduces the udhaar first, then refunds money. No damaged-goods condition|
|A11.1|Payment methods setup|M|Fixed list|
|A11.2/3, A14.3|Shifts, drawer, reconciliation|M|`shifts` table unused|
|A12.1|Expenses|Pa|Filter, correct and reverse. No payment method or attached evidence; not tied to a cash balance|
|A12.2|Other income|M||
|A12.3|Cash flow, balances|M||
|A12.4|Profit and loss|Pa|Return treatment unverified|
|A13.1|Sales reports|Pa||
|A13.2|Product performance|Pa|Revenue order only|
|A13.3|Inventory reports|Pa||
|A13.4/5|Payment report, ledgers|M||
|A13.6|Expense report|P||
|—|Dashboard totals|P|Today and month now include part-paid sales and returns|
|A14.1|Staff accounts|Pa|Create, edit, reset password, switch off. No rank rules|
|A14.2|Audit log|P||
|A14.4|Backup, export, restore|Pa|On a Shop PC the owner can back up, restore and download; daily backup at start. No sales export screen; interrupted restore unverified|
|A15.1/3|Coupons, branches|M|Conditional: not to be built without approval|
|A15.4|WhatsApp|M|Last|
|A17|Setup wizard, tutorials|M||
|A18|Ledger OCR|M|Optional|
|A19|Schema builder|Pa|Graphical builder works; no AI builder|
|A20|Urdu, RTL|M|"language" setting changes nothing|
|A25|Analytics|M||

## Priority 3 and 4
| Item | Status | Note |
|---|---|---|
|Password hashing, hashed session tokens, login throttling|P||
|Roles and ranks|Pa|owner/manager/cashier/superadmin only|
|Per-shop isolation|P|Adversarial check unverified|
|Device revocation|Pa|Phones: from the desktop, immediate|
|Secrets|Pa|AI key plain in database; external DB passwords only encoded; app session token plain file|
|SQL injection safety|Unverified||
|Atomic posting, idempotency|Pa|Checkout, customer payments and assistant actions are once-only. Sales-screen payment, return and purchases send no key|
|Logs without query text|**B**|AI log stores the first 200 characters of each question|
|Core/Logs database split, local business data|Pa|New app keeps data on the PC; online service stores identity in Core and metadata in Logs. The old all-in-one server still runs beside it and holds an owner-created shop `DEV`|
|Desktop dashboards by role|Pa||
|Web, mobile dashboards|Pa|Phone shows a first role summary; no connection to web|

## Flaws in the tasks, with proposed fixes
1. (Done) Local server first, then the online service (`cloud/`, https://universalpos.duckdns.org/cloud/).
2. "Money → Sales", the "Data" tab and "Developer Console" do not exist here (they match Munshi). Assumed
   mapping: Sales page; Settings "Getting started / Business package"; Platform Console "AI Activity".
3. (Done) The model no longer words or computes figures: results are formatted by code, one model call per question.
   It still names which columns are money; code overrides counts. Result headings come from the model.
4. Public forms cannot be reached from outside once data is local; they need the relay.
5. A Shop PC still seeds a platform account (`admin`) with a random password nobody knows. Remove it with the
   role and rank work (Priority 3).
6. Existing online shops move to a PC by package download and restore (restore path on a fresh PC unverified).
7. Anyone can register a shop computer online (rate limited). It gets nothing until approved.

Cashier dashboard no longer shows profit boxes (they showed zero). P4's cashier dashboard is otherwise not built.

## Unverified
The Android app on a real phone (QR scan, same Wi-Fi, mobile data, speech);
Windows firewall prompt for phone access; platform sign-in on the live server (no account exists yet; tested locally); microphone recording; Core 2 Duo / 2 GB
performance (measured here: server 49 MB, app with web view 368 MB; online service 50 MB); minimum Windows version;
the installer on another PC; unplugged-network run; Pashto/Punjabi speech; the hidden row in "Money → Sales";
printing on paper.

## Done / next / blocked
- Done: audit; Windows server; bundled local server and installer; in-app shop creation; owner backups; local
  agent commands; online service with agent access, model proxy, metadata logs and resend after an outage.
- 2026-11-27, v0.4.0: replies written in English, spoken in Urdu. The OpenAI project does not allow
  `gpt-realtime-2.1-mini` or `gpt-transcribe`, so the service falls back to translate (`gpt-4o-mini`) +
  `gpt-4o-mini-tts`, and `gpt-4o-mini-transcribe` with an Urdu-script rewrite. It switches by itself once the new
  models are allowed (untested against the real new models). **Deadlines:** `gpt-4o-mini-tts` stops 2027-01-06,
  `gpt-4o-mini` 2027-01-14, `gpt-4o-mini-transcribe` 2027-02-26 (the assistant's text model needs replacing too).
  Unverified: speaking into a microphone with the new setup, spoken Urdu commands containing number words, English
  speech with Urdu as the language, and how natural the Urdu sounds.
- 2026-11-27, v0.5.0: the assistant answers about the app only from `universapos/app/app_map.py` (screens, controls,
  jobs, what is sensitive): how/where questions show the way on screen, sensitive jobs are shown and never done, the
  model only chooses a map entry, and unknown requests name real things to ask. `app.check_map` blocks a build when
  the map is stale. Per-user voice choice: listening free (Whisper large-v3-turbo on the PC, 537 MB download on
  request, 6 GB memory) / paid good / paid best; speaking paid good / paid best / off. No free speaking: the only
  Urdu voice found needs a GPL engine and the owner chose to leave it out.
  Unverified: the download from GitHub inside the app, a real microphone, free listening on another PC, spoken Urdu
  numbers in commands (they arrive as words, so the amount is asked or refused), guides in Urdu (replies are
  English), the phone screen with free listening.
- Done since: confirmed agent actions, missing-value and ambiguity questions, deterministic answers.
- Done: Shop PC pairing and phone listener, relay (deployed), Android app build, desktop Phones screen.
- Done since: Android app run on the emulator; desktop installer rebuilt with phones.
- Done since: commit 681cc49 and the Priority 2 first batch pushed to `abdul/universapos`.
- Next: Priority 2 item 2 remainder: supplier payments and payables, purchase orders and returns, split payment,
  line discount, hold/resume, categories screen, credit limit, other income, cash drawer and shifts, payment
  report. Then try the APK on a real phone. Within P1: streamed speech.
- Dates (fixed): a Shop PC now stores and shows its own local time. An older database is converted
  once at start, after a `before-local-time` backup; restored old backups are converted too. Undo:
  `python -m app.localtime utc`. Sessions stay UTC. Checked in the app with a UTC+5 clock. Changing the computer's
  time zone later does not move existing records. The shared online server still uses UTC.
- Existing pytest suite does not start on Windows (`/tmp/opencode` path in `tests/conftest.py`).
- Released 2026-11-27: v0.2.0 (installer and Android APK) in the public downloads repository. The APK is a
  non-debuggable build signed with this PC's development key (`~/.android/debug.keystore`): an update signed with
  another key needs an uninstall first. Create a real signing key before any wider release.
- Repository: `main` plus one branch per module (`tools/modules.py`, `CLAUDE.md`). Munshi moved to the private
  repository `AWW4B/munshi-archive`.
- Server: the old all-online version was replaced by the website build. Backup on the VM:
  `/home/ubuntu/universapos-before-0.2.0-20261127.tar.gz` (contains the `DEV` shop and settings).
- Website marketing text still describes the old online product (multi-shop, platform console, self-service).
- 2026-11-27, v0.3.0: business-level access and rank grants, deployed to `upos-cloud` and the downloads repository
  (server backup `/home/ubuntu/upos-cloud-before-0.3.0.tar.gz`). Not done: the business owner cannot choose another
  shop's managers from the main shop (that shop's owner sign-in does it); a joined shop cannot leave on its own.
- Do not deploy the current website build to the old server: it has not been updated for this design.
