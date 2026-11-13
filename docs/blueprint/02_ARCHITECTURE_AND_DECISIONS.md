# 02 — Architecture assessment, target architecture and decisions

The marks used in this document:
- **[V]** verified against official documentation on 13 Nov 2026 (sources in §5);
- **[R]** recommendation (my engineering judgement);
- **[A]** assumption that the implementer must verify;
- **[D#]** a decision that is yours to make, listed in `06_EXTERNAL_SETUP.md` §1.

---

## 1. Current architecture (as found at `89c8281`)

```
 Shop PC (Windows)                                Cloud (single process)                         Devices
 ┌────────────────────────────┐   outbound WSS    ┌──────────────────────────────────────┐   HTTPS   ┌────────────────┐
 │ NexoPOS 6.3 (Laravel 12)   │◄──── query ───────┤ aiohttp app (munshi_cloud)            │◄─────────►│ PWA /app/      │
 │  SQLite database.sqlite    │                   │  api.py      REST + auth + rate limit │           │  phone: talk   │
 │ munshi_agent (service)     │──── rows ────────►│  gateway.py  AgentHub (WS)            │           │  desktop: console
 │  compiler → reviewed SQL   │                   │  catalogue.py deterministic matcher   │           ├────────────────┤
 │  executor: read-only +     │                   │  planner.py  Claude structured plan   │           │ /admin/ staff  │
 │  SQLite authorizer         │                   │  answers.py  figures by code          │           └────────────────┘
 │  DPAPI token, updater      │                   │  store.py    SQLite WAL (control plane)│
 └────────────────────────────┘                   └──────────────────────────────────────┘
```

**Strengths to keep [R]:**
- **Agent safety:** the agent is read-only and outbound-only. Specs are allow-listed and validated twice (cloud and agent), and the SQLite authorizer is enforced.
- **Grounded answers:** the "figures written by code" rule.
- **Cheap common path:** the catalogue fast path (no model call for common questions).
- **Lean stack:** one dependency-light Python service with a single SQLite file (WAL), parameterised SQL everywhere, and an append-only audit log enforced by triggers.
- **Frontend:** vanilla ES modules with a strict CSP and no build step.

**Gaps found (detail in `00_README.md` §3, Inventory):**
1. The only backend surface for the shop app is `/api/ask` and `/api/history`. About 20 screen endpoints the frontend already calls do not exist.
2. There is no messaging, no speech, no memory and no telemetry beyond `query_log`.
3. The AI layer is Anthropic-only, and the model name is hard-coded in `planner.py`.
4. **The data model has no `salesman` role**, so the approval workflow has nowhere to attach (F24).
5. There are no background jobs (scheduled reminders, retention purge).
6. Writes are impossible by design (the agent is read-only), but the UI offers entries, stock corrections and credit limits.

---

## 2. Target architecture

```
                                   ┌────────────────────────── munshi_cloud (one aiohttp process) ───────────────────────────┐
 Phone / desktop PWA ──HTTPS──►    │ api.py (existing)          shopapi.py (new: screens)       adminapi.py (new: staff extras) │
 Staff console      ──HTTPS──►     │      │                          │                               │                       │
 Meta / Twilio webhooks ─────►     │ webhooks.py (new) ──► messaging.py (provider adapters) ◄── jobs.py (reminders, purge)  │
                                   │      ▼                                                                                  │
                                   │ assistant.py (new pipeline) ─► interpreter.py ─► llm.py (provider adapters: openai,     │
                                   │   │   │   │                        composer        anthropic)  ◄── aiconfig.py (all config)│
                                   │   │   │   └─► speech.py (xai | azure | openai | browser, per-language routing)            │
                                   │   │   └─────► memory/ (store, manager = Instance A, compaction = Instance B)              │
                                   │   └─────────► gateway.py (existing AgentHub) ─► shop agent (unchanged, read-only)        │
                                   │ telemetry.py (ai_requests, ai_calls, evals)    shopdata.py (cloud journal, settings, ...) │
                                   │ store.py (existing; + extend(), + migrations)  ── one SQLite file, WAL ──                 │
                                   │ [branch munshi/module/developer-portal]  devportal/ plugin + static/dev/                 │
                                   └──────────────────────────────────────────────────────────────────────────────────────────┘
```

**Request flow for one question (target) [R]:**
1. `POST /api/ask` (text), or `/api/ask/voice` (audio: STT first).
2. Deterministic language guess.
3. Memory context package (FTS5 retrieval, **no model call**).
4. Understanding:
   - the catalogue fast path when it matches and the language is clear, otherwise **one** interpreter call (structured JSON);
   - the confidence gate then decides: if uncertain, return `kind: "confirm"` in the user's language and stop.
5. Action:
   - query: a validated spec goes to the agent;
   - entry: a cloud draft for read-back;
   - chat, memory or clarify: a reply.
6. Answer:
   - English answers come from code;
   - any other language uses a composer template with placeholders filled by code (this is the second and last model call).
7. Persist thread messages and the request log.
8. Background, **only when triggered**: memory supervisor (Instance A) and compaction (Instance B).

Typical cost per question:
- 0 model calls (catalogue match, English);
- 1 (catalogue match, Urdu answer);
- 2 (free-form Urdu question).

The memory machinery adds **no** model call on the normal path.

---

## 3. Architecture decision records

### ADR-01: Keep the stack (aiohttp, SQLite WAL, vanilla JS). No new framework. [R]
- **Considered:**
  - FastAPI + SQLAlchemy + Postgres;
  - Celery/Redis for jobs;
  - a vector database for memory.
- **Decision:** keep aiohttp and SQLite, and add tables through a small migration helper (§ADR-14). Background work runs as in-process asyncio tasks.
- **Why:**
  - It is a single-tenant-per-shop pilot with modest load. The existing code is clean, tested (106 passing) and dependency-light.
  - A rewrite buys nothing measurable and risks the agent protocol and the tests.
- **Scaling path (documented, not built):**
  - `store.py` already isolates SQL, so Postgres means replacing one module.
  - The jobs move to a worker when there is more than one instance. The `RateLimiter` already notes the same limit.

### ADR-02: Primary LLM `gpt-4o-mini` as requested, and **a planned switch before 14 Jan 2027**. [V]+[D1]
- **Verified [V]:**
  - `gpt-4o-mini`: 128k context, 16,384 max output, $0.15 / $0.60 per 1M tokens, structured outputs.
  - It is **deprecated: announced 14 Oct 2026, shutdown 14 Jan 2027**, and OpenAI names `gpt-6-luna` as the replacement.
- **`gpt-6-luna` [V]:**
  - 1.05M context, $0.10 / $0.50, cached input $0.01;
  - structured outputs, streaming;
  - Chat Completions and Responses both supported;
  - `reasoning_effort` with values none, low, medium (default), high, xhigh, max.
  - Temperature support is not documented. **[A] Do not send `temperature` to it.**
- **Decision:**
  - Ship with `MUNSHI_LLM_MODEL=gpt-4o-mini` as you asked.
  - Build a per-model capability table (`aiconfig.MODEL_CAPS`: `temperature`, `reasoning_effort`, `logprobs`, `max_tokens_param`), so `gpt-6-luna` works by changing one variable.
  - Run the evaluation suite (T-09) on **both** models.
  - Recommend switching once the evals pass, and in any case before 14 Jan 2027.
  - Use `reasoning_effort: "none"` for the interpreter (latency) and `"low"` for compaction.
- **Rejected alternative:** start directly on `gpt-6-luna`. Rejected because you explicitly asked for `gpt-4o-mini`. The switch is yours (D1).
- **D1 decided (13 Nov 2026):** build on `gpt-4o-mini` and switch later, before 14 Jan 2027. The implementer must still deliver the luna capabilities (`MODEL_CAPS`) and the side-by-side eval run, so the switch needs no code change.

### ADR-03: Call providers over plain HTTPS with aiohttp. No OpenAI SDK. [R]
- **Considered:**
  - the official `openai` Python SDK;
  - LiteLLM;
  - the existing `anthropic` SDK.
- **Decision:** a thin adapter per provider in `llm.py`, using aiohttp (already a dependency).
- **Why:**
  - The same pattern is needed anyway for xAI, Azure and WhatsApp, none of which share an SDK.
  - Explicit control over streaming (to measure TTFT), usage capture (`stream_options.include_usage`), retries and timeouts.
  - One fewer dependency to pin and audit. LiteLLM is a large dependency surface for two providers.
- **Consequence:** the `anthropic` package becomes optional, since the Anthropic adapter also uses HTTPS. Keep it installed until the old tests are migrated (T-04).

### ADR-04: Chat Completions API rather than the Responses API. [V]+[R]
- Both models support both APIs [V].
- **Why Chat Completions:**
  - It is stateless, which matches our own thread storage.
  - It exposes `logprobs` (useful for measured confidence, ADR-08).
  - It has `response_format: {type: "json_schema", strict: true}`.
  - Streaming with `stream_options: {include_usage: true}` returns usage in the final chunk.
- **Revisit:** if we need server-side tools. We don't: the model never executes anything.

### ADR-05: One interpreter call replaces the planner. The catalogue fast path is kept. [R]
- The old `planner.py` returned only a lookup plan.
- The new interpreter returns, in one strict-JSON call:
  - language and its confidence;
  - intent (`query | entry | chat | memory | clarify | unsupported`);
  - a restatement in the user's language and in English;
  - interpretation and translation confidence;
  - catalogue id or spec;
  - entry fields;
  - a reply for non-query intents.
- **Why one call:** latency and cost. Splitting language ID, intent and planning would triple TTFT for no accuracy gain on this narrow domain.
- **Fast path:** `catalogue.match()` stays first. When it matches and the deterministic language confidence is at least the threshold, no model is called.

### ADR-06: Native multilingual understanding, no pivot translation. Figures always written by code. [R]
- The system prompt makes the model a native Urdu/Punjabi/Pashto/Pakistani-English speaker, with the domain lexicon. The message is passed **untranslated**.
- **Reply language:**
  1. the language of the current message;
  2. if that is unclear (confidence below 0.6), the session language;
  3. otherwise the tenant setting `answerLanguage`;
  4. the default is Urdu.
  - Roman input gets a Roman reply (`romanized` flag from detection).
- **Numbers guarantee (keeps FR-AO-05 / NFR-01):**
  - English answers come from `answers.summarise` (code).
  - Other languages use a **composer** call that must return a template using placeholders `{rXcY}` only. Code rejects any template containing a digit (ASCII, Arabic-Indic or Extended Arabic-Indic) outside placeholders, and fills the placeholders.
  - On rejection, fall back to the code answer: English, plus a fixed native-language lead-in.
- **Rejected alternative:** translate to English, plan, then translate back. Two extra hops, loses idiom and code-switching, and every hop can corrupt numbers.

### ADR-07: Language identification, deterministic first and reconciled with the model. [R]
- `language.detect()`:
  - script analysis: Pashto-only letters ټډړږښګڼۍېځڅ are near-certain;
  - function-word lexicons for Urdu, Shahmukhi Punjabi, Pashto and Roman variants;
  - flags for code-switching and Roman script.
- `combine()`:
  - agreement raises confidence;
  - disagreement lowers it, so the gate asks;
  - a Pashto-letter hit can't be overruled.
- Cost: microseconds, no dependency. **Rejected:** fastText/CLD3. They need extra binaries, Roman Urdu is poorly covered, and Punjabi Shahmukhi is often misread as Urdu.

### ADR-08: Confidence: measured versus self-reported, and gating only what matters. [R]

| Signal | Source | Kind |
|---|---|---|
| STT | xAI per-word `confidence` (mean) [V]; Azure `NBest[0].Confidence` [V]; browser `SpeechRecognitionResult.confidence` (often 0, so treat 0 as "unknown") | **Measured** (provider) |
| Language | `detect()` margin, reconciled with the model's reading | **Heuristic** plus self-report |
| Interpretation | Interpreter field, **plus** token log-probability of the `intent` and `catalogue_id` values where the model supports `logprobs` (`gpt-4o-mini` does) [A: confirm `logprobs` + `json_schema` together on the live API] | Self-report, plus a **measured** proxy |
| Translation | Interpreter field (non-English only) | Self-report |

- **Gate (`assess()`):**
  - Ask "did you mean ...?" only for `query` and `entry` intents.
  - Never for chat.
  - A catalogue match is trusted (rule-based).
  - Entries are **always** read back before saving (existing product rule).
- **Default thresholds:** STT 0.70, language 0.60, interpretation 0.65, translation 0.60. All configurable.
- **Calibration:** the eval suite (T-09) reports, per threshold, the confirmation rate against the error rate caught. Also track production `user_corrected` and confirm/reject rates on the developer portal. Re-tune from those numbers. Never treat any value as a probability in UI copy.
- **Confirmation UX:**
  - The prompt is in the user's language and script, quoting the model's restatement.
  - "Yes" executes the stored interpretation with **no new model call**.
  - "Change" sends corrected text. That marks the original request `user_corrected` and feeds the memory feedback loop.
  - Pending state lives in working memory for 30 minutes.

### ADR-09: Memory, critical evaluation of "two model instances". [R]

Your preference: Instance A (memory manager / supervisor) and Instance B (compaction engine).

**Evaluation:**
1. **Running both as model calls on every message is the wrong design.** It would add two LLM round-trips per question: roughly 2× latency and 2–3× cost. Most turns ("aaj ki bikri?") create no memory at all.
2. **Retrieval does not need a model.** With fewer than 200 memories per owner, ranking is a lexical-relevance plus priority plus recency problem. SQLite **FTS5** (verified available in the bundled SQLite 3.42.0, and it tokenises Urdu script with `unicode61`) gives BM25 ranking in under a millisecond.
3. **Supervision does need a model, but rarely.** Deciding what is worth remembering, detecting contradictions in meaning, and merging paraphrases are judgement tasks.
4. **Compaction does need a model, and only at a threshold.**

**Decision (preserves the separation of responsibilities and drops the waste):**

| Role | Implementation | When it runs | Model? |
|---|---|---|---|
| A1 Retriever and context builder | `memory/manager.py build_context()`: FTS5 query + score `0.55·bm25_norm + 0.25·priority + 0.10·recency + 0.10·helpfulness`, packed into `context_budget_tokens` (default 1,200) in a fixed section order | Every request | **No** |
| A2 Supervisor | `memory/manager.py run()`: its own `LLMClient` (`MUNSHI_MEMORY_LLM_*`). It proposes ops; **code supervises**: dedup (FTS similarity, then Jaccard ≥ 0.75), contradiction (same key, Jaccard < 0.5), versioning, the human-in-the-loop queue, and a cap of 200 active items | On triggers only: an explicit remember/correct signal (regex over 4 languages), new feedback, every 8 turns | Yes |
| B Compaction engine | `memory/compaction.py`: its own `LLMClient` (`MUNSHI_COMPACTION_LLM_*`), structured summary schema, preservation guard, coverage metric, versioned summaries | Threshold only | Yes |

- Both A2 and B default to the primary provider and model, but are separately configurable and **logged as separate components**, so their token use is visible on the portal.
- **Upgrade path:** if evals show lexical retrieval misses paraphrases (for example Urdu ↔ Roman Urdu), add embeddings, stored in SQLite as BLOBs, with cosine in Python. That is a measured decision, not a default.

**The 60% threshold, critically:**
- At 60%:
  - `gpt-4o-mini` triggers at **76,800 tokens**;
  - `gpt-6-luna` at **630,000 tokens**.
- A shop conversation rarely approaches either.
- Before that point, each question would resend tens of thousands of tokens: cost grows linearly with history, and TTFT rises.

**Decision:**
- Keep `MUNSHI_MEMORY_COMPACTION_THRESHOLD=0.60` (fraction of the window) exactly as requested.
- **Also** add `MUNSHI_MEMORY_COMPACTION_MAX_TOKENS=8000`. Compaction triggers at `min(0.60 × window, 8000)`.
- The primary model is only ever sent the last `keep_recent_messages` (6) live turns plus the summary plus the memory package, so prompts stay at about 3–4k tokens regardless.
- **[D2]** You can set `MAX_TOKENS=0` to disable the cap and get the pure-60% behaviour.

**Layers: storage and lifecycle.** All in one SQLite file; no layer needs its own database.

| Layer | Storage | Retrieval | Update | Expiry / deletion |
|---|---|---|---|---|
| Semantic (facts, preferences) | `memory_items(layer='semantic')` + FTS5 index | FTS5 + score, every request | Supervisor ops; versioned (`memory_versions`) | Never auto-expires; purged after 365 days unused; user can delete |
| Episodic (events) | `memory_items(layer='episodic')` | Only when FTS5 relevance > 0 | Supervisor, compaction `decisions` | TTL 180 days |
| Procedural (standing instructions) | `memory_items(layer='procedural')` | Always included first (at most 8) | Supervisor, compaction `user_instructions` | Never auto-expires; user can delete |
| Thread | `threads`, `thread_messages`, `thread_summaries` (versioned) | Last 6 live messages + latest summary | Appended per turn; compaction flags messages `compacted=1` (never silently deleted) | Thread closes after 12 h idle; deleted with the user's data |
| Session | `session_memory` keyed by a session-token hash | Language and recent topics, every request | Every turn | 12 h TTL |
| Working | `threads.state_json.working` | The pending confirmation token and interpretation | Set and cleared by the gate | 30 min TTL |
| Supervisor | A2 above | — | — | — |
| Feedback loop | `memory_feedback` (confirm, correction, thumbs up/down) + `memory_items.helpful/unhelpful` | Read by the supervisor; ratings adjust the score | — | Marked processed |
| Human in the loop | `memory_items.status='pending'` for low-confidence (< 0.75), sensitive, or contradicting-a-user-confirmed items; deletions of user-confirmed items | `GET /api/memory?status=pending` | Owner confirms, edits or rejects | Rejected content erased after 30 days |

**Compaction algorithm (Instance B):**
1. Check the trigger.
2. Open a `compaction_runs` row.
3. Fold all live messages except the last 6, together with the previous summary.
4. Call the model with a strict schema:
   - `summary`, `user_instructions`, `decisions`, `active_tasks{task,status,next_step}`, `open_questions`, `constraints`, `preferences`, `facts`, `entities{name,kind,note}`, `resolved`, `language`.
5. Run the **preservation guard** in code: every previous instruction, constraint, preference and active task survives unless it appears in `resolved`. Restored items are counted.
6. Compute quality:
   - coverage of names and numbers from the owner's folded messages;
   - compression ratio;
   - restored count.
7. Save the summary as version n+1, and flag the folded messages.
8. Hand facts, preferences and instructions to A2's `ingest_candidates()` (no model call).

**Failure recovery:**
- Transport retries happen in the client, plus one retry for malformed JSON.
- On failure: no change, `compaction_failed_at` is set, and the run backs off for 10 minutes.
- If the live prompt reaches 90% of the window while the model is failing, a **deterministic extractive fallback** keeps the owner's own words (trimmed) and the previous summary. Nothing is invented and the window cannot overflow.

### ADR-10: Speech: xAI STT as primary, per-language TTS routing because xAI TTS does not list Urdu, Punjabi or Pashto. [V]+[D3]

**Verified:**

| | xAI | Azure AI Speech | OpenAI |
|---|---|---|---|
| STT endpoint | `POST https://api.x.ai/v1/stt`, multipart, `file` last; WebSocket `wss://api.x.ai/v1/stt` | Regional REST/SDK | `POST /v1/audio/transcriptions` |
| STT model | `grok-voice-transcribe-2.0` (default) | — | `gpt-transcribe` (recommended); `gpt-4o(-mini)-transcribe` and `whisper-1` **shut down 26 Feb 2027** |
| STT languages | 38+; **Urdu `ur` listed**; Punjabi and Pashto **not listed** | `ps-AF` ✓, `pa-IN` ✓, **`ur-IN` only (no `ur-PK`)** | Urdu (Whisper set) |
| STT confidence | Per word, 0–1 | `NBest[].Confidence` | Not documented for `gpt-transcribe` |
| STT price | $0.10/h REST, $0.20/h streaming | (check the Azure pricing page) | — |
| TTS endpoint | `POST https://api.x.ai/v1/tts`, JSON `{text, language (BCP-47 or auto), voice_id (eve default; ara, rex; list via GET /v1/tts/voices), output_format{codec,sample_rate,bit_rate}, speed 0.7–1.5}`; **no model id**; max 60,000 characters | SSML REST | `/v1/audio/speech`: **all models shut down 6 Jan 2027** |
| TTS languages | 20 listed; **Urdu, Punjabi and Pashto not listed** ("additional languages … varying accuracy") | **`ur-PK-UzmaNeural`, `ur-PK-AsadNeural`, `ps-AF-LatifaNeural`, `ps-AF-GulNawazNeural`, `pa-IN-OjasNeural`, `pa-IN-VaaniNeural`** | Urdu listed, but deprecated |
| TTS price | $15 per 1M characters | (check) | — |

- **"Grok Turbo" speech:** no model or offering with "turbo" or "fast" in its name appears in the xAI voice documentation [V].
  - The speech-to-speech realtime model is `grok-voice-latest` at `wss://api.x.ai/v1/realtime`, priced at $0.08/min.
  - It is a full voice agent, which would bypass our grounding and confirmation pipeline. **Rejected** for this product.

**Decision:**
- **STT:**
  - xAI `grok-voice-transcribe-2.0` for `ur` and `en`. It is cheapest, lists Urdu, and gives measured per-word confidence.
  - If the owner's voice language setting is `ps` or `pa` **and** Azure is configured, route to Azure `ps-AF` / `pa-IN`; otherwise use xAI with `language` omitted (auto-detect).
  - Keyterms (`keyterm`, up to 100) are sent from tenant nicknames and products.
- **TTS (per language, `MUNSHI_TTS_ROUTES`):**
  - `en` → xAI (`eve`);
  - `ur` → Azure `ur-PK-UzmaNeural`;
  - `ps` → Azure `ps-AF-LatifaNeural`;
  - `pa` → Azure `ur-PK-UzmaNeural`. **[A]** Azure `pa-IN` voices read Gurmukhi, while Pakistani Punjabi is written in Shahmukhi (Perso-Arabic). An Urdu voice will read Shahmukhi intelligibly. Verify by listening.
  - Without Azure, everything goes to xAI with `language: "auto"`, or to `browser` when nothing is configured.
- **[D3]:**
  - You wanted xAI for both directions. xAI TTS for Urdu is not documented.
  - T-09 includes a 20-sentence Urdu listening test (xAI against Azure). Your ears decide; the routing is one variable.
  - Do **not** adopt OpenAI TTS: it shuts down in January 2027.
- **Privacy:**
  - Audio is never stored by default (`retention` setting: `none | 7days | keep`).
  - When kept, it is stored as files under `MUNSHI_AUDIO_DIR`, purged by the retention job.

### ADR-11: The POS stays read-only; Munshi keeps a cloud journal. [R]+[D4]
- Confirmed entries, stock corrections and credit-limit overrides are stored in cloud tables with `pos_sync='pending'`. Screens merge them with POS data, marked "recorded in Munshi".
- **Rejected for now:** writing to NexoPOS.
  - It needs either direct DB writes (which bypass NexoPOS business logic: stock movements, accounting) or NexoPOS REST API calls through the agent (a new authenticated write channel).
  - Either reverses the security decision that made the agent safe.
- **[D4]:** if you want write-back, the right design is a separate agent capability that calls the local NexoPOS REST API with a scoped token. Every write is owner-confirmed and audited. Out of scope until approved.

### ADR-12: WhatsApp through the Meta Cloud API direct, with a Twilio adapter behind the same interface. [V]+[R]
- **Verified:**
  - Send: `POST https://graph.facebook.com/{version}/{PHONE_NUMBER_ID}/messages`.
  - The most recent official example uses **v25.0**. Versions are retired on a schedule, so the version is configurable.
  - Business-initiated messages outside the 24-hour window must be **approved templates**.
  - Marketing templates have a separate `/marketing_messages` API. Reminders are *utility*, so use `/messages`.
- **Why Meta direct:** no BSP margin, and Pakistani numbers are supported. Twilio is a drop-in alternative if Meta onboarding stalls.
- **Webhooks:**
  - `GET` verify: `hub.mode`, `hub.verify_token`, `hub.challenge`.
  - `POST` events, verified with `X-Hub-Signature-256` = HMAC-SHA256(app secret, raw body).
  - Statuses (sent, delivered, read, failed) update `reminders`.
  - Inbound STOP / BAND / بند / روکیں opts the number out.

### ADR-13: Developer portal as an additive plugin on its own branch. [R]
- Portal code lives on `munshi/module/developer-portal`:
  - `munshi_cloud/devportal/` (routes, auth, RBAC, audit);
  - `static/dev/` (UI).
- Main gets only a **generic plugin hook**: `MUNSHI_PLUGINS=munshi_cloud.devportal`. `create_app` imports each listed module and calls `setup(app)`, and does nothing if the list is empty.
- So the branch merges with no conflicts, and main never ships the portal unless the plugin is enabled.
- The portal reads `ai_requests`, `ai_calls`, `eval_*`, `compaction_runs` and `memory_*`, which main writes.
- It has separate auth:
  - `dev_users` and `dev_sessions`;
  - roles `dev_viewer < dev_analyst < dev_admin`;
  - separate session storage key.
- Conversation content is behind `dev_admin` and every view is audited (ADR-15).

### ADR-14: Schema migrations: a numbered, idempotent helper. [R]
- `store.py` uses `CREATE TABLE IF NOT EXISTS`, which cannot change a CHECK constraint (needed for the `salesman` role).
- **Add** a `schema_migrations(version, applied_at)` table and `Store.migrate(list[(version, sql)])`, applied in order inside a transaction.
- Feature modules register their schema with `Store.extend()`.
- Migration 1 rebuilds `users` with the `salesman` role, using SQLite's documented 12-step table rebuild: create new, copy, drop, rename, with foreign keys off for the duration.

### ADR-15: Privacy and logging. [R]
- **Content mode:** `MUNSHI_PRIVACY_LOG_CONTENT` = `redacted` (default), `full` or `none`.
  - Redaction runs **before** the write and covers: phone (PK formats), CNIC, email, 13–19 digit numbers, `sk-…`/`xai-…` keys and bearer tokens.
  - Secrets are scrubbed even in `full` mode.
- **Retention:** request logs 30 days, memories 365 days unused. Purged by a daily job.
- **Identifiers:** session identifiers are stored as hash prefixes, never tokens. API keys are read from the environment at call time and never stored on objects, so they can't appear in a `repr`.
- **Portal access:** reading raw conversation content needs `dev_admin`. Each read writes an append-only `dev_audit` row (who, which request, when, why: a mandatory reason field).

---

## 4. Explicitly out of scope (and why)
- **POS write-back (D4):** a security decision for you.
- **Cookie-based auth (F11):** a cross-cutting change; documented, not scheduled.
- **Multi-instance deployment:** the in-process rate limiter, jobs and AgentHub state are single-instance by design. Documented in ADR-01.
- **Realtime speech-to-speech (`grok-voice-latest`):** it bypasses the grounding pipeline (ADR-10).

## 5. Sources (fetched 13 Nov 2026)
- OpenAI model pages:
  - `gpt-4o-mini`: https://developers.openai.com/api/docs/models/gpt-4o-mini
  - `gpt-6-luna`: https://developers.openai.com/api/docs/models/gpt-6-luna
  - All models: https://developers.openai.com/api/docs/models
- OpenAI deprecations (`gpt-4o-mini` shutdown 2027-01-14; TTS 2027-01-06; transcribe 2027-02-26): https://developers.openai.com/api/docs/deprecations
- OpenAI speech guides:
  - Speech to text: https://developers.openai.com/api/docs/guides/speech-to-text
  - Text to speech: https://developers.openai.com/api/docs/guides/text-to-speech
- xAI speech:
  - STT REST: https://docs.x.ai/developers/rest-api-reference/inference/speech-to-text
  - STT guide: https://docs.x.ai/developers/model-capabilities/audio/speech-to-text
  - TTS: https://docs.x.ai/developers/model-capabilities/audio/text-to-speech
  - Voice overview: https://docs.x.ai/developers/model-capabilities/audio/voice
  - Pricing: https://docs.x.ai/developers/pricing
- Azure Speech language support: https://learn.microsoft.com/en-us/azure/ai-services/speech-service/language-support?tabs=tts
- Meta WhatsApp Business Platform:
  - Templates: https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/overview
  - Changelog: https://developers.facebook.com/documentation/business-messaging/whatsapp/changelog/
  - Marketing messages: https://developers.facebook.com/documentation/business-messaging/whatsapp/marketing-messages/get-started
