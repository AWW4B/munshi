# UniversaPOS desktop app

The POS screens from `../universapos/frontend` (`vite build --mode desktop`) in a Tauri window.
Marketing, shop sign-up, agent download and public forms stay on the website.

The shell serves the UI on its own origin and forwards `/api/*` to the POS server, so the
server needs no changes.

```powershell
npm install
npx tauri dev
```

- Start the POS server first. Default address `http://127.0.0.1:8600`; override with the `POS_SERVER` environment variable.
- Run `npm install` once in `../universapos/frontend` too.
- `tauri dev` does not rebuild the UI on change: run `npm run build:desktop` in the frontend, then reload.
- Tests: `cargo test` in `src-tauri`.

## Installer for the website

1. Set `POS_SERVER` to the live server address (otherwise the installer points at this computer).
2. `npx tauri build`
3. Copy `src-tauri/target/release/bundle/nsis/*-setup.exe` to
   `../universapos/frontend/public/downloads/UniversaPOS-setup.exe`.
4. In the frontend, set `VITE_SUPPORT_EMAIL` for the Support page, then `npm run build`.
   The Download page shows its button only when that file exists.
