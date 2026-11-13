# Munshi developer monitoring portal

Branch: `munshi/module/developer-portal` (cut from `065b0af`). **Not merged into `main`.** Merge only after review.

A separate application for Munshi's developers and operators: request logs, token usage and cost, latency, errors, quality (confidence, human confirmation, corrections, memory effectiveness), evaluation runs, compaction history. It is not part of the shop app or the staff console and shares none of their sessions or accounts.

## 1. How it is attached

It is a **plugin**. Without it, the running product is byte-for-byte the main-line product: no routes, no tables, no static files.

```
MUNSHI_PLUGINS=munshi_cloud.devportal     # the app imports the module and calls setup(app)
MUNSHI_DEV_PORTAL=1                       # the plugin only registers routes when this is true
MUNSHI_DEV_ALLOWED_IPS=203.0.113.4,10.0.0.0/8   # optional allow-list; empty = any
```

Run the portal on a different host or port than the shop product if you can; at minimum, put it behind your VPN or the IP allow-list.
A plugin that fails to import stops the server at startup (a misconfigured portal must not silently disappear). With `MUNSHI_DEV_PORTAL` unset, the plugin logs one line and registers nothing.

Create the first administrator (password from `MUNSHI_DEV_PASSWORD` or a prompt, 12+ characters; unset the variable afterwards):

```
python -m munshi_cloud create-developer --username alice --role dev_admin
```

Then open `https://<host>/dev/`.

## 2. Roles

| Role | Sees | Cannot |
|---|---|---|
| `dev_viewer` | Aggregates only: overview, usage and cost, performance, quality, evaluations, memory/compaction, errors, the live feed (metadata) | See any question or answer text, open a request |
| `dev_analyst` | Everything a viewer sees, plus the request log and request detail with **redacted** text | See raw text, change anything |
| `dev_admin` | Everything, plus settings, developer accounts, the audit log, running evaluations, and **raw** content with a recorded reason | Edit or delete audit entries (the database refuses) |

Redaction removes phone numbers, ID (CNIC) numbers, emails, card-like numbers and secrets before text leaves the server. Text search (`q`) over raw stored text is allowed only to admins, or when the log stores redacted text anyway (otherwise a search could reveal what redaction hides).

## 3. Security design

- **Separate identities.** `dev_users`, `dev_sessions`, `dev_audit`, `dev_settings` tables; scrypt password hashes; opaque random session tokens stored only as hashes; 8-hour sessions; token kept in `sessionStorage` (cleared when the tab closes), sent as `Authorization: Bearer`. A shop or staff token does not work on `/api/dev/*` and a developer token does not work anywhere else (tested both ways).
- **Lockout.** 5 failed sign-ins lock the account for 15 minutes; per-IP login rate limit as well. Unknown users take the same time as wrong passwords.
- **IP allow-list.** Outside the list the portal answers `404`, indistinguishable from a missing page.
- **Content policy.** `MUNSHI_PRIVACY_LOG_CONTENT` = `full | redacted | none` decides what the request log stores at all. Changing it in the portal (admin) applies to new requests immediately, survives restarts, and is audited. It does not erase text already stored; retention (`retention_days`, 1 to 365) removes it with age.
- **Reveal with a reason.** Raw content needs `dev_admin`, a reason of at least 8 characters, and writes `request.reveal` (who, which request, why, from which IP) to the audit log before the data is returned.
- **Append-only audit.** SQLite triggers abort `UPDATE` and `DELETE` on `dev_audit`. Logged: sign-ins, reveals, settings changes, developer creation/activation, evaluation runs.
- **No secrets out.** API keys are read from the environment at call time and never stored; the configuration page shows `configured` / `missing` only. Logs pass through the same secret scrubber as the rest of the product.
- **Last-admin and self protection.** You cannot deactivate yourself or the last active admin.
- **Strict CSP, no inline script/style, no `innerHTML`** in the portal UI (enforced by the existing frontend tests, which now include `static/dev`).
- **SQL.** Every query is parameterised; filters are whitelisted columns; free text goes through `LIKE ... ESCAPE`. Tested with injection strings.

## 4. What it shows

| Page | Source | Notes |
|---|---|---|
| Overview | `ai_requests`, `ai_calls`, `compaction_runs` | KPIs, requests/errors, p95 latency and first-token time, tokens, token share by component, live feed |
| Requests | `ai_requests` | Filters (status, language, channel, model, user, shop, text), paging, detail drawer with confidence figures, a per-call timeline, redacted text, admin reveal |
| Usage and cost | `ai_requests`, `ai_calls` | By user/shop, by model, by component. Cost is an **estimate** from the price table, not a bill |
| Performance | `ai_requests`, `ai_calls` | p50/p95/p99/max for first token, total, STT, TTS, memory, compaction; provider latency by component; retry histogram |
| Quality | `ai_requests`, `memory_items`, `compaction_runs`, `eval_results` | Confidence distributions for STT, language, interpretation, translation; confirmation reasons; corrections; thumbs; memory effectiveness; compaction coverage |
| Evaluations | `eval_runs`, `eval_results` | History and per-case failures. Admins can start an offline or live run (one at a time) |
| Memory | `compaction_runs` | Trigger and threshold, tokens before/after, coverage, facts restored by the guard, model tokens, errors |
| Errors | `ai_calls`, `ai_requests` | Grouped by component and message, with example request links |
| Admin | `dev_*` tables, `AIConfig.describe()` | Settings, developers, audit log, read-only AI configuration |

Percentiles are computed over at most 100,000 rows per query. If a range has more, the page says so rather than presenting a partial figure as complete.

**What production cannot tell you.** Language-identification and interpretation *accuracy* need ground truth. In production the portal shows confidence and the confirmations/corrections it caused; accuracy comes from the evaluation suite (`Quality` links the latest result). Do not read a confidence figure as a probability.

## 5. API (all `/api/dev/*`, JSON)

`POST auth/login`, `POST auth/logout`, `GET me`, `GET summary`, `GET timeseries?metric=requests|errors|tokens|cost|ttft_p95|latency_p95&bucket=hour|day`, `GET requests`, `GET requests/{id}[?reveal=1&reason=...]`, `GET usage/{users|models|components}`, `GET performance`, `GET errors`, `GET quality`, `GET evals`, `GET evals/{id}`, `POST evals/run`, `GET memory/compactions`, `GET config`, `GET|POST settings`, `GET audit`, `GET|POST users`, `POST users/{id}/active`, `GET stream` (Server-Sent Events: new requests, metadata only).
Common query parameters: `from`, `to` (epoch seconds or ISO date), `status`, `language`, `channel`, `model`, `provider`, `user`, `tenant`, `page`, `page_size`.

## 6. Files

```
cloud/munshi_cloud/devportal/   __init__.py (setup, routes, static, IP guard)  auth.py  queries.py  api.py
cloud/munshi_cloud/static/dev/  index.html  main.js  ui.js  chart.js  dev.css  views/{overview,requests,usage,performance,quality,evals,memory,errors,admin}.js
cloud/tests/test_devportal.py   31 tests
```

## 7. Changes to main-line files (review these before merging)

| File | Change | Why |
|---|---|---|
| `cloud/munshi_cloud/app.py` | Plugin loader: imports each module in `MUNSHI_PLUGINS` and calls `setup(app)`; a failing plugin stops startup | Lets the portal attach without the product knowing about it |
| `cloud/munshi_cloud/__main__.py` | `create-developer` command | First administrator |
| `cloud/munshi_cloud/evals/runner.py` | `run(..., persist=store)` saves a run to `eval_runs`/`eval_results`; the case count now equals cases actually run (it counted all defined cases) | Portal history; the staff quality panel also reads these |
| `cloud/pyproject.toml` | Packages now include `munshi_cloud.evals` and `munshi_cloud.devportal`; package data includes `static/**/*`, `prompts/*.txt`, `evals/*.jsonl` | **Fixes a packaging bug present on `main`**: an installed wheel was missing the evaluation package, prompts and nested static files. Worth cherry-picking to `main` on its own |
| `tests/test_frontend_assets.py` | Checks that every portal nav entry has a view file | Views are imported by name at run time |

## 8. Deploying

1. Set `MUNSHI_PLUGINS`, `MUNSHI_DEV_PORTAL=1`, and `MUNSHI_DEV_ALLOWED_IPS` (or restrict at the proxy).
2. Terminate TLS at the reverse proxy. For the live feed the proxy must not buffer `text/event-stream` (the server sends `X-Accel-Buffering: no`).
3. Create the first admin, then create the rest from the Admin page.
4. Decide the content mode (`redacted` is the default and the recommendation).
5. Single instance only, like the rest of the product (in-memory login rate limit and a single SQLite writer).

## 9. Limitations

- Developer sessions use a bearer token in `sessionStorage`, not a cookie. A page-script compromise would expose it; the strict CSP and the no-`innerHTML` rule are the mitigation.
- No password reset flow: an admin deactivates the account and creates a new one, or runs `create-developer` on the server.
- No two-factor authentication. Use the IP allow-list or a VPN in front.
- Cost figures depend on the price table in the server configuration; check it against the provider's current prices.
- The live feed is polling over SSE at a few-second interval, not a push of every event.
- The portal UI was checked in the embedded browser at one desktop width and a narrow one, in dark mode. Light mode, other browsers, screen readers and the keyboard-only path were not tested.
- Not exercised against real provider traffic; the figures in testing came from seeded and fake-provider requests.
