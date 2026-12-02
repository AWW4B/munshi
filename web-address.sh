#!/usr/bin/env bash
# Writes the web address for this project: /cloud/* to the online service, the rest
# to the website server. The old Caddyfile is restored if the change is invalid.
set -euo pipefail
HOST="$1"
# the old address keeps working, so apps installed before the new name still reach the service
ALIAS="${2-munshipos.duckdns.org}"
[ "$ALIAS" != "$HOST" ] || ALIAS=""
FILE=/etc/caddy/universapos.caddy
cp -p /etc/caddy/Caddyfile /tmp/Caddyfile.previous
[ ! -f "$FILE" ] || cp -p "$FILE" /tmp/universapos.caddy.previous
cat > "$FILE" <<EOF
$HOST${ALIAS:+, $ALIAS} {
	encode gzip
	@apidocs path /docs /docs/* /redoc /openapi.json
	respond @apidocs 404
	handle /cloud/* {
		reverse_proxy 127.0.0.1:8700
	}
	handle {
		reverse_proxy 127.0.0.1:8600
	}
}
EOF
chmod 644 "$FILE"
grep -qx 'import /etc/caddy/universapos.caddy' /etc/caddy/Caddyfile \
  || printf '\nimport /etc/caddy/universapos.caddy\n' >> /etc/caddy/Caddyfile
if ! caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile >/tmp/caddy-validate.log 2>&1; then
  cp -p /tmp/Caddyfile.previous /etc/caddy/Caddyfile
  [ ! -f /tmp/universapos.caddy.previous ] || cp -p /tmp/universapos.caddy.previous "$FILE"
  echo "Caddy rejected the change; previous files restored."; tail -5 /tmp/caddy-validate.log; exit 1
fi
systemctl reload caddy
rm -f /tmp/Caddyfile.previous /tmp/universapos.caddy.previous /tmp/caddy-validate.log
echo "web address ready: https://$HOST"
