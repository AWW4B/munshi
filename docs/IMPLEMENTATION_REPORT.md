# Implementation report: from a frontend-complete state to an integrated system

Written 13 Nov 2026 against `main` at `89c8281`, with all work uncommitted in the working tree (per your standing rule).
Companion documents: the plan in `docs/blueprint/` (decisions D1–D6 and external setup in `06_EXTERNAL_SETUP.md`) and the frontend
critique in `docs/blueprint/01_FRONTEND_CRITIQUE.md`.

## 1. Headline

| | |
|---|---|
| Tests | **549 passed, 7 skipped** (baseline was 106 passed, 4 skipped). The 7 skips are the live-provider tests in `tests/test_live_llm.py`; they run only with `OPENAI_API_KEY` and say so when skipped. |
| Offline evaluation | **72 of 72** deterministic cases pass; 45 cases that need a model are reported as skipped, not passed. |
| Measured latency (in process) | Memory retrieval p95 **5.4 ms** (200 memories, 30-message thread; target was under 15 ms). Whole pipeline overhead for a catalogue question p95 **2.9 ms**. |
| Real model, speech, WhatsApp | **Not exercised.** No credentials exist in this environment. Everything that talks to them is tested against scripted fakes of their documented request shapes. |
| Frontend | Edited only where the critique authorised, plus the defects listed in section 5. Design and layout untouched. |
| Developer portal | **Not built yet.** It must be cut from a commit that contains this work, so it waits for you to commit (section 7). |

## 2. Status by area

Legend: **Done** = implemented, tested, and where marked, also verified in the browser against the real server and the real NexoPOS database.
**Awaiting credentials** = fully built and tested against fakes, never run against the real provider.

| Area | Status | Notes |
|---|---|---|
| Schema migrations, `salesman` role | Done | Applied to a copy of your real `.dev/cloud.sqlite`: every row kept, no dangling foreign keys. |
| Central AI configuration, `check-config` | Done | `aiconfig.py`; `python -m munshi_cloud check-config`. Keys are read from the environment at call time and never stored or printed. |
| Provider-independent LLM client | Awaiting credentials | OpenAI and Anthropic adapters, streaming, TTFT and token capture, retries, per-model capability table (so `gpt-6-luna` is a setting change). |
| Native multilingual understanding (ur, en, pa, ps) | Awaiting credentials | Language detection works offline (100% on 49 tuning and 21 held-out sentences, **written by me, not reviewed by native speakers**). Understanding and replies need the model. |
| Confidence gate and "did you mean…?" | Done (gate); awaiting credentials (model signals) | Measured STT confidence, a token-probability proxy for interpretation, and self-reports are kept apart and labelled. Verified offline end to end, including Yes (no re-interpretation) and Change (feeds the feedback loop). |
| Memory (all six layers, supervisor, feedback, human in the loop) | Done (storage, retrieval, rules); awaiting credentials (the supervisor's model call) | 59 tests. Retrieval uses SQLite FTS5 and makes no model call. |
| Compaction engine | Done (logic, guard, fallback); awaiting credentials (the model call) | Triggers at min(60% of window, 8,000 tokens). Failure recovery and the model-free fallback tested. |
| Speech to text and text to speech | Awaiting credentials | xAI (`grok-voice-transcribe-2.0`, `/v1/tts`) and Azure adapters with per-language routing; browser speech remains the fallback. See section 6 for what xAI does and does not cover. |
| Shop API: settings, PIN, entries, approvals, undo, credit limits, stock corrections | Done, browser-verified | Cloud-held journal; the POS is untouched (decision D4). |
| Live reads: today, customers, ledger, stock, reports, money lists | Done, browser-verified, and tested against the real NexoPOS database through a real agent | They no longer spend the owner's question quota. |
| Reminders, WhatsApp provider, webhooks, jobs | Awaiting credentials | Signed webhooks, opt-out, weekly cap, quiet hours, scheduling. Without WhatsApp, reminders queue as "Waiting for WhatsApp setup" (and expire after 48 h). |
| Team, invitations, join | Done, browser-verified | Without WhatsApp the owner is shown the one-time code to hand over. |
| Activity, plan, connections, export, delete | Done | Delete needs the PIN and removes the cloud copy only. |
| Staff console panels (overview, messaging, quality, billing, rollout) | Done | Real data replaces the samples. |
| CSV import, bill/khata scan | Done (CSV); awaiting credentials (scan needs a model that accepts images, unverified) | Excel files get "Save as CSV" guidance. |
| Telemetry (per request and per call, redaction, retention) | Done | Feeds the staff panels now and the developer portal later. |
| Evaluation harness, benchmark | Done | `python -m munshi_cloud eval` and `bench`. |
| Developer monitoring portal | **Not built** | Waits for your commit. |
| POS write-back (entries, stock into NexoPOS) | **Blocked by decision D4** | The agent is read-only by design. |
| Voice-recording retention | Not implemented | Audio is never stored, so the "keep recordings" setting has no effect. |
| Cookie-based sessions (finding F11), multi-instance deployment | Not implemented | Documented in the blueprint as out of scope. |

## 3. What was verified in a real browser against the real server

The cloud server and the shop agent ran against a copy of your migrated dev database and the real NexoPOS data.
- Today: one `/api/today` call, live figures, no `/api/ask` spend.
- Customers and the ledger drawer: the running balance ends at exactly what the customer owes (Rs 3,154.13).
- PIN: set (stored as an scrypt hash, audited). A wrong PIN is refused by the **server** (403) and the screen now says so. The right PIN saved a credit limit that the drawer showed ("Rs 1,845.87 left before the limit"). The audit row has no PIN.
- New entry: a "say it" sentence gives an honest 422 ("needs the AI assistant, not set up yet"); the fill-in payment drafted, confirmed, appeared in Payments and moved the ledger balance from 3,154.13 to 1,654.13; undo restored 3,154.13; a second undo was refused.
- Reports (14 zero-filled days, best sellers) and "Explain this" (no model: 501, the sentence is read as it is).
- Team and the invitation-code dialog; uploads through the real client (CSV preview and commit; 6 MB refused client-side with 413; Excel refused with guidance; scan reports its server reason).
- Phone width: the talk screen answered "aaj ki bikri".

**Not verified**: any real model, xAI or Azure speech, WhatsApp, microphone recording and server-voice playback in a real browser, PWA install and offline (the embedded browser registers no service worker), Firefox and Safari, screen readers, right-to-left rendering of the few new strings.

## 4. Where I departed from the blueprint

- `POST /api/explain` instead of `GET /api/explain?text=`, so the sentence (which can contain figures) never travels in a URL.
- Customer ids keep the POS's spelling and case (`Name|last-10-phone-digits`), because the ledger query matches the name exactly. My earlier draft lowercased it and would have matched nothing.
- `normalise_phone` accepts Pakistani mobiles only (`923xxxxxxxxx`), so landlines and foreign numbers are refused with a clear message.
- `/api/me` reports `sample_data_allowed` (false unless `MUNSHI_ALLOW_SAMPLE_DATA=true`), so production never quietly shows invented data.

## 5. Defects found and fixed along the way (real, not planned)

Found by tests, the offline evaluation, or the browser:
1. **The client treated any 404 as "endpoint not built yet"** and silently switched to simulated data. A real "customer not found" would have made the app fake every later reminder. Now only the router's plain-text 404 and the server's 501 mean "unavailable".
2. **`actionButton` swallowed every failed write** (wrong PIN, reminder cap, size limit). Failures are now reported and the dialog stays open.
3. **English questions in uncommon words got an Urdu "did you mean…?" prompt** (language lexicon too thin). Found by the offline eval; fixed with a regression test.
4. **Log scrubbing missed secrets inside exception tracebacks.** Added a scrubbing formatter.
5. An unexpected exception returned a raw plain-text 500; now a JSON 500 with a fixed message.
6. The customer drawer's "Statement" was hard-wired to "Preview" even with live data; the "Roll out an update" heading likewise.
7. After setting a PIN the screen still said "No PIN yet".
8. `aiohttp.BasicAuth` (deprecated for removal) replaced in the Twilio adapter.
9. Login lockout, JSON size limits, upload sniffing by real bytes, and a malformed agent reply never being phrased by the model.

## 6. Provider facts to know (verified in official documentation on 13 Nov 2026)

- **`gpt-4o-mini` is deprecated by OpenAI; shutdown 14 Jan 2027** (replacement `gpt-6-luna`). You chose to ship on it and switch later (decision D1). It is a setting change: `MUNSHI_LLM_MODEL=gpt-6-luna`.
- **xAI has no "Turbo" speech product.** STT is `grok-voice-transcribe-2.0` (Urdu listed; Punjabi and Pashto not). TTS has no model id and does not list Urdu, Punjabi or Pashto. Azure has Urdu, Pashto and Punjabi voices, so the plan routes per language (decision D3; a listening test decides).
- OpenAI's text-to-speech models shut down on 6 Jan 2027 and its older transcription models on 26 Feb 2027.

## 7. What happens next

1. **You review and commit** this work (suggested split by module branch is in `docs/blueprint/04_TASKS.md`). I have not committed or pushed anything.
2. I then create `munshi/module/developer-portal` from that commit and build the monitoring portal there (blueprint tasks DP-01 to DP-05).
3. Your credential and setup steps are listed in `docs/blueprint/06_EXTERNAL_SETUP.md`; each feature says "not configured" until its step is done, and `python -m munshi_cloud check-config` verifies each one.

## 8. Known limitations

- Fill-in **sales** are recorded as paid (the form has no credit toggle); credit sales work by saying them. Recording a sale in Munshi does not change the POS or its stock.
- "Total sales: -" appears for a period with no sales (an empty sum is null); the Reports headline compares a part-month with a full month.
- Without a model, answers are English, produced by code; Urdu, Punjabi and Pashto answers need the model. When the language is unclear, replies fall back to Urdu (the requested default).
- Punjabi and Pashto lexicons, eval sentences and the Urdu UI strings need review by native speakers (decision D5).
- Credit limits and stock corrections are Munshi-side overrides until write-back (D4). The append-only audit log keeps names and amounts after "delete my data" (it holds no message content).
- Sessions are 7-day tokens in browser storage (finding F11). One server instance only (in-process rate limiter, jobs, and agent hub state). A rollout offered from the console is held in memory.
- Azure speech-to-text accepts only WAV or OGG, so browser WebM recordings use xAI; Pashto and Punjabi speech recognition via Azure therefore needs a browser that records OGG.
