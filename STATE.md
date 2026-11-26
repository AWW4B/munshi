# STATE — Munshi finishing run

Updated: 2026-11-25. Worktree: `.claude/worktrees/youthful-vaughan-c76e00` (all work uncommitted; no git writes).
Spec: `docs/MUNSHI_PRD.md` (Appendix A, verbatim). Plan before the master prompt: `PLAN_AGENT_OCR.md`.

## Current phase / module
Phase 1 — integrity and security. Phase 0 done (layout sweep finished by coder D; see below). Module 1 (permission matrix) done and live-checked; next module: console privacy (AWW-16) with the /admin merge (AWW-22).

## Done (with evidence)
- **Permission matrix (2026-11-25):** `permissions.py`, `docs/PERMISSIONS.md`; routes, assistant, `/api/me` `can`, screens. Live check on a real shop server as owner and cashier (API statuses and browser clicks); `cloud/tests/test_permissions.py`. Full Python run: 1440 passed with 2 old tests expecting the previous access; both updated and their files re-run green (full suite not re-run after that last change). JS 45/45.
- **Layout sweep, second pass (coder D):** fixed the phone screen overflowing (489px on 375px), the Urdu status pill, Urdu cells jumping sides. Unchecked: Stock correct-count dialog, khata page open, phone records/khata/entry-detail sheets, dialogs at 1440/1920.

- Appendix A saved to `docs/MUNSHI_PRD.md` (722 lines, copied by line range from the prompt file).
- Server route lists per role: `docs/audit/routes-hub.txt` (183), `docs/audit/routes-cloud.txt` (150), generated from the real `create_app`.
- Before the master prompt (2026-11-24), deployed to the live server and checked there:
  - admin portal reads AI tables from the Logs DB (was ORA-00942); verified with read-only queries on live Oracle;
  - nightly memory purge no longer touches `memory_fts` on Oracle; verified by running it on live;
  - live TTS (OpenAI `gpt-4o-mini-tts`, voice coral): one real call, 70 KB mp3 in 1.9 s.
  None of these was clicked through by the owner yet.

## In progress — parked work from the five coders (kept, not reverted)
The workstreams were started from `PLAN_AGENT_OCR.md` before the master prompt. Each is now a module that goes through the module loop (wire check, live check, adversarial check, review) before it can be called done.
| WS | Module | State | Files | Next step |
|---|---|---|---|---|
| A | Paid AI access + AI logs (Developer Console) | coder finished; NOT live-checked by me | accessapi.py, adminapi.py, agentproxy.py (requests endpoint), entitlements.py, telemetry.py, observability.py, hub/reporter.py, hub/run.py, static/admin/views/{ai,metrics,access}.js, static/common/access.js, sql/{core,logs}/004_*.sql | live check in the real portal; Oracle migrations 004 must be applied before deploy |
| B | Voice streaming TTS + server STT | coder finished; UNVERIFIED(no real audio heard, no real OpenAI STT call yet) | speech.py, aiconfig.py, agentspeech.py, api.py (speech_synthesize), common/voice.js | measure per-stage latency with real calls (ledger); live server needs `MUNSHI_STT_PROVIDER=openai` |
| C | Agent acts on screen | coder finished its report, then hit the session limit; NOT live-checked by me | agent_actions.py (new), assistant.py, interpreter.py, prompts/interpreter.txt, api.py (ask, ask_screen, conversation), desktop/screen.js, desktop/snapshot.js, views/ask.js, mobile/talk.js, common/agentrules.js, common/agentphone.js, static/app/agent.css | needs from others: records.js `paintPreview` TDZ fix; `shell.js` hook `import("/app/desktop/snapshot.js").then(m=>m.trackScreens())`; access gate mount; llm `LLMNotApproved` handling in assistant.py |
| D | Data tab → Data setup page; overlap fixes | PARKED cleanly. Data setup page built and clicked through on a local hub (source, connect file, mapping edit, allowed tables, glossary, examples; dark + Urdu viewed). Money→Sales root cause fixed: sticky `tfoot` inside `.table-wrap` (overflow-x) lifted totals 32px over the last row on every totals table; status bar was sticky over list ends; Urdu cells in English tables misaligned. 15 routes swept at 1280×720 and 1920×1080, light/dark, en/ur: 0 issues after fixes. NOT done: dialogs/sheets sweep, phone 375×812/360×640, 1366×768, 1440×900; non-owner view of Data setup. "Your data" block (import, download, backup, delete) stayed in Settings → Shop. | views/settings.js, views/datasetup.js, views/records.js (New-table TDZ fix), desktop.css, pages.css, components.css, tests/test_app_speed_and_cloud_settings.py | finish dialog + phone sweep (Phase 0.4); Urdu strings in strings-ur.D.json to merge |
| E | Khata OCR (Tesseract urd+eng, local) | coder finished; desktop page clicked through on a local hub (upload by script — file picker not driven); phone sheet renders but has no entry button (AWW-17). Benchmark (generated pages, this PC): Naskh+ASCII digits 18/18 cells 1.8 s 70 MB; Urdu digits 8/18; Nastaliq 0/18; blur 0/18. No real handwritten page tested (AWW-28). Bundle +192 MB. Save = Records table only (no udhaar/customer import API). | ocr/, khataapi.py, views/khata.js, mobile/khata.js, khata.css, build-hub.ps1, tauri.conf.json resources, main.rs env, tests | engine choice with real khata photos; import through validated services with duplicate prevention (PRD A18) |
Lead-side changes already made: `llm.py` `LLMNotApproved` (403 ai_not_approved), voice entitlement check in agentspeech.py, `generate_oracle_sql.py` knows core 004, shared wiring (sidebar routes khata/data, css links, route registration, two Urdu labels).

## Next (ordered)
Phase 0 is done except 0.4's remaining sweep (dialogs, phone sizes, 1366/1440), which coder D is running now.
1. (done) permission matrix. Open: role change/deactivate for members; configurable per-user permissions; PRD 3-case UI E2E tests.
2. Phase 1, module 2: **console privacy** (AWW-16) together with merging devportal into /admin (AWW-22).
3. Phase 1, module 3: Core DB holds conversation memory → move it (PRD 4.1).
4. Phase 1, module 4: idempotency on every write + restore from backup (14.4, A21).
5. Phase 1, module 5: dead/unclear items AWW-17, 19, 20, 23, 24, 25, 26.
6. Then the POS core build (AWW-29), module by module.

## Blocked
- (none yet)

## Open findings (to become Linear issues)
- With a POS file connected as the source, `/api/records` returns 501, so the owner's own Records tables disappear (seen by coder D; intent unknown).
- After a restart one local hub could not decrypt its own database (seen by coder D in a test hub; needs reproduction before it is called a bug).
- Lead fixes done: shell.js Data setup icon (`database` glyph doesn't exist → `table`), POS banners go to `#/data`, screen-snapshot hook for "explain my screen" (`snapshot.trackScreens()` at desktop start).

## UNVERIFIED (reason)
- B: streaming TTS audible playback — UNVERIFIED(no audio output in headless checks; needs the owner's ears or a real device).
- B: Android WebView MediaSource playback — UNVERIFIED(no device/emulator run yet).
- B: OpenAI STT with webm/opus from the recorder — UNVERIFIED(no real call made).
- C: real-model behaviour of the new action/explain intents — UNVERIFIED(only scripted fake model so far).
- Live admin portal pages after workstream A — UNVERIFIED(not deployed).

## Wiring matrix counts (WIRING.md; static trace, not clicked)
Wired 344 / Dead 17 / Disconnected 6 / Unclear 9 (desktop 229/2/0/4, mobile 49/12/0/3, web 66/3/6/2).

## Linear
Project "Munshi finishing run (master prompt)" P-AWW-1: https://linear.app/awwab-ahmad/project/munshi-finishing-run-master-prompt-7267614afc02
Open: AWW-16 (console shows customer AI text, Urgent), AWW-17 (phone khata unreachable), AWW-18 (mobile states), AWW-19 (quick-login QR / Log in), AWW-20 (pairing cancel), AWW-21 (Owner Dashboard missing), AWW-22 (devportal not mounted), AWW-23 (settings that do nothing), AWW-24 (Stock change refused), AWW-25 (Records 501 with POS file), AWW-26 (decrypt after restart, needs repro), AWW-27 (Money overlap, fix in place, In Progress), AWW-28 (OCR engine evidence), AWW-29 (POS core missing, Urgent, owner decision).
Closed: none.

## Decisions and why
- 2026-11-25 owner: **build Munshi's own POS** to Appendix A (A7–A14), module by module (AWW-29).
- 2026-11-25 owner: **will send real khata photos** for the OCR engine benchmark → put them in `docs/khata-samples/` (folder created). Tesseract stays the baseline until then (AWW-28).
- 2026-11-25 owner: **merge the developer portal into /admin and delete static/dev** (AWW-22): tabs Overview, Requests (redacted, audited admin reveal), Access approvals, Health.
- Phase 0 outputs: WIRING.md, docs/FEATURE_STATUS.md, docs/ROADMAP.md, DESIGN.md (skeleton).
- OCR engine: Tesseract 5 LSTM (urd+eng) on the Shop PC, Pillow for image work; owner approved the downloads and an optional cloud reading (OpenAI vision) for approved shops. Master prompt asks to benchmark options on real handwritten samples — still to do; Tesseract is the current candidate, not yet chosen with evidence.
- Paid AI: `ask` and `voice` off by default; admin approval = tenant-level allow override.

## Real-API-call ledger (n/15)
- (before this prompt, not counted) 1 OpenAI TTS call on the live server, 2026-11-24.
- 0/15 used under the master prompt.

## Performance numbers
- Live TTS whole-file synthesis: 1.9 s for one sentence (before streaming).

## Known limitations
- Graphify indexes the GitHub repo (AWW4B/munshi), not this uncommitted worktree, so its graph is stale for ~236 changed files; wiring is traced by grep on the worktree.
- Wonder is not connected; Subtext only sees sites that run its snippet (not the local desktop app).
