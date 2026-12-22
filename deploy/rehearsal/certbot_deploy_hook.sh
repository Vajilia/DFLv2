#!/bin/sh
# Certbot deploy hook for the private rehearsal host: copy the freshly issued pair to where Caddy loads it, check it, and reload Caddy. Run by Certbot (`--deploy-hook`), as root:
#   RENEWED_LINEAGE=/etc/letsencrypt/live/<host>   (set by Certbot)
# It never prints key material. The old pair stays in place unless the new one passes `check-tls-pair`; Caddy is reloaded only if the whole configuration validates (never restarted).
# Environment (defaults in brackets): TLS_DIR [/etc/dfl-tls]  CADDY_GROUP [caddy]  CADDYFILE [/etc/caddy/Caddyfile]  MIN_CERT_HOURS [84]  TOOLS [/opt/dflv2-src/current/tools]  ALLOW_NON_ROOT=1 (tests only)
set -eu
umask 027
TLS_DIR="${TLS_DIR:-/etc/dfl-tls}"; CADDY_GROUP="${CADDY_GROUP:-caddy}"; CADDYFILE="${CADDYFILE:-/etc/caddy/Caddyfile}"; MIN_CERT_HOURS="${MIN_CERT_HOURS:-84}"; TOOLS="${TOOLS:-/opt/dflv2-src/current/tools}"
die() { echo "DEPLOY HOOK STOPPED: $*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || [ "${ALLOW_NON_ROOT:-}" = 1 ] || die "run as root (by Certbot)"
L="${RENEWED_LINEAGE:-}"
case "$L" in /etc/letsencrypt/live/*) ;; *) [ "${ALLOW_NON_ROOT:-}" = 1 ] || die "RENEWED_LINEAGE is not under /etc/letsencrypt/live";; esac
HOST="$(basename "$L")"; HOST="${HOST%-staging}"                 # a staging lineage is named HOST-staging so it never collides with the real one
case "$HOST" in ""|*[!A-Za-z0-9.-]*|.*) die "unexpected lineage name";; esac
[ -f "$L/fullchain.pem" ] && [ -f "$L/privkey.pem" ] || die "the lineage has no fullchain.pem and privkey.pem"
NEW="$TLS_DIR/$HOST.new"; CUR="$TLS_DIR/$HOST"
rm -rf "$NEW"; mkdir -p "$NEW"
cp "$L/fullchain.pem" "$NEW/fullchain.pem"; cp "$L/privkey.pem" "$NEW/privkey.pem"       # real files, not links into Certbot's private archive
if [ "$(id -u)" = 0 ]; then chown "root:$CADDY_GROUP" "$NEW" "$NEW/fullchain.pem" "$NEW/privkey.pem"; fi
chmod 750 "$NEW"; chmod 644 "$NEW/fullchain.pem"; chmod 640 "$NEW/privkey.pem"
FLAG="--require-root-owner"; [ "${ALLOW_NON_ROOT:-}" = 1 ] && FLAG=""
python3 -I "$TOOLS/render_rehearsal_caddy.py" check-tls-pair --host "$HOST" --folder "$NEW" --min-hours "$MIN_CERT_HOURS" $FLAG || { rm -rf "$NEW"; die "the new pair is not usable: the old pair (if any) is untouched"; }
rm -rf "$CUR.old"; [ -d "$CUR" ] && mv "$CUR" "$CUR.old"
mv "$NEW" "$CUR"
if command -v caddy >/dev/null 2>&1 && [ -f "$CADDYFILE" ]; then
  if caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1; then
    systemctl reload caddy || { rm -rf "$CUR"; [ -d "$CUR.old" ] && mv "$CUR.old" "$CUR"; die "Caddy would not reload: the previous pair is back"; }
  else
    rm -rf "$CUR"; [ -d "$CUR.old" ] && mv "$CUR.old" "$CUR"; die "Caddy's configuration does not validate with the new pair: the previous pair is back and Caddy was not reloaded"
  fi
fi
rm -rf "$CUR.old"
echo "deploy hook: pair for $HOST installed in $CUR (valid at least $MIN_CERT_HOURS more hours), Caddy reloaded"
