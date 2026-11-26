#!/usr/bin/env bash
# Removes UniversaPOS from the VM:   sudo bash uninstall.sh           (keeps the data)
#                                    sudo bash uninstall.sh --purge   (deletes the data too)
# It never touches /opt/munshi, /etc/munshi or the munshi service.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }

systemctl disable --now universapos 2>/dev/null || true
rm -f /etc/systemd/system/universapos.service
systemctl daemon-reload

cp -p /etc/caddy/Caddyfile /tmp/Caddyfile.previous
sed -i '\#^import /etc/caddy/universapos.caddy$#d' /etc/caddy/Caddyfile
if ! caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile >/tmp/caddy-validate.log 2>&1; then
  cp -p /tmp/Caddyfile.previous /etc/caddy/Caddyfile
  echo "Caddy rejected the change; Caddyfile restored."; tail -5 /tmp/caddy-validate.log; exit 1
fi
systemctl reload caddy
rm -f /etc/caddy/universapos.caddy
rm -rf /opt/universapos
# Keep this command while data remains, so --purge can still be run later.
[ "${1:-}" != "--purge" ] || rm -f /usr/local/sbin/universapos-uninstall

if [ "${1:-}" = "--purge" ]; then
  rm -rf /var/lib/universapos /etc/universapos.env
  userdel universapos 2>/dev/null || true
  echo "UniversaPOS removed, including all its data."
else
  echo "UniversaPOS removed. Data kept in /var/lib/universapos and /etc/universapos.env."
fi
