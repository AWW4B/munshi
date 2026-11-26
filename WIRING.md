# Wiring matrix (Phase 0.2)

Built 2026-11-25 by static tracing of the working tree. Each row goes UI control → handler → API route → server handler → side effect, and gets a status. Full per-control tables:
- Desktop (Shop PC app): [docs/audit/wiring-desktop.md](docs/audit/wiring-desktop.md) — 235 controls
- Mobile (Android shell + phone screens): [docs/audit/wiring-mobile.md](docs/audit/wiring-mobile.md) — 64 controls
- Web (public site, staff/developer console, owner web): [docs/audit/wiring-web.md](docs/audit/wiring-web.md) — 77 controls
- Real route lists, from the running servers: [docs/audit/routes-hub.txt](docs/audit/routes-hub.txt) (209, from `hub.run.start`), [docs/audit/routes-cloud.txt](docs/audit/routes-cloud.txt) (150)

**"Wired" here means statically traced, not clicked.** The master prompt's bar is click → watch → persisted. Every Wired row still needs its live check in its module loop before it counts as done.

## Counts (after re-checking "Disconnected" rows against the full hub route list)
| Edge | Wired | Dead | Disconnected | Unclear |
|---|---|---|---|---|
| Desktop | 229 | 2 | 0 | 4 |
| Mobile | 49 | 12 | 0 | 3 |
| Web | 66 | 3 | 6 | 2 |
| **Total** | **344** | **17** | **6** | **9** |

The first scan's 21 desktop and 4 mobile "Disconnected" rows were an artefact. My first route list was built from `create_app` only and missed the routes added by `hub.run` (`/api/pos/*`, `/local/*`, `/v1/hub/*`, `/api/server/check`); they exist.

## Dead
| Edge | Control | Where | Why |
|---|---|---|---|
| Desktop | Settings → Connections: "Reply with a voice note" switch | views/settings.js:249 | saved, nothing reads it |
| Desktop | Settings → Connections: "Language you speak" select | views/settings.js:250 | saved, nothing reads it |
| Mobile | Khata scan sheet (camera, gallery, read, edit, Munshi AI, fix, save — 11 rows) | mobile/khata.js:8 → views/khata.js | `openKhataScan` has no caller on the phone screen (planned lead wiring, not done yet) |
| Mobile | (counted in the 12 above) | | |
| Web | "Create a new shop account" on cloud login | app/login.js:60-63 | not rendered on the cloud |
| Web | Owner pages other than Settings on the cloud | app/desktop/shell.js:215 | redirected to Settings on the cloud by design; the Owner Dashboard (PRD §5) is therefore missing on the web |
| Web | "Your data" block on the cloud (import, download, back up, delete) | views/settings.js | only rendered in the Shop tab, which the cloud hides; `/api/records/backup` is not a cloud route |

## Disconnected
| Edge | Control | Why |
|---|---|---|
| Web | Developer portal (`static/dev`): sign in, sign out, requests, settings, developers, run evaluation (6) | the devportal plugin is not mounted (only via `MUNSHI_PLUGINS`), so `/api/dev/*` doesn't exist on the live server |

## Unclear
| Edge | Control | Question |
|---|---|---|
| Desktop | + Add → "Stock change" type | the dialog offers a type the server refuses |
| Desktop | Settings → Shop: City field | saved, nothing reads it |
| Desktop | Settings → Shop: Units chips + Save | saved, nothing reads units |
| Desktop | Cloud-only "Generate link code" | correct on the cloud (route exists there); check it is never shown on the hub |
| Mobile | Quick-login QR (`/app/#/q/...`) | QR is built from the computer's own origin; the launcher accepts only the cloud origin |
| Mobile | Cancel while pairing is pending | the pending request on the computer is never withdrawn |
| Mobile | "Log in" | lands on the cloud `/app/`, which always starts the desktop shell |
| Web | Windows / Android Download | depend on files in `MUNSHI_DOWNLOADS_DIR` on the server |

## Backend-only (routes no UI calls) — see the "Backend-only" lists in each edge file.

## Mobile connection states (PRD §5.3)
All seven have some code. Missing visible text: **reconnecting** (silent retry), **auth expired** (silent redirect to login), **relay unavailable** (folded into "Cannot reach your shop computer").

## Security / privacy findings from the scan
- **Developer Console shows customer content.** `GET /api/admin/ai/requests` and `/api/admin/ai/requests/{id}` return question and reply text for every shop to any staff user, with text search. The master prompt requires redaction rules and a documented admin-only reveal policy. Also, the console's own audit page says staff never see questions. → defect.
- The console exposes no stock, sales, customers, entries or records routes (good).
