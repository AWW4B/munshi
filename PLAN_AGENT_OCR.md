# Plan: agent that works the app, paid AI access, full AI logs, voice, khata OCR, layout fixes (2026-11-24)

Each goal has a "done when" line. Nothing counts as done until it has been clicked through in the real app.

## Goals

### 1. Voice: faster, better hearing, better speaking (workstream B)
- **Faster:** the spoken reply starts while the text is still appearing, not seconds after. Measure from answer text shown to first sound.
  - The first sentence is spoken first, and the audio streams from server → shop computer → app instead of downloading whole.
- **Better speech to text:** the shop computer sends recordings to the Munshi server, which transcribes with OpenAI (Urdu hint).
  - The browser's English-only recogniser is no longer the default.
  - Unclear audio (low confidence) still asks "did you mean…" before acting.
- **Better text to speech:** the reply's language picks the voice (already done).
  - The server uses a natural voice with Pakistani Urdu instructions.
- **Done when:** a spoken question gets a spoken answer that starts within about 1.5 s of the text on a normal connection, and Roman and Urdu-script replies are read as Urdu.

### 2. The agent does what the owner can do, on screen (workstream C)
- **In scope:** customers, money, stock, shop, schema and tables (Records), today's entries.
  - Examples: "add 10 bags of sugar to stock", "add customer Ahmed, phone …", "sale of 2 kg sugar to Ahmed at 160", "create a table for daily milk deliveries", "delete row 3".
- **How it acts:** the assistant decides an action and the app carries it out in front of the owner.
  - It opens the page, highlights and clicks the button, types into the fields (visible animation), then saves.
  - Nothing is done only in the background.
- **Explain the screen:** "what do these numbers mean", "what does this graph show". The app sends what is visible on the current page (headings, figures, chart values); the assistant explains it in the owner's language.
- **Security-related actions** (team members, roles, owner PIN, passwords, phone pairing/removal, delete data, backups, POS connection):
  - The agent never clicks these itself.
  - It opens the page, points at the control, explains what each choice means, and asks the owner to click.
- **Unclear audio:** it repeats back what it heard and waits for yes/change before doing anything.
- **Done when:** each example above works by text and by voice on the desktop, and the phone runs the same requests.

### 3. AI is a paid feature, approved by an admin (workstream A)
- **Default off:** installing the app does not give the assistant. Every shop starts with AI off.
- **Request:** the Ask page (desktop) and the talk screen (phone) show "Request AI access" with a short note. One click sends the request.
- **Approve:** the admin portal gets an "AI access" page listing requests (shop, owner, when).
  - Approve and Deny are recorded in the audit log; access can be revoked later.
  - Approval is an `allow` entitlement override for `ask` and `voice`.
- **Status:** the app shows Pending / Approved / Denied. The AI proxy refuses a shop that is not approved with a clear message, never a vague error.
- **Done when:** a fresh shop sees the request screen, the admin approves it, and asking works without reinstalling.

### 4. Admin portal: full AI logs (workstream A)
- **Requests page:** every AI request with:
  - time, shop, user, channel (text/voice), route;
  - the question as sent, the reply as sent;
  - model, input/output/cached tokens, cost;
  - TTFT, total latency, speech-to-text time, text-to-speech time;
  - status, error, retries, confirmation asked and why;
  - user correction/feedback.
- **Filters:** shop, status, date, channel, text search. Click a row for full detail: the model calls of that request with their tokens and timings.
- **Metrics page:**
  - questions per day;
  - p50/p95 latency and TTFT;
  - failure rate;
  - correction rate (how often the owner said "no, I meant"), used as the accuracy figure;
  - tokens and cost per day and per shop.
- **Content storage:** the shop computer's model calls go through the cloud proxy, so the proxy stores the question and reply (it deliberately did not before). The Privacy page says so.
- **Done when:** a question asked on the shop computer appears in the portal with its text, reply, tokens and timings.

### 5. Settings: only settings; Data setup gets its own page (workstream D)
- The "Data" tab (which database Munshi reads, POS table mapping, tables the AI may read) moves to a new **Data setup** page in the sidebar.
- Settings keeps Shop, Team & phones, Plan & activity. Old `#/settings/data` addresses go to the new page.
- **Done when:** Data setup works end to end (choose source, review mapping, save) with no console errors.

### 6. Overlapping and cut-off UI (workstream D)
- **Example:** the Money → Sales row is half hidden under the element below it.
- **Audit:** every page at 1280×720, 1440×900 and 1920×1080, plus the phone at 375×812:
  - nothing overlaps;
  - no row is clipped;
  - sticky headers and footers do not cover content;
  - dialogs fit the window.
- **Done when:** a screenshot of every page at those sizes shows no overlap.

### 7. Khata OCR (workstream E)
- **Engine:** local, on the shop computer. Tesseract 5 with the Urdu (`urd`) and English models.
  - It runs on an old Core 2 Duo with 2 GB RAM: about 150 MB of memory, roughly 10–30 s per page.
  - The phone takes the photos (camera or gallery). The shop computer reads them over Wi-Fi or through the server relay; nothing needs a GPU or the internet.
- **Desktop:** upload several pages at once; each page is queued with progress.
- **Reading a page:**
  - straighten and clean the image;
  - find rows and columns from text positions and ruled lines;
  - put the values in an editable table.
  - Rows struck through by hand are detected (a line through the text) and shown greyed as "excluded". The owner can include them back.
- **When no table can be formed:**
  - say why (no columns lined up, too blurry, page cut off, mostly handwriting the model cannot read);
  - show the lines that were read;
  - ask the owner what each name/value is.
- **Editing:**
  - the owner edits cells directly;
  - or says or types a fix ("teesri row mein raqam 500 hai", "row 3 amount is actually 500"), and the assistant changes that cell, shown highlighted, for the owner to keep or undo.
- **Saving:** save as a Records table, or as customer balances (udhaar).
- **Done when:** a printed or neat Urdu khata photo becomes a table on desktop and phone, a correction by voice changes the right cell, and a messy page gets the explanation and questions.

## Honest limits
- **Handwriting:** Tesseract reads printed and neat Urdu reasonably; messy handwritten khata will often come out wrong. The edit and correction flow is there for that.
  - If accuracy is not good enough, the alternative is an optional cloud reading (OpenAI vision through the Munshi server), for approved shops only.
- **Downloads needed** (your OK required):
  - Tesseract's Windows build and the Urdu model, to bundle into the installer (about 40 MB more);
  - a working JDK 21 to rebuild the APK, if the phone ever needs native changes. The current plan needs none: the phone screens come from the shop computer.
- **Privacy:** storing questions and replies on the Munshi server changes what the Privacy page promises. It is updated in the same change.

## Workstreams and files (no two coders touch the same file)
| | Workstream | Owns |
|---|---|---|
| A | Admin logs + paid AI access | adminapi.py, agentproxy.py, entitlements.py, telemetry.py/observability.py (if needed), static/admin/**, new accessapi.py, common/access.js, Privacy text in scripts/make_site.py |
| B | Voice | speech.py, aiconfig.py, agentspeech.py, common/voice.js, the speech endpoints in api.py |
| C | Agent on screen | assistant.py, interpreter.py, prompts/interpreter.txt, the ask endpoint in api.py, desktop/screen.js, desktop/entry.js, views/ask.js, mobile/talk.js, static/app/agent.css |
| D | Data setup page + layout | views/settings.js, views/datasetup.js, all other desktop views, desktop.css, pages.css, components.css, base.css, mobile.css |
| E | Khata OCR | new ocr/ package, khataapi.py, views/khata.js, mobile/khata.js, static/app/khata.css, scripts/build-hub.ps1 |

Shared wiring done up front: sidebar entries and routes (`khata`, `data`), CSS links, route registration for agentspeech.py and khataapi.py, Urdu labels.
Last step (me): wire the access gate into Ask/talk, add the khata button on the phone, run all tests, click through every goal in the built app, deploy the server, rebuild the installer.
