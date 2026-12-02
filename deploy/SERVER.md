# Tez Khata on the Oracle VM

Live: **https://tezkhata.duckdns.org** (the old address munshipos.duckdns.org keeps working) · VM `ubuntu@137.23.39.255` (shared with Munshi)

| What | Where on the VM |
|---|---|
| Service | `universapos` (127.0.0.1:8600, soft 200 MB, hard 250 MB) |
| Code and website | `/opt/universapos` |
| **All data** (database, uploads, backups, AI log) | `/var/lib/universapos` |
| Settings and first admin password | `/etc/universapos.env` (root only) |
| Web address | `/etc/caddy/universapos.caddy`, plus one `import` line in the Caddyfile |

It uses no Oracle database. Nothing below touches Munshi.

## Online service for the desktop app

`upos-cloud` (127.0.0.1:8700, code in `/opt/upos-cloud`, settings and Oracle wallets in `/etc/upos-cloud`, copied
once from the Munshi settings). Public under `/cloud/`; approval page `https://tezkhata.duckdns.org/cloud/platform`.
It uses the two Oracle databases' existing tables and keeps no shop data or text.

Create your platform account once (it asks for a password; PowerShell on the PC):

```powershell
ssh -t -i "C:\Users\allai\Documents\ssh-key-2026-11-17.key" ubuntu@137.23.39.255 "sudo bash -c 'set -a; . /etc/upos-cloud/service.env; set +a; cd /opt/upos-cloud; venv/bin/python service.py create-account owner dev_admin'"
```

Update it (Git Bash on the PC):

```bash
tar --force-local -czf cloud.tar.gz cloud/*.py cloud/platform.* cloud/requirements.txt deploy/cloud-install.sh deploy/web-address.sh deploy/upos-cloud.service
scp -i "C:/Users/allai/Documents/ssh-key-2026-11-17.key" cloud.tar.gz ubuntu@137.23.39.255:/tmp/
ssh -i "C:/Users/allai/Documents/ssh-key-2026-11-17.key" ubuntu@137.23.39.255 'rm -rf /tmp/upc && mkdir /tmp/upc && tar -xzf /tmp/cloud.tar.gz -C /tmp/upc && sudo bash /tmp/upc/deploy/cloud-install.sh'
```

Stop it: `sudo systemctl disable --now upos-cloud` (the assistant then shows offline; shops keep selling).
**Before removing Munshi:** `caddy` stays; `/etc/upos-cloud` already has its own copies of the settings.

The same service relays paired phones to their shop computer (`/cloud/v1/relay/...`, WebSocket). It passes
encrypted bytes it cannot read and stores nothing; a restart drops live phone connections, which reconnect.

## Connect (PowerShell on the PC)

```powershell
ssh -i "C:\Users\allai\Documents\ssh-key-2026-11-17.key" ubuntu@137.23.39.255
```

All the commands in the next sections run on the VM.

## Everyday

```bash
systemctl status universapos                      # is it running?
sudo journalctl -u universapos -n 50 --no-pager   # recent errors
sudo systemctl restart universapos
sudo grep PASSWORD /etc/universapos.env           # password for the user "admin"
```

**AI assistant:** off until you add a key. `sudo nano /etc/universapos.env`, fill in `OPENAI_API_KEY=` and remove its `#`,
restart, then switch AI on in the desktop app (admin sign-in, Tenants page).

## Back up the data

```bash
sudo tar -czf ~/universapos-data.tar.gz -C /var/lib universapos -C /etc universapos.env
sudo chown ubuntu ~/universapos-data.tar.gz
```

Stop the service first for a guaranteed clean copy. The file contains the admin password and all shop data, so keep it private.
Download it from the PC with `scp`.

## Shut down

| Goal | Command | Brings it back |
|---|---|---|
| Pause | `sudo systemctl stop universapos` | `sudo systemctl start universapos` |
| Off, also after reboots | `sudo systemctl disable --now universapos` | `sudo systemctl enable --now universapos` |
| Remove the app, **keep data** | `sudo universapos-uninstall` | Re-create, below |
| **Remove for good, data too** | `sudo universapos-uninstall --purge` | Not recoverable without a backup |

While stopped, the web address shows an error (502). Never run these on `munshi` or stop `caddy`: Munshi needs both.

## Re-create or update

On the PC, from the project folder, build the website and pack it (the last line needs Git Bash):

```powershell
cd universapos\frontend; npm run build; cd ..\..
```

```bash
bash deploy/pack.sh
scp -i "C:/Users/allai/Documents/ssh-key-2026-11-17.key" deploy/universapos.tar.gz ubuntu@137.23.39.255:/tmp/
```

Then on the VM:

```bash
rm -rf /tmp/up && mkdir /tmp/up && tar -xzf /tmp/universapos.tar.gz -C /tmp/up && sudo bash /tmp/up/deploy/install.sh
```

Kept data is reused. After a purge you get an empty shop and a new admin password.

**Restore a backup:** install first, then

```bash
sudo systemctl stop universapos
sudo tar -xzf ~/universapos-data.tar.gz -C /tmp universapos
sudo find /var/lib/universapos -mindepth 1 -delete
sudo cp -a /tmp/universapos/. /var/lib/universapos/ && sudo rm -rf /tmp/universapos
sudo chown -R universapos:universapos /var/lib/universapos
sudo systemctl start universapos
```

## Desktop installer and website text

The Download buttons point at the newest release of the public repository
[AWW4B/universal-pos-downloads](https://github.com/AWW4B/universal-pos-downloads) (files `TezKhata-setup.exe`
and `TezKhata.apk`). For a new version, build both and publish a release with those two file names; the website
needs no change.
Set `VITE_SUPPORT_EMAIL` before `npm run build` to show a support contact.

**New address** (any name pointing to the VM): run the installer with
`sudo POS_HOST=your.new.name bash /tmp/up/deploy/install.sh`, and rebuild the desktop installer for it.
The name is a free DuckDNS record in your account; it must keep pointing at `137.23.39.255`.
