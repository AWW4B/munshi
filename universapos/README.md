# universapos

The shop server, the screens and the phone screen of the Universal POS System.

| Folder | What it holds |
|---|---|
| `app/` | The shop server (FastAPI, SQLite): `routers/` (what the screens call), `services/` (money rules), `db.py` (schema and migrations), `security.py` (sign-in and sessions) |
| `app/agent_*.py`, `app_map.py`, `roman*.py` | The assistant: its closed list of actions, what it knows about the app, Roman Urdu wording |
| `app/mobile/` | The phone's screen, served by the shop computer |
| `frontend/` | The React screens: `npm run build:desktop` is the app, `npm run build` is the website |
| `tests/` | Automated tests |

Rules of the road are in the root `CLAUDE.md`; who may call what is in `PERMISSIONS.md`; security measures are in `SECURITY.md`; the current state of the work is in the root `STATE.md`.

## Run from source

```powershell
$env:POS_DATA_DIR = "C:\temp\shop"; $env:POS_PORT = "8600"; $env:POS_LOCAL = "1"
.venv\Scripts\python shop_server.py
```

`pos-ai` (the question-to-SQL engine) must sit beside this folder.

## Checks

```powershell
.venv\Scripts\python -m app.check_map     # the assistant's map of the app matches the screens
.venv\Scripts\python -m app.agent_tools   # the assistant's own self-check
.venv\Scripts\python -m pytest tests
```

## Build

`bash build-server.sh` builds the shop server for the installer; it refuses to run if `check_map` fails.
