# 04 — Implementation tasks, dependency graph and sequence

**Working rules for the implementer:**
1. **Git:** the owner's standing rule is **do not commit, do not push**. Leave every change in the working tree; the owner reviews and commits.
2. **Inspect first:** read the "Inspect" files before changing anything.
3. **Draft code:** `docs/blueprint/reference_drafts/munshi_cloud/` contains untested drafts written during planning. **Copy, then correct per `03` §1.4.** Do not import from the docs folder.
4. **Testing after every task:**
   - run `.venv/Scripts/python -m pytest -q`;
   - the baseline is **106 passed, 4 skipped**, and it must never go down;
   - new tests are added per task.
5. **Frontend:** only the FE-xx edits listed in `01_FRONTEND_CRITIQUE.md` §E. No restyling, no restructuring.
6. **Unverifiable work:** if something can't be verified without credentials, say so in the status file. Never report it as passing.

---

## Dependency graph

```
T-00 ─► BE-01 ─► BE-02 ─────────────────────────────────────────────┐
          │                                                         │
          └─► AI-01 ─► AI-02 ─► AI-03 ─┬─► AI-04 ─► T-04            │
                                        │      │                     │
                                        │      ▼                     │
                                        ├─► AI-06 ─────► AI-05 ◄─────┤ (AI-05 needs AI-04, AI-06, AI-07(stt), BE-03)
                                        ├─► AI-07 ──────────┘        │
                                        └─► BE-03 ─┬─► BE-04 ─► BE-05│
                                                   ├─► BE-06 ─► BE-07│
                                                   ├─► BE-08 ◄───────┘ (needs BE-02 roles)
                                                   ├─► BE-09
                                                   └─► BE-10 (needs AI-02 for scan)
 Backend complete ─► FE-01..FE-09 (FE-05 needs AI-05; FE-06 needs AI-07)
 AI-03 + AI-06 ─► DP-00 (main hook) ─► [owner commits main] ─► DP-01 ─► DP-02 ─► DP-03 ─► DP-04 ─► DP-05
 Everything ─► T-09 (evals) ─► T-10 (contract and security) ─► T-11 (performance) ─► T-12 (docs)
```

**Can run in parallel** once AI-03 is done, because each touches different files:
- {AI-04, AI-06, AI-07};
- {BE-03 → BE-04, BE-05, BE-06/07, BE-08, BE-09, BE-10}.

`api.py` and `app.py` are **shared files**. Serialise the edits to them: each task adds its routes through its own `add_*_routes(app)` function in its own module, and `app.py` calls them. That keeps conflicts down to one line per task.

**Must be sequential:**
- BE-01 → BE-02 (the migration framework comes first);
- AI-01 → AI-02 → AI-03;
- AI-05 last among the AI tasks;
- DP-01 only **after the owner commits** the main-line work, because the portal branch is cut from that commit.

---

## Phase 0

### T-00 — Baseline and environment
- **Do:**
  1. Run the tests and record the counts.
  2. Confirm FTS5 is available: `select sqlite_compileoption_used('ENABLE_FTS5')` must return 1. It was 1 in planning, on SQLite 3.42.0.
  3. Run `python -c "import zoneinfo; zoneinfo.ZoneInfo('Asia/Karachi')"`. If it fails, `pip install tzdata` and note it in the dependencies.
  4. Copy `docs/blueprint/env.example` to the repo root as `.env.example`, and confirm that `.gitignore` excludes `.env`.
- **Accept when:** the counts are recorded in the status file, and the `tzdata` decision is recorded.

## Phase 1 — Foundations (sequential)

### BE-01 — Migration framework
- **Inspect:** `store.py`, `tests/test_end_to_end.py` (fixtures).
- **Modify:** `store.py`. Add `extend()` and `migrate()` per `03` §1.1, plus the `schema_migrations` table.
- **Test:** `cloud/tests/test_store_migrations.py` must show that:
  - migrations apply once and are idempotent on re-open;
  - a failing migration rolls back and leaves no version row.
- **Accept when:** existing tests pass and the new tests pass.

### BE-02 — `salesman` role and user profile columns
- **Modify:**
  - `store.py`: migration 1 (users rebuild, `03` §1.1) and migration 2 (`phone`, `display_name`);
  - `api.py`: `TENANT_ROLES` gains `salesman`.
- **Test:**
  - migrating a database that already holds users and sessions keeps every row and every foreign key (`foreign_key_check` returns nothing);
  - a salesman can log in and ask;
  - a salesman gets 403 on staff routes.
- **Accept when:** an old `.dev/cloud.sqlite` copy opens and migrates cleanly.

### AI-01 — Central AI configuration
- **Create:** `cloud/munshi_cloud/aiconfig.py`, copied from the draft, then:
  - add `reasoning_effort` to `ModelConfig`;
  - add `compaction_max_tokens=8000` to `MemoryConfig`;
  - add `routes` to the TTS config;
  - add `MODEL_CAPS`;
  - keep the rule that a key in the JSON file is rejected.
- **Modify:** `__main__.py`. Add the `check-config` command (`03` §4).
- **Test:** `cloud/tests/test_aiconfig.py`:
  - env overrides the file, and the file overrides defaults;
  - the memory and compaction instances inherit the primary provider and model unless overridden;
  - `describe()` never contains a key value (set a fake key, assert it does not appear);
  - type coercion works for float, int and bool.
- **Accept when:** `check-config` with no keys prints every provider as "missing" and exits 0. With a deliberately wrong key it exits non-zero.

### AI-02 — Provider-independent LLM client
- **Create:** `llm.py` from the draft, with these changes:
  - apply `MODEL_CAPS`;
  - `logprobs: true` plus `top_logprobs: 0` when the model supports it, so `LLMResult.logprobs` is populated;
  - catch `json.JSONDecodeError` inside the stream loop and treat it as retryable;
  - add a `logging.Filter` that redacts secrets (`03` §7.5), installed in `configure_logging()`.
- **Test** with `aiohttp.test_utils.TestServer` as a fake OpenAI endpoint, no network:
  - streaming text is assembled correctly;
  - TTFT is measured;
  - usage is read from the final chunk;
  - 429 with `retry-after` is retried and the retry count recorded;
  - 400 → `LLMRejected` with no retry;
  - a refusal delta → `LLMRejected`;
  - a missing key → `LLMNotConfigured`, and the HTTP server is never called;
  - `temperature` is omitted for a caps-false model.
- **Accept when:** these tests pass with no network access.

### AI-03 — Request telemetry
- **Create:** `telemetry.py` from the draft.
- **Modify:** `app.py`. Create `Telemetry` in `create_app` and run `purge()` at startup.
- **Test:**
  - redaction of PK phone formats (`0300-1234567`, `+92 300 1234567`), CNIC, email, card-like numbers, `sk-…` and `Bearer …`;
  - `none` mode stores NULL content;
  - `full` mode still scrubs secrets;
  - `purge` removes old rows;
  - `record` writes the request and its calls in one transaction.

## Phase 2 — Features (parallel where the graph allows)

### AI-04 — Language identification and interpreter
- **Create:** `language.py`, `interpreter.py`, and `prompts/` (move the prompt strings into `.txt` files and load them at import; compute `PROMPT_VERSION` as their SHA-256 prefix).
- **Delete:** `planner.py`, after T-04 has moved its tests. `catalogue.py` and `answers.py` stay unchanged.
- **Test** (`cloud/tests/test_language.py`, `test_interpreter.py`, with a fake `LLMClient`):
  - detection table: Urdu script, Roman Urdu, English, Shahmukhi Punjabi, Roman Punjabi, Pashto script (with Pashto-only letters), Roman Pashto, mixed. At least 40 sentences, in `cloud/tests/data/language_cases.jsonl`;
  - `combine()` agreement and disagreement rules;
  - `to_interpretation` for every intent;
  - `fill_template` rejects ASCII, Arabic-Indic (٠-٩) and Extended Arabic-Indic (۰-۹) digits, and rejects out-of-range placeholders;
  - `rephrase` round-trips numbers.
- **Accept when:** the language detector reaches ≥ 90% on the case file, measured in the test.

### T-04 — Migrate the old planner tests
- **Modify:**
  - `conftest.py`: add a `FakeLLM` that implements `complete()` with canned JSON and records its calls. Keep `FakeAnthropic` only if still used.
  - `cloud/tests/test_query_layer.py`, `tests/test_end_to_end.py`, `tests/test_live_llm.py`: replace Planner usage with the Assistant/Interpreter and `FakeLLM`.
  - Rename the `live_llm` marker to "calls the real configured provider (needs its key)". Live tests are skipped without `OPENAI_API_KEY`.
- **Accept when:** every end-to-end scenario that existed before still exists and passes.

### AI-06 — Memory: store, Instance A (retriever and supervisor), Instance B (compaction)
- **Create:** `memory/__init__.py`, `memory/store.py`, `memory/manager.py`, `memory/compaction.py` from the drafts, with the corrections in `03` §1.4: FTS5 retrieval and the min(ratio, max tokens) trigger.
- **Test** (`cloud/tests/test_memory.py`):
  - **Layers:** add, update (version increments, `memory_versions` row), delete; episodic TTL expiry; session TTL; working TTL; `forget_user` removes every layer.
  - **Retrieval:** FTS5 finds Urdu-script and Roman memories; the token budget is respected (package tokens ≤ budget); procedural items come first; `mark_used` is updated.
  - **Supervision** (`apply`):
    - duplicates merge (similarity ≥ 0.9 → reinforce);
    - a contradiction with a user-confirmed item → `pending`;
    - low confidence → `pending`;
    - sensitive → `pending`;
    - secret-like content is refused;
    - deleting a user-confirmed item turns into a pending "Forget:" item;
    - the 200-item cap is enforced.
  - **Human in the loop:** confirming a pending item supersedes the old one; reject; confirming a "Forget:" item deletes its target.
  - **Feedback loop:** three "down" ratings with zero "up" → item goes to `pending`.
  - **Compaction:**
    - the trigger fires at `min(0.6×window, max_tokens)` (use `context_window=2000` in tests);
    - the last 6 messages stay live, and the rest are flagged and not deleted;
    - the summary version increments;
    - the preservation guard restores a dropped instruction;
    - coverage is computed;
    - a malformed model output is retried once, then the run is `failed` and the messages are untouched;
    - the backoff is respected;
    - at the hard limit with the model failing → `fallback` summary, nothing invented (it contains only the owner's own words);
    - compaction facts reach memory through `ingest_candidates`.
  - **Continuity across sessions:** a preference stated in thread 1 / session 1 appears in the context package for thread 2 / session 2.
- **Accept when:** all of the above pass with `FakeLLM`.

### AI-07 — Speech providers and routing
- **Create:** `speech.py` from the draft, with the corrections in `03` §1.4.4 (TTS routes, STT routing by voice-language setting, `gpt-transcribe` defaults, OpenAI TTS marked deprecated).
- **Routes:** add `GET /api/speech`, `POST /api/speech/synthesize`, `POST /api/ask/voice` (the last one is wired in AI-05).
- **Test** with `TestServer` fakes for the xAI, Azure and OpenAI endpoints:
  - multipart field order (`file` last, the xAI requirement);
  - the confidence mean is taken over word confidences;
  - Azure SSML escapes `<&>` in the text;
  - routing picks Azure for `ps` when configured and xAI otherwise;
  - not configured → `SpeechNotConfigured` → 501;
  - size limits.
- **Accept when:** no network calls are made in tests, and every provider's request shape matches `02` §ADR-10 exactly.

### AI-05 — Assistant pipeline and confirmation gate (human in the loop)
- **Inspect:** `api.py ask()`, `gateway.py query()`, `answers.py`.
- **Create:** `assistant.py` from the draft, then:
  - apply the reply-language order (`03` §1.4.6);
  - compute interpretation confidence as `min(self_report, p(intent token))` when logprobs are available, and label it as measured in `confidence.interpretation.source`;
  - schedule background tasks with `Assistant.drain()` on shutdown (`app.on_cleanup`).
- **Modify:** `api.py`. `ask()` delegates to `Assistant.handle`, maps `status_code`, and adds the `/api/ask/voice` multipart handler. Keep the quota and rate limits.
- **Test** (`cloud/tests/test_assistant.py`, with `FakeLLM` plus the real `AgentHub` from the e2e fixtures): every behaviour in `03` §3 items 1 to 8, plus:
  - a pending confirmation expires after the working TTL;
  - a "Change" correction writes a `memory_feedback` row;
  - quota exhaustion → 402;
  - offline agent → 503 with the answer in the user's language.
- **Accept when:** all `03` §3 behaviours are asserted.

### BE-03 — Cloud journal core: settings, PIN, entries, approvals
- **Create:** `shopdata.py` from the draft. `shopapi.py` with `add_shop_routes(app)` provides `GET/POST /api/settings`, `POST /api/pin`, `POST /api/entries/draft`, `/confirm`, `/undo`, `GET /api/approvals`, `POST /api/approvals/{id}`.
- **Test:**
  - settings: nested merge, unknown keys dropped, wrong types dropped;
  - PIN: set, change (requires the current PIN), lockout after 5;
  - a fields-draft for each type;
  - a salesman's entry above the limit → `awaiting_approval`, and the owner approves;
  - undo outside the window → 409;
  - every id route isolated by tenant.

### BE-04 — Live reads through the agent
- **Add to `shopapi.py`:** `/api/today`, `/api/setup`, `/api/customers`, `/api/customers/{id}`, `/api/stock`, `/api/reports`, `/api/entries` (merging POS and cloud rows).
- Each spec is built in code and passed through `validate_spec`. The specs are listed in `03` §2.2.
- **Test:** against the real NexoPOS database fixture (`shop_db`) through a connected agent (copy the e2e fixture pattern):
  - response key sets equal the contract;
  - `query_log` is **not** written (quota unaffected);
  - offline → 503.

### BE-05 — Explain
- `GET /api/explain` (`03` §2.2).
- **Test:** numbers are preserved, and the endpoint returns 501 without a model.

### BE-06 — WhatsApp provider and webhooks
- **Create:** `messaging.py` (draft: Meta and Twilio adapters, `normalise_phone`) and `webhooks.py` (GET verify, POST signed events).
- **Test:**
  - a valid signature → 200 and the reminder status is updated;
  - an invalid or missing signature → 401;
  - the verify handshake returns the challenge, and a wrong token → 403;
  - inbound STOP, BAND and بند → opt-out;
  - the request body sent to Meta matches the template-message shape in `02` ADR-12;
  - phone normalisation table (`0300…`, `+92…`, `0092…`, `3…`).

### BE-07 — Reminders and jobs
- **Create:** `jobs.py` (`03` §5). Add `GET/POST /api/reminders` to `shopapi.py`.
- **Test:**
  - `send_at` parsing: null, ISO, and `tomorrow 10:00` in Asia/Karachi;
  - quiet-hours clamp;
  - weekly cap → 429;
  - an opted-out number → 409;
  - not configured → status `waiting_setup`;
  - the job sends due reminders through a fake provider and records `messages_log` with the phone stored as a hash only;
  - retention purge.

### BE-08 — Team, invites, activity, plan, connections
- **Routes:** `/api/team`, `/api/team/invite`, `/api/team/join` (public, rate-limited), `/api/activity`, `/api/plan`, `/api/connections`.
- Map role labels to ids per F24.
- **Test:**
  - invite → join creates a user with the right role;
  - an expired or used code → 401;
  - the code is returned only when WhatsApp is not configured;
  - a non-owner gets only their own activity.

### BE-09 — Export, delete and staff extras
- **Routes:** `/api/data/export`, `/api/data/delete`. Create `adminapi.py` with `/api/admin/overview`, `messaging`, `quality`, `billing`, `agents/rollout`.
- **Test:**
  - delete requires the PIN and leaves the users and tenant in place;
  - after delete, export is empty;
  - rollout validates sha256 and https, and the next agent connection receives the offer (use the e2e harness);
  - the staff routes return the exact keys `admin/data.js` reads.

### BE-10 — Import and scan
- **Routes:** `/api/import/preview` (multipart CSV, response shapes per F26), `/api/import/commit`, `/api/scan` (vision draft).
- **Test:**
  - CSV with English headers, with Urdu headers, `;`-delimited, with a BOM, with bad numbers (an issue is reported), and `.xlsx` → 415;
  - scan with a fake vision reply creates drafts, and confirm with `keep` saves only the kept rows.

## Phase 3 — Frontend integration

FE-01 to FE-09 exactly as in `01_FRONTEND_CRITIQUE.md` §E.

After each one:
1. Run `node --check` on every changed module.
2. Run `tests/test_frontend_assets.py` (imports resolve, CSP-safe, Urdu coverage).
3. Run a browser pass on the affected screens with the built-in browser:
   - desktop at 1280 px;
   - phone at 375 px;
   - dark mode;
   - Urdu RTL.
4. Confirm no screen shows the "Preview" tag once its endpoint exists.

## Phase 4 — Developer portal

- **DP-00 (main):** the plugin hook in `app.py` (`03` §6.5).
  - **Test:** an empty `MUNSHI_PLUGINS` does nothing; a bad module name makes startup fail.
  - **🛑 CHECKPOINT:** ask the owner to review and commit the main-line work (Phases 1–3 plus DP-00).
- **DP-01:** create the branch and worktree: `git worktree add "../munshi-worktrees/developer-portal" -b munshi/module/developer-portal main`. Run `git status` and `git worktree list` first, and **never** reuse an existing path. Then add `devportal/__init__.py`, `auth.py` (dev_users, dev_sessions, RBAC decorator `requires_dev(role)`), the audit table with triggers, and the `create-developer` CLI.
- **DP-02:** the `/api/dev/*` endpoints (`03` §6.3), with percentiles computed in SQL using window functions (SQLite 3.25+), plus SSE.
- **DP-03:** the `static/dev/` UI (`03` §6.4) and its SVG chart module.
- **DP-04:** settings overrides (`log_content`, `retention_days` read by `Telemetry` at runtime) and the eval-run trigger.
- **DP-05:** tests:
  - the RBAC matrix (every route × every role);
  - app and staff tokens rejected;
  - a content view without `reason` → 400, and with it → an audit row;
  - redaction on by default;
  - IP allow-list;
  - SSE emits;
  - `dev_audit` is append-only;
  - plus a browser pass.
- **Branch rule:** do not merge into main. Do not push.

## Phase 5 — Quality, measurement and handover

- **T-09:** evals (see `05_TESTING_AND_EVALS.md`).
- **T-10:** `tests/test_contract.py` (`03` key sets for every endpoint) and `tests/test_security.py` (`03` §7, each item).
- **T-11:** performance measurement (`05` §4). Record the numbers in the status file, with conditions: machine, model, network.
- **T-12:** update `MUNSHI_IMPLEMENTATION_STATUS.md`. Add a section; don't overwrite the existing ones. Cover:
  - each task's state, using the five labels: implemented and tested / awaiting credentials / partial / not implemented / blocked;
  - the exact files changed;
  - test counts;
  - eval and performance results;
  - known limitations.
  Also update the frontend CONTRACT comment (FE-02).

## Suggested mapping onto the existing module branches (the owner decides when committing)

| Branch | Tasks |
|---|---|
| `munshi/module/auth-multitenancy` | BE-01, BE-02 |
| `munshi/module/ai-query` | AI-01 to AI-07, T-04 |
| `munshi/module/agent-gateway` | BE-04 |
| `munshi/module/admin-dashboard` | BE-09 staff routes, the admin frontend |
| `munshi/module/mobile-frontend` | FE-01 to FE-09 |
| `munshi/module/testing-deployment` | T-09 to T-12, `.env.example`, docs |
| New `munshi/module/messaging` | BE-06, BE-07, BE-08 (optional) |
| New `munshi/module/developer-portal` | DP-01 to DP-05 (required separate branch) |
