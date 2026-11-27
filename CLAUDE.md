# Module: desktop-app

Tauri shell for Windows.

Work only inside this module unless the task changes something it shares with another one (see `CLAUDE.md` on `main`).

- Build: first `bash ../universapos/build-server.sh`, then `npx tauri build` (from `main`).
- Requests go through `src-tauri/src/lib.rs`; a new request header must be forwarded there.
