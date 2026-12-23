#!/bin/sh
# PHASE A of a private rehearsal on a public IPv4 address: get the HTTPS certificate BEFORE any viewer content, feed, credentials or league data exist on the host.
# Run as root, from a TOOLS-ONLY layout (tools/render_rehearsal_caddy.py + deploy/rehearsal/: no package, no league), after Caddy is installed and BEFORE access_gate.sh:
#     HOST=203.0.113.7 CERT_MODE=staging    sh issue_certificate.sh      # rehearsal of the issuance itself (Let's Encrypt STAGING: not trusted by browsers or the gate)
#     HOST=203.0.113.7 CERT_MODE=production sh issue_certificate.sh      # the real certificate (shortlived profile, about 6 days, enough for the 72-hour deadline)
# What it does, in this order, and stops at the first failure:
#   1. refuses unless Certbot >= 5.4 is installed (older versions cannot do a WEBROOT challenge for an IP address); never installs software itself
#   2. creates ONE folder for challenge files, $WEBROOT, owned by root, with nothing else in it, and installs a Caddy block that serves ONLY /.well-known/acme-challenge/* from it
#      over plain HTTP and redirects everything else to https://HOST (render-acme80; no viewer, no feed, no log, no listing); validates; reloads (never restarts)
#   3. only if the OWNER has already read and accepted the subscriber agreement by registering an account (this script never passes --agree-tos): runs  certbot certonly --preferred-profile shortlived --webroot --webroot-path $WEBROOT --ip-address HOST --deploy-hook deploy/rehearsal/certbot_deploy_hook.sh
#      (adds --staging for CERT_MODE=staging); the hook copies the pair to $TLS_DIR/HOST/, checks it (key not world-readable, key matches, names HOST, valid >= MIN_CERT_HOURS) and reloads
#   4. production only: checks the pair once more and says what it found (never any key material)
# It never reads or writes the viewer, feed, private or monitor folders, never creates credentials, never opens another port, never uses a bypass. Everything it adds is listed on exit.
# Environment (defaults in brackets): HOST (required, a public IPv4)  CERT_MODE (required: staging or production)  WEBROOT [/var/lib/dfl-acme/webroot]  TLS_DIR [/etc/dfl-tls]
#   CADDY_DIR [/etc/caddy]  CONF_D [$CADDY_DIR/conf.d]  CADDYFILE [$CADDY_DIR/Caddyfile]  CADDY_GROUP [caddy]  MIN_CERT_HOURS [84]  CERTBOT [certbot]  LE_ACCOUNTS [/etc/letsencrypt/accounts]
#   ALLOW_NON_ROOT=1 (tests only)
# Exit codes: 2 usage/paths/commands, 3 Certbot too old, 6 Caddy rejected the challenge block (nothing changed), 9 Certbot failed, 10 the issued pair failed its checks, 11 the owner has not registered a Let's Encrypt account (subscriber agreement) yet.
set -eu
umask 022
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="${TOOLS:-$HERE/../../tools}"                     # a tools-only layout is enough: TOOLS/render_rehearsal_caddy.py and deploy/rehearsal/ beside it. No package, no league, no store.
HOST="${HOST:?HOST (a public IPv4 address) is required}"
CERT_MODE="${CERT_MODE:?CERT_MODE=staging or production is required}"
WEBROOT="${WEBROOT:-/var/lib/dfl-acme/webroot}"; TLS_DIR="${TLS_DIR:-/etc/dfl-tls}"; CADDY_DIR="${CADDY_DIR:-/etc/caddy}"; CONF_D="${CONF_D:-$CADDY_DIR/conf.d}"
CADDYFILE="${CADDYFILE:-$CADDY_DIR/Caddyfile}"; CADDY_GROUP="${CADDY_GROUP:-caddy}"; MIN_CERT_HOURS="${MIN_CERT_HOURS:-84}"; CERTBOT="${CERTBOT:-certbot}"
BLOCK="$CONF_D/dflv2-acme80.caddy"
say() { printf '%s\n' "$*"; }
die() { code="$1"; shift; say "STOPPED: $*" >&2; exit "$code"; }
[ "$(id -u)" = 0 ] || [ "${ALLOW_NON_ROOT:-}" = 1 ] || die 2 "run as root"
case "$CERT_MODE" in staging|production) ;; *) die 2 "CERT_MODE must be staging or production";; esac
case "$HOST" in *[!0-9.]*|"") die 2 "HOST must be a public IPv4 address";; esac
[ -f "$TOOLS/render_rehearsal_caddy.py" ] && [ -f "$HERE/certbot_deploy_hook.sh" ] || die 2 "this script must sit in deploy/rehearsal/ beside tools/ (a tools-only layout)"
case "$WEBROOT" in /var/lib/*|/tmp/*) ;; *) die 2 "WEBROOT must be a folder of its own under /var/lib";; esac
[ -d "$CONF_D" ] || die 2 "$CONF_D does not exist (is Caddy installed with the conf.d import?)"
[ ! -f "$CADDYFILE" ] || python3 -I "$TOOLS/render_rehearsal_caddy.py" check-toplevel "$CADDYFILE" || die 6 "$CADDYFILE is not the rehearsal top-level file (one global block with auto_https disable_redirects, then the conf.d import). Run deploy/rehearsal/install_toplevel.sh first."
command -v "$CERTBOT" >/dev/null 2>&1 || die 3 "Certbot is not installed: see docs/PRIVATE_ACCESS_REHEARSAL_2026-12-22.md, 'Certbot bootstrap'"
ver="$("$CERTBOT" --version 2>&1 | awk '{print $NF}')"
case "$ver" in [0-9]*.[0-9]*) ;; *) die 3 "cannot read Certbot's version ($ver)";; esac
major="${ver%%.*}"; rest="${ver#*.}"; minor="${rest%%.*}"
{ [ "$major" -gt 5 ] || { [ "$major" -eq 5 ] && [ "$minor" -ge 4 ]; }; } || die 3 "Certbot $ver is too old: a webroot challenge for an IP address needs 5.4 or newer"
say "certbot $ver ok"

# ---- 2. the challenge folder and its block (the previous Caddy configuration is put back if validation fails)
had=0; [ -f "$BLOCK" ] && { cp -a "$BLOCK" "$BLOCK.before"; had=1; }
rm -f "$BLOCK"
python3 -I "$TOOLS/render_rehearsal_caddy.py" render-acme80 --host "$HOST" --webroot "$WEBROOT" --out "$BLOCK" || { [ "$had" = 1 ] && cp -a "$BLOCK.before" "$BLOCK"; die 6 "the challenge block cannot be rendered: nothing was reloaded."; }
mkdir -p "$WEBROOT"; chmod 755 "$WEBROOT"
if [ -n "$(ls -A "$WEBROOT" 2>/dev/null | grep -v '^\.well-known$' || true)" ]; then rm -f "$BLOCK"; [ "$had" = 1 ] && cp -a "$BLOCK.before" "$BLOCK"; die 2 "$WEBROOT holds something besides .well-known: it must hold challenge files only"; fi
if command -v caddy >/dev/null 2>&1 && [ -f "$CADDYFILE" ]; then
  if caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1; then
    systemctl reload caddy || die 6 "Caddy would not reload"
  else
    rm -f "$BLOCK"; [ "$had" = 1 ] && cp -a "$BLOCK.before" "$BLOCK"; die 6 "Caddy rejected the challenge block: it was removed again, nothing was reloaded."
  fi
fi
rm -f "$BLOCK.before"
say "challenge block installed: $BLOCK (serves only /.well-known/acme-challenge/* from $WEBROOT)"

# ---- 3a. The subscriber agreement is the OWNER's to accept: this script never passes --agree-tos, never registers an account and never picks an e-mail address.
# The owner reads the agreement and registers once per server, by hand, before this step:   certbot register [--staging] [--email ADDRESS | --register-unsafely-without-email]
case "$CERT_MODE" in staging) SERVER_DIR=acme-staging-v02.api.letsencrypt.org;; *) SERVER_DIR=acme-v02.api.letsencrypt.org;; esac
LE_ACCOUNTS="${LE_ACCOUNTS:-/etc/letsencrypt/accounts}"
if [ -z "$(ls -A "$LE_ACCOUNTS/$SERVER_DIR/directory" 2>/dev/null || true)" ]; then
  say "the challenge block stays in place (it serves nothing but challenge files)."
  die 11 "no Let's Encrypt account exists for the $CERT_MODE server. The owner must read the subscriber agreement (https://letsencrypt.org/repository/) and register once, by hand:  $CERTBOT register$( [ "$CERT_MODE" = staging ] && printf ' --staging' ) --agree-tos  (adding --email ADDRESS or --register-unsafely-without-email). Then run this again."
fi
say "a Let's Encrypt account for the $CERT_MODE server exists (registered by the owner)"

# ---- 3. Certbot, explicit issuance; the deploy hook installs and checks the pair
mkdir -p "$TLS_DIR"; chmod 755 "$TLS_DIR"
HOOK="$HERE/certbot_deploy_hook.sh"
LINEAGE="$HOST"; [ "$CERT_MODE" = staging ] && LINEAGE="$HOST-staging"
set -- certonly --non-interactive --preferred-profile shortlived --webroot --webroot-path "$WEBROOT" --ip-address "$HOST" --cert-name "$LINEAGE" \
  --deploy-hook "env TLS_DIR=$TLS_DIR CADDY_GROUP=$CADDY_GROUP CADDYFILE=$CADDYFILE MIN_CERT_HOURS=$MIN_CERT_HOURS TOOLS=$TOOLS sh $HOOK"
[ "$CERT_MODE" = staging ] && set -- "$@" --staging
say "running certbot ($CERT_MODE)"
"$CERTBOT" "$@" || die 9 "Certbot failed (see above). Nothing else was changed; the challenge block stays until uninstall."

# ---- 4. what was issued
FLAG="--require-root-owner"; [ "${ALLOW_NON_ROOT:-}" = 1 ] && FLAG=""
python3 -I "$TOOLS/render_rehearsal_caddy.py" check-tls-pair --host "$HOST" --folder "$TLS_DIR/$HOST" --min-hours "$MIN_CERT_HOURS" $FLAG || die 10 "the issued pair failed its checks (above)"
if [ "$CERT_MODE" = staging ]; then
  say "STAGING pair installed. It is NOT trusted by browsers or by the gate: this proved the issuance path only. Remove it before the real run:  rm -rf $TLS_DIR/$HOST ; $CERTBOT delete --cert-name $HOST-staging"
else
  say "PRODUCTION pair installed for $HOST. Next: access_gate.sh up (the access phase), later install_rehearsal.sh."
fi
