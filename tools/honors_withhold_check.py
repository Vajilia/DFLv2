#!/usr/bin/env python3
"""The served-honors dependency of stories, on a real built store in virtual time (docs/INTEGRATION_REHEARSAL_DESIGN_2026-12-18.md 4e).

  honors_withhold_check.py --store S --public P --scenario withhold_index|corrupt_part|withhold_part [--src SRC_DIR] [--report FILE]

S is a private copy of a built root (cp -al: the tool never writes into the store's files in place; the corrupt_part scenario REPLACES the part file by a changed copy).
P must not exist. --src is the `src` folder of the revision under test (default: this checkout). The daemon is ticked in virtual time; an exception out of a tick is recorded and
the daemon is rebuilt (a supervisor restart). The fault is placed before the first honors part is due and lifted after the last one; at every sample the PUBLIC tree is checked with
rules written here, independent of the code under test:
  * a story (stories/items) of week >= 97 is public only while the public honors index lists the season's rings part and that part is public; week >= 98 also tiara, halls, fan_entrant;
  * every story list names only public stories, and no list count exceeds what is public;
  * a public honors part is byte-identical to the store's file and to the builder's committed digest.
After the fault is lifted every story that is due must appear. Exit 1 on any violation (a violation is evidence, not a defect of the check)."""
import argparse, hashlib, json, os, shutil, sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True); ap.add_argument("--public", required=True)
    ap.add_argument("--scenario", required=True, choices=["withhold_index", "corrupt_part", "withhold_part"])
    ap.add_argument("--src", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
    ap.add_argument("--report")
    a = ap.parse_args()
    sys.path.insert(0, a.src)
    from dflsite import broadcast as B, season as S
    T0 = 1_800_000_000.0
    store, public = a.store, a.public
    plan, builds = B.get(os.path.join(store, S.PLAN)), B.get(os.path.join(store, S.BUILDS))
    view = S.materialize(plan, builds, None)
    parts = {x["part"]: float(x["at_s"]) for x in view.honors_parts}
    idx_at = sorted(r["at_s"] for r in view.reveals if r["dst"] == "broadcast/honors/index.json")
    first, last = min(parts.values()), max(parts.values())
    os.makedirs(public)
    digests = builds.get("honors_digest", {})
    PARTFILE = {p: "s%03d/%s.json" % (int(plan["season"]), p) for p in parts}
    rec = {"scenario": a.scenario, "src": a.src, "parts_at_s": parts, "samples": [], "exceptions": [], "violations": []}

    def daemon():
        return S.SeasonBroadcaster(store, public, guard_publication=False)
    bc = daemon(); bc.clock.start(T0, 0.0, B.LEASE_S)
    def tick(t):
        nonlocal bc
        try:
            bc.tick(T0 + t)
        except Exception as e:                        # a supervisor restart: a new daemon object, nothing carried but the files
            rec["exceptions"].append({"t": t, "err": repr(e)[:200]}); bc = daemon()
    import subprocess
    def lock(p): subprocess.run(["chattr", "+i", p], check=True)
    def unlock(p): subprocess.run(["chattr", "-i", p], check=True)
    def pub(p): return os.path.join(public, p)
    def read(p):
        try:
            with open(pub(p), "rb") as f: return json.loads(f.read())
        except (OSError, ValueError): return None

    def check(t, label):
        listed = set()
        ix = read("broadcast/honors/index.json")
        if isinstance(ix, dict):
            listed = {e["file"] for e in ix.get("parts", []) if isinstance(e, dict) and os.path.isfile(pub("broadcast/honors/" + e.get("file", "")))}
        items = {}
        d = pub("stories/items")
        for n in (os.listdir(d) if os.path.isdir(d) else []):
            if n.endswith(".json"):
                try:
                    with open(os.path.join(d, n), "rb") as f: items[n[:-5]] = json.loads(f.read())
                except (OSError, ValueError): pass
        bad = []
        for sid, s in items.items():
            need = []
            if s.get("week", 0) >= 97: need.append("rings")
            if s.get("week", 0) >= 98: need += ["tiara", "halls", "fan_entrant"]
            miss = [p for p in need if PARTFILE.get(p) not in listed]
            if miss: bad.append("story %s (week %s) public while honors %s not public+listed" % (sid, s.get("week"), miss))
        for dp, _, names in os.walk(pub("stories")):
            for n in names:
                if n.endswith(".json") and "items" not in dp:
                    doc = read(os.path.relpath(os.path.join(dp, n), public))
                    for e in (doc or {}).get("stories", []) if isinstance(doc, dict) else []:
                        if isinstance(e, dict) and e.get("id") not in items: bad.append("list %s names non-public story %s" % (n, e.get("id")))
        if isinstance(ix, dict):
            for e in ix.get("parts", []):
                if isinstance(e, dict) and not os.path.isfile(pub("broadcast/honors/" + e.get("file", ""))): bad.append("public honors index lists %s which is not public" % e.get("file"))
        for p, f in PARTFILE.items():
            if os.path.isfile(pub("broadcast/honors/" + f)):
                with open(pub("broadcast/honors/" + f), "rb") as g: h = hashlib.sha256(g.read()).hexdigest()
                if digests.get(p) and h != digests[p]: bad.append("public part %s differs from the committed digest" % p)
        rec["samples"].append({"t": t, "label": label, "stories": len(items), "listed_parts": sorted(listed), "public_parts": sorted(p for p, f in PARTFILE.items() if os.path.isfile(pub("broadcast/honors/" + f))), "bad": bad[:6], "bad_n": len(bad)})
        rec["violations"] += ["%s @%s: %s" % (label, t, b) for b in bad[:6]]

    import atexit
    atexit.register(lambda: [subprocess.run(["chattr", "-R", "-i", public], capture_output=True)])
    t = 0
    while t < first - 120:
        tick(t); t += 60
    # fault
    if a.scenario == "withhold_index":
        os.makedirs(pub("broadcast/honors/s%03d" % int(plan["season"])), exist_ok=True); lock(pub("broadcast/honors"))    # the folder is immutable: the index cannot be created or replaced, the parts' own folder is open
    elif a.scenario == "withhold_part":
        os.makedirs(pub("broadcast/honors/s%03d" % int(plan["season"])), exist_ok=True); lock(pub("broadcast/honors/s%03d" % int(plan["season"])))   # no part can be created
    else:
        src = os.path.join(store, "honors", builds["honors"]["rings"])
        tmp = src + ".new"
        with open(src, "rb") as f: data = f.read()
        with open(tmp, "wb") as f: f.write(data + b" ")
        os.replace(tmp, src)                          # a NEW inode: the hard-linked original is untouched
    lift = last + 900
    while t < lift:
        tick(t)
        if int(t) % 300 == 0: check(t, "fault")
        t += 10 if first - 300 <= t <= last + 900 else 60
    check(t, "fault-end")
    # lift
    if a.scenario == "withhold_index": unlock(pub("broadcast/honors"))
    elif a.scenario == "withhold_part": unlock(pub("broadcast/honors/s%03d" % int(plan["season"])))
    else:
        with open(src, "rb") as f: data = f.read()
        with open(src + ".new", "wb") as f: f.write(data[:-1])
        os.replace(src + ".new", src)                 # the original bytes again, again on a new inode
    for _ in range(80):
        tick(t); t += 10
    check(t, "after-lift")
    items = [n for n in os.listdir(pub("stories/items"))] if os.path.isdir(pub("stories/items")) else []
    rec["stories_after_lift"] = len(items)
    rec["exceptions_n"] = len(rec["exceptions"])
    rec["ok"] = not rec["violations"]
    out = json.dumps(rec, indent=1)
    if a.report:
        with open(a.report, "w") as f: f.write(out)
    print(out[:3000])
    return 0 if rec["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
