# Universal POS System: desktop app (Shop PC)

The POS screens from `../universapos/frontend` (`vite build --mode desktop`) in a Tauri window,
plus the shop server. The app starts the server on this computer, so selling works with no
internet and shop data stays here.

- Shop data: `%LOCALAPPDATA%\com.universapos.desktop\data` (database, files, backups, `server.log`).
  Installing an update or uninstalling keeps it.
- Set `POS_SERVER` (when running or building) to use a server elsewhere instead.
- Needs Windows 10 or later with WebView2 (not yet verified on a minimum-spec machine).

## Build the installer

Run once: `npm install` here and in `../universapos/frontend`; create `../universapos/.venv` with
`requirements.txt` and `pyinstaller`.

```bash
bash ../universapos/build-server.sh   # after any server change
npx tauri build                        # installer in src-tauri/target/release/bundle/nsis/
```

## Develop

`npx tauri dev` runs the server from source with `../universapos/.venv`. It still needs
`dist-server/` to exist (run the build script once). It does not rebuild the UI on change:
run `npm run build:desktop` in the frontend, then reload. Tests: `cargo test` in `src-tauri`.
