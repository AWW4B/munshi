# Deploying a bundle to the VM, by hand

For a Windows PowerShell user. Nothing here is automatic: you build a zip on your PC, copy it to the VM, and run one script there.
The script installs the new version, migrates the databases, restarts the service, checks that it is healthy, and puts the old
version back by itself if any check fails.

The VM is `ubuntu@137.23.39.255`. The key is `C:\Users\allai\Documents\ssh-key-2026-11-17.key`.

## 0. Once per PowerShell window

```powershell
$Key = "C:\Users\allai\Documents\ssh-key-2026-11-17.key"
$Vm  = "ubuntu@137.23.39.255"
$Py  = "X:\University\Semester 7\AI Prod\Proj\munshi\.venv\Scripts\python.exe"
cd "X:\University\Semester 7\AI Prod\Proj\munshi-worktrees\deploy-candidate"
```

If `ssh` or `scp` says `UNPROTECTED PRIVATE KEY FILE`, the key's permissions are too open. Fix it once:

```powershell
icacls $Key /inheritance:r
icacls $Key /grant:r "$($env:USERNAME):(R)"
```

## 1. Edit the settings file on the VM (only if this build needs it)

The settings are in `/etc/munshi/munshi.env`. Only root can read it; `install.sh` never writes it. See **"Settings changes for this
build"** below for exactly which names to add, change or remove. To list the names that are set, without showing any value:

```powershell
ssh -i $Key $Vm "sudo grep -oE '^[A-Z0-9_]+' /etc/munshi/munshi.env | sort"
```

To edit: `ssh -i $Key $Vm`, then `sudo nano /etc/munshi/munshi.env`, then `exit`. The service reads the file when it starts, and
`install.sh` restarts it.

## 2. Build the bundle (on your PC)

```powershell
& $Py scripts\build_deploy_bundle.py
```

It writes `dist\munshi-deploy-<commit>.zip` and prints its SHA-256. It builds from the **committed** tree and refuses if tracked files
have uncommitted changes. It needs internet (pip downloads setuptools to build); add `--no-build-isolation` to build offline.

The zip holds the two wheels (`munshi_cloud`, `munshi_protocol`), `SHA256SUMS`, `MANIFEST.txt` and `install.sh`. It holds no
`.env`, no key, no wallet and nothing from `/etc/munshi`; the build fails if it finds any.

## 3. Copy it to the VM

```powershell
$Zip = Get-ChildItem dist\munshi-deploy-*.zip | Sort-Object LastWriteTime -Descending | Select-Object -First 1
(Get-FileHash $Zip.FullName -Algorithm SHA256).Hash.ToLower()        # note this
scp -i $Key $Zip.FullName "${Vm}:/tmp/"
```

## 4. Run it on the VM

```powershell
ssh -i $Key $Vm
```

You are now on the VM. Replace `<commit>` with the one in the zip's name:

```bash
cd /tmp
sha256sum munshi-deploy-<commit>.zip          # must equal the hash you noted on your PC
rm -rf munshi-deploy-<commit> && python3 -m zipfile -e munshi-deploy-<commit>.zip .
cd munshi-deploy-<commit>
bash install.sh
```

(`python3 -m zipfile -e` unzips without needing the `unzip` package.)

**It will ask for the Oracle ADMIN password**, once for each database that has a new migration in this bundle (this build: both the Logs
and the Core database, so twice, Logs first). That is `db-migrate` itself prompting on the terminal: the script never sees the password and does not store it.
It is why you must run it from an interactive `ssh` session as above; run as `ssh ... "bash install.sh"` it refuses, before changing
anything. `db-migrate` also re-grants the application user its rights on every table, so a table it has just created is usable by
the running server. A database with no new migration file is skipped (`MUNSHI_MIGRATE=all bash install.sh` forces both).

What you will see, in order: `bundle: commit ...` and the `sql` lines listing the migrations it ships, the wheels' `OK` lines,
`rollback point saved`, `installing`, the `db-migrate` step(s), `restarting munshi`, `waiting up to 60s`, the doctor's `[ok]` lines,
and finally `OK: the new version is running, healthy, and doctor passes.` The exit code is 0.

If something fails, the script says `FAILED at "<step>"`, puts the previous version back, restarts it, checks `/healthz` again, and
exits non-zero. Then:

```bash
journalctl -u munshi -n 100 --no-pager        # why the new version failed
```

Running `bash install.sh` again is always safe.

## 5. Check it from your PC

```powershell
exit                                           # leave the VM
& $Py scripts\smoke_deploy.py
```

It creates one throwaway account, links a pretend shop computer, asks the AI one short question, and prints `9 passed, 0 failed`.
It makes one small model call (a fraction of a cent) and prints the account's names, never a password or token.

### Deleting the test account

The API has no "delete account" call. The supported clean-up switches the account off: it revokes the test agent and suspends the
test tenant, so the account can no longer log in and the agent can no longer call the AI. You need a staff login:

```powershell
& $Py scripts\smoke_deploy.py --cleanup                                 # test, then switch the new test account off
& $Py scripts\smoke_deploy.py --cleanup-only --tenant-id <id> --agent-id <id>   # switch off an earlier run's account (ids are printed)
```

The rows stay in the database: the tenant, its owner, its shop and its agent, plus the audit entries, which are append-only by design.
They are harmless once suspended, and a few small rows per run. If you want them physically removed, that is a manual, careful SQL job
across the Core tables (`tenants`, `shops`, `users`, `sessions`, `agents`, `enrollment_codes`, `audit_log`, ...) that I have not
written and would not run without you looking at it first.

Signup is limited to 5 per hour per IP address and enrollment to 5 per 5 minutes, so do not run the smoke test in a loop.

## Rolling back by hand

Every run of `install.sh` saves the packages it replaces in `/opt/munshi/rollback/<date-time>/` (the newest five are kept):
`freeze.txt` is the pip line, and `site/` is the copy of `munshi_cloud` and `munshi_protocol`. `install.sh` restores it on a failed
deploy. To go back later by hand, copy `site/*` over the venv's `site-packages` (path in `purelib.txt` in that folder), after removing
`munshi_cloud`, `munshi_protocol` and their `*.dist-info` folders there, then `sudo systemctl restart munshi`.

Database migrations are **not** undone. They only add tables and columns, and the previous version ignores what it does not know.

## Settings changes for this build (names only)

This build is the merge of `agent-integration` (authenticated agent proxy, signup, client-IP fix) plus the jobs fix.

| Name | Action |
| --- | --- |
| `OPENAI_API_KEY` | **must be set.** The agent proxy (`/api/agent/chat`) calls the model with it. |
| `MUNSHI_ROLE` | must be `cloud`. The agent proxy and signup are cloud-role features. |
| `MUNSHI_ENV` | must be `production`. |
| `MUNSHI_LLM_PROVIDER` | keep (`openai`). |
| `MUNSHI_SITE_ORIGINS` | set to the origin of the public website, if it is hosted somewhere other than this server (for example a Cloudflare address). Only `/api/support` honours it. |
| `MUNSHI_TRUSTED_PROXIES` | optional. The default `127.0.0.1,::1` is right when Caddy runs on the same VM. Set it only if the reverse proxy is elsewhere. |
| `MUNSHI_ALLOW_SAMPLE_DATA` | **remove** if present. |
| `MUNSHI_AGENT_UPDATE_VERSION`, `MUNSHI_AGENT_UPDATE_URL`, `MUNSHI_AGENT_UPDATE_SHA256`, `MUNSHI_MIN_AGENT_VERSION` | **remove** if present. The code that read them is gone. Leaving them is harmless. |
| `MUNSHI_CLOUD_URL`, `MUNSHI_CLOUD_AGENT_ID`, `MUNSHI_CLOUD_AGENT_TOKEN`, `MUNSHI_AGENT_SEND_ROWS` | **do not add.** These belong on shop computers only. |

No new Oracle settings. Two database changes, both applied by `install.sh`'s `db-migrate`:

- `logs/003_agent_events.sql`: the `agent_events` table. Its column is `severity`: `level` is an Oracle reserved word and the first
  version was rejected with ORA-03050.
- `core/002_users_roles_and_profile.sql`: adds `users.phone` and `users.display_name`, and replaces the CHECK on `users.role` so it
  allows `admin` and `salesman`. Oracle never ran the SQLite/PostgreSQL migrations that made these changes elsewhere, so without this
  file signup with a phone number fails (ORA-00904) and creating an admin fails (ORA-02290). It contains one PL/SQL block that finds
  the role CHECK by looking in `ALL_CONSTRAINTS` and drops it by its generated name. **This block has only been tested against a
  stand-in, not a real Oracle database.** If it fails, `db-migrate` reports the ORA- error, version 2 is not recorded, `install.sh`
  puts the old code back, and nothing is lost (a column that was added stays and is tolerated on the retry).

`db-migrate` also re-grants the application user its rights on every table, so the new `agent_events` table is usable by the server.

## What this does not cover

- `/etc/munshi/munshi.env`, the systemd unit, Caddy and the purge timer are not touched. If a later build changes
  `deploy/munshi.service`, install it by hand as `deploy/README.md` describes.
- Signup (`POST /api/auth/signup`) is public: nothing in the server tells a desktop request from a web or mobile one.
- Assistant memory on Oracle: `memory_fts` does not exist there, so memory search and writes can still fail. The jobs fix stops the
  failure from blocking the other retention steps and the reminder jobs from running on the cloud, but does not fix memory itself.
