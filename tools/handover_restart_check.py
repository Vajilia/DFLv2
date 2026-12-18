#!/usr/bin/env python3
"""A real built store across the season-1 -> season-2 hand-over in virtual time, once uninterrupted and once with the daemon killed and restarted.

  handover_restart_check.py --store S1 --public P1 --store2 S2 --public2 P2 --kill-at SECONDS [--until SECONDS] [--report FILE]

S1 and S2 are two private copies of the same built root (cp -al root copy: hard links are fine, the daemon replaces files atomically); P1 and P2 are NEW folders.
Time is virtual. Run 1 ticks the daemon from 0 to --until (5 s steps). Run 2 is the same, but at --kill-at the daemon object is dropped, and a NEW one is made (a new
process: nothing carried but the files) and the clock is left standing for 700 s, the way the whole-season check's restart scenario does. At the end the two public trees
must be equal path for path and byte for byte (except clock and status), the carry record must name season 1 and the same offset, and every story under stories/items must
be present exactly once and be the byte-identical store file; the story lists must name exactly the shown stories. Exit 1 on any difference.
"""
import argparse, hashlib, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflsite import broadcast as B  # noqa: E402
from dflsite import season as S  # noqa: E402

T0 = 1_800_000_000.0


def tree(public):
    out = {}
    for d, _, names in os.walk(public):
        for n in names:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, public)
            if rel.startswith("broadcast/clock.json") or rel == "status.json" or rel.endswith("clock_log.jsonl") or ".tmp" in rel:
                continue
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            out[rel] = h.hexdigest()
    return out


def daemon(store, public):
    return S.SeasonBroadcaster(store, public, guard_publication=False)


def run(store, public, until=None, kill_at=None, target=None, step=5):
    """Ticks the daemon: to wall second `until`, or (target) until the broadcast POSITION reaches `target`. Returns the final broadcast position."""
    os.makedirs(public, exist_ok=False)
    bc = daemon(store, public)
    bc.clock.start(T0, 0.0, B.LEASE_S)
    t, restarted = 0, False
    while True:
        pos = bc.clock.position(T0 + t) or 0.0
        if target is None and t > until:
            return pos
        if target is not None and pos >= target - 1e-6:
            return pos
        if kill_at is not None and t >= kill_at and not restarted:
            restarted = True
            bc = daemon(store, public)               # a new process: nothing in memory
            t += 700                                  # it was away for 700 s
            continue
        bc.tick(T0 + t)
        t += 1 if (target is not None and pos > target - 8) else step


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True); ap.add_argument("--public", required=True)
    ap.add_argument("--store2", required=True); ap.add_argument("--public2", required=True)
    ap.add_argument("--kill-at", type=int, required=True)
    ap.add_argument("--until", type=int, default=None)
    ap.add_argument("--report")
    a = ap.parse_args()
    plan1 = B.get(os.path.join(a.store, S.PLAN))
    until = a.until or int(plan1["total_s"]) + 12000
    target = run(a.store, a.public, until)
    run(a.store2, a.public2, kill_at=a.kill_at, target=target)      # compared at the SAME broadcast position (the clock's own downtime rule decides how long that takes)
    t1, t2 = tree(a.public), tree(a.public2)
    bad = []
    only1, only2 = sorted(set(t1) - set(t2)), sorted(set(t2) - set(t1))
    diff = sorted(k for k in set(t1) & set(t2) if t1[k] != t2[k])
    if only1 or only2 or diff:
        bad.append("trees differ: %d only uninterrupted, %d only restarted, %d bytes differ (e.g. %s)" % (len(only1), len(only2), len(diff), (only1 + only2 + diff)[:4]))
    carries = []
    for st in (a.store, a.store2):
        p = os.path.join(st, S.CARRY)
        c = B.get(p) if os.path.exists(p) else None
        carries.append(None if c is None else {"season": c["season"], "seasons": c["seasons"], "offset_s": c["offset_s"]})
    if carries[0] is None or carries[0] != carries[1]:
        bad.append("carry records differ or are missing: %s" % carries)
    items = [k for k in t2 if k.startswith("stories/items/")]
    for k in items:
        if t2[k] != hashlib.sha256(open(os.path.join(a.store2, k.replace("stories/items/", "stories/items/")), "rb").read()).hexdigest():
            bad.append("story %s is not the store's file" % k); break
    shown = {os.path.basename(k)[:-5] for k in items}
    listed = set()
    for k in t2:
        if k.startswith("stories/S") and "/W" in k:
            listed |= {e["id"] for e in json.load(open(os.path.join(a.public2, k)))["stories"]}
    if listed != shown:
        bad.append("week lists name %d stories, %d are public" % (len(listed), len(shown)))
    rep = {"until": until, "kill_at": a.kill_at, "files": len(t1), "stories_public": len(shown), "carry": carries, "problems": bad, "ok": not bad}
    out = json.dumps(rep, indent=1)
    if a.report:
        open(a.report, "w").write(out)
    print(out)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
