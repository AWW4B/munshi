#!/usr/bin/env bash
# Installs or updates the online service on the VM:  sudo bash cloud-install.sh
# Run from an unpacked archive that holds cloud/ and deploy/. Safe to run again.
# It changes no database structure and stops no other service.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/upos-cloud
ETC=/etc/upos-cloud
HOST="${POS_HOST:-universalpos.duckdns.org}"
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
[ -f "$SRC/cloud/service.py" ] || { echo "Archive is incomplete."; exit 1; }

id uposcloud >/dev/null 2>&1 || useradd --system --home-dir "$APP" --shell /usr/sbin/nologin uposcloud
install -d -m 755 "$APP" "$ETC"
install -m 644 "$SRC"/cloud/{service.py,store.py,platform.html,platform.js,requirements.txt} "$APP/"
[ -x "$APP/venv/bin/python" ] || python3.11 -m venv "$APP/venv"
systemd-run --scope --quiet -p MemoryMax=300M -p CPUWeight=20 \
  "$APP/venv/bin/pip" install --quiet --no-cache-dir -r "$APP/requirements.txt"
chmod -R a+rX "$APP"

# First install only: take the database logins, wallets and model key from the
# settings already on this server. Values are copied file to file, never printed.
if [ ! -f "$ETC/service.env" ]; then
  OLD=/etc/munshi/munshi.env
  [ -f "$OLD" ] || { echo "No settings to copy from; write $ETC/service.env by hand."; exit 1; }
  install -d -m 750 -g uposcloud "$ETC/wallets"
  for db in core logs; do
    from="$(sed -n "s/^MUNSHI_ORACLE_${db^^}_WALLET_DIR=//p" "$OLD")"
    install -d -m 750 -g uposcloud "$ETC/wallets/$db"
    install -m 640 -g uposcloud "$from"/* "$ETC/wallets/$db/"
  done
  (
    umask 077
    {
      echo "UPOS_ORACLE=1"
      grep -E '^MUNSHI_ORACLE_(CORE|LOGS)_(USER|PASSWORD|DSN|SCHEMA|WALLET_PASSWORD)=' "$OLD" | sed 's/^MUNSHI_/UPOS_/'
      echo "UPOS_ORACLE_CORE_WALLET_DIR=$ETC/wallets/core"
      echo "UPOS_ORACLE_LOGS_WALLET_DIR=$ETC/wallets/logs"
      grep -E '^OPENAI_API_KEY=' "$OLD"
    } > "$ETC/service.env"
  )
fi

install -m 644 "$SRC/deploy/upos-cloud.service" /etc/systemd/system/upos-cloud.service
systemctl daemon-reload
systemctl enable --quiet upos-cloud
systemctl restart upos-cloud
for _ in $(seq 1 40); do curl -fsS -m 5 http://127.0.0.1:8700/cloud/health >/dev/null 2>&1 && break; sleep 1; done
curl -fsS -m 20 http://127.0.0.1:8700/cloud/health >/dev/null || { echo "Service did not start:"; journalctl -u upos-cloud -n 30 --no-pager; exit 1; }
echo "service is up and reaches the database"
bash "$SRC/deploy/web-address.sh" "$HOST"
