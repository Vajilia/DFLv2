#!/usr/bin/env python3
"""Real-data spoiler invariant with positive controls (docs/BROADCAST_REHEARSAL.md T1): change what the broadcast has NOT reached and the public tree must not change.

  future_mutation_check.py --store S --work W [--at 60000] [--src SRC] [--report FILE]

S is a built private store (never written). Hard-linked worlds are made under W (W must not exist) and the daemon is ticked in virtual time to broadcast position --at in each:
  A  pristine
  B  FUTURE mutation: a token is added to a text field of a file of each class whose reveal is more than an hour after --at (a game's replay and live segment, a transactions release, a
     statistics release, a story) and a game's final score (end file) is changed to 777. The public tree of B must equal A's byte for byte and the token must appear nowhere in it.
  C  POSITIVE controls, one world per class: the token is added to a file of that class that was already due. The token must appear in that world's public tree, or the daemon must refuse the
     file (a schema or digest guard, recorded) - either way the check can see a leak of that class; silence is a failure of the check.
Exit 1 on any failure. Worlds' public trees are deleted at the end unless --keep (disk)."""
import argparse, hashlib, json, os, shutil, sys

TOKEN = "T1-MUTATION-TOKEN-5f3a91"
TEXT_KEYS = ("text", "headline", "note", "label", "title", "name")


def has_text(o):
    """True when the document has a string value under a text-like key (the token can be added without leaving the schema)."""
    if isinstance(o, dict):
        return any((isinstance(v, str) and k in TEXT_KEYS) or has_text(v) for k, v in o.items())
    if isinstance(o, list):
        return any(has_text(v) for v in o)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True); ap.add_argument("--work", required=True)
    ap.add_argument("--at", type=float, default=60000.0)
    ap.add_argument("--src", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
    ap.add_argument("--report"); ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    sys.path.insert(0, a.src)
    from dflsite import broadcast as B, season as S
    T0 = 1_800_000_000.0
    plan, builds = B.get(os.path.join(a.store, S.PLAN)), B.get(os.path.join(a.store, S.BUILDS))
    view = S.materialize(plan, builds, None)
    os.makedirs(a.work)

    def classes(sel):
        """One reveal per class whose time satisfies sel(at_s): {class: (at_s, src relative to store)}."""
        out = {}
        for r in sorted(view.reveals, key=lambda r: r["at_s"]):
            src = r.get("src")
            if not src or not sel(r["at_s"]):
                continue
            for cls, pre in (("replay", "playback/games/"), ("transactions", "transactions/releases/"), ("statistics", "stats/releases/"), ("story", "stories/items/")):
                if src.startswith(pre) and cls not in out:
                    full = os.path.join(a.store, src)
                    if os.path.isdir(full):                     # a release is a folder: mutate the first JSON object file in it
                        for d, _, names in sorted(os.walk(full)):
                            for n in sorted(names):
                                if n.endswith(".json") and cls not in out:
                                    try:
                                        with open(os.path.join(d, n), "rb") as f: ok = has_text(json.loads(f.read()))
                                    except ValueError: ok = False
                                    if ok: out[cls] = (r["at_s"], os.path.relpath(os.path.join(d, n), a.store))
                    elif os.path.isfile(full):
                        out[cls] = (r["at_s"], src)
        # live files of a game: the first game whose window starts after the selection
        for w in view.windows:
            if sel(w["start_s"]) and "live" not in out:
                for g in w["games"]:
                    d = os.path.join(a.store, "games", g["gid"].split("/")[1].replace(":", "-") if False else g["gid"].replace("S001/", "S001-").replace(":", "-"))
                    segs = sorted(n for n in (os.listdir(d) if os.path.isdir(d) else []) if n.startswith("s") and n.endswith(".json"))
                    if segs:
                        out["live"] = (w["start_s"], os.path.relpath(os.path.join(d, segs[len(segs) // 2]), a.store)); out["live_end"] = (w["start_s"], os.path.relpath(os.path.join(d, "end.json"), a.store))
                        break
        return out
    future = classes(lambda t: t > a.at + 3600)
    past = classes(lambda t: t < a.at - 3600)
    need = {"replay", "transactions", "statistics", "story", "live", "live_end"}
    if need - set(future) or need - set(past):
        print("cannot pick every class: future %s past %s" % (sorted(future), sorted(past))); return 2

    def mutate_string(doc):
        """Append the token to one existing string value (a key of the schema, so the file stays valid): a text/headline field if there is one."""
        found = []
        def walk(o, key=None):
            if isinstance(o, dict):
                for k in sorted(o): walk(o[k], k)
            elif isinstance(o, list):
                for i, v in enumerate(o): walk(v, key)
            elif isinstance(o, str) and key in TEXT_KEYS: found.append((o, key))
        walk(doc)
        if not found: return False
        def put(o):
            if isinstance(o, dict):
                for k in sorted(o):
                    if isinstance(o[k], str) and o[k] == found[0][0] and k == found[0][1]: o[k] = o[k] + " " + TOKEN; return True
                    if put(o[k]): return True
            elif isinstance(o, list):
                for i, v in enumerate(o):
                    if isinstance(v, str): continue
                    if put(v): return True
            return False
        return put(doc)

    def world(name, muts):
        root = os.path.join(a.work, name)
        shutil.copytree(a.store, os.path.join(root, "store"), copy_function=os.link)
        for f in ("clock.json", "clock_log.jsonl", "daemon.lock", "CANARY.txt"):
            p = os.path.join(root, "store", f)
            if os.path.exists(p): os.remove(p)
        for cls, (at, rel) in muts.items():
            p = os.path.join(root, "store", rel)
            with open(p, "rb") as f: doc = json.loads(f.read())
            if not isinstance(doc, dict): raise SystemExit("not an object: " + rel)
            if cls == "live_end":
                doc["final"]["home"] = 777                  # a RESULT: the final score of a game the broadcast has not reached
            elif not mutate_string(doc): raise SystemExit("no string to mutate in " + rel)
            with open(p + ".new", "w") as f: json.dump(doc, f, separators=(",", ":"))
            os.replace(p + ".new", p)                  # a new inode: the hard-linked original is untouched
        return root

    def run(root, until):
        pub = os.path.join(root, "public"); os.makedirs(pub)
        bc = S.SeasonBroadcaster(os.path.join(root, "store"), pub, guard_publication=False)
        bc.clock.start(T0, 0.0, B.LEASE_S)
        t, exc = 0, None
        while t <= until:
            try:
                bc.tick(T0 + t)
            except Exception as e:                      # a refusal (schema, digest): the daemon stops publishing; recorded, the run ends here
                exc = {"t": t, "err": repr(e)[:240]}; break
            t += 30
        return pub, exc

    def tree(pub):
        out, hits = {}, []
        for d, _, names in os.walk(pub):
            for n in names:
                p = os.path.join(d, n)
                with open(p, "rb") as f: data = f.read()
                rel = os.path.relpath(p, pub)
                if TOKEN.encode() in data or (rel.startswith("broadcast/live/") and rel.endswith("/end.json") and b'"home":777' in data.replace(b" ", b"")): hits.append(rel)
                out[rel] = hashlib.sha256(data).hexdigest()
        return out, hits
    rep = {"at": a.at, "src": a.src, "future_mutated": {k: {"at_s": v[0], "file": v[1]} for k, v in future.items()}, "past_mutated": {k: {"at_s": v[0], "file": v[1]} for k, v in past.items()}, "problems": []}
    res, excs = {}, {}
    for name, muts in (("A", {}), ("B", future)):
        root = world(name, muts); pub, exc = run(root, a.at); res[name] = tree(pub); excs[name] = exc
        if not a.keep: shutil.rmtree(pub, ignore_errors=True)
    ta, tb = res["A"][0], res["B"][0]
    rep["files"] = {"A": len(ta), "B": len(tb)}; rep["exceptions"] = {k: v for k, v in excs.items() if v}
    only = sorted(set(ta) ^ set(tb)); diff = sorted(k for k in set(ta) & set(tb) if ta[k] != tb[k])
    if only or diff: rep["problems"].append("FUTURE mutation changed the public tree: %d only-in-one, %d bytes differ (e.g. %s)" % (len(only), len(diff), (only + diff)[:4]))
    if res["B"][1] or res["A"][1]: rep["problems"].append("token appears in the public tree of A/B: %s" % (res["B"][1] + res["A"][1])[:4])
    if excs["A"] or excs["B"]: rep["problems"].append("a pristine or future-mutated world raised: %s" % [excs["A"], excs["B"]])
    rep["positive_controls"] = {}
    PRE = {"replay": "playback/games/", "transactions": "transactions/releases/", "statistics": "stats/releases/", "story": "stories/items/", "live": "broadcast/live/", "live_end": "broadcast/live/"}
    for cls in sorted(need):
        at, rel = past[cls]
        root = world("C_" + cls, {cls: past[cls]}); pub, exc = run(root, min(a.at, at + 1800)); tr, hits = tree(pub)
        if not a.keep: shutil.rmtree(pub, ignore_errors=True)
        seen = [h for h in hits if h.startswith(PRE[cls])]
        rep["positive_controls"][cls] = {"mutated": rel, "token_in_public": len(seen) > 0, "refused": exc, "example": seen[:1]}
        if not seen and not exc: rep["problems"].append("positive control for %s: token not in public and not refused: the check could not see it" % cls)
    rep["ok"] = not rep["problems"]
    out = json.dumps(rep, indent=1)
    if a.report:
        with open(a.report, "w") as f: f.write(out)
    print(out[:3500]); return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
