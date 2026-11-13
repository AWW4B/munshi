# 03 — Specifications: data, API, AI pipeline, speech, messaging, portal, security

These conventions apply throughout.

**Responses**
- JSON responses use `{"error": "<human message>"}` on failure, which the existing `_error()` helper produces.
- All routes under `/api/` require `Authorization: Bearer <token>` unless they are marked *public*.
- Times are epoch seconds (float) unless they are marked *date*, which means a `YYYY-MM-DD` string.

**Roles**

| Name | Members |
|---|---|
| `T` | owner, accountant, salesman, viewer |
| `W` | owner, accountant, salesman |
| `O` | owner only |
| `S` | Munshi staff (the existing `staff` role) |

**The contract fixture rule.** Every shop-app response must carry exactly the keys the screens read. `static/common/samples.js` is the fixture for those shapes. Task T-10 adds `tests/test_contract.py`, which asserts each live endpoint's key sets against the key sets listed in §2.

---

## 1. Database: additive schema (one SQLite file, WAL)

The full DDL is in `reference_drafts/munshi_cloud/{telemetry.py, memory/store.py, shopdata.py}`, in each module's `SCHEMA` string. Copy it as written, then apply the corrections in §1.4.

### 1.1 Migration framework (ADR-14). File: `store.py`
- `CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied_at REAL NOT NULL)`
- `Store.extend(schema: str)` runs `executescript` under the lock and is idempotent.
- `Store.migrate(migrations: list[tuple[int, str]])` applies every version that is not yet recorded, in ascending order. Each migration runs in `BEGIN IMMEDIATE … COMMIT`. When a migration has to rebuild a table, `PRAGMA foreign_keys=OFF` is set before it and back ON after it.
- **Migration 1 adds the `salesman` role (F24).** Follow SQLite's documented rebuild:
  1. Create `users_new` with `CHECK (role IN ('staff','owner','accountant','salesman','viewer'))` and the other columns unchanged.
  2. Run `INSERT INTO users_new SELECT * FROM users`.
  3. Drop `users`.
  4. Rename `users_new` to `users`.
  5. Run `PRAGMA foreign_key_check`, which must return no rows.
- Also add `users.phone TEXT` and `users.display_name TEXT`, which the team screen needs (migration 2, `ALTER TABLE ADD COLUMN`).
- In `api.py`, set `TENANT_ROLES = ("owner", "accountant", "salesman", "viewer")`.

### 1.2 New tables by module

| Module | Tables |
|---|---|
| telemetry | `ai_requests` (one row per user request), `ai_calls` (one row per model or speech call), `eval_runs`, `eval_results` |
| memory | `memory_items`, `memory_versions`, `memory_fts` (**new**, see 1.4), `threads`, `thread_messages`, `thread_summaries`, `session_memory`, `memory_feedback`, `compaction_runs` |
| shopdata | `entries`, `tenant_settings`, `owner_pins`, `credit_limits`, `reminders`, `opt_outs`, `invites`, `stock_adjustments`, `imports`, `messages_log` |
| devportal (branch) | `dev_users`, `dev_sessions`, `dev_audit` (append-only triggers like `audit_log`), `dev_settings` |

### 1.3 Indexes that the hot paths need (already in the drafts)
- `ai_requests(created_at)`, `(user_id, created_at)`, `(status, created_at)`
- `ai_calls(created_at, component)`, `(request_id)`
- `memory_items(user_id, status, layer)`
- `thread_messages(thread_id, compacted, id)`
- `reminders(status, send_at)`
- `entries(tenant_id, status, created_at)`

### 1.4 Corrections to the reference drafts (mandatory)
1. **Use FTS5 for memory retrieval** (ADR-09) instead of the draft's Python token overlap:
   ```sql
   CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(content, key, item_id UNINDEXED, user_id UNINDEXED, tokenize='unicode61 remove_diacritics 2');
   ```
   - Keep it in sync on insert and update from `MemoryStore.add_item` and `update_item`: delete, then re-insert. Do this in the same transaction.
   - Retrieval query: `SELECT item_id, bm25(memory_fts) AS r FROM memory_fts WHERE memory_fts MATCH ? AND user_id = ? ORDER BY r LIMIT 40`.
   - Build the MATCH string as the query's tokens OR-joined. Escape each token by wrapping it in double quotes.
   - Normalise bm25 as `-r / (1 + -r)`. Items with no FTS hit still compete on priority and recency, but only in the procedural and semantic sections.
2. `compaction.should_compact` triggers at `min(threshold × window, MUNSHI_MEMORY_COMPACTION_MAX_TOKENS)`. A value of 0 for `MAX_TOKENS` disables the cap (ADR-09, D2).
3. `llm.py` adds `MODEL_CAPS` (ADR-02). If `caps.temperature` is false, omit `temperature`. If `caps.reasoning_effort` is true, send `reasoning_effort` from `ModelConfig.reasoning_effort`, with a default of `"none"` for the primary and `"low"` for compaction. Use `max_completion_tokens` when `caps.max_tokens_param == "max_completion_tokens"`.
   - `gpt-4o-mini`: `{temperature: true, reasoning_effort: false, logprobs: true, max_tokens_param: "max_tokens"}`
   - `gpt-6-luna`: `{temperature: false, reasoning_effort: true, logprobs: false, max_tokens_param: "max_completion_tokens"}`. **[A]** `logprobs` and `max_completion_tokens` are unverified for luna. Default to the conservative values shown, and record what the live API actually accepted in the eval report.
4. `speech.py`:
   - Add per-language TTS routing: `MUNSHI_TTS_ROUTES="en:xai,ur:azure,ps:azure,pa:azure"`. Each route uses that provider's config block.
   - STT routing:
     - `ps` or `pa` voice preference with Azure configured: Azure.
     - otherwise: xAI.
   - Azure STT REST short-audio accepts **WAV/OGG only**. The browser records webm/opus, so for Azure:
     - use `MediaRecorder` with `audio/ogg;codecs=opus` where the browser supports it (Firefox);
     - otherwise send webm to xAI and do not route to Azure.
     - **[A]** Verify against Azure's current format list before relying on this.
   - Remove the OpenAI TTS adapter's default status. It may stay as an optional adapter, marked deprecated with a 2027-01-06 shutdown.
   - The OpenAI STT adapter defaults to model `gpt-transcribe` and sends `languages` (plural) for that model [V]. The draft's `include[]=logprobs` is not documented for `gpt-transcribe`: remove it and return `confidence=None`.
5. `shopdata.DEFAULT_SETTINGS` already matches the settings screen. Keep it as it is.
6. The `assistant.py` reply-language rule must apply ADR-06 order: current message, then session, then the tenant `answerLanguage`, then `ur`.
7. Every `INSERT … (cols) VALUES` built from dict keys in the drafts uses keys controlled by code, never by the request. Keep it that way, and never pass request JSON keys through as column names.

---

## 2. API contract

### 2.1 Existing endpoints and their changes

| Method and path | Role | Change |
|---|---|---|
| `POST /api/ask` | T | Body: `{question, shop_id?, thread_id?, confirm_token?, confirm?: bool, stt_confidence?: 0..1, language?: "ur"\|"en"\|"pa"\|"ps"}`. Delegates to `Assistant.handle`. The response is one of the `kind` envelopes below. When the envelope carries `status_code` (402, 502 or 503), reply with that HTTP status and `{"error": answer}`, so the existing `friendlyError` keeps working. Rate limit unchanged (30/min). |
| `GET /api/me` | T, S | Adds `pin_set: bool`, `sample_data_allowed: bool` (env `MUNSHI_ALLOW_SAMPLE_DATA`, default **false** in production), `speech: {stt: {provider, available}, tts: {provider, available, languages: [..]}}`, `language: settings.answerLanguage`. |
| `GET /api/history` | T | Unchanged. |
| `GET /api/admin/usage` | S | Adds `cost_usd` per tenant (from `ai_calls`). |

**`/api/ask` response envelopes** (each also carries `request_id`, `thread_id`, `language`, and `confidence: {stt, language, interpretation, translation}`, where each is `{value, source}` or null):
```jsonc
{ "kind": "result",  "answer": str, "columns": [..], "column_types": [..], "rows": [[..]], "truncated": bool, "route": "catalogue"|"llm", "written_by": "code"|"model" }
{ "kind": "message", "answer": str }                                   // chat, memory, clarify, unsupported, help
{ "kind": "confirm", "answer": str, "interpretation": str, "heard": str, "confirm_token": str, "reasons": ["transcription"|"language"|"interpretation"|"translation"] }
{ "kind": "draft",   "answer": str, "draft": { "id", "kind", "kind_id", "party", "lines":[{product,quantity,unit,price}], "total", "on_credit", "spoken", "confidence", "heard", "language" } }
```

**`POST /api/ask/voice`** (T): multipart with `audio` (≤ 10 MB) plus the same fields as form values. The handler runs STT, then the same pipeline. Requires the STT provider to be available; otherwise `501 {"error": "Speech to text is not configured."}`. The frontend then falls back to browser speech.

### 2.2 New shop-app endpoints (`shopapi.py`)

"Agent" means the data is read live through `hub.query()` with a spec built in code and checked by `validate_spec()`. These reads **do not** go to `query_log` and **do not** count toward the quota.

**Error handling for agent reads:**
- `AgentUnavailable` → `503 {"error": "Your shop computer is offline…"}`
- `AgentError` → `502`

| Method and path | Role | Source | Response (exact keys) |
|---|---|---|---|
| `GET /api/today` | T | Agent (5 specs in parallel with `asyncio.gather`) and cloud | `{sales:{total,count,credit}, receivable:{total,over60}, lowStock:{count,items:[{product_name,unit_name,quantity,low_stock_level}]}, expiring:{count,items:[{product_name,expiry_date,days_to_expiry,quantity_left}]}, customers:[Customer], approvals:{items:[Approval]}, setup:{steps:[{id,label,done,route}]}}` |
| `GET /api/setup` | T | Cloud | `{steps:[{id:"pc"\|"wa"\|"team"\|"import", label, done, route}]}`. `done` for each step: `pc` when the agent is online; `wa` when messaging is configured and validated; `team` when the tenant has more than 1 user or a pending invite; `import` when any committed import exists. |
| `GET /api/customers` | T | Agent `customer_balances` (all columns, `balance_due` descending, limit 500), plus cloud `credit_limits` overrides and `opt_outs` | `{list:[Customer], partial:false}`. A Customer is `{id, name, phone, owed, credit_limit, due_0_30, due_31_60, due_over_60, last_sale_date, opted_out, over_limit, limit_source:"pos"\|"munshi"}`, where `id = customer_key(name, phone)` (draft `shopdata.customer_key`, URL-encoded by the client). |
| `GET /api/customers/{id}` | T | Agent `sales` filtered `customer_name = <name from key>` (limit 200, by date), plus confirmed cloud `entries` for this party | `{ledger:[{date,kind,ref,debit,credit,balance}]}`, newest first, with `balance` the running due. A POS sale gives `debit=total` and `credit=paid`. A cloud `payment_received` gives `credit=total` and kind "Payment received (Munshi)". |
| `POST /api/customers/{id}/credit-limit` | O | Cloud | Body `{limit: number ≥ 0, pin: "dddd"}`. PIN check results: `unset` → 409 "Set a PIN first"; `wrong` → 403; `locked` → 423. Writes the `audit_log` action `customer.credit_limit`. Returns `{ok:true}`. |
| `GET /api/reminders` | T | Cloud | `{items:[{id, customer, amount, status, when, channel:"WhatsApp"}]}`. `status` display strings: Scheduled, Sent, Delivered, Read, Not delivered, Waiting for WhatsApp setup, Opted out. `when` is a display string in the same style as the samples, and the raw time is also returned as `when_at`. |
| `POST /api/reminders` | W | Cloud and messaging | Body `{customer_id, message, send_at: null\|ISO\|"tomorrow HH:MM"}`. Steps: 1. resolve the customer phone through the agent (`customer_balances` for that name); 2. normalise to E.164 (`messaging.normalise_phone`); 3. if the number is opted out → 409; 4. if send_at is null and the provider is configured → send now; 5. if the provider is not configured → save with status `waiting_setup`; 6. clamp scheduled times to the quiet hours in settings; 7. at most `reminders.maxPerWeek` per customer per week → 429. Returns `{id,status}`. |
| `GET /api/entries?kind=sales\|purchases\|payments\|expenses` | T | sales: agent `sales` (limit 100) plus cloud; purchases: agent `purchases` plus cloud; payments and expenses: cloud | `{items:[{id,date,party,detail,total,paid,status,by,via}]}`. `status` is one of Paid, Part paid, On credit, Recorded, Waiting for approval, Undone. `via` is one of voice, tap, web, import, pos. Merged and sorted by date descending. |
| `POST /api/entries/draft` | W | Cloud and interpreter | Body `{text}` or `{fields:{type, party, item, quantity, unit, price, amount, note, method}}`. **Text:** run the assistant with the intent forced to entry; if the model finds no entry → 422 with the reply text. **Fields:** map `type` as sale→sale, purchase→purchase, payment→payment_received, paid→payment_made, expense→expense, with no model call. Returns the Draft object (same shape as in the `/api/ask` draft envelope). |
| `POST /api/entries/{id}/confirm` | W | Cloud | Status becomes `confirmed`, or `awaiting_approval` when the role is not owner and total > `approvalLimit`. Returns `{ok:true, status}`. Writes the audit action `entry.confirm`. |
| `POST /api/entries/{id}/undo` | W | Cloud | Allowed within `undoMinutes` (setting, default 10) of confirmation. Returns `{ok:true}`. |
| `GET /api/approvals` | T | Cloud | `{items:[{id,by,text,party,detail,amount,limit,when}]}`. `text` is `heard`; `when` is epoch seconds. |
| `POST /api/approvals/{id}` | O | Cloud | `{decision:"approve"\|"reject"}` → `confirmed` or `rejected`. Writes an audit entry. |
| `GET /api/stock` | T | Agent `stock` (limit 500) and `expiring_stock` (limit 500), plus pending cloud `stock_adjustments` | `{items:[{id,name,sku,category,unit,quantity,low_stock_level,price,next_expiry,batches:[{batch,expiry,left}],pending_change}], low:{rows:[..]}, expiring:{rows:[..]}}`. `id` is the sku, or the name when there is no sku. Batches are expiring rows grouped by `product_name`. |
| `POST /api/stock/adjust` | W | Cloud | `{product_id, change:number, reason}` → `{ok:true}`, with `pos_sync:"pending"`. |
| `GET /api/reports?period=this\|last` | T | Agent | `{sales:{current,previous,count,credit}, topProducts:[{name,value,quantity}], daily:[{date,value}] (last 14 days, zero-filled), slow:[{name,days,quantity,unit}], insights:[{id,tone:"ok"\|"warn"\|"owe",title,body,route}]}`. Slow movers are in-stock products with no `sale_items` in the last 30 days, ordered by days since last sale (looked back over at most 365 days), limit 8. Insights come from code, with **fixed English titles** so `t()` can translate them, and the numbers go in `body`. The rules are: customers over their limit, lots expiring within 7 days, low-stock count, and sales against last month (±15%). |
| `GET /api/explain?topic=&text=` | T | Composer `rephrase()` (numbers masked as `{nN}`) | `{text}`. When the model is not configured → **501**, so the client bridge keeps working. |
| `POST /api/import/preview` | W | `shopdata.parse_import` | Multipart `file` (CSV, ≤ 5 MB). Response `{id, file, found:{customers,products,sales}, mapping:[{source,target,sample,confidence:"high"\|"medium"}], issues:[{id,kind,text,count}]}`. These are the **shapes the import screen reads (F26)**, so adapt the draft's output to them. An `.xlsx` upload → 415 with "Save as CSV" guidance. **[R]** Do not add `openpyxl` for the pilot. |
| `POST /api/import/commit` | W | Cloud | `{id?}` → `{ok:true, created}`. |
| `POST /api/scan` | W | Primary model vision: an image part `data:image/...;base64`, ≤ 4 MB after the client downscales it to 1600 px | `{draft_id, page, rows:[{id,party,detail,amount,confidence}]}`. Saves one draft entry per row with source `scan`. `draft_id` confirms them all; FE-04 sends the kept row ids as `{keep:[ids]}` to `/api/entries/{draft_id}/confirm`. Requires a model with image input. **[A]** Image input was not confirmed for either `gpt-4o-mini` or `gpt-6-luna` in this research. Check the model page's input modalities and test with one khata photo before building the UI path. If neither supports images, return 501, and the scan screen falls back to its existing error state. |
| `GET /api/settings`, `POST /api/settings` | T / O | Cloud | GET returns the `DEFAULT_SETTINGS` keys plus `pinSet`. POST merges a partial patch (nested sections merged, unknown keys dropped) and returns the merged settings. |
| `POST /api/pin` | O | Cloud | `{pin:"dddd", current_pin?}`. The current PIN is required once a PIN is set. The PIN is stored as an scrypt hash; 5 failures lock it for 15 minutes. Returns `{ok:true}`. |
| `GET /api/team` | T | Cloud users and invites | `{items:[{id,name,role,phone,status:"Active"\|"Invited"\|"Disabled",last_active}]}`. `role` is a display label: Owner, Accountant, Salesman, Read-only. `last_active` is the latest session `created_at`. |
| `POST /api/team/invite` | O | Cloud and messaging | `{phone, role:"Salesman"\|"Accountant"\|"Read-only"}`. Creates an invite with a one-time code (hash stored, 7-day expiry) and sends it over WhatsApp when configured. `POST /api/team/join` (*public*, rate-limited) `{code, username, password}` creates the user. Returns `{ok:true, status:"sent"\|"waiting_setup", code?}`. The code is returned **only** when WhatsApp is not configured, so the owner can pass it on by hand. |
| `GET /api/activity` | T (O sees all users, others see their own) | `audit_log` and `ai_requests` for the tenant | `{items:[{id,at,who,kind:"question"\|"entry"\|"command"\|"undo"\|"security"\|"import",text,confirmed,model}]}` |
| `GET /api/plan` | T | Tenant and `query_log` | `{name, price, quota, used, renews, invoices:[]}`. `invoices` stays empty until billing exists, which is out of scope. |
| `GET /api/connections` | T | Messaging and settings | `{whatsapp:{linked, number, templates:[{name,status}]}, voice:{replyWithVoice, language}}`. `templates` come from the provider (Meta: `GET /{WABA_ID}/message_templates?fields=name,status`, cached for 1 hour). When nothing is configured: `linked:false, templates:[]`. |
| `POST /api/data/export` | O | Cloud | Returns the JSON export inline (`Content-Disposition: attachment; filename=munshi-export.json`): the shopdata export, memories (active), threads (titles and summaries) and the activity log. The UI's "we will message you" text still fits. |
| `POST /api/data/delete` | O | Cloud | `{pin}`. Deletes the tenant's cloud data (shopdata, memory `forget_user` for every user of the tenant, `ai_requests` content set to NULL) and writes an audit entry. It **does not** touch the POS database and **does not** delete the tenant or users. Returns `{ok:true}`. |
| `GET /api/memory?status=active\|pending` | T (own) | Memory | `{items:[{id,layer,key,content,status,confidence,source,updated_at,version}]}` |
| `POST /api/memory` | T | Memory | `{content, layer?:"semantic"\|"procedural"}`, saved as source user. Returns the created item. |
| `POST /api/memory/{id}/confirm` | T (own) | Manager | `{content?}` → `{ok:true}` |
| `POST /api/memory/{id}/forget` | T (own) | Manager | → `{ok:true}` |
| `GET /api/threads`, `GET /api/threads/{id}` | T (own) | Memory | Lists, or `{id,title,messages:[{role,content,created_at}],summary}` |
| `POST /api/feedback` | T | Telemetry and manager | `{request_id, kind:"up"\|"down"\|"correction", detail?}` |
| `GET /api/speech` | T | Speech | `{stt:{available,provider}, tts:{available,languages}}` |
| `POST /api/speech/synthesize` | T | Speech | `{text ≤ 2000, language, request_id?}` → audio bytes with the provider's content-type. Adds an `ai_calls` row (component `tts`) under `request_id` and updates `ai_requests.tts_ms`. Rate limit 30/min. Returns 501 when not configured. |
| `GET /webhooks/whatsapp` | *public* | Messaging | Meta verify handshake: return `hub.challenge` as text/plain, or 403. |
| `POST /webhooks/whatsapp` | *public* | Messaging | Verify `X-Hub-Signature-256` over the **raw** body; reject with 401 otherwise. Process statuses and inbound STOP. Always 200 quickly; do the work inline (it is small). |

### 2.3 New staff endpoints (`adminapi.py`, role S). These replace the samples in `admin/data.js`.

| Path | Response |
|---|---|
| `GET /api/admin/overview` | `{questionsToday, failedToday, p95Seconds, confirmRejectRate, series:[7 daily counts]}` from `ai_requests`, falling back to `query_log` for older rows |
| `GET /api/admin/messaging` | `{window:{delivered,read,failed} (rates over 7 days), templates:[{name,language,status,sent}], failures:[{when,shop,reason}]}` |
| `GET /api/admin/quality` | `{versions:{planner, catalogue, prompt, asr}, metrics:[{label,value,target,ok}]}`. `planner` is the primary model id, `prompt` is the SHA-256 prefix of the system prompt, and `asr` is the STT model. The metrics are understood rate (1 − corrections/total), confirmation rate, p95 reply time, entries rejected after read-back, and the latest eval pass rate. |
| `GET /api/admin/billing` | `{plans:[{name,price}] (from env MUNSHI_PLANS JSON), costPerTenant:[{name,cost,price}]}`. `cost` is converted to PKR with `MUNSHI_USD_PKR` (no default; if it is unset, show USD and say so). |
| `POST /api/admin/agents/rollout` | `{version,url,sha256}` (sha256: 64 hex characters; url: https). Sets `hub.update`, which offers the update to agents on their next connection. Writes the audit action `agent.rollout`. |

### 2.4 Request size limits
- Raise `client_max_size` to 11 MB.
- **Enforce 64 KB on JSON routes inside `_json_body`** by checking `request.content_length` before reading.
- The upload routes have their own limits: audio 10 MB, image 4 MB, CSV 5 MB.

---

## 3. AI pipeline specification

- **Code:** `reference_drafts/munshi_cloud/{aiconfig.py, llm.py, interpreter.py, assistant.py, language.py}`. The flow and the ADRs are in `02` §2 and §3.
- **Prompts:**
  - `interpreter.SYSTEM_PROMPT` (domain lexicon, intents, reply rules, injection guard);
  - `COMPOSE_SYSTEM` and `EXPLAIN_SYSTEM`;
  - `memory/manager.SYSTEM`;
  - `memory/compaction.SYSTEM`.
- Treat the prompts as versioned artifacts. Put them in `cloud/munshi_cloud/prompts/*.txt` and record the SHA-256 prefix in `ai_requests.prompt_version` (add this column).
- **Strict JSON schemas:** `INTERPRET_SCHEMA`, `COMPOSE_SCHEMA`, `OPS_SCHEMA`, `SUMMARY_SCHEMA`. OpenAI strict mode requires every property to be listed in `required` and `additionalProperties:false` on every object. The drafts comply, so keep it that way.

**Behaviour the implementation must meet (each item is tested in T-09):**
1. Urdu script in → Urdu script out. Roman Urdu in → Roman Urdu out. English in → English out. Punjabi in → Punjabi out (Shahmukhi when the input was Shahmukhi). Pashto in → Pashto out.
2. Code-switched input ("aaj ki sale kitni hui") is `ur`, and the answer comes back in Roman Urdu.
3. No figure in a `result` answer is absent from the result rows. The composer rejects any template with digits of its own.
4. A `chat` or `clarify` reply containing a figure (3 or more characters) that the user did not say is replaced by help text.
5. A low-confidence query returns `confirm`. "Yes" answers it **with no interpreter call** (assert 0 `interpreter` calls in the trace). "Change" marks the original request `user_corrected=1`.
6. A catalogue match with clear language makes 0 interpreter calls, and makes 0 composer calls when the language is English.
7. A spoken entry always returns `draft`. Nothing is saved until confirmation.
8. The interpreter is skipped when no LLM key is set, and the help text comes back in the detected language (graceful degradation).

---

## 4. Configuration (single source: `aiconfig.py`)

The full variable list with defaults is in `env.example`. These are the rules:

**Precedence**
- Order is environment variable, then the `MUNSHI_AI_CONFIG` JSON file, then the code default.
- The JSON file may not contain anything that looks like a key. It is rejected at load (the draft implements this).

**Variable names**
- Per-instance blocks: `MUNSHI_LLM_*` (primary), `MUNSHI_MEMORY_LLM_*` (Instance A2), `MUNSHI_COMPACTION_LLM_*` (Instance B).
- Fields in each block: `PROVIDER, MODEL, TEMPERATURE, MAX_OUTPUT_TOKENS, TIMEOUT_S, MAX_RETRIES, BASE_URL, CONTEXT_WINDOW, REASONING_EFFORT`.
- Speech blocks: `MUNSHI_STT_*` and `MUNSHI_TTS_*`, with fields `PROVIDER, MODEL, VOICE, LANGUAGE, RATE, AUDIO_FORMAT, TIMEOUT_S, REGION`. TTS also has `MUNSHI_TTS_ROUTES`.
- Policy: `MUNSHI_CONFIDENCE_{STT_MIN, LANGUAGE_MIN, INTERPRETATION_MIN, TRANSLATION_MIN, ALWAYS_CONFIRM_WRITES}`.
- Memory: `MUNSHI_MEMORY_{COMPACTION_THRESHOLD, COMPACTION_MAX_TOKENS, KEEP_RECENT_MESSAGES, CONTEXT_BUDGET_TOKENS, MANAGER_EVERY_N_TURNS, EPISODIC_TTL_DAYS, SESSION_TTL_HOURS, WORKING_TTL_MINUTES, PENDING_CONFIRMATION_BELOW}`.
- Privacy: `MUNSHI_PRIVACY_{LOG_CONTENT, RETENTION_DAYS, MEMORY_RETENTION_DAYS}`.

**Keys**
- Keys are read only from `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `XAI_API_KEY`, `AZURE_SPEECH_KEY`, the `WHATSAPP_*` and `TWILIO_*` variables, and `MUNSHI_DEV_*`.
- They are read at call time, never stored on objects, and never logged.

**Startup validation:** `python -m munshi_cloud check-config`
- prints `AIConfig.describe()`, which shows "configured" or "missing" and never values;
- makes one cheap authenticated call per configured provider:
  - OpenAI: `GET /v1/models/{model}`;
  - xAI: `GET /v1/tts/voices`;
  - Azure: `GET https://{region}.tts.speech.microsoft.com/cognitiveservices/voices/list`;
  - Meta: `GET /{PHONE_NUMBER_ID}?fields=display_phone_number`;
- exits non-zero if any configured provider fails.
- `serve` logs the same summary at startup but does not exit, so unconfigured features degrade.

---

## 5. Background jobs (`jobs.py`)

These are started from `create_app` with `app.on_startup` / `on_cleanup` as `asyncio` tasks. A tick never raises: catch, log, continue.

| Job | Interval | Work |
|---|---|---|
| reminders | 60 s | Take up to 50 due `reminders` (`status='scheduled' AND send_at<=now`). Skip opted-out numbers. Send through the provider. Set `sent`/`failed` and `provider_id`. Write `messages_log` (phone stored as a hash ref only). |
| retention | 24 h | `telemetry.purge()`, `memory.purge()`, expired `session_memory`, expired invites, audio files older than the retention setting. |
| weekly auto-reminders | 24 h at 10:00 shop time | For tenants with `reminders.autoWeekly`: customers with `due_over_60 > 0`, not opted out, under the weekly cap → schedule. Needs the agent online; skip the tenant otherwise. |

The shop timezone is `MUNSHI_TIMEZONE`, default `Asia/Karachi`, through `zoneinfo`. On Windows this needs the `tzdata` package. **[A]** Check whether it is installed; if not, add `tzdata` to the dependencies. It is the only new dependency in this blueprint.

---

## 6. Developer portal specification (branch `munshi/module/developer-portal`)

### 6.1 Placement
- `cloud/munshi_cloud/devportal/__init__.py` exposes `setup(app)`, which adds routes under `/api/dev/` and static files at `/dev/`, served with the same CSP.
- `cloud/munshi_cloud/static/dev/` holds `index.html`, `dev.css`, `main.js` and `views/*.js`. It **reuses** `/common/tokens.css`, `base.css`, `components.css` and `lib.js` (no duplication), with a denser, data-first layout.
- **Isolation:** separate login screen, separate token key (`munshi.dev.token` in sessionStorage), separate tables. A shop-app or staff token gets 401 on `/api/dev/*`.
- **Enabling:** the portal is active only when `MUNSHI_PLUGINS` contains `munshi_cloud.devportal` **and** `MUNSHI_DEV_PORTAL=1`. Optionally restrict it to `MUNSHI_DEV_ALLOWED_IPS` (CIDR list; requests from elsewhere get 404).

### 6.2 Authentication and RBAC
- `dev_users`: `id, username UNIQUE, password_hash (scrypt via security.py), role CHECK IN ('dev_viewer','dev_analyst','dev_admin'), active, failed_logins, locked_until, created_at`.
- `dev_sessions`: hashed tokens, **8-hour** TTL, revocable.
- Created with the CLI `python -m munshi_cloud create-developer --username X --role dev_admin`; the password comes from `MUNSHI_DEV_PASSWORD` or a prompt, minimum 12 characters.
- Lockout and the login rate limit are the same as for the app.

| Permission | dev_viewer | dev_analyst | dev_admin |
|---|---|---|---|
| Dashboards, aggregates, charts, evals | ✓ | ✓ | ✓ |
| Request list (metadata, redacted text) | | ✓ | ✓ |
| Request detail: redacted query and output, timings, calls, memory item ids | | ✓ | ✓ |
| **Raw content** (only if `LOG_CONTENT=full`) and retrieved memory text | | | ✓ (needs a `reason`, audited) |
| Run evals, change retention and log mode (`dev_settings`), manage developers | | | ✓ |

- `dev_audit`: `id, actor_id, action, target, reason, ip, created_at`. It is append-only, with triggers like `audit_log`.
- Every `dev_admin` content view, settings change, eval run and user change writes a row.

### 6.3 API (all GET unless noted; filter parameters `from, to, user, tenant, model, provider, status, language, channel, q (search in redacted query), page, page_size ≤ 200`)

| Path | Returns |
|---|---|
| `POST /api/dev/auth/login`, `POST /api/dev/auth/logout`, `GET /api/dev/me` | Auth |
| `GET /api/dev/summary` | KPIs for the range: requests, errors, error rate, p50/p95 TTFT, p50/p95 total, tokens in/out, cost, confirmation rate, correction rate, STT avg confidence, compaction runs |
| `GET /api/dev/timeseries?metric=requests\|tokens\|cost\|ttft_p95\|latency_p95\|errors&bucket=hour\|day` | `[{t, value, by?:{model}}]` |
| `GET /api/dev/requests` | Paged list: `id, created_at, user, tenant, thread_id, channel, language, status, model, input_tokens, output_tokens, ttft_ms, total_ms, retries, needed_confirmation, user_corrected` |
| `GET /api/dev/requests/{id}` | The row plus `calls[]` (from `ai_calls`) and the config snapshot (model, temperature, prompt_version). Memory used: ids for analysts, content for admins with a `reason`. Content is redacted unless the caller is an admin and the mode is `full`. |
| `GET /api/dev/usage/users`, `/usage/models`, `/usage/components` | Token and cost aggregates (components: interpreter, composer, memory_manager, compaction, stt, tts, vision) |
| `GET /api/dev/performance` | p50/p95/p99 of ttft, total, stt_ms, tts_ms, memory_ms, compaction_ms; failures by error class; retry histogram |
| `GET /api/dev/errors` | Grouped errors (status, component, first and last seen, count, sample request ids) |
| `GET /api/dev/quality` | Language-ID agreement (heuristic against model), STT and interpretation confidence distributions, confirmation and correction rates, memory effectiveness (used items rated helpful divided by rated), compaction quality (coverage, restored, compression) |
| `GET /api/dev/evals`, `GET /api/dev/evals/{run}`; `POST /api/dev/evals/run` (admin) | Eval history and details; a run starts in the background and returns its run id |
| `GET /api/dev/memory/compactions` | `compaction_runs` |
| `GET/POST /api/dev/settings` (admin) | `{log_content, retention_days}`. Overrides the environment at runtime and is audited. |
| `GET /api/dev/audit` (admin) | `dev_audit` |
| `GET /api/dev/stream` | Server-Sent Events: a new-request summary every 5 seconds (near real time). CSP `connect-src 'self'` already allows this. |

### 6.4 UI (premium, minimal, data-first; uses the existing tokens)
- **Views:**
  - Overview: KPI strip, requests and errors chart, latency p95 chart, token and cost by component.
  - Requests: a search bar plus a filter row, a virtualised table and a detail drawer with a timeline of calls.
  - Usage: per-user, per-model and per-component tables.
  - Performance.
  - Quality.
  - Evals.
  - Memory and compaction.
  - Errors.
  - Settings and audit (admin).
- **Charts:** inline SVG drawn by a small local `chart.js` module (line, bar, histogram). **No chart library**, because the CSP forbids external scripts.
- Use tabular numerals and monospace request ids, and support keyboard navigation.

### 6.5 Main-branch hook (the only portal-related code on main)
`app.py`:
```python
for name in filter(None, os.environ.get("MUNSHI_PLUGINS", "").split(",")):
    importlib.import_module(name.strip()).setup(app)
```
Put it after the core routes. A failed import must **fail startup loudly**: a misconfigured security plugin must not be silently skipped.

---

## 7. Security requirements (cross-cutting; each is verified in T-10)
1. Every new route uses `@requires(...)` with the roles in §2. Tenant scoping comes from `request[USER]["tenant_id"]`, **never** from the body. Each entry, reminder or memory lookup by id checks `tenant_id`, or `user_id` where it applies. Test: a second tenant gets 404 for every id-addressed route.
2. Shop data never reaches the model: the interpreter sees question, history and memory only, and the composer sees only the rows of the answer it is phrasing. Scan images are sent to the model, and the privacy note in settings already says so.
3. Prompt-injection posture:
   - The model output is JSON validated by schema.
   - Specs are re-validated by `validate_spec` (cloud) and by the agent.
   - The model cannot write: entries need human confirmation.
   - Memory ops are supervised by code, and secret-like content is refused (`_looks_secret`).
4. Webhooks: HMAC-verified using `hmac.compare_digest` over the **raw** body; the verify token is compared in constant time.
5. No secrets in logs:
   - `telemetry.scrub_secrets` on every stored error.
   - The logging formatter for `munshi.*` loggers redacts `Bearer …`, `sk-…` and `xai-…`. Add a `logging.Filter`.
6. The PIN uses an scrypt hash, with lockout after 5 failures for 15 minutes. It is required for credit limits and data deletion.
7. Uploads: size caps, MIME sniffing (magic bytes for PNG, JPEG, WEBP, webm, ogg, wav), and nothing written to disk except audio when retention is enabled, into a dedicated directory with random names.
8. Rate limits:
   - `/api/ask`, `/api/ask/voice`, `/api/speech/synthesize`: 30/min per user;
   - `/api/team/join` and `/api/dev/auth/login`: 10/min per IP;
   - webhooks: none (they are signed).
9. CSP stays `default-src 'self'` and adds only `media-src 'self' blob:`.
