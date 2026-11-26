# UniversaPOS on the Oracle VM

Live: **https://pos.137-23-39-255.sslip.io** · VM `ubuntu@137.23.39.255` (shared with Munshi)

| What | Where on the VM |
|---|---|
| Service | `universapos` (127.0.0.1:8600, soft 200 MB, hard 250 MB) |
| Code and website | `/opt/universapos` |
| **All data** (database, uploads, backups, AI log) | `/var/lib/universapos` |
| Settings and first admin password | `/etc/universapos.env` (root only) |
| Web address | `/etc/caddy/universapos.caddy`, plus one `import` line in the Caddyfile |

It uses no Oracle database. Nothing below touches Munshi.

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

The Download button serves `universapos/frontend/public/downloads/UniversaPOS-setup.exe` from your PC; it is not in git.
Rebuild it only if the address changes (see `desktop-app/README.md`, with `POS_SERVER` set to the new address).
Set `VITE_SUPPORT_EMAIL` before `npm run build` to show a support contact.

**New address** (for example a DuckDNS name pointing to the VM): run the installer with
`sudo POS_HOST=name.duckdns.org bash /tmp/up/deploy/install.sh`, and rebuild the desktop installer for it.
`sslip.io` is a free outside service that turns the IP into a name; if it stops, the address stops resolving.
