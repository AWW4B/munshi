# Deploying the Munshi cloud server

One Ubuntu 22.04 VM, one Python process, two Oracle Autonomous Databases. Nothing else: no Docker, no PostgreSQL,
no Redis, no local database file.

**What this server holds.** Accounts and logins, licences and plans, devices and entitlements, the AI proxy, and the
audit and usage logs. That is all.

**What it must never hold.** A shop's business data — customers, ledgers, stock, entries, the daybook, imports,
records. That lives on the shop's own computer and never leaves it. `MUNSHI_ROLE=cloud` is what enforces this: in
cloud mode the server neither creates nor serves any shop-data table or route.

Every command below runs on the VM as `ubuntu` unless it says otherwise. Replace `<...>` as you go.

---

## 0. Before you start

You need, from the Oracle Cloud console:

- the VM's public IP, and SSH access to it as `ubuntu`;
- both database wallets (**Database connection → Download wallet**) for `munshi-core` and `munshi-logs`, as two
  separate zip files, on your own machine;
- the ADMIN password for each database;
- the service alias from each wallet's `tnsnames.ora` — `munshicore_tp` and `munshilogs_tp`.

Check that each database's access control list allows the VM's IP, and that mTLS is required. Those are the
settings that make the wallet the only way in.

The wallets are credentials. Keep them out of the repository, out of chat, out of email, and out of any backup you
do not control. They go to one place: `/etc/munshi/wallets/` on the VM.

---

## 1. Swap

1 GB of memory with no swap means the kernel kills the process rather than slowing it down. Give it 2 GB of swap on
the 45 GB disk:

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
sudo sysctl -w vm.swappiness=10
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-munshi.conf
free -h        # Swap: should read 2.0Gi
```

## 2. Python 3.11

Ubuntu 22.04 ships Python 3.10; Munshi needs 3.11 or newer. Install 3.11 **alongside** the system Python — do not
replace it, because Ubuntu's own tools depend on 3.10.

```bash
sudo apt-get update
sudo apt-get install -y software-properties-common
sudo add-apt-repository -y ppa:deadsnakes/ppa
sudo apt-get update
sudo apt-get install -y python3.11 python3.11-venv python3.11-dev build-essential git
python3.11 --version        # Python 3.11.x
```

## 3. The user, the folders, and the code

```bash
sudo useradd --system --create-home --home-dir /var/lib/munshi --shell /usr/sbin/nologin munshi
sudo mkdir -p /opt/munshi /etc/munshi/wallets/core /etc/munshi/wallets/logs /var/lib/munshi/keys
sudo chown -R ubuntu:ubuntu /opt/munshi
sudo chown -R munshi:munshi /var/lib/munshi

git clone <your repository url> /opt/munshi
cd /opt/munshi
git checkout production-oracle
```

## 4. The virtual environment

```bash
python3.11 -m venv /opt/munshi/venv
/opt/munshi/venv/bin/pip install --upgrade pip
/opt/munshi/venv/bin/pip install ./protocol "./cloud[oracle]"
/opt/munshi/venv/bin/python -c "import oracledb; print(oracledb.__version__, 'thin mode')"
```

`oracledb` runs in thin mode: pure Python, no Oracle Instant Client, no system packages.

## 5. The wallets

From **your own machine**, copy each zip across, then unzip it into its folder on the VM:

```bash
# on your machine
scp munshi-core-wallet.zip munshi-logs-wallet.zip ubuntu@<vm-ip>:/tmp/
```

```bash
# on the VM
sudo apt-get install -y unzip
sudo unzip -o /tmp/munshi-core-wallet.zip -d /etc/munshi/wallets/core
sudo unzip -o /tmp/munshi-logs-wallet.zip -d /etc/munshi/wallets/logs
shred -u /tmp/munshi-core-wallet.zip /tmp/munshi-logs-wallet.zip

# the munshi user reads them; nobody else can even list the folder
sudo chown -R root:munshi /etc/munshi/wallets
sudo chmod 750 /etc/munshi/wallets /etc/munshi/wallets/core /etc/munshi/wallets/logs
sudo chmod 640 /etc/munshi/wallets/core/* /etc/munshi/wallets/logs/*
sudo ls -l /etc/munshi/wallets/core        # tnsnames.ora, ewallet.pem, cwallet.sso, sqlnet.ora ...
grep -o '^[a-z_]*' /etc/munshi/wallets/core/tnsnames.ora | sort -u   # the service aliases, e.g. munshicore_tp
```

The server refuses to start if a wallet folder is readable by other users, so do not widen those permissions.

## 6. The settings file

```bash
sudo install -D -m 600 -o root -g root /opt/munshi/deploy/munshi.env.template /etc/munshi/munshi.env
sudo nano /etc/munshi/munshi.env
```

Fill in every `<...>`. The two application passwords are yours to choose now — you will type the same ones into
`db-setup` in the next step. Type them into the file with the editor; do not `echo` them, or they land in your shell
history.

Nothing else on the VM needs to know them, and nothing outside this file should.

## 7. Create the databases' schemas

This is the one command that uses the Oracle **ADMIN** account. It prompts for the ADMIN password and does not
store it; the running server never has it.

```bash
cd /opt/munshi
set -a; . /etc/munshi/munshi.env; set +a      # just for this shell, so db-setup sees the settings
sudo -E /opt/munshi/venv/bin/python -m munshi_cloud db-setup --target core
sudo -E /opt/munshi/venv/bin/python -m munshi_cloud db-setup --target logs
exit                                          # end this shell so the settings leave your environment
```

What it does, per database: creates the schema owner (`MUNSHI_CORE` / `MUNSHI_LOGS`) with **no authentication**, so
nothing can log in as it; creates the application user with the password from the settings file; applies the
versioned DDL in `cloud/munshi_cloud/sql/<target>/`; and grants the application user `CREATE SESSION` plus the data
rights it needs — no DDL, no quota, and insert-and-read only on the audit tables. It is safe to run again.

Later schema changes:

```bash
sudo -E /opt/munshi/venv/bin/python -m munshi_cloud db-migrate --target core
```

## 8. Check it

```bash
cd /opt/munshi
set -a; . /etc/munshi/munshi.env; set +a
/opt/munshi/venv/bin/python -m munshi_cloud doctor
exit
```

`doctor` really connects to both databases and reports: the wallet files present, `SELECT 1 FROM dual` answered,
which user it connected as (and fails if that is an administrator), the pool open, the schema version against the
files on disk, every expected table present, and the Logs insert grant. It prints no password, no DSN secret and no
wallet contents.

Fix anything it marks `PROBLEM` before going on.

## 9. Start the service

```bash
sudo install -m 644 /opt/munshi/deploy/munshi.service /etc/systemd/system/munshi.service
sudo systemctl daemon-reload
sudo systemctl enable --now munshi
systemctl status munshi --no-pager
```

Logs:

```bash
sudo journalctl -u munshi -f              # follow
sudo journalctl -u munshi -n 200 --no-pager
sudo journalctl -u munshi -p warning      # warnings and worse only
```

Health, from the VM itself:

```bash
curl -fsS http://127.0.0.1:8080/healthz && echo
```

Memory, which is the thing to watch on this shape:

```bash
systemctl show munshi -p MemoryCurrent
free -h
```

## 9a. The content-encryption key, and backing it up

Only relevant if `MUNSHI_PRIVACY_LOG_CONTENT` is `full` or `redacted`, which means prompt and answer text is stored.
That text is encrypted, and the key comes from one of two places:

| `MUNSHI_KMS` | Where the key lives | Cost |
|---|---|---|
| `aws` | AWS KMS; the key never leaves the service | an AWS account, billed per request |
| `local` | a file in `/var/lib/munshi/keys` on this VM | nothing |

`local` is refused outside development unless you set `MUNSHI_KMS_ALLOW_LOCAL=1`, and the server logs a warning
every time it starts under that flag. The reason is worth stating plainly:

- The key is on the same disk as the server. Anything that can read the file can read the content it protects.
  Mode 600 on the files, 700 on the folder, owned by `munshi`, is the whole of the protection.
- **Nothing backs it up.** Lose the folder and every encrypted prompt and answer in the Logs database becomes
  permanently unreadable. The rows are still there; the content inside them is gone. No support, no recovery, no
  re-derivation.

So back it up, off this VM, before you turn the flag on:

```bash
sudo tar -czf - -C /var/lib/munshi keys | gpg --symmetric --cipher-algo AES256 -o munshi-keys-$(date +%F).tar.gz.gpg
# then copy that file somewhere you control, and keep the passphrase somewhere else again
```

To restore it onto a rebuilt VM:

```bash
gpg --decrypt munshi-keys-YYYY-MM-DD.tar.gz.gpg | sudo tar -xzf - -C /var/lib/munshi
sudo chown -R munshi:munshi /var/lib/munshi/keys
sudo chmod 700 /var/lib/munshi/keys && sudo chmod 600 /var/lib/munshi/keys/*
```

If none of this appeals, the third option is to store no prompt text at all: set
`MUNSHI_PRIVACY_LOG_CONTENT=none`, leave `MUNSHI_KMS_ALLOW_LOCAL` unset, and the question does not arise. Usage
counts, timings and costs are still recorded; only the words are not.

## 10. Retention for the Logs database

Every table in the Logs database is kept, but the rows are not kept forever, and not for the same length of time.
The defaults:

| Group | Keeps | Tables |
|---|---|---|
| content | 7 days | ai_context_snapshots, ai_context_items, ai_prompt_snapshots, ai_tool_calls |
| usage | 30 days | ai_requests, ai_calls, ai_stage_timings, ai_memory_events, query_log |
| evals | 365 days | eval_runs, eval_results |
| keys | 400 days | ai_content_keys |

Content goes first because it is the most sensitive and the least useful after a week. The wrapping keys are kept
longest **on purpose**: deleting a key does not delete the rows it protects, it makes them permanently unreadable.
`logretention.periods()` refuses a key period shorter than the longest content period and extends it instead.

All four are set in `/etc/munshi/munshi.env` (`MUNSHI_RETENTION_*_DAYS`); `0` disables purging a group entirely.

The running server already purges daily from its own job loop. Install the timer as well, so retention still
happens when the server has been stopped for a while:

```bash
sudo install -m 644 /opt/munshi/deploy/munshi-purge.service /opt/munshi/deploy/munshi-purge.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now munshi-purge.timer
systemctl list-timers munshi-purge --no-pager
```

To see what would go without deleting anything, and then to do it:

```bash
cd /opt/munshi
set -a; . /etc/munshi/munshi.env; set +a
/opt/munshi/venv/bin/python -m munshi_cloud logs-purge --dry-run
/opt/munshi/venv/bin/python -m munshi_cloud logs-purge
exit
```

The command opens the Logs database only. It cannot reach the Core database, and a failure on one table leaves the
others alone and reports which one.

## 11. Reach it from your own machine

There is no domain yet, and the server listens on `127.0.0.1` only. Use an SSH tunnel:

```bash
ssh -N -L 8080:127.0.0.1:8080 ubuntu@<vm-ip>
```

Leave that running and open `http://localhost:8080/` in your browser. Everything is reachable through it: the
public site at `/`, the shop portal at `/app/`, the admin console at `/admin/`, and the API the desktop and phone
apps use.

See `deploy/TESTING.md` for what to point each client at while the tunnel is up.

## 12. A domain, later

When there is a domain, do **not** open port 8080 and do not put the server on a public interface. Put a tunnel in
front of it, so the VM needs no inbound firewall rule at all:

```bash
# install
curl -fsSL https://pkg.cloudflare.com/cloudflared-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared jammy main" | sudo tee /etc/apt/sources.list.d/cloudflared.list
sudo apt-get update && sudo apt-get install -y cloudflared

# authenticate, create the tunnel, point a hostname at this server
cloudflared tunnel login
cloudflared tunnel create munshi
cloudflared tunnel route dns munshi api.<your-domain>
```

`/etc/cloudflared/config.yml`:

```yaml
tunnel: munshi
credentials-file: /root/.cloudflared/<tunnel-id>.json
ingress:
  - hostname: api.<your-domain>
    service: http://127.0.0.1:8080
  - service: http_status:404
```

```bash
sudo cloudflared service install
sudo systemctl enable --now cloudflared
```

Then set `MUNSHI_SITE_ORIGINS=https://api.<your-domain>` in `/etc/munshi/munshi.env`, restart `munshi`, and change
the clients' API base URL (see `deploy/TESTING.md`). A free Cloudflare Tunnel costs nothing; nothing here enables
anything billable.

---

## Upgrading

```bash
cd /opt/munshi
git pull
/opt/munshi/venv/bin/pip install --upgrade ./protocol "./cloud[oracle]"
set -a; . /etc/munshi/munshi.env; set +a
sudo -E /opt/munshi/venv/bin/python -m munshi_cloud db-migrate --target core
sudo -E /opt/munshi/venv/bin/python -m munshi_cloud db-migrate --target logs
/opt/munshi/venv/bin/python -m munshi_cloud doctor
exit
sudo systemctl restart munshi
```

## When something is wrong

| What you see | What it means |
|---|---|
| `Refusing to start: ...` | A production check failed. The message names the setting to change. |
| `Oracle core is not configured: set ...` | A `MUNSHI_ORACLE_CORE_*` value is missing from `/etc/munshi/munshi.env`. |
| `The core wallet folder ... is missing: tnsnames.ora` | The zip was unzipped into the wrong folder, or into a subfolder. |
| `The wallet folder ... is readable by other users` | Re-run the `chmod` in step 5. |
| `must not connect as ADMIN` | `MUNSHI_ORACLE_*_USER` is set to `ADMIN`. Use the application user. |
| `ORA-12506` / `ORA-12543` | The database's access control list does not allow the VM's IP. |
| `ORA-01017` | The application password in the settings file does not match the one `db-setup` was given. Re-run `db-setup`. |
| The service restarts repeatedly | `journalctl -u munshi -n 100`. If it is `MemoryMax`, check step 1 really gave you swap. |
| `The local key service keeps its key in a file on this machine` | Step 9a. Pick one of the three ways out it names. |
| `the logs database is behind this version of Munshi` | A Logs table is missing a column. Run `db-migrate --target logs`. The server keeps running meanwhile and drops those values. |
| `ORA-00904: invalid identifier` | The same thing, but on a column the code needs. `db-migrate --target logs`, then `doctor`. |
| Logins work but no usage appears | The Logs database is unreachable. That is by design: rows are dropped and counted, and the request path is untouched. `doctor` will say why. |
