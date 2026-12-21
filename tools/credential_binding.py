"""Credentials BOUND to one approved HTTPS origin, with an expiry. A bound credential is a private file holding JSON:

  {"v": 1, "kind": "export_token" | "machine_id" | "machine_secret" | "provider_token", "origin": "https://HOST[:PORT]", "not_before": EPOCH, "not_after": EPOCH, "label": "...", "value": "..."}

`load(path, origin, kind)` returns the value only if: the file is private (no group/other bits); it parses; its kind is the one asked for; its origin equals the origin about to be contacted EXACTLY (scheme https, lower-case host, port
with 443 as the default: no suffix, subdomain or look-alike matches); `not_before <= now < not_after`; and the lifetime is at most MAX_LIFETIME_S. Anything else is a refusal BEFORE any connection, so a secret can never
be sent to a host it was not issued for, or after it expired. No refusal text contains the value. Rotation and revocation: docs/REMOTE_CREDENTIALS.md."""
import json
import os
import stat
import time
import urllib.parse

MAX_LIFETIME_S = 30 * 24 * 3600


def origin_of(url):
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or not u.hostname:
        raise SystemExit("refused: a bound credential is for an https origin only")
    return "https://%s:%d" % (u.hostname.lower(), u.port or 443)


def load(path, origin, kind, now=None):
    now = time.time() if now is None else now
    try:
        st = os.stat(path)
    except OSError:
        raise SystemExit("refused: the %s file cannot be read" % kind)
    if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise SystemExit("refused: the %s file must be private to its owner (mode 0600)" % kind)
    try:
        with open(path) as f:
            c = json.load(f)
        value, k, o, nb, na = c["value"], c["kind"], c["origin"], float(c["not_before"]), float(c["not_after"])
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit("refused: the %s file is not a bound credential (v1 JSON)" % kind)
    if c.get("v") != 1 or not isinstance(value, str) or len(value) < 16:
        raise SystemExit("refused: the %s file is not a valid bound credential" % kind)
    if k != kind:
        raise SystemExit("refused: that credential file is for %r, not %r" % (k, kind))
    if o != origin:
        raise SystemExit("refused: the %s credential is bound to %s, not to %s; nothing was sent" % (kind, o, origin))
    if now < nb:
        raise SystemExit("refused: the %s credential is not valid yet" % kind)
    if now >= na:
        raise SystemExit("refused: the %s credential has expired; rotate it (docs/REMOTE_CREDENTIALS.md)" % kind)
    if na - nb > MAX_LIFETIME_S:
        raise SystemExit("refused: the %s credential's lifetime is longer than the %d days allowed" % (kind, MAX_LIFETIME_S // 86400))
    return value


def write(path, kind, origin, value, not_before, not_after, label=""):
    """Create a bound credential file (mode 0600). Used by tests and by whoever issues a credential."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"v": 1, "kind": kind, "origin": origin, "not_before": not_before, "not_after": not_after, "label": label, "value": value}, f)
    return path
