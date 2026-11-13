# Frontend audit (Phase 1, read-only)

Scope: everything under `cloud/munshi_cloud/static/` as it stood at commit `89c8281`, so before any Phase 2 change:
- the shop app: phone "talk" screen and desktop console;
- the staff console;
- the shared `common/` layer.

How it was done:
- I read every module and traced each user journey against the backend routes in `cloud/munshi_cloud/api.py`.
- The browser runs from the previous session were cross-checked.
- No frontend file was modified. Section E lists the integration changes the implementer is authorised to make, mapped to task IDs in `04_TASKS.md`.

Classification used below:
- **Defect:** wrong behaviour now, or certain to break once the backend exists.
- **Contract gap:** the frontend and backend disagree on a shape or role.
- **Architectural concern:** works, but carries risk.
- **Optional improvement.**

The severity column applies to all four.

Severity scale:
- **Critical**: data loss or security breach.
- **High**: a feature looks finished but does not work, or there is a significant risk.
- **Medium**: wrong behaviour in some cases.
- **Low**: polish.

## A. Findings

| # | Location | Issue | Why it matters | Sev. | Recommended correction | Depends on |
|---|---|---|---|---|---|---|
| F1 | `common/data.js` `mutate()` | Every write to an endpoint that answers 404/405/501 "succeeds" with sample data. The only signal is a "Preview only" toast. | An owner can believe a credit limit, stock count, entry or reminder was saved. `CONFIG.allowSample` is `true` in the shipped file. | **High** | Build the endpoints (done in Phase 2) and set `CONFIG.allowSample = false` for production. | Backend endpoints |
| F2 | `common/data.js` `today()`, `stock()`, `reports()` | Each screen load fires 3–5 `/api/ask` catalogue questions. | Each successful one counts against the tenant's monthly question quota (`queries_this_month` counts `status='ok'`) and the 30-per-minute rate limit. Opening Today → Stock → Reports can use about 10 of the owner's questions. | **High** | Dedicated read endpoints that do not count as questions (`/api/customers`, `/api/stock`, `/api/reports`, `/api/today`). | Backend endpoints |
| F3 | `common/data.js` `importPreview()` / `scanBill()` | Only `{name, size}` is posted, never the file itself. | Import and bill scanning can never work, even once the endpoints exist. The server also caps bodies at 64 KB (`client_max_size`). | **High** | Add a multipart upload to `api.js`, send the file, and raise the server body limit on upload routes only. | Upload endpoints |
| F4 | `common/data.js` `ask()` | When the server returns a plain message for a sentence containing "udhaar/diye/…" plus a digit, the client invents a draft through `/api/entries/draft`. Until that exists, it shows a sample draft. | Transaction detection belongs on the server, which has the language model. The client regex misfires on questions such as "kitna udhaar diya 2 din pehle?". | **High** | The server classifies intent and returns `kind: "draft"` itself. The client keeps the fallback only for older servers. | AI pipeline |
| F5 | Server `answers.summarise()` shown by `talk.js` / `ask.js` | Answers are always English sentences ("total sales: Rs 12,345"), even when the UI is Urdu and the question was Urdu. | The product's primary users speak Urdu. Text-to-speech then reads English in an Urdu voice. | **High** | Compose answers in the user's language on the server, keeping figures inserted by code. | Multilingual pipeline |
| F6 | `common/voice.js` | Uses the browser's Web Speech API only. Urdu recognition works only in Chrome. Urdu voices are rarely installed, so `speak()` silently uses an English voice for Urdu text. | Voice is the main input on phones. It fails silently on Firefox and much of iOS, and sounds wrong elsewhere. | **High** | Server speech-to-text and text-to-speech behind a provider abstraction, with the browser speech as fallback. | Speech providers |
| F7 | `common/voice.js` | Recognition confidence (`results[i][0].confidence`) is thrown away. | A low-confidence transcript cannot be asked back to the user, which human-in-the-loop requires. | Medium | Pass the confidence to the server with the question. | Confidence policy |
| F8 | `app/desktop/views/reports.js` → `data.reports("last")` | For "Last month" it calls `askRows(null)`, which posts the question `"None"` to `/api/ask`. | This spends an LLM call (or returns help text) on every visit to Last month. | Medium | Skip the call when there is no previous period. | — |
| F9 | `app/mobile/talk.js` `pickPhoto()` | The scanned-bill card uses the draft id `"scan"`, so "Yes" posts `/api/entries/scan/confirm`. | Confirm cannot succeed once the endpoint is real. | Medium | `/api/scan` returns a real draft id. | Scan endpoint |
| F10 | `common/data.js` `mapCustomers()` | In bridge mode a customer's id is their display name. | Names are not unique (two "Ahmed"s), so the ledger, credit limit and reminders could hit the wrong person. | Medium | A stable customer id from the server. Until the agent exposes POS ids, use a name-plus-phone hash. | Customer endpoint |
| F11 | `app/main.js` | The shop token is stored in `localStorage`. | Any XSS could read it. The CSP (`default-src 'self'`, no inline script) makes that unlikely; the staff console already uses `sessionStorage`. | Medium | Move to an `HttpOnly` `SameSite=Strict` cookie plus a CSRF header, or keep `localStorage` but shorten the session lifetime. | Auth change (out of scope here) |
| F12 | `common/lib.js` (top) | Patches `Element.prototype.replaceChildren` and `append` globally. | It changes built-in behaviour for any code on the page, including future third-party code. | Medium (architecture) | Make `mount()`/`append()` the only path and remove the patch. | — |
| F13 | Desktop credit-limit flow (`askPin`) | The PIN is collected in the client, but no server verifies it. | Until the endpoint exists the "PIN-protected" action is protected by nothing. | Medium | Verify the owner PIN on the server, hashed and rate-limited. | PIN endpoint |
| F14 | `admin/data.js` | Overview extras, Messaging, AI quality and Billing are sample data tagged Preview. | Staff could read invented quality or cost figures as real. | Medium | Build `/api/admin/{overview,messaging,quality,billing}`. | Telemetry |
| F15 | CSP in `app.py` | Has no `media-src`. | Audio returned by server text-to-speech (blob URLs) would be blocked. | Medium | Add `media-src 'self' blob:`. | Speech |
| F16 | `common/i18n.js`, `talk.js` language switch | The UI offers English and Urdu only. | The new requirement adds Punjabi and Pashto. The UI chrome can stay en/ur, but answers must follow the speaker's language. | Medium | Answers follow the detected language. Add a language preference with en/ur/pa/ps in settings. | Multilingual pipeline |
| F17 | `common/data.js` `history()` | Hides any question whose text equals a "system" question, such as "Low stock". | If the owner types "Low stock", it never shows in Recent. | Low | Mark system questions with a flag (`source: "screen"`) instead of matching text. | Read endpoints remove the need |
| F18 | `app/main.js` | When the viewport crosses 719 px the whole app restarts. | Rotating a tablet loses the conversation on screen. | Low | Keep the thread in session memory (the server-side thread now does this). | Threads |
| F19 | `app/mobile/talk.js` `submit()` | Taps on ideas while a question is in flight are silently dropped (`state.busy`). | The user gets no feedback. | Low | Disable the idea buttons while busy. | — |
| F20 | `common/data.js` CONTRACT comment | `/api/setup` is used but not listed in the contract. | The documentation is out of step. | Low | Add it. | — |
| F21 | Staff console `admin/main.js` | When a session expires the login form shows no reason. | Confusing. | Low | Pass a notice ("Your session ended"). | — |
| F22 | `app/sw.js` | The shell cache name is fixed (`munshi-shell-v3`). It is network-first, so this is only a problem offline after a deploy. | An offline device may mix old and new modules. | Low | Bump the cache name on each release (build step or release checklist). | — |

### Checked and found sound: keep unchanged

These must not be rewritten. Any alternative would be preference, not improvement:
- the design system;
- the tiered data layer;
- hash routing;
- the dialog, menu and toast primitives;
- the Urdu i18n approach;
- the phone/desktop split.

Specific checks that passed:
- **Text insertion:** all through `textContent`. The only `innerHTML` is for authored SVG constants in `lib.js`.
- **CSP:** strict, with no inline scripts or styles.
- **Sessions:** 401 handling clears the token everywhere.
- **Write buttons:** hidden for viewer roles (`ctx.canWrite`).
- **Dialogs:** focus-trapped and closable with Escape.
- **Motion:** reduced-motion fallbacks exist.
- **Contrast:** WCAG AA tokens are tested in `tests/test_frontend_assets.py`.
- **Loading states:** loading, empty and error states exist on every desktop view (`loadInto`).
- **Breakpoints:** desktop and tablet use the console layout at 720 px and above; phones use the talk screen.

## B. Functional flow trace (before Phase 2)

| Journey | State |
|---|---|
| Log in, then Today | Works. Its figures come from catalogue questions (F2). Approvals and setup are sample data. |
| Ask a question (text) | Works end to end for catalogue questions. LLM questions need `ANTHROPIC_API_KEY`. Answers are in English only (F5). |
| Ask by voice (phone) | Chrome only. No confidence. The answer is read in the wrong voice for Urdu (F6, F7). |
| Record a sale, payment or expense by voice | **Not functional:** sample draft only (F4). |
| Customers, then the ledger drawer | The list is live (bridge). **The ledger is sample data.** |
| Set a credit limit with PIN | **Not functional:** preview only (F1, F13). |
| Send a WhatsApp reminder | **Not functional:** preview only. No messaging backend existed. |
| Money: entries and approvals | **Sample data.** |
| Stock: low and expiring | Live through the catalogue (F2). "All products" and batches are sample data. Correcting a count is preview only. |
| Reports | Sales and best sellers are live. Daily bars, slow movers and insights are sample data. "Explain" is canned. |
| Import a file, scan a bill | **Not functional** (F3, F9). |
| Settings: profile, team, invite, plan, connections, export, delete | **Sample data or preview.** |
| Staff console: tenants, shops, users, agents, usage, audit | Live. Overview extras, messaging, quality and billing are sample data (F14). |

## C. Architectural improvements (separate from bugs)

1. **Make it production-safe:**
   - Ship with `CONFIG.allowSample = false`.
   - Keep sample data available only behind the explicit "View sample data" switch, which already exists.
2. **Data access:**
   - Replace the catalogue bridge with purpose-built read endpoints.
   - Keep `/api/ask` for questions the owner actually asks, so quota means "questions asked".
3. **Server-held thread:**
   - Keep a server-side conversation thread so a reload, rotation or device switch continues the conversation.
   - The memory architecture in Phase 5 needs this anyway.
4. **Upload helper:** one `api.upload(path, file)` helper with progress and a size check before upload.
5. **Remove the prototype patch** (F12) once `mount()` is used consistently.
6. **Response envelopes:** a typed envelope for all `/api/ask` responses (`kind: result | message | draft | confirm`). The phone and desktop then render from the same switch.

## D. Further findings, from tracing the write flows against the backend contract

| # | Location | Issue | Why it matters | Sev. | Recommended correction | Task |
|---|---|---|---|---|---|---|
| F23 | `app/desktop/views/settings.js` `setPin()` | Sends `saveSettings({ pinSet: true })`. **The PIN digits are never sent.** | No server can ever verify the PIN that `askPin()` later collects, so every PIN-protected action is unprotectable. | **High** | Add `data.setPin(pin, currentPin)` → `POST /api/pin`. The view calls it instead of `saveSettings`. | FE-03 |
| F24 | `app/desktop/views/settings.js` invite dialog, Team table | Offers the role **"Salesman"**. The backend has only `owner`, `accountant`, `viewer` (`api.py TENANT_ROLES`, `users.role` CHECK). | The approval workflow ("a salesman's entry above the limit waits for the owner") has no backend role to attach to. | **High** (contract gap) | Add a `salesman` role in the backend (BE-02 migration). Map UI labels to role ids on the server: Salesman→`salesman`, Accountant→`accountant`, Read-only→`viewer`. | BE-02, BE-08 |
| F25 | `app/desktop/views/customers.js` reminder dialog | Sends `send_at` as the literal string `"tomorrow 10:00"`, or `null`. | Not a machine-readable time. | Medium | The server accepts `null` (now), an ISO-8601 string, or `"tomorrow HH:MM"` (shop timezone). No UI change needed. | BE-07 |
| F26 | `app/desktop/views/import.js` `finish()` | Scan path calls `confirmDraft("scan")`. The import summary expects `found: {customers, products, sales}`, `mapping[{source,target,sample,confidence}]`, `issues[{id,kind,text,count}]`. | The scan confirm targets an id that cannot exist. The import shapes are a contract the backend must match exactly. | Medium | `/api/scan` returns `{draft_id, page, rows}`, and the view confirms `draft_id`. `/api/import/preview` returns exactly the shapes above. | FE-04, BE-10 |
| F27 | `app/desktop/shell.js:17` | `canWrite = owner \|\| accountant`, so a salesman, once added, could not record entries. | Blocks the salesman flow. | Medium | `canWrite` includes `salesman`. Approvals and settings stay owner-only. | FE-03 |
| F28 | `app/desktop/views/settings.js` Voice block | The "Language you speak" options are ur-PK / en-IN / pa-PK "(soon)". Pashto is missing. | The new requirement covers four languages. | Low | Add Pashto (`ps-AF`) and enable Punjabi once the speech routing in AI-07 lands. | FE-05 |

## E. Recommended frontend integration changes (to be made by the implementer, not made here)

These are the **only** frontend edits the blueprint authorises. Each is wiring between existing UI and new endpoints. None changes layout, styling, copy tone or navigation. Everything else in the frontend stays as it is.

| Task | Files | Change | Fixes |
|---|---|---|---|
| FE-01 | `common/api.js` | Add `upload(path, file, fields)`: multipart, same auth/401 handling, size check before upload. | F3 |
| FE-02 | `common/data.js` | <ul><li>Read endpoints are tried first (they already are: once they answer 200 the bridge is skipped, so most of F2 resolves itself).</li><li>`today()`, `stock()` and `reports()` call `/api/today`, `/api/stock`, `/api/reports` *before* `askRows`.</li><li>Skip `askRows(null)` (F8).</li><li>`importPreview` / `scanBill` use `api.upload` (F3).</li><li>Drop the client-side draft guess in `ask()` when the server returns `kind` itself (F4).</li><li>Add `setPin`, `memory*`, `feedback`, `confirmAsk` methods.</li><li>Update the CONTRACT comment (F20).</li></ul> | F2, F3, F4, F8, F20 |
| FE-03 | `views/settings.js`, `shell.js` | `setPin` → `data.setPin`. Role values per F24. `canWrite` per F27. | F23, F24, F27 |
| FE-04 | `views/import.js`, `mobile/talk.js` | Confirm the scan draft by the `draft_id` the server returns. | F9, F26 |
| FE-05 | `mobile/talk.js`, `desktop/views/ask.js` | Render `kind: "confirm"` with the existing draft-card styles: show `answer` plus two buttons, "Yes" (`confirmAsk(token, true)`) and "Change" (opens typing prefilled with `heard`). Add the Pashto voice option (F28). | AI-05 HITL |
| FE-06 | `common/voice.js` | Optional server speech: `recordAndTranscribe()` via `MediaRecorder` (webm/opus), posting to `/api/ask/voice`. `speakServer(text, lang)` plays `/api/speech/synthesize` audio. Both are used only when `GET /api/speech` reports the provider available. The browser Web Speech API remains the fallback. Pass browser recognition confidence when present (F7). | F6, F7 |
| FE-07 | `app.py` CSP (backend file) | `media-src 'self' blob:`. | F15 |
| FE-08 | `common/data.js` | Production switch: `CONFIG.allowSample` is read from `/api/me` (`sample_data_allowed`), so the shipped build cannot silently simulate writes. | F1 |
| FE-09 | `common/samples.js` / `strings-ur.js` | Urdu strings for any new UI text (the confirm card, the Pashto option). `tests/test_frontend_assets.py` enforces coverage. | — |

**Left as documented, needing your decision rather than automatic change:**
- **F11 (token storage):** a cookie migration touches auth and CSRF.
- **F12 (prototype patch):** a cross-cutting refactor with no functional gain today.
- **F17, F18, F19, F21, F22:** low-severity polish.

## F. Outcome (13 Nov 2026): what was actually changed in the frontend

The authorised integration edits (section E) were made, plus the defects below that only became visible once real endpoints existed.
No layout, styling, navigation or copy tone was changed; 6 new interface strings were added with Urdu translations
(`tests/test_frontend_assets.py` enforces coverage). Everything below was checked with `node --check` on every module and,
where marked, in the built-in browser against the real server.

### New findings, all fixed

| # | Where | Defect | Fix |
|---|---|---|---|
| F29 | `common/api.js` `isUnavailable` | Treated **every** 404 as "endpoint not built yet" and switched to simulated data. With real endpoints, a legitimate 404 ("customer not found", "nothing to import") would mark the whole endpoint gone and fake every later write. | Only the router's plain-text 404/405 and the server's 501 mean unavailable; a JSON 404 is a real answer. |
| F30 | `app/desktop/ui.js` `actionButton` | `try/finally` with no `catch`: any failed write (wrong PIN, reminder limit, 413, 422) vanished as an unhandled rejection. **Browser-verified.** | Failures are shown (the server's own sentence for specific reasons) and the dialog stays open. The two draft-confirm buttons got the same handling. |
| F31 | `customers.js`, `admin/views/agents.js` | "Statement" and "Roll out an update" headings hard-coded `preview: true`, so live data wore a "Preview" tag. **Browser-verified.** | The tag follows the data. |
| F32 | `settings.js` | After saving a PIN the row still read "No PIN yet". **Browser-verified.** | The screen re-renders after a successful save. |
| F33 | `admin/views/usage.js` | Costs in US dollars would have been labelled rupees and compared with rupee prices. | The server reports `currency`; dollars are shown as dollars and not compared. |
| F34 | `data.js` `mutateUpload` | A feature that is not configured (scan needs an AI model) showed a generic "not available yet". | The server's own reason is shown. |

### Status of the authorised tasks

| Task | State |
|---|---|
| FE-01 `api.upload`, `api.blob` | Done (`api.js`) |
| FE-02 data layer: live endpoints first, F8 "None" question removed, uploads, contract comment | Done (`data.js`) |
| FE-03 PIN really sent, current-PIN field, `canWrite` includes salesman | Done (`settings.js`, `data.js`, `shell.js`). "Set a limit" is now owner-only on screen, matching the server (it needs the owner's PIN); before, accountants were shown a button the server refused. |
| FE-04 scan confirms the real batch | Done (`import.js`, `talk.js`) |
| FE-05 confirmation card on phone and desktop; Pashto in the voice list | Confirmation card done (`talk.js`, `ask.js`). **Pashto voice option not added** to the Settings language select (decision pending, D3/D5). |
| FE-06 server speech with browser fallback; confidence passed on | Done (`voice.js`, `talk.js`, `ask.js`). **Not exercised in a real browser** (microphone and playback). |
| FE-07 CSP `media-src` | Done (server side) |
| FE-08 sample data only when the server allows it | Done (`main.js` reads `/api/me`) |
| FE-09 Urdu strings | Done (6 strings) |
| FE-10 (new) invitation code shown when WhatsApp cannot send it; export downloads | Done (`settings.js`, `data.js`) |

### Still open, by design
F11 (token storage), F12 (prototype patch), F17 to F19, F21, F22.
