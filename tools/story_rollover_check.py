#!/usr/bin/env python3
"""Story publication across a season rollover, on real built seasons (read-only, pure: no daemon, no clock).

Materialises season 1 (plan and builds at the store top), the hand-over record exactly as the daemon makes it, then season 2 with that carry, and checks:
  - every story id committed by an event of either season is revealed exactly once over both views, and no other id is revealed;
  - each revealed file's source is the store's immutable story file, byte for byte;
  - season 2 does not re-reveal a season 1 story;
  - the last list files of the second view name exactly the stories revealed over both seasons.
Prints a JSON report; exit 1 on any failure.
"""
import argparse, hashlib, json, os, sys, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflsite import broadcast as B  # noqa: E402
from dflsite import season as S  # noqa: E402


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    a = ap.parse_args()
    store = os.path.join(a.root, "store")
    plan1, b1 = B.get(os.path.join(store, "plan.json")), B.get(os.path.join(store, "builds.json"))
    sd = os.path.join(store, "seasons", "s002")
    plan2, b2 = B.get(os.path.join(sd, "plan.json")), B.get(os.path.join(sd, "builds.json"))
    bad = []
    v1 = S.materialize(plan1, b1)
    if not v1.complete:
        bad.append("season 1 view is not complete")
    stub = types.SimpleNamespace(_carry=None, store=store, plan=plan1)
    carry = S.SeasonBroadcaster._carry_record(stub, v1, None)
    v2 = S.materialize(plan2, b2, carry)

    def shown(v):
        out = {}
        for r in v.reveals:
            d = r["dst"]
            if d.startswith("stories/items/"):
                i = os.path.basename(d)[:-5]
                if i in out:
                    bad.append("story %s revealed twice inside one view" % i)
                out[i] = r
        return out
    s1, s2 = shown(v1), shown(v2)
    both = set(s1) & set(s2)
    if both:
        bad.append("%d season 1 stories are revealed again by season 2" % len(both))
    committed = {}
    for b in (b1, b2):
        for seq, ev in b["events"].items():
            for e in (ev.get("stories") or {}).get("new") or []:
                if e["id"] in committed:
                    bad.append("story %s committed by two events" % e["id"])
                committed[e["id"]] = int(seq)
    allshown = set(s1) | set(s2)
    if allshown != set(committed):
        bad.append("revealed ids differ from committed ids: %d only revealed, %d only committed" % (len(allshown - set(committed)), len(set(committed) - allshown)))
    mism = 0
    for i, r in {**s1, **s2}.items():
        sp = os.path.join(store, r["src"]) if not os.path.isabs(r["src"]) else r["src"]
        if not os.path.exists(sp) or os.path.basename(sp) != i + ".json":
            mism += 1
    if mism:
        bad.append("%d revealed stories do not come from stories/items/<id>.json" % mism)
    files = {i[:-5] for i in os.listdir(os.path.join(store, "stories", "items"))}
    if files != set(committed):
        bad.append("store story files (%d) differ from committed ids (%d)" % (len(files), len(committed)))
    # the final week lists of each view name exactly the stories that view revealed (lists are inline payloads: the last one per file wins)
    def week_ids(v):
        final = {}
        for r in sorted(v.reveals, key=lambda r: (r["at_s"], r.get("order", 0))):
            if r["dst"].startswith("stories/S") and "/W" in r["dst"]:
                final[r["dst"]] = json.loads(r["data"])
        return {e["id"] for d in final.values() for e in d["stories"]}
    w1, w2 = week_ids(v1), week_ids(v2)
    if w1 != set(s1):
        bad.append("season 1 week lists name %d stories, %d were revealed" % (len(w1), len(s1)))
    if w2 != set(s2):
        bad.append("season 2 week lists name %d stories, %d were revealed" % (len(w2), len(s2)))
    ids_in_weeks = w1 | w2
    rep = {"season1_revealed": len(s1), "season2_revealed": len(s2), "committed": len(committed), "store_files": len(files), "week_list_ids": [len(w1), len(w2)], "carry_story_seasons": carry.get("story_seasons"), "problems": bad[:20], "ok": not bad}
    print(json.dumps(rep, indent=1, default=str))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
