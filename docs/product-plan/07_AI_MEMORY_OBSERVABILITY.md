# 07: AI execution tracing and memory observability

Goal (your words): per prompt, the query, the response, tokens, and **what was in each memory layer for that prompt**, kept **as a database** and shown on the developer dashboard. Decision U4: full content, encrypted, with redacted views for analysts and audited decryption for admins.

## 1. What is captured, per request
| Stage | Captured | Where |
|---|---|---|
| Intake | channel (app/mobile/whatsapp/desktop), user, shop, device, client version, language hint | `ai.requests` |
| Speech | provider, model, audio seconds, STT confidence, transcript | `ai.requests`, `ai.calls(component='stt')` |
| Language | heuristic guess, model guess, combined result, confidences, romanized flag | `ai.requests` |
| Memory read | the exact context package sent to the model, **by layer**: procedural, thread (summary + recent messages), semantic, episodic, session, working; item ids with their **version numbers**; scores; token cost per section; budget | `ai.context_snapshots` + `ai.context_items` |
| Prompt construction | prompt template name and version hash, the full message array sent for each model call (system, history, context, user), parameters (model, temperature, reasoning effort, max tokens, response format) | `ai.prompt_snapshots` |
| Model calls | provider, model, status, tokens: input, **cached input**, output, **reasoning**, audio; TTFT, total time, retries, cost; raw structured output | `ai.calls` |
| Interpretation | intent, spec or entry draft, interpretation/translation confidence, confirmation reason | `ai.requests` |
| Tool calls | catalogue match or relay query: dataset, fields, filters (spec), approval path (strict local / remote / trusted), approval wait time, row count, truncated flag, Core latency; values used by the composer (see Q-A3) | `ai.tool_calls` |
| Answer | composed text, template id, language, TTS provider and characters | `ai.requests` |
| Memory write | every create/update/supersede/delete/reject/pending caused by this request or by the supervisor run it triggered: layer, key, before/after content and version, actor, reason, confidence | `ai.memory_events` |
| Working/session changes | state before and after (JSON diff) | `ai.memory_events(layer='working'|'session')` |
| Compaction | the existing `compaction_runs` plus the before/after summary text | `ai.compaction_runs` (moved) |
| Pipeline timing | per stage: start offset and duration | `ai.stage_timings` |

## 2. Encryption model
- Each content column is a pair: `<name>_ct bytea` (AES-256-GCM ciphertext; AAD = `request_id|column`) and `<name>_red text` (redacted with the existing `redact()` at write time, extended for names in the shop's customer list where available). Columns without a `_red` twin are never shown to analysts.
- The data key is generated per month through KMS `GenerateDataKey` on CMK `munshi/ai-content`. The wrapped key is stored in `ai.content_keys(month, wrapped_key, key_id)`. The plaintext data key is held in process memory for that month only.
- Decryption happens only in the API process for an admin request carrying a reason (≥ 8 characters, existing rule). It writes `ops.team_audit(action='content.reveal', target=request_id, reason)` before returning.
- Retention: a nightly worker job sets `*_ct = NULL` for rows older than `retention_days` (default 30, from portal settings). Redacted twins and metrics are kept for the metrics retention (13 months).
- `log_content` modes stay: `full` (new default, per U4) = ciphertext + redacted; `redacted` = redacted only; `none` = metadata only. The portal setting switches modes for new rows.

## 3. Tables (`ai` schema, PostgreSQL, monthly partitions)
```sql
ai.requests(id text pk, created_at timestamptz, tenant_id uuid, shop_id uuid, user_id uuid, device_id uuid, session_id uuid, thread_id uuid,
  channel text, client_version text, language text, language_confidence real, romanized bool, stt_confidence real,
  interpretation_confidence real, translation_confidence real, needed_confirmation bool, confirmation_reason text,
  user_corrected bool, feedback text, route text check (route in ('catalogue','model','entry','explain','confirm','error')),
  status text, error_code text, error_red text,
  query_ct bytea, query_red text, transcript_ct bytea, transcript_red text, interpretation_ct bytea, interpretation_red text,
  output_ct bytea, output_red text, key_month date,
  input_tokens int, cached_input_tokens int, output_tokens int, reasoning_tokens int, audio_seconds real, tts_chars int,
  memory_tokens int, compaction_tokens int, context_tokens int, cost_usd numeric(12,6),
  ttft_ms int, total_ms int, stt_ms int, tts_ms int, memory_ms int, relay_ms int, approval_wait_ms int, compaction_ms int, retries int,
  prompt_version text, model text, provider text, temperature real,
  search_tsv tsvector)                                         -- built from *_red only
ai.calls(id bigint pk, request_id text, created_at, component text, provider, model, status, input_tokens, cached_input_tokens,
  output_tokens, reasoning_tokens, audio_seconds, units, ttft_ms, total_ms, retries, cost_usd, error_red text,
  prompt_snapshot_id bigint, response_ct bytea, response_red text)
ai.prompt_snapshots(id bigint pk, request_id text, call_id bigint, template text, template_hash text,
  params jsonb,                                                -- model, temperature, max tokens, response format name
  messages_ct bytea, messages_red jsonb, token_estimate int)
ai.context_snapshots(request_id text pk, budget_tokens int, used_tokens int, build_ms int,
  sections jsonb,                                              -- {"procedural":{"lines":3,"tokens":40}, ...}
  text_ct bytea, text_red text)
ai.context_items(request_id text, layer text, item_id text, item_version int, score real, tokens int, rank int,
  primary key (request_id, item_id))                           -- content is reconstructable from memory_versions by (item_id, version)
ai.memory_events(id bigint pk, request_id text, run_id text, at timestamptz, tenant_id uuid, user_id uuid,
  layer text check (layer in ('semantic','episodic','procedural','thread','working','session')),
  op text check (op in ('create','update','supersede','delete','reject','pending','approve','expire','compact','read')),
  item_id text, key text, version_before int, version_after int,
  before_ct bytea, after_ct bytea, before_red text, after_red text,
  actor text check (actor in ('manager','user','system','compaction')), reason_red text, confidence real)
ai.tool_calls(id bigint pk, request_id text, kind text check (kind in ('catalogue','relay_query','entry_draft','explain')),
  dataset text, spec jsonb,                                    -- spec values pass redact() before storage
  approval_path text, approval_wait_ms int, row_count int, truncated bool, core_ms int, status text, error_code text,
  composer_inputs_ct bytea)                                    -- per Q-A3
ai.stage_timings(request_id text, stage text, start_ms int, duration_ms int, primary key (request_id, stage))
ai.compaction_runs(...)                                        -- current columns + summary_before_ct, summary_after_ct
ai.content_keys(month date pk, wrapped_key bytea, kms_key_id text, created_at)
```
**Memory as a database:** the memory tables themselves (`memory_items`, `memory_versions`, `threads`, `thread_messages`, `thread_summaries`, `session_memory`, `memory_feedback`) move to schema `mem` in PostgreSQL with content encrypted the same way (`content_ct` + `content_red`). This means "what was in semantic memory for prompt X" is answerable exactly: `ai.context_items(request X)` → `(item_id, version)` → `mem.memory_versions`. Working and session state at request time are stored in `ai.memory_events(op='read', layer='working'|'session', after_ct=state)`.

## 4. Code changes (cloud), precisely
1. `llm.py`: parse `usage.prompt_tokens_details.cached_tokens`, `usage.completion_tokens_details.reasoning_tokens` and audio fields into `LLMResult`/`CallRecord`; price cached input separately (`TOKEN_PRICES` gains a cached-input price per model, configurable).
2. `llm.py`: `LLMClient.complete` hands the final message array and params to a `Trace.prompt(...)` hook. The hook stores the snapshot only if the trace is "recording" (always, for requests).
3. `memory/manager.py`: `build_context` returns `ContextPackage` with per-section lines, item ids, **versions** and scores (add the fields; keep the existing text output unchanged for the model).
4. `memory/store.py`: every mutating method takes an optional `event_sink` and emits `memory_events` with before/after.
5. `assistant.py`: create a `RequestRecorder` at the start of `handle`; pass it through STT, language, memory, interpreter, relay, composer, the supervisor trigger; `_finish` flushes it in one transaction.
6. `telemetry.py`: `record` becomes the writer for the new tables. Keep `usage_for_plan` (Abdul) working: it reads `query_red` for the user's own recent questions (or decrypts the caller's own question only; see Q-A2).
7. Background supervisor and compaction: their runs carry the triggering `request_id` (already partly done via `record_background`) and emit `memory_events` with `run_id`.
8. Performance budget: recording adds at most 5 ms p95 to request overhead and stays off the hot path. Content is encrypted in a thread pool, and inserts are batched into one transaction at `_finish`. Measured with the existing `bench`.

## 5. Developer dashboard additions (team console)
- **Request detail (extends the existing drawer):** stage timeline (waterfall from `stage_timings`); prompt tab (per call: template, params, messages, redacted or revealed); context tab (sections by layer with token bars, item ids linking to the memory explorer at that version); memory changes tab (diff before/after per event); tool calls tab (spec, approval path, wait, rows); tokens tab (input/cached/output/reasoning/audio, cost formula shown).
- **Memory explorer:** per tenant and user: current items by layer and status, version history, events timeline, the requests that read each item, helpful/unhelpful counts. Analyst = redacted; admin = reveal with reason.
- **Token and cost analytics:** split by component and model, cached-token share, reasoning tokens, cost per channel, per shop, per day; budget alerts (daily cost above a threshold → console alert).
- **Benchmarks:** existing evals and `bench`, plus a scheduled nightly offline eval run with trend charts; model-migration comparison view (two runs side by side by category).
- **Exports:** CSV of redacted metrics for a filter (admin only, audited). No raw-content export.

## 6. Acceptance criteria
- For a request with memory hits in at least 4 layers, the dashboard shows each layer's exact text, and `ai.context_items` + `mem.memory_versions` reproduce the context text byte for byte (automated test).
- A memory update caused by request X appears in `ai.memory_events` with correct before/after versions (test).
- Cached and reasoning tokens are recorded when the provider returns them (fake-provider test with the OpenAI usage shape).
- An analyst sees only `_red` fields; an admin reveal writes the audit row before the data is returned (test).
- Content older than the retention setting has `*_ct IS NULL` after the purge job (test with a frozen clock).
- Overhead: `bench` p95 pipeline overhead with recording ≤ the current 2.9 ms + 5 ms (measured, reported).
