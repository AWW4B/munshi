# Module: universapos

Shop server (`app/`), screens (`frontend/`), phone screen (`app/mobile/`).

Work only inside this module unless the task changes something it shares with another one (see `CLAUDE.md` on `main`).

- Run the server from source: `shop_server.py` (needs `POS_DATA_DIR`, `POS_PORT`) and `../pos-ai`.
- Screens: `cd frontend && npm run build:desktop` (app) or `npm run build` (website).
- Assistant self-check: `python -m app.agent_tools`.
- The assistant knows the app only through `app/app_map.py` (screens, controls, jobs, what is sensitive).
  Change a screen, menu or button: update the map in the same commit. For every new app version, review it and raise
  `APP_VERSION`. `python -m app.check_map` must pass; `build-server.sh` refuses to build otherwise.
- The assistant replies in Roman Urdu unless the person chose English. Every map sentence needs a line in
  `app/roman_text.py` (the map check fails without it); the assistant's own sentences are worded in `app/roman.py`.
- Who may call what: `PERMISSIONS.md`. Change a route's gate: update that table.
- Phones reach only the routes in `PHONE_PATHS` (`app/phones.py`).
- Records use `shop_now()`; sessions use `utcnow()`.
