#!/usr/bin/env bash
# Installs or updates UniversaPOS on the VM, beside Munshi:  sudo bash install.sh
# Run from the folder the archive was unpacked into. Safe to run again.
# It never touches /opt/munshi, /etc/munshi or the munshi service.
set -euo pipefail
HOST="${POS_HOST:-universalpos.duckdns.org}"
SRC="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/universapos
DATA=/var/lib/universapos
ENV=/etc/universapos.env
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
[ -f "$SRC/universapos/frontend/dist/index.html" ] || { echo "Archive is incomplete."; exit 1; }
# Refuse to take a port another program holds.
if ss -ltnp | grep ':8600 ' | grep -qv python; then echo "Port 8600 is taken."; exit 1; fi

id universapos >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin universapos
install -d -m 700 -o universapos -g universapos "$DATA"
install -d -m 755 "$APP"
rm -rf "$APP/universapos" "$APP/pos-ai" "$APP/pos-agent"
cp -r "$SRC/universapos" "$SRC/pos-ai" "$SRC/pos-agent" "$APP/"
chmod -R a+rX "$APP"

[ -x "$APP/venv/bin/python" ] || python3.11 -m venv "$APP/venv"
# Capped so that installing packages can never starve Munshi of memory.
systemd-run --scope --quiet -p MemoryMax=350M -p CPUWeight=20 \
  "$APP/venv/bin/pip" install --quiet --no-cache-dir -r "$APP/universapos/requirements.txt"
chmod -R a+rX "$APP/venv"

if [ ! -f "$ENV" ]; then
  umask 077
  cat > "$ENV" <<EOF
POS_DATA_DIR=$DATA
POS_AI_ANALYTICS=$DATA/ai_analytics.jsonl
POS_INITIAL_ADMIN_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_urlsafe(15))')
# Uncomment and fill in to switch the AI assistant on, then restart the service:
#OPENAI_API_KEY=
EOF
  umask 022
fi

install -m 755 "$SRC/deploy/uninstall.sh" /usr/local/sbin/universapos-uninstall
install -m 644 "$SRC/deploy/universapos.service" /etc/systemd/system/universapos.service
systemctl daemon-reload
systemctl enable --quiet universapos
systemctl restart universapos
for _ in $(seq 1 30); do curl -fsS -m 2 http://127.0.0.1:8600/api/auth/shops >/dev/null 2>&1 && break; sleep 1; done
curl -fsS -m 5 http://127.0.0.1:8600/api/auth/shops >/dev/null || { echo "Service did not start:"; journalctl -u universapos -n 40 --no-pager; exit 1; }
echo "service is up on 127.0.0.1:8600"

bash "$SRC/deploy/web-address.sh" "$HOST"
