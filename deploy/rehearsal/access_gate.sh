#!/bin/sh
# THE ACCESS PHASE (the first 45 minutes) of the private rehearsal: trusted HTTPS, the sign-in, and nothing else. Needs ONLY a tools-only layout:
#     TOOLS/render_rehearsal_caddy.py  and  TOOLS/rehearsal_tls_gate.py        (TOOLS defaults to ../../tools beside this script)
# No league, no store, no package, no viewer build, no feed content, no daemon, no systemd unit exists or is needed. Run as root on the host AFTER issue_certificate.sh (a certificate pair in
# $TLS_DIR/$HOST) and after the owner has made the sign-in file ($AUTH_FILE: ONE basic_auth block, bcrypt hash made on this host by `caddy hash-password`):
#     DFL_REHEARSAL_BASIC=user:password sh access_gate.sh up      # typed with read -rs by the owner, never on a command line
#     sh access_gate.sh down
# `up`: renders the private block with INERT roots ($ACCESS_ROOT/feed holds only gate.json; $ACCESS_ROOT/site holds one placeholder page), validates, reloads (never restarts), then runs the gate
# (rehearsal_tls_gate.py check --authed --http-port 80): trusted certificate that matches the address, anonymous callers refused everywhere, HTTP only redirects, the dummy file served only to the
# right credentials, private paths closed. On any failure the block is taken out again (the previous block is put back), Caddy reloaded, exit 7. There is NO option to accept an untrusted certificate:
# a Let's Encrypt STAGING pair fails here by design.
# SWITCHING ROOTS (later, same host, after all 16 real-Caddy tests passed): run `up` again with FEED_ROOT and SITE_ROOT set to the real folders and ALLOW_REAL_ROOTS=1. The block is rendered again for those
# roots and the gate runs again (anonymous and authenticated); the dummy file is removed afterwards. install_rehearsal.sh repeats this proof as its last step.
# Environment (defaults in brackets): HOST (required)  TLS_MODE [external for an IPv4 host, else acme-name]  TLS_DIR [/etc/dfl-tls]  AUTH_FILE [/etc/dflv2/rehearsal_auth.caddy]
#   ACCESS_ROOT [/srv/dfl-access]  FEED_ROOT SITE_ROOT [$ACCESS_ROOT/feed, $ACCESS_ROOT/site]  ALLOW_REAL_ROOTS  CADDY_DIR [/etc/caddy]  CONF_D  CADDYFILE  MIN_CERT_HOURS [84]
#   CHECK_URL [https://$HOST]  HTTP_PORT [80]  WAIT_S [120: a new certificate may need a moment to be served]  TOOLS  ALLOW_NON_ROOT=1 and CAFILE (a test certificate's trust): TESTS ONLY
# Exit codes: 2 usage/paths/credentials, 6 the block or the pair is unusable (nothing changed), 7 the gate failed (block removed again).
set -eu
umask 022
ACTION="${1:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="${TOOLS:-$HERE/../../tools}"
HOST="${HOST:?HOST is required}"
case "$HOST" in *[!0-9.]*|"") DEFAULT_TLS=acme-name;; *) DEFAULT_TLS=external;; esac
TLS_MODE="${TLS_MODE:-$DEFAULT_TLS}"; TLS_DIR="${TLS_DIR:-/etc/dfl-tls}"; ETC_DIR="${ETC_DIR:-/etc/dflv2}"; AUTH_FILE="${AUTH_FILE:-$ETC_DIR/rehearsal_auth.caddy}"
ACCESS_ROOT="${ACCESS_ROOT:-/srv/dfl-access}"; FEED_ROOT="${FEED_ROOT:-$ACCESS_ROOT/feed}"; SITE_ROOT="${SITE_ROOT:-$ACCESS_ROOT/site}"
CADDY_DIR="${CADDY_DIR:-/etc/caddy}"; CONF_D="${CONF_D:-$CADDY_DIR/conf.d}"; CADDYFILE="${CADDYFILE:-$CADDY_DIR/Caddyfile}"; MIN_CERT_HOURS="${MIN_CERT_HOURS:-84}"
CHECK_URL="${CHECK_URL:-https://$HOST}"; HTTP_PORT="${HTTP_PORT:-80}"; WAIT_S="${WAIT_S:-120}"
SNIPPET="$CONF_D/dflv2-rehearsal.caddy"
say() { printf '%s\n' "$*"; }
die() { code="$1"; shift; say "STOPPED: $*" >&2; exit "$code"; }
[ "$(id -u)" = 0 ] || [ "${ALLOW_NON_ROOT:-}" = 1 ] || die 2 "run as root"
case "$ACTION" in up|down) ;; *) die 2 "usage: access_gate.sh up|down";; esac
[ -f "$TOOLS/render_rehearsal_caddy.py" ] && [ -f "$TOOLS/rehearsal_tls_gate.py" ] || die 2 "$TOOLS must hold render_rehearsal_caddy.py and rehearsal_tls_gate.py"
[ -z "${CAFILE:-}" ] || [ "${ALLOW_NON_ROOT:-}" = 1 ] || die 2 "no alternative trust is accepted on a real host (a staging or self-made certificate is a stop)"
for p in "$ACCESS_ROOT" "$FEED_ROOT" "$SITE_ROOT"; do
  case "$p" in /srv/dflv2|/srv/dflv2/*|/var/www|/var/www/*|/|"") die 2 "$p is a production or system path";; /*) ;; *) die 2 "$p is not absolute";; esac
done
[ -d "$CONF_D" ] || die 2 "$CONF_D does not exist"
[ ! -f "$CADDYFILE" ] || python3 -I "$TOOLS/render_rehearsal_caddy.py" check-toplevel "$CADDYFILE" || die 6 "$CADDYFILE is not the rehearsal top-level file (one global block with auto_https disable_redirects, then the conf.d import). Run deploy/rehearsal/install_toplevel.sh first."
ROOT_FLAG="--require-root-owner"; [ "${ALLOW_NON_ROOT:-}" = 1 ] && ROOT_FLAG=""

if [ "$ACTION" = down ]; then
  rm -f "$SNIPPET" "$FEED_ROOT/gate.json"
  if command -v caddy >/dev/null 2>&1 && [ -f "$CADDYFILE" ]; then caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1 && systemctl reload caddy || die 6 "Caddy did not validate or reload after the block was removed"; fi
  say "access block removed (the inert folders under $ACCESS_ROOT are left for you to delete)"; exit 0
fi

# ---- up
case "$CHECK_URL" in https://*) ;; *) [ "${ALLOW_NON_ROOT:-}" = 1 ] || die 2 "CHECK_URL must be https";; esac
case "${DFL_REHEARSAL_BASIC:-}" in ?*:?*) ;; *) die 2 "DFL_REHEARSAL_BASIC=user:password is required for the authenticated half of the gate (typed by the owner; never on a command line)";; esac
[ -f "$AUTH_FILE" ] || die 2 "the sign-in file $AUTH_FILE does not exist: the block is never installed without it (there is no open fallback)"
if [ "$TLS_MODE" = external ]; then
  python3 -I "$TOOLS/render_rehearsal_caddy.py" check-tls-pair --host "$HOST" --folder "$TLS_DIR/$HOST" --min-hours "$MIN_CERT_HOURS" $ROOT_FLAG || die 6 "the certificate pair in $TLS_DIR/$HOST is not usable (above): nothing was changed"
fi
if [ "${ALLOW_REAL_ROOTS:-}" != 1 ]; then
  [ "$FEED_ROOT" = "$ACCESS_ROOT/feed" ] && [ "$SITE_ROOT" = "$ACCESS_ROOT/site" ] || die 2 "other roots than the inert ones need ALLOW_REAL_ROOTS=1 (switching roots, after the real-Caddy tests passed)"
  mkdir -p "$FEED_ROOT" "$SITE_ROOT"
  extra="$(ls -A "$FEED_ROOT" | grep -vx 'gate.json' || true)$(ls -A "$SITE_ROOT" | grep -vx 'index.html' || true)"
  [ -z "$extra" ] || die 2 "the inert roots hold something besides gate.json and index.html: the access phase serves inert content only"
  [ -f "$SITE_ROOT/index.html" ] || printf '<!doctype html><title>inert</title><p>inert placeholder</p>\n' > "$SITE_ROOT/index.html"
  chmod 755 "$ACCESS_ROOT" "$FEED_ROOT" "$SITE_ROOT"; chmod 644 "$SITE_ROOT/index.html"
else
  [ -d "$FEED_ROOT" ] && [ -d "$SITE_ROOT" ] || die 2 "the real roots do not exist"
fi
had=0; [ -f "$SNIPPET" ] && { cp -a "$SNIPPET" "$SNIPPET.before"; had=1; }
putback() { if [ "$had" = 1 ]; then cp -a "$SNIPPET.before" "$SNIPPET"; else rm -f "${SNIPPET:?}"; fi; }
reload() { if command -v caddy >/dev/null 2>&1 && [ -f "$CADDYFILE" ]; then caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1 && systemctl reload caddy; fi; }
rm -f "$SNIPPET"
python3 -I "$TOOLS/render_rehearsal_caddy.py" render --host "$HOST" --tls "$TLS_MODE" --tls-dir "$TLS_DIR" --auth-file "$AUTH_FILE" --feed-root "$FEED_ROOT" --site-root "$SITE_ROOT" $ROOT_FLAG --out "$SNIPPET" \
  || { putback; die 6 "the private block cannot be rendered (above): nothing was reloaded"; }
chmod 644 "$SNIPPET"
if command -v caddy >/dev/null 2>&1 && [ -f "$CADDYFILE" ] && ! caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1; then putback; die 6 "Caddy rejected the block (the previous state is back, nothing reloaded)"; fi
reload || { putback; die 6 "Caddy would not reload"; }
printf '{"gate": "dfl-gate-ok"}\n' > "$FEED_ROOT/gate.json"; chmod 644 "$FEED_ROOT/gate.json"
GATE_ARGS="check --url $CHECK_URL --authed --http-port $HTTP_PORT --min-cert-hours $MIN_CERT_HOURS"
[ -n "${CAFILE:-}" ] && GATE_ARGS="$GATE_ARGS --cafile $CAFILE"
LOG="$(mktemp)"; waited=0; ok=0
while :; do
  # shellcheck disable=SC2086
  if python3 -I "$TOOLS/rehearsal_tls_gate.py" $GATE_ARGS >"$LOG" 2>&1; then ok=1; break; fi
  [ "$waited" -ge "$WAIT_S" ] && break
  sleep 10; waited=$((waited + 10))
done
rm -f "$FEED_ROOT/gate.json"
if [ "$ok" = 1 ]; then tail -n 4 "$LOG"; rm -f "$LOG" "$SNIPPET.before"; say "ACCESS GATE PASSED for $HOST: trusted HTTPS, sign-in required everywhere, dummy file only with the credentials."; exit 0; fi
cat "$LOG" >&2; rm -f "$LOG"; putback; reload || true; rm -f "$SNIPPET.before"
die 7 "the access gate FAILED (above): the block was taken out again and Caddy reloaded. Do not continue: at minute 45 this means stop and clean up."
