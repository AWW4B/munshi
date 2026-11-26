# UniversaPOS AI Agent

A standalone, read-only NL2SQL assistant for any POS database — SQLite, MySQL
or PostgreSQL, local or cloud (Supabase / Neon / Railway). Ask questions in
English, Urdu or Roman Urdu and get answers plus the table of rows behind them.

## Two AI sources

| | UniversaPOS AI (recommended) | Local AI |
|---|---|---|
| API key | Platform key — nothing to configure | Your own OpenAI key |
| Account | Sign in / sign up from the agent UI | Not needed |
| Visibility | Every question is recorded in the UniversaPOS admin console (Platform Console → AI Agents) | Nothing is shared |
| Your data | Stays on this machine (only schema text goes to the LLM) | Stays on this machine |

Sign-up creates an **AI-only account** on UniversaPOS: no shop, no users, no
business record — just the agent identity, the database *type/label* it is
connected to, and its AI usage.

## Connecting a database

1. **Auto-detect** — scans this computer for a SQLite POS database.
2. **Local server** — structured form for MySQL / PostgreSQL (host, port,
   database, user, password, SSL) with a **Test connection** step.
3. **Cloud / URL** — paste a connection URL (Supabase, Neon, Railway,
   `mysql+pymysql://…`, or a SQLite path). SSL is enforced for Postgres URLs.

Access is strictly read-only: SQLite uses a hard authorizer, MySQL/PostgreSQL
sessions are switched to `READ ONLY`, and every generated statement must be a
single `SELECT` over the tables you ticked. Use a read-only database user for
defence in depth. Credentials are stored only in `~/.pos_agent/config.json`
(mode 0600) and are never sent to the platform.

## Running

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python agent.py          # open http://127.0.0.1:8765
```

The agent expects the UniversaPOS platform at `http://127.0.0.1:8600` by
default (change it in the sign-in form). Optional environment variables:

- `PLATFORM_URL` — UniversaPOS base URL
- `OPENAI_API_KEY` / `OPENAI_MODEL` — local AI fallback
- `MAIN_SERVER_URL`, `AGENT_TOKEN` — legacy central-gateway mode (main_server.py)

## Files

- `agent.py` — FastAPI app: discovery, read-only engines, RAG build, ask pipeline
- `rag.py` — local schema/value index with PII masking and hybrid retrieval
- `index.html` — UniversaPOS-styled single-page UI
- `main_server.py` — optional standalone central gateway (separate product path)

> The OpenAI key once committed to `.env` was exposed — rotate it at
> platform.openai.com if you ever used it. This repo no longer contains keys.
