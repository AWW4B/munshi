# Running your own Munshi

Anyone with the product can stand up their own cloud, with their own database and their own settings. Nothing here depends on Munshi-run
infrastructure. This guide is for the **cloud service** (accounts, assistant, device trust, operator console). Shop computers run the
shop agent and, later, the desktop app; those are covered at the end.

What you need: Python 3.11 or newer, **or** Docker. A PostgreSQL 16 database for anything beyond a trial (SQLite is built in and needs nothing).

## The website

The same service serves the public website (English at `/`, Urdu at `/ur/`): home, features, downloads, support form, privacy, terms and
a "Sign in" page that links to the shop app (`/app/`), the staff console (`/admin/`) and the developer portal (`/dev/`). Support messages
land in the staff console under **Support**. To change the text, edit `scripts/make_site.py` and run `python scripts/make_site.py`. The
privacy and terms pages are **drafts**; replace them with your own legal text. To publish installers, put the files in a folder, set
`MUNSHI_DOWNLOADS_DIR` to it, and list them in `cloud/munshi_cloud/static/site/releases.json` with their SHA-256.

## 1. Fastest start (one machine, SQLite, about two minutes)

```bash
pip install ./protocol ./cloud
python -m munshi_cloud setup                 # creates munshi-cloud.sqlite, a .env file and the first operator account
python -m munshi_cloud serve
```

`setup` prints a one-time operator password (store it in a password manager). Open `http://127.0.0.1:8080/admin/` to sign in as the
operator, create a shop (tenant), its owner account and an enrolment code. Shop users use `http://127.0.0.1:8080/app/`.

SQLite means **one process only**: rate limits and the shop relay live in that process. It is right for evaluation and a single small
deployment, not for several servers.

## 2. With PostgreSQL (recommended for real use)

Create an empty database and a user for it (any PostgreSQL 16 host: your own server, RDS, Cloud SQL, Neon, Supabase...), then:

```bash
pip install "./cloud[production]"
python -m munshi_cloud setup --database-url "postgresql://munshi:YOURPASSWORD@db-host:5432/munshi" --create-database
```

`--create-database` is only needed if the database itself does not exist yet (the user then needs the right to create databases).
`setup` is safe to run again: it never changes an existing account or an existing line of your configuration file.

Check the result at any time:

```bash
python -m munshi_cloud doctor
```

It reports the environment, the database connection, whether every migration is applied, Redis, the key service, which provider keys are
set (names only, never values) and which plugins are loaded.

### Moving an existing SQLite deployment to PostgreSQL

```bash
python -m munshi_cloud migrate-to-postgres --from munshi-cloud.sqlite --to "postgresql://munshi:PASSWORD@db-host:5432/munshi" --dry-run
python -m munshi_cloud migrate-to-postgres --from munshi-cloud.sqlite --to "postgresql://munshi:PASSWORD@db-host:5432/munshi"
```

The target must be an empty database. Tables are copied parents first, and each is verified afterwards (same row count and the same content
hash); the source file is only ever read. Stop the service while you copy so nothing changes underneath, then start it with
`MUNSHI_DATABASE_URL` set.

## 3. Docker (the whole stack: service + PostgreSQL + Redis)

```bash
cp .env.example .env            # set POSTGRES_PASSWORD and, if you have them, OPENAI_API_KEY / XAI_API_KEY / GROQ_API_KEY / AZURE_SPEECH_KEY
docker compose up -d --build
docker compose run --rm munshi setup --admin-username ops
```

Open `http://localhost:8080/admin/`. The containers' files (`cloud/Dockerfile`, `docker-compose.yml`) were written but could not be run on
the machine they were developed on (Docker was not running there): read them before relying on them, and report anything that fails.

## 4. Configuration

Everything is an environment variable; `.env.example` lists every one with a comment. The ones you will touch first:

| Setting | What it does |
|---|---|
| `MUNSHI_DATABASE_URL` | PostgreSQL connection. Empty = a SQLite file at `MUNSHI_DB_PATH` |
| `MUNSHI_REDIS_URL` | Shared rate limits and the shop relay between several service processes. Empty = single process |
| `OPENAI_API_KEY` ... | The assistant's model and speech providers. Without any, the assistant answers only from its built-in catalogue |
| `MUNSHI_PRIVACY_LOG_CONTENT` | `full` keeps each request's raw text **encrypted** (recommended), `redacted` keeps masked text only, `none` keeps numbers only |
| `MUNSHI_ENV` | `development` (default) or `staging` / `production`. Outside development a `.env` file is refused and secrets must come from the environment or a secret store |
| `MUNSHI_SECRETS=aws` + `MUNSHI_SECRETS_ID` | Read secrets from one AWS Secrets Manager secret at start |
| `MUNSHI_KMS` | `local` (development: key files in `.dev/kms`) or `aws` (production) |
| `MUNSHI_PLUGINS=munshi_cloud.devportal` + `MUNSHI_DEV_PORTAL=1` | The developer monitoring portal at `/dev/` |

## 5. Production checklist

1. `MUNSHI_ENV=production`; no `.env` file next to the service; secrets from your platform's secret store.
2. PostgreSQL with backups switched on (point-in-time recovery if your host offers it). Munshi stores nothing it cannot rebuild except what is in this database.
3. Redis with a password, over `rediss://`. It carries rate-limit counters and shop queries in flight for a few seconds.
4. TLS in front of the service (a reverse proxy or load balancer). Set HSTS there as well; the service already sends it for secure requests.
5. A real key service (`MUNSHI_KMS=aws`). Without one, raw request text is not stored at all (the log keeps only the redacted form), which is safe but less useful for debugging.
6. Restrict the operator and developer pages (`/admin/`, `/dev/`) by network where you can; use `MUNSHI_DEV_ALLOWED_IPS` for the developer portal.
7. Run `doctor` after every change.

## 6. Shops, shop computers, phones

- **Create a shop:** operator console, or `POST /api/admin/tenants` then `/shops` and `/users`.
- **Connect a shop computer today:** give the shop an enrolment code (`POST /api/admin/shops/{id}/enrollment-code`), then on the shop PC
  `python -m munshi_agent enroll --cloud https://your-host --code ABCD-1234 --db <path to the POS database>` and `python -m munshi_agent run`.
- **Device trust (new):** the owner registers the shop computer's key with `POST /v1/devices/enroll` and pairs phones with
  `/v1/pairing/start`, `/claim`, `/{id}/decision`. Every device request is signed by a key that never leaves the device; a copied
  link, QR code, password or token cannot impersonate a device. The Desktop and Mobile apps that use these endpoints are not built yet; the
  endpoints, their rules and their tests are in `docs/product-plan/05_API_AND_PROTOCOLS.md` and `cloud/tests/test_devices.py`.
- **Turning features off for a shop or device:** `POST /api/admin/tenants/{id}/entitlements` (feature or limit, a reason, an optional end
  time). Everyone keeps full access by default. Billing is not built; when it is, it will use the same mechanism.

## 7. The shop's own database and "make your own tables"

Shops without a POS get a database that lives **on the shop's PC** (encrypted SQLite, key sealed to that machine, recovery key shown once).
Munshi does not host it, copy it or back it up to any Munshi service. The module is `agent/munshi_agent/localdb/`:

- **Your own tables:** an owner can describe any table (name, then typed columns: text, whole number, number, money, date, yes/no, choice),
  add/change/delete rows, filter and sort, import and export CSV. Names can be in any language; they are labels only and never become SQL
  identifiers. Spreadsheet formulas in exported cells are neutralised. Archiving comes before deleting, and deleting needs the table's name typed back.
- **Backup and restore:** a single `.munshibak` file the owner puts wherever they choose; it restores on a new PC with the recovery key.
- **Delete everything:** destroys the key first, then overwrites and removes the files.
- **Local API:** `munshi_agent.localdb.api.create_local_app` serves all of this on `127.0.0.1` with a per-start secret, for the desktop window.

What is not done yet: the desktop window that uses it, asking the assistant questions about custom tables (this needs a protocol change so a
shop can announce its custom datasets), and moving the shop records the cloud keeps today onto the PC.

## 8. Updating

`git pull`, reinstall, `python -m munshi_cloud doctor`, restart. Migrations apply on start and are recorded; one that fails leaves no trace and
is retried on the next start.

## 9. Not built yet (so you know before you plan around it)

Native Desktop and Mobile apps, WhatsApp per-shop connection and voice notes, signed installers and auto-update signing, the public website,
Android hardware-key attestation (the server can require it; the verifier is not written), billing, multi-factor sign-in, the AWS
infrastructure code. See `docs/product-plan/10_ROADMAP_AND_SONNET_TASKS.md` for the order they will be built in.
