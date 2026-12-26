#!/bin/sh
# Install the DFLv2 STAGING site beside the live one. Run as root on the Droplet, from the unpacked deployment package:
#     sh install_staging.sh PACKAGE_DIR
# It never touches the production site block, never restarts Caddy (only `systemctl reload`, and only after `caddy validate` passes), and undoes its
# Caddy change itself if validation fails. Every step is repeatable.  See docs/STAGING_RUNBOOK.md.
#
# Environment (defaults in brackets):
#   HOST [preview.diamondfootballleague.com]   BASE [/srv/dflv2]   CADDY_DIR [/etc/caddy]   CADDYFILE [$CADDY_DIR/Caddyfile]
#   CONF_D [$CADDY_DIR/conf.d]   ROLLBACK_ROOT [/root/dfl-rollback]   SNAPSHOT_MAX_AGE_MIN [1440]   SERVICE_USER [dflv2]
#   FORCE_DNS=1  go on even though the host does not resolve to this machine (Caddy will then be unable to get a certificate)
set -eu
PKG="${1:?usage: install_staging.sh PACKAGE_DIR}"
HOST="${HOST:-preview.diamondfootballleague.com}"
BASE="${BASE:-/srv/dflv2}"
CADDY_DIR="${CADDY_DIR:-/etc/caddy}"
CADDYFILE="${CADDYFILE:-$CADDY_DIR/Caddyfile}"
CONF_D="${CONF_D:-$CADDY_DIR/conf.d}"
ROLLBACK_ROOT="${ROLLBACK_ROOT:-/root/dfl-rollback}"
SNAPSHOT_MAX_AGE_MIN="${SNAPSHOT_MAX_AGE_MIN:-1440}"
SERVICE_USER="${SERVICE_USER:-dflv2}"
SNIPPET="$CONF_D/dflv2-preview.caddy"
say() { printf '%s\n' "$*"; }
die() { code="$1"; shift; say "STOPPED: $*" >&2; exit "$code"; }

# ---- 0. preconditions (nothing is changed before all of these hold)
[ "$(id -u)" = 0 ] || [ "${ALLOW_NON_ROOT:-}" = 1 ] || die 2 "run as root"
for c in caddy systemctl python3 sha256sum; do command -v "$c" >/dev/null 2>&1 || die 2 "missing command: $c"; done
[ -f "$PKG/PACKAGE.json" ] && [ -f "$PKG/SHA256SUMS" ] && [ -d "$PKG/repo" ] || die 2 "$PKG is not an unpacked deployment package"
(cd "$PKG" && sha256sum -c SHA256SUMS --quiet) || die 2 "the package does not match its SHA256SUMS: do not install it"
PKGID="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['id'])" "$PKG/PACKAGE.json")"
say "package $PKGID verified"
[ -f "$CADDYFILE" ] || die 2 "no Caddyfile at $CADDYFILE (set CADDYFILE if it lives elsewhere)"

# ---- 0b. staging is SEED-ONLY: a feed folder that already holds anything its release manifests do not list, and above all a populated broadcast tree, is refused HERE, before any
#      directory, symlink, site release, seed or Caddy file is touched (the package's own copy of tools/served_tree_check.py, run without --store on purpose). Run again after the seed is
#      copied (6b) on the finished tree. A populated tree is accepted only by cutover_production.sh with STORE=<the run store>.
if [ -d "$BASE/feed" ] && [ -n "$(ls -A "$BASE/feed" 2>/dev/null | grep -v '^\.' || true)" ]; then
  python3 -I "$PKG/repo/tools/served_tree_check.py" feed --feed-root "$BASE/feed" >"${TMPDIR:-/tmp}/.dfl_staging_feed_check.$$" 2>&1 || { cat "${TMPDIR:-/tmp}/.dfl_staging_feed_check.$$" >&2; rm -f "${TMPDIR:-/tmp}/.dfl_staging_feed_check.$$"; die 5 "the feed folder already holds something its release manifests do not list, or a populated broadcast tree (staging is seed-only): NOTHING was changed"; }
  rm -f "${TMPDIR:-/tmp}/.dfl_staging_feed_check.$$"
fi

# ---- 1. a rollback copy must exist and be recent
if ! find "$ROLLBACK_ROOT" -maxdepth 1 -mindepth 1 -mmin "-$SNAPSHOT_MAX_AGE_MIN" 2>/dev/null | grep -q .; then
  die 3 "no rollback copy newer than $SNAPSHOT_MAX_AGE_MIN minutes in $ROLLBACK_ROOT. Run  sh $PKG/repo/deploy/website/snapshot_config.sh  first (and take the DigitalOcean snapshot)."
fi
say "rollback copy found: $(ls -1dt "$ROLLBACK_ROOT"/* | head -n 1)"

# ---- 2. DNS: the staging host must already point here, or HTTPS cannot be issued
mine="$( (ip -o addr show 2>/dev/null | awk '{print $4}' | cut -d/ -f1; curl -fsS -m 3 http://169.254.169.254/metadata/v1/interfaces/public/0/ipv4/address 2>/dev/null) | sort -u)"
theirs="$(getent ahosts "$HOST" 2>/dev/null | awk '{print $1}' | sort -u)"
if [ -z "$theirs" ]; then
  [ "${FORCE_DNS:-}" = 1 ] || die 4 "$HOST does not resolve yet. Add the DNS record first (docs/STAGING_RUNBOOK.md, step 2), wait for it, and run this again."
  say "WARNING: $HOST does not resolve; continuing because FORCE_DNS=1 (no HTTPS certificate will be issued until it does)"
else
  hit=""; for a in $theirs; do echo "$mine" | grep -qx "$a" && hit="$a"; done
  if [ -z "$hit" ]; then
    [ "${FORCE_DNS:-}" = 1 ] || die 4 "$HOST resolves to [$(echo $theirs)] but this machine's addresses are [$(echo $mine)]. Fix the DNS record (or use FORCE_DNS=1 to go on anyway)."
    say "WARNING: DNS does not point at this machine; continuing because FORCE_DNS=1"
  else say "DNS ok: $HOST -> $hit (this machine)"; fi
fi

# ---- 3. user and directories (nothing existing is moved)
id "$SERVICE_USER" >/dev/null 2>&1 || useradd --system --home-dir "$BASE" --shell /usr/sbin/nologin "$SERVICE_USER"
mkdir -p "$BASE/repo-releases" "$BASE/site" "$BASE/feed" "$BASE/league"
chmod 755 "$BASE"

# ---- 4. the code, as a new directory beside any earlier one; BASE/repo is a symlink switched in one rename
dest="$BASE/repo-releases/$PKGID"
if [ ! -d "$dest" ]; then cp -a "$PKG/repo" "$dest.partial" && mv "$dest.partial" "$dest"; fi
ln -sfn "repo-releases/$PKGID" "$BASE/.repo.new" && mv -T "$BASE/.repo.new" "$BASE/repo"
say "code installed: $BASE/repo -> repo-releases/$PKGID"

# ---- 5. the site (a new release; the previous one stays for rollback.sh --site)
BASE="$BASE" sh "$BASE/repo/deploy/website/install_site.sh" "$BASE/repo/site" >/dev/null
say "site installed: $(readlink "$BASE/site/current")"

# ---- 6. the seed feed (verified before and after copying; the previous feed release, if any, stays)
chown -R "$SERVICE_USER":"$SERVICE_USER" "$BASE/feed"
if [ -d "$PKG/seed-feed" ]; then
  # The seed is read by the service user, who cannot enter /root (where a package is usually unpacked) and must not be given a way to: copy it to a
  # folder under $BASE that anyone may read, install from there, and remove the copy.
  seed_stage="$BASE/.seed-incoming"; rm -rf "$seed_stage"; cp -a "$PKG/seed-feed" "$seed_stage"; chmod -R a+rX "$seed_stage"
  if command -v runuser >/dev/null 2>&1; then runuser -u "$SERVICE_USER" -- python3 -I "$BASE/repo/tools/seed_feed.py" "$seed_stage" "$BASE/feed"
  else su -s /bin/sh "$SERVICE_USER" -c "python3 -I '$BASE/repo/tools/seed_feed.py' '$seed_stage' '$BASE/feed'"; fi
  rm -rf "$seed_stage"
else
  say "no seed feed in this package: the feed folder is left as it is (a league exporter fills it)"
fi
chmod -R a+rX "$BASE/site" "$BASE/feed" "$BASE/repo-releases"

# ---- 6b. allow-list of what the server may serve (tools/served_tree_check.py): the site must be exactly the reviewed site/, the feed only what its release manifests list. The Caddy
#      rules hide private NAMES; they cannot know that a file with an ordinary public name was never reviewed. A failure stops here, before Caddy is touched.
#      STAGING IS SEED-ONLY: the feed check is run WITHOUT --store on purpose, so a feed folder that holds a populated broadcast tree (broadcast/, playback/ files) is refused, whatever else is set.
#      A populated tree is accepted only by cutover_production.sh with STORE=<the run store> (strict eligibility, required files and content, read only).
CHECK="$BASE/repo/tools/served_tree_check.py"
[ -f "$CHECK" ] || die 2 "no $CHECK: deploy the site first (deploy_pinned.sh)"
python3 -I "$CHECK" site --site-root "$BASE/site/current" --reference "$BASE/repo/site" >"$BASE/.served_tree_site.txt" 2>&1 || { cat "$BASE/.served_tree_site.txt" >&2; die 5 "the installed site is not exactly the reviewed site (nothing about Caddy was changed)"; }
if [ -n "$(ls -A "$BASE/feed" 2>/dev/null | grep -v '^\.' || true)" ]; then
  python3 -I "$CHECK" feed --feed-root "$BASE/feed" >"$BASE/.served_tree_feed.txt" 2>&1 || { cat "$BASE/.served_tree_feed.txt" >&2; die 5 "the feed folder holds something its release manifests do not list (nothing about Caddy was changed)"; }
  say "served-tree allow-list: site and feed pass"
else
  say "served-tree allow-list: site passes; the feed folder is empty, so there is nothing to serve from it yet"
fi
rm -f "$BASE/.served_tree_site.txt" "$BASE/.served_tree_feed.txt"

# ---- 7. Caddy: add one site block for the staging host in its own file; roll back at once if the configuration does not validate
mkdir -p "$CONF_D"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
cp -a "$CADDYFILE" "$CADDYFILE.dfl-staging.$stamp.bak"
had_snippet=""; [ -f "$SNIPPET" ] && { cp -a "$SNIPPET" "$SNIPPET.$stamp.bak"; had_snippet=1; }
TLS_MODE="${TLS_MODE:-acme-name}"      # `files` (with TLS_CERT and TLS_KEY) is for local rehearsals only
[ -f "$BASE/repo/tools/render_public_caddy.py" ] && [ -f "$BASE/repo/deploy/public/Caddyfile.public.template" ] || die 2 "this package has no hardened public template or renderer"
python3 -I "$BASE/repo/tools/render_public_caddy.py" render --host "$HOST" --tls "$TLS_MODE" --feed-root "$BASE/feed" --site-root "$BASE/site/current" ${TLS_CERT:+--tls-cert "$TLS_CERT"} ${TLS_KEY:+--tls-key "$TLS_KEY"} > "$SNIPPET.new" \
  || { rm -f "$SNIPPET.new"; die 5 "the hardened public block could not be rendered for $HOST; the Caddyfile was not changed."; }
chmod 644 "$SNIPPET.new" && mv "$SNIPPET.new" "$SNIPPET"   # explicit mode: Caddy runs as another user, and a root shell with umask 077 once left this 0600 and the reload failed   # explicit mode: Caddy runs as another user, and a root shell with umask 077 once left this 0600 and the reload failed
IMPORT="import $CONF_D/*.caddy"
added=""
if ! grep -Eq "^[[:space:]]*import[[:space:]]+(\./)?(conf\.d|$CONF_D)/\*" "$CADDYFILE"; then printf '\n# added by install_staging.sh (DFLv2 staging): drop-in site blocks\n%s\n' "$IMPORT" >> "$CADDYFILE"; added=1; fi
undo() {
  cp -a "$CADDYFILE.dfl-staging.$stamp.bak" "$CADDYFILE"
  if [ -n "$had_snippet" ]; then cp -a "$SNIPPET.$stamp.bak" "$SNIPPET"; else rm -f "$SNIPPET"; fi
}
if ! caddy validate --config "$CADDYFILE" --adapter caddyfile; then
  undo; die 5 "Caddy rejected the configuration; the Caddyfile and snippet are back as they were and Caddy was not reloaded."
fi
if ! systemctl reload caddy; then
  undo; caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1 && systemctl reload caddy || true
  die 6 "Caddy would not reload; the previous configuration was restored."
fi
python3 - "$PKG/PACKAGE.json" "$BASE" "$(sha256sum "$PKG/SHA256SUMS" | cut -d' ' -f1)" "$(readlink "$BASE/site/current")" <<'PY'
import json, sys, time
meta = json.load(open(sys.argv[1]))
rec = {"commit": meta["commit"], "package_id": meta["id"], "package_sums_sha256": sys.argv[3], "site_release": sys.argv[4], "spec_edition": meta.get("spec_edition"),
       "installed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "dirty": meta.get("dirty")}
json.dump(rec, open(sys.argv[2] + "/DEPLOYED_REVISION.json.new", "w"), indent=1, sort_keys=True)
PY
mv "$BASE/DEPLOYED_REVISION.json.new" "$BASE/DEPLOYED_REVISION.json"; chmod 644 "$BASE/DEPLOYED_REVISION.json"
# the site is recorded on its own as well, so that a later frontend-only update can change it without touching the engine/tools record above
python3 -I "$BASE/repo/deploy/website/record_site_revision.py" --base "$BASE" --commit "$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["commit"])' "$PKG/PACKAGE.json")" \
  --release "$(basename "$(readlink "$BASE/site/current")")" --site-dir "$BASE/repo/site" --by install_staging.sh
say "Caddy reloaded with the staging block for $HOST (Caddyfile import line added: ${added:-no, it was already there}). Backup: $CADDYFILE.dfl-staging.$stamp.bak"
say ""
say "NEXT: from any computer run:  python3 $BASE/repo/tools/verify_deployment.py https://$HOST --production https://${PRODUCTION_HOST:-diamondfootballleague.com} --baseline <file saved before the install>"
