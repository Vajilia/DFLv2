#!/usr/bin/env python3
"""Check published honors recipients against CONTEMPORANEOUS public evidence (read-only).

For each season of a built root: every Ring and Tiara recipient (id, name, position, club; staff by name and role)
must appear in the feed release published by the event that awards it (the Ambassador Bowl for rings, the Coronation
for tiaras), with the same club, name and position, and tiara staff in the champion's leaders. The honors documents
are what the journal and the public site use; the feed release is independent evidence from the same moment.
Prints a JSON report; exit 1 on any mismatch.
"""
import argparse, json, os, sys


def load(p):
    with open(p, "rb") as f:
        return json.loads(f.read())


def season_builds(store):
    out = []
    top = os.path.join(store, "builds.json")
    if os.path.exists(top):
        out.append(load(top))
    sd = os.path.join(store, "seasons")
    if os.path.isdir(sd):
        for n in sorted(os.listdir(sd)):
            p = os.path.join(sd, n, "builds.json")
            if os.path.exists(p):
                out.append(load(p))
    return out


def rosters(store, release):
    d = os.path.join(store, "feed", "releases", release, "rosters")
    res = {}
    for f in os.listdir(d):
        x = load(os.path.join(d, f))
        res[x["abbr"]] = x
    return res


ROLE = {"CEO": "ceo", "General manager": "gm", "Head coach": "hc", "Offensive coordinator": "oc", "Defensive coordinator": "dc", "Special teams coordinator": "stc"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    a = ap.parse_args()
    store = os.path.join(a.root, "store")
    report, bad = {"seasons": []}, []
    for b in season_builds(store):
        evs = b["events"]
        by_key = {}
        for seq, ev in evs.items():
            by_key[ev["key"]] = ev
        for part in ("rings", "tiara"):
            rel = b.get("honors", {}).get(part)
            if not rel or "ambassador_bowl" not in by_key or "coronation" not in by_key:
                continue
            doc = load(os.path.join(store, "honors", rel))
            ev = by_key["ambassador_bowl" if part == "rings" else "coronation"]
            ros = rosters(store, ev["release"])
            n_ok = n_staff = 0
            for r in doc["recipients"]:
                if "pos" in r and "id" in r:
                    c = ros.get(r["club"])
                    p = next((x for x in (c["players"] if c else []) if x["id"] == r["id"]), None)
                    if p is None or p["name"] != r["name"] or p["pos"] != r["pos"]:
                        bad.append("%s s%s player %s not matched in %s of %s" % (part, doc["season"] if "season" in doc else "?", r.get("id"), ev["key"], r.get("club")))
                    else:
                        n_ok += 1
                else:
                    want = ROLE.get(r.get("role"), r.get("role"))
                    clubs = [ros.get(r["club"])] if r.get("club") in ros else ([ros.get(doc["club"])] if doc.get("club") in ros else list(ros.values()))
                    l = next((x for c in clubs if c for x in c["leaders"] if x["name"] == r["name"] and x["role"] == want), None)
                    if l is None:
                        bad.append("%s staff %s (%s) not matched in %s" % (part, r.get("name"), r.get("role"), ev["key"]))
                    else:
                        n_staff += 1
            report["seasons"].append({"part": part, "year": doc.get("year"), "event": ev["key"], "players_matched": n_ok, "staff_matched": n_staff, "recipients": len(doc["recipients"])})
    report["mismatches"] = bad[:40]
    report["ok"] = not bad and bool(report["seasons"])
    print(json.dumps(report, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
