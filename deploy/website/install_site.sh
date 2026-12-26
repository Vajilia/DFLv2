#!/bin/sh
# Install a build of the static site as a new release and switch to it atomically. Usage: install_site.sh SITE_DIR
# Layout:  $BASE/site/releases/<id>/ ... and $BASE/site/current -> releases/<id>  (the symlink is replaced in one rename; no moment without a site).
# It never touches the feed ($BASE/feed) or the league. Keeps the last $KEEP releases so rollback.sh can switch back.
set -eu
SRC="${1:?usage: install_site.sh SITE_DIR}"
BASE="${BASE:-/srv/dflv2}"
KEEP="${KEEP:-5}"
[ -f "$SRC/index.html" ] && [ -d "$SRC/assets" ] || { echo "not a site directory: $SRC" >&2; exit 2; }
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BASE/site/releases"
# A second install within the same second (a retried script) must get its OWN release name: `mv X.partial X` onto an existing directory moves the copy INSIDE it, and the live
# site would then hold a nested copy. (Found by tools/served_tree_check.py, 2026-12-26.) Names stay sortable: 20261226T110122Z, 20261226T110122Z-2, ...
id="$stamp"; n=1
while [ -e "$BASE/site/releases/$id" ] || [ -e "$BASE/site/releases/$id.partial" ]; do n=$((n + 1)); id="$stamp-$n"; done
rel="$BASE/site/releases/$id"
cp -a "$SRC" "$rel.partial"
mv "$rel.partial" "$rel"
ln -sfn "releases/$id" "$BASE/site/.current.new"
mv -T "$BASE/site/.current.new" "$BASE/site/current"
ls -1 "$BASE/site/releases" | sort | head -n -"$KEEP" | while read -r old; do rm -rf "$BASE/site/releases/$old"; done
echo "$id"
