#!/bin/sh
# Put the rehearsal TOP-LEVEL Caddyfile on the ISOLATED rehearsal host: one global block holding the single switch `auto_https disable_redirects`, then one import of conf.d.
# Why: without it Caddy's own generated HTTP->HTTPS redirect answers an unknown Host with a redirect to that Host header (found on the real host 2026-12-22, test_11).
# NEVER run this on the existing website's host: the switch is global. The script refuses to replace a Caddyfile that holds any site of its own.
# Run as root, from a TOOLS-ONLY layout, after Caddy is installed and BEFORE issue_certificate.sh:   sh install_toplevel.sh
# Environment (defaults in brackets): CADDY_DIR [/etc/caddy]  CONF_D [$CADDY_DIR/conf.d]  CADDYFILE [$CADDY_DIR/Caddyfile]  ROLLBACK_FILE [/root/Caddyfile.before-dfl-rehearsal]  TOOLS [../../tools]  ALLOW_NON_ROOT [unset: tests only]
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="${TOOLS:-$HERE/../../tools}"
CADDY_DIR="${CADDY_DIR:-/etc/caddy}"; CONF_D="${CONF_D:-$CADDY_DIR/conf.d}"; CADDYFILE="${CADDYFILE:-$CADDY_DIR/Caddyfile}"; ROLLBACK_FILE="${ROLLBACK_FILE:-/root/Caddyfile.before-dfl-rehearsal}"
say() { printf '%s\n' "$*"; }
die() { code="$1"; shift; say "STOPPED: $*" >&2; exit "$code"; }
[ "$(id -u)" = 0 ] || [ "${ALLOW_NON_ROOT:-}" = 1 ] || die 2 "run as root"
[ -f "$TOOLS/render_rehearsal_caddy.py" ] || die 2 "TOOLS must hold render_rehearsal_caddy.py"
command -v caddy >/dev/null 2>&1 || die 3 "Caddy is not installed"
case "$CONF_D" in /*) ;; *) die 2 "CONF_D must be an absolute path";; esac
[ -f "$CADDYFILE" ] || die 2 "no Caddyfile at $CADDYFILE"
NEW="$(mktemp)"; trap 'rm -f "$NEW" "$NEW.err"' EXIT; rm -f "$NEW"
python3 -I "$TOOLS/render_rehearsal_caddy.py" render-toplevel --conf-d "$CONF_D" --out "$NEW" || die 6 "the top-level file cannot be rendered: nothing was changed"
if python3 -I "$TOOLS/render_rehearsal_caddy.py" check-toplevel "$CADDYFILE" >/dev/null 2>&1; then
  say "$CADDYFILE is already the rehearsal top-level file: nothing to do"
  exit 0
fi
python3 -I "$TOOLS/render_rehearsal_caddy.py" may-replace-toplevel "$CADDYFILE" || die 6 "$CADDYFILE holds other configuration (it may belong to an existing website). This script will not replace it. Nothing was changed."
[ ! -e "$ROLLBACK_FILE" ] || die 2 "$ROLLBACK_FILE already exists: a first original is never overwritten"
mkdir -p "$CONF_D"
cp -a "$CADDYFILE" "$ROLLBACK_FILE"
cp "$NEW" "$CADDYFILE"
if ! caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>"$NEW.err"; then
  cat "$NEW.err" >&2; cp -a "$ROLLBACK_FILE" "$CADDYFILE"; die 6 "Caddy rejected the top-level file: the original was put back and nothing was reloaded."
fi
if ! systemctl reload caddy; then
  cp -a "$ROLLBACK_FILE" "$CADDYFILE"; systemctl reload caddy >/dev/null 2>&1; die 6 "Caddy would not reload: the original was put back."
fi
say "the rehearsal top-level file is in place at $CADDYFILE (original kept at $ROLLBACK_FILE)"
