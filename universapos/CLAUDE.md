# Module: universapos

Shop server (`app/`), screens (`frontend/`), phone screen (`app/mobile/`).

Work only inside this module unless the task changes something it shares with another one (see `CLAUDE.md` on `main`).

- Run the server from source: `shop_server.py` (needs `POS_DATA_DIR`, `POS_PORT`) and `../pos-ai`.
- Screens: `cd frontend && npm run build:desktop` (app) or `npm run build` (website).
- Assistant self-check: `python -m app.agent_tools`.
- Phones reach only the routes in `PHONE_PATHS` (`app/phones.py`).
- Records use `shop_now()`; sessions use `utcnow()`.
