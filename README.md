# POS AI Assistant 🤖

**Natural-language analytics for your POS — in English, Urdu script (اردو) and Roman Urdu.**

Two ways to use it:

1. **Integrated into UniversaPOS (recommended)** — an "AI Assistant" page inside
   the POS app. Auth-scoped to the logged-in user's business automatically.
   See [UniversaPOS integration](#universapos-integration) below.
2. **Standalone** — its own chat UI at `http://127.0.0.1:8610`.

Ask questions like:

| English | اردو | Roman Urdu |
|---|---|---|
| What was yesterday's sales total? | کل کی فروخت کتنی تھی؟ | kal ki sale kitni thi? |
| Which product sells the most? | سب سے زیادہ فروخت والا پروڈکٹ کون سا ہے؟ | sabse zyada bikri wala saman? |
| Which items are out of stock? | اسٹاک ختم ہونے والے پروڈکٹس دکھاؤ | khali stock wale products dikhao |
| Who still owes me money? | کس کس کا بقایا باقی ہے؟ | kis kis ka baqaya hai? |

The AI **answers in the same language you asked in**.

---

## UniversaPOS integration

pos-ai is wired directly into the UniversaPOS app:

| Piece | File |
|---|---|
| AI endpoints (auth-protected) | `universapos/app/routers/ai.py` |
| Chat page in the POS UI | `universapos/frontend/src/pages/AiAssistantPage.jsx` (menu: **Operations → AI Assistant**) |
| Frontend API functions | `endpoints.aiStatus / aiAsk / aiSetKey` |

How it works:

- `universapos/app/routers/ai.py` imports the `pos_ai` package from the sibling
  folder and calls `pipeline.ask(question, business_id=biz_id(user))` — the
  business scope comes **from the session**, so tenant isolation is enforced by
  the POS auth itself (no dropdown, no way to query another shop).
- Only signed-in users can ask (`current_user`); unauthenticated → 401.
- The OpenAI key can come from `universapos/.env` / the `OPENAI_API_KEY`
  environment variable **or**
  be saved by the Owner on the AI Assistant page (`POST /api/ai/key`, stored in
  the settings table, never returned to any client — the generic
  `GET /api/settings` response filters `openai_*` keys out).
- The engine binds to the app's own SQLite file (`app.db.DB_PATH`), so it
  follows `POS_DATA_DIR`. MySQL/PostgreSQL backends are not supported by the
  AI engine yet — `/api/ai/status` reports `enabled: false` in that case.
- Install note: `openai` was added to universapos' `requirements.txt`.

Owner key setup without env vars: open **AI Assistant** in the POS, paste the
key, press **Save key**.

---

## Standalone mode

Run the assistant as its own service with its own chat UI:

```bash
cd /home/adbul-rehman/Documents/Product/pos-ai
source .venv/bin/activate
python run.py            # → http://127.0.0.1:8610 (business selector at the top)
                         # secrets load automatically from pos-ai/.env
```

## Architecture

Modeled on the NL2SQL reference project (`~/Music/NL2SQL`), simplified into one
Python service and extended with an Urdu language layer. It connects **read-only**
to the UniversaPOS database and is **multi-tenant aware**.

```
question ("کل کی فروشت کتنی تھی؟")
   │
   ▼
language.py          detect Urdu-script / Roman-Urdu / English
   │                 translate_terms(): کل(yesterday) کی فروخت(sales)…
   ▼
retriever.py         BM25 over schema KB → pick ≤8 relevant tables (+join expansion)
   │
   ▼
pipeline.py          LLM call 1 (gpt-4o-mini, JSON mode): SQLite SQL generation
   │                 · schema-locked prompt (only real tables/columns)
   │                 · Urdu glossary + exact date context injected
   │                 · multi-tenant scope: WHERE business_id = <selected shop>
   ▼
validator.py         read-only firewall: single SELECT, no writes/DDL,
   │                 approved tables only
   ▼
executor.py          SQLite authorizer (physical table-level deny) + step budget
   │
   ▼
pipeline.py          LLM call 2: natural answer — in Urdu script, Roman Urdu
                     or English, matching the question's language
```

### Folder layout

```
pos-ai/
├── run.py                  # python run.py → http://127.0.0.1:8610
├── requirements.txt
├── urdu_glossary.json      # Urdu-script + Roman-Urdu → English POS terms
└── pos_ai/
    ├── config.py           # env config (DB path, OpenAI, limits)
    ├── language.py         # detection + term translation
    ├── schema_kb.py        # live DB introspection → KB documents
    ├── retriever.py        # BM25 table selection + FK expansion
    ├── validator.py        # SQL firewall
    ├── executor.py         # authorized read-only execution
    ├── pipeline.py         # the full NL→SQL→answer flow
    ├── main.py             # FastAPI endpoints
    └── ui/index.html       # chat UI (RTL-aware)
```

---

## Quick start

```bash
cd /home/adbul-rehman/Documents/Product/pos-ai

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env            # then put your real OPENAI_API_KEY inside .env
python run.py                   # .env is loaded automatically — nothing to export
```

Open **http://127.0.0.1:8610** — pick a shop (business) at the top and ask.

### `.env` support (automatic)

Secrets live in `pos-ai/.env` (git-ignored, mode 600). It is loaded
automatically at startup — **no exporting needed**. Existing environment
variables always win over `.env` values, so you can still override per-run:

```dotenv
OPENAI_API_KEY=sk-proj-...
OPENAI_MODEL=gpt-4o-mini
# OPENAI_BASE_URL=       # for OpenAI-compatible local proxies
# POS_AI_DB=…            # point at another POS database
```

See `.env.example` for the full list. The same `.env` is read by the
UniversaPOS integration (`universapos/.env` — see
[UniversaPOS integration](#universapos-integration)).

### Configuration

| Variable | Default | Purpose |
|---|---|---|
| `POS_AI_DB` | `../universapos/data/universapos.db` | Target POS database (opened read-only) |
| `OPENAI_API_KEY` | *(required)* | OpenAI key for SQL generation + answers |
| `OPENAI_MODEL` | `gpt-4o-mini` | Chat model |
| `OPENAI_BASE_URL` | *(unset)* | For OpenAI-compatible local proxies |
| `POS_AI_ROW_LIMIT` | `200` | Max rows returned per query |
| `POS_AI_TIMEOUT` | `10` | Query step budget (seconds-equivalent) |
| `POS_AI_PORT` | `8610` | Server port |

## API

| Endpoint | Description |
|---|---|
| `POST /api/ask` | `{question, business_id?}` → `{answer, sql, columns, rows, language, tables, elapsed_ms, cached, usage}` |
| `GET /api/analytics` | Token usage, estimated USD cost, latency, cache hit rate, recent events (JSONL-backed) |
| `POST /api/transcribe` | Multipart audio file → `{text}` (voice questions; `gpt-4o-mini-transcribe`, Urdu supported) |
| `POST /api/tts` | `{text}` → `audio/mpeg` (spoken answers; `gpt-4o-mini-tts`) |
| `GET /api/businesses` | Registered tenants for the shop selector |
| `GET /api/schema` | Tables the AI can see |
| `GET /api/health` | Liveness + config status |

## Observability

Every LLM/audio call is logged with token counts, latency and an **estimated
USD cost** (price book in `observability.py`), and every question is recorded
to `data/analytics.jsonl` (question, language, tables, SQL, cached?, error).
`GET /api/analytics` returns totals + recent events. Identical questions
within the cache TTL (`POS_AI_CACHE_TTL`, default 300 s) are served from an
in-memory query cache — no LLM cost — so answers are marked `"cached": true`.

The chat UI shows cost/latency per answer, a 🎙 mic button (record → Whisper
transcribe → auto-ask) and a 🔊 button that speaks the answer aloud.

## Safety model

- The DB connection is opened with `mode=ro` — **nothing can ever be written**.
- `validator.py` rejects anything but a single `SELECT`/`WITH`, write/DDL keywords,
  and tables outside the approved KB set.
- `executor.py` installs a SQLite **authorizer**, so even a prompt-injected query
  physically cannot read a non-approved table (e.g. `sessions`, password hashes)
  or mutate data, plus a step budget kills runaway queries.
- Sensitive tables (`sessions`, `backups`, migrations…) and columns
  (`password_hash`, tokens) are excluded from the KB entirely.
- Multi-tenant: when a business is selected, the prompt **requires**
  `business_id` filtering so one shop never sees another's numbers.

## Extending

- **Vectors**: add FastEmbed (`sentence-transformers/all-MiniLM-L6-v2`, same as
  pos-agent) embeddings over `schema_kb` documents and blend with BM25 scores in
  `retriever.py` for true hybrid retrieval on much larger schemas.
- **Follow-up context**: keep a per-session message list and rewrite follow-up
  questions ("aur kal?" → "and yesterday?") before step 1, like NL2SQL's
  `query-rewriter.ts`.

## Speech models

Defaults: `POS_AI_STT_MODEL=gpt-4o-mini-transcribe` (Whisper-1 is not enabled
on every OpenAI project; set `POS_AI_STT_MODEL=whisper-1` if yours allows it),
`POS_AI_TTS_MODEL=gpt-4o-mini-tts`, `POS_AI_TTS_VOICE=alloy`.
Audio is capped at 25 MB (`POS_AI_MAX_AUDIO_MB`).
