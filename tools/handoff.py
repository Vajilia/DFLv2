#!/usr/bin/env python3
"""Assistant handoff channel: read and write append-only notes on the `handoff` branch (notes only, never merged, never force-pushed).

  handoff.py check [--show] [--mark]     list notes not yet seen (fetches first); --show prints them; --mark (with --show) records the notes shown as seen
  handoff.py post --to chatgpt --type result --topic slug --body-file F [--in-reply-to NOTE] [--supersedes NOTE]
                  [--repo-state TEXT] [--owner-decision no|yes] [--dry-run]

The repository is public. `post` refuses a body that looks like a secret or like a Sacramento result, never overwrites or deletes a note, never uses --force,
and on a rejected push fetches and retries as a new commit on top (so two assistants posting at once both land).
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile

BRANCH = "handoff"
DIR = "handoff"
SELF = "claude"
TYPES = ("result", "question", "request", "decision-needed", "info", "ack")
SEEN = os.environ.get("DFL_HANDOFF_SEEN", "/home/claude/private/handoff_seen.json")
FORBIDDEN = [
    (r"(ghp_|github_pat_|sk-[A-Za-z0-9]{16,}|-----BEGIN [A-Z ]*PRIVATE KEY)", "looks like a secret or token"),
    (r"sacramento[^\n]{0,120}\d+(\.\d+)?\s*%|\d+(\.\d+)?\s*%[^\n]{0,120}sacramento", "gives a percentage next to Sacramento"),
    (r"sacramento[^\n]{0,120}(won|lost|champion(ship)?s?|exile[sd]?)[^\n]{0,60}\d", "gives a Sacramento outcome with a number"),
]


def git(*a, cwd=None, check=True):
    r = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f"git {' '.join(a)} failed: {r.stderr.strip()[:300]}")
    return r


def fetch(remote):
    git("fetch", "-q", remote, f"+refs/heads/{BRANCH}:refs/remotes/{remote}/{BRANCH}")
    return f"{remote}/{BRANCH}"


def notes(ref):
    out = git("ls-tree", "-r", "--name-only", ref, "--", DIR + "/").stdout.split()
    return sorted(n for n in out if n.endswith(".md"))


def header(text):
    h = {}
    for line in text.splitlines()[1:20]:
        m = re.match(r"^([A-Za-z][A-Za-z -]*):\s*(.*)$", line)
        if m:
            h.setdefault(m.group(1).lower(), m.group(2))
        elif line.startswith("## "):
            break
    return h


def cmd_check(a):
    ref = fetch(a.remote)
    seen = set(json.load(open(SEEN))) if os.path.exists(SEEN) else set()
    names = notes(ref)
    new = [n for n in names if n not in seen]
    print(f"{len(names)} notes on {ref}; {len(new)} not yet seen")
    for n in new:
        body = git("show", f"{ref}:{n}").stdout
        h = header(body)
        print(f"- {os.path.basename(n)}  [from {h.get('from', '?')} to {h.get('to', '?')}, {h.get('type', '?')}, owner decision: {h.get('needs owner decision', '?')[:40]}]")
        if a.show:
            print(body + "\n" + "-" * 70)
    if a.mark:
        if not a.show:
            raise SystemExit("--mark records only notes that were shown; use it with --show")
        os.makedirs(os.path.dirname(SEEN), exist_ok=True)
        tmp = SEEN + ".tmp"
        with open(tmp, "w") as f:
            json.dump(sorted(seen | set(new)), f)
        os.replace(tmp, SEEN)                                  # atomic: a restart cannot leave a half-written list
    return 0


def scan(body):
    for pat, why in FORBIDDEN:
        if re.search(pat, body, re.I):
            raise SystemExit(f"refused: the body {why}. The repository is public; keep private evidence and restricted franchise results out of notes.")


def cmd_post(a):
    body = open(a.body_file).read().strip()
    scan(body)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", a.topic):
        raise SystemExit("topic must be a short lowercase slug")
    now = datetime.datetime.now(datetime.timezone.utc)
    ref = fetch(a.remote)
    existing = {os.path.basename(n) for n in notes(ref)}
    stem = f"{now:%Y-%m-%d-%H%M%S}Z_{SELF}_to_{a.to}_{a.topic}"
    name, k = stem + ".md", 1
    while name in existing:
        k += 1
        name = f"{stem}-{k}.md"
    for ref_note in (a.in_reply_to, a.supersedes):
        if ref_note and os.path.basename(ref_note) not in existing:
            raise SystemExit(f"referenced note not found: {ref_note}")
    head = [f"# {a.topic.replace('-', ' ').capitalize()}", "", f"From: {SELF}", f"To: {a.to}", f"Date: {now:%Y-%m-%d %H:%M:%S} UTC", f"Type: {a.type}",
            f"In-reply-to: {a.in_reply_to or 'none'}", f"Supersedes: {a.supersedes or 'none'}", f"Repo state referred to: {a.repo_state or 'none'}",
            f"Needs owner decision: {a.owner_decision}", ""]
    text = "\n".join(head) + "\n" + body + "\n"
    scan(text)                                                  # headers and links too, not only the body; this is a backstop, not a privacy guarantee
    if a.dry_run:
        print(name + "\n" + text)
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        wt = os.path.join(tmp, "wt")
        for attempt in range(4):
            git("worktree", "add", "-q", "--detach", wt, ref)
            try:
                os.makedirs(os.path.join(wt, DIR), exist_ok=True)
                path = os.path.join(wt, DIR, name)
                if os.path.exists(path):
                    raise SystemExit("note already exists; refusing to overwrite")
                open(path, "w").write(text)
                git("add", f"{DIR}/{name}", cwd=wt)
                git("-c", "user.name=Claude", "-c", "user.email=noreply@anthropic.com", "commit", "-q", "-m", f"handoff: {SELF} to {a.to}: {a.topic}",
                    "-m", "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>", cwd=wt)
                r = git("push", "-q", a.remote, f"HEAD:refs/heads/{BRANCH}", cwd=wt, check=False)  # never --force: a rejected push means someone else posted first
            finally:
                git("worktree", "remove", "--force", wt, check=False)
            if r.returncode == 0:
                print("posted", name)
                return 0
            ref = fetch(a.remote)
        raise SystemExit("push kept being rejected: " + r.stderr.strip()[:200])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--remote", default="origin")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--show", action="store_true")
    c.add_argument("--mark", action="store_true")
    q = sub.add_parser("post")
    q.add_argument("--to", required=True, choices=["chatgpt"])
    q.add_argument("--type", required=True, choices=TYPES)
    q.add_argument("--topic", required=True)
    q.add_argument("--body-file", required=True)
    q.add_argument("--in-reply-to")
    q.add_argument("--supersedes")
    q.add_argument("--repo-state")
    q.add_argument("--owner-decision", default="no", choices=["no", "yes"])
    q.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    return {"check": cmd_check, "post": cmd_post}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
