# Universal POS System

One branch per module, plus `main` with everything. A module branch holds only that folder, at its root.

| Folder / branch | What it is | Talks to |
|---|---|---|
| `universapos` | Shop server (FastAPI), React screens (desktop app and website), phone screen | `pos-ai` (imported), `cloud` (HTTP) |
| `pos-ai` | Question-to-SQL engine and language handling | imported by `universapos` |
| `desktop-app` | Windows app (Tauri) that shows the screens and runs the shop server | builds from `universapos` |
| `mobile-app` | Android app: pairing and connection; its shop screen comes from `universapos/app/mobile` | `universapos`, `cloud` relay |
| `cloud` | Online service: agent access, model proxy, phone relay | `universapos`, `mobile-app` |
| `deploy` | Server install scripts and runbook | `universapos`, `cloud` |
| `pos-agent` | Separate agent for other POS systems | standalone |

## Releases

`python tools/release.py plan X.Y.Z` shows the steps; `... X.Y.Z --yes` releases (build, website data and guide, push,
downloads, deploy, remove older files, verify). Describe changes under "Unreleased" in `CHANGELOG.md` first.
Do not edit `universapos/frontend/src/data/site.json` by hand: `python tools/release.py site`.

The assistant's map of the app (`universapos/app/app_map.py`) must match the screens in every release. A new version
in `desktop-app/src-tauri/tauri.conf.json` needs the map reviewed and `APP_VERSION` raised, or the server build fails.

## Working on one module

When a task names a module, read and change only that folder. Read another module only when the task
changes something between them (a route, a message format, a build path), and say so.

On `main`: edit the folder, commit, then `python tools/modules.py sync`.

On a module branch (its own folder, so `main` stays checked out):

    git worktree add ../upos-cloud cloud
    # edit and commit there, then from the main checkout:
    python tools/modules.py sync cloud

`sync` moves changes both ways and stops on a conflict. It never pushes. Push `main` and the branches that
changed. Do not merge a module branch with `git merge`: its files sit at the root and would land in the wrong place.
A module branch cannot build what needs a sibling folder; build and run from `main`.

Tasks (source of truth, never edit): `TASKS.md`. State, code map and unverified items: `STATE.md`. Asked but not
working: `NOT_WORKING.md`. All three are on `main`; read `STATE.md` before reading code. Server runbook: `deploy/SERVER.md`.
