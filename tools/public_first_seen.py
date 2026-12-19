#!/usr/bin/env python3
"""Sample a LIVE public folder and record when each file of the watched surfaces first became visible (wall time and broadcast position).

  public_first_seen.py --public P --clock STORE/clock.json --out FILE.jsonl [--every 5]

Watched: stories/items, transactions/releases, stats/releases, playback/games, broadcast/replays, broadcast/live/<game>/ (head, end), broadcast/honors. Resolution is the sampling interval.
Read-only: it never writes under P. One JSON line per new file: {"f": relative path, "wall": ..., "pos": broadcast position at that wall second}."""
import argparse, json, os, time

WATCH = ("stories/items", "transactions/releases", "stats/releases", "playback/games", "broadcast/replays", "broadcast/honors")


def position(clock):
    try:
        with open(clock) as f: c = json.load(f)
        return c["anchor_pos"] + (time.time() - c["anchor_wall"]) if c.get("state") == "running" else c["anchor_pos"]
    except (OSError, ValueError, KeyError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--public", required=True); ap.add_argument("--clock", required=True); ap.add_argument("--out", required=True); ap.add_argument("--every", type=float, default=5.0)
    a = ap.parse_args()
    seen = set()
    if os.path.exists(a.out):
        with open(a.out) as f:
            seen = {json.loads(l)["f"] for l in f if l.strip()}
    while True:
        t = time.time(); pos = position(a.clock); new = []
        roots = [os.path.join(a.public, w) for w in WATCH]
        live = os.path.join(a.public, "broadcast", "live")
        if os.path.isdir(live):
            roots += [os.path.join(live, g) for g in os.listdir(live)]
        for r in roots:
            if not os.path.isdir(r): continue
            for dp, dn, fn in os.walk(r):
                for n in fn:
                    if ".tmp" in n: continue
                    rel = os.path.relpath(os.path.join(dp, n), a.public)
                    if "/live/" in "/" + rel and not (n.startswith("head") or n == "end.json" or n == "manifest.json"): continue
                    if rel not in seen: seen.add(rel); new.append(rel)
        if new:
            with open(a.out, "a") as f:
                for rel in new: f.write(json.dumps({"f": rel, "wall": round(t, 2), "pos": None if pos is None else round(pos, 2)}) + "\n")
        time.sleep(max(0.5, a.every - (time.time() - t)))


if __name__ == "__main__":
    main()
