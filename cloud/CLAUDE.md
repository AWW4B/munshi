# Module: cloud

Online service on the server (port 8700, under `/cloud/`).

Work only inside this module unless the task changes something it shares with another one (see `CLAUDE.md` on `main`).

- No shop data or request text is stored or logged.
- No database structure changes: it uses existing tables.
- Install: see `deploy/SERVER.md` on `main`.
