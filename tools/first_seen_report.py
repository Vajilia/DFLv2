#!/usr/bin/env python3
"""Observed first-seen vs scheduled reveal for a live run (tools/public_first_seen.py output + the store's plan).
  first_seen_report.py --store S --seen FILE.jsonl [--src SRC] [--report FILE]
Per surface: n, observed minus scheduled broadcast position (s): min / median / p95 / max (resolution = the sampler's interval). Also: stories first seen before the covering transactions
release (should be 0) and, for trade stories, observed delay after that release."""
import argparse, json, statistics, sys, os
ap = argparse.ArgumentParser(); ap.add_argument("--store", required=True); ap.add_argument("--seen", required=True); ap.add_argument("--src", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")); ap.add_argument("--report")
a = ap.parse_args(); sys.path.insert(0, a.src)
from dflsite import season as S
plan = json.load(open(a.store + "/plan.json")); builds = json.load(open(a.store + "/builds.json"))
v = S.materialize(plan, builds, None)
at = {r["dst"]: r["at_s"] for r in v.reveals if "src" in r}
seen = {}; first = None
for l in open(a.seen):
    d = json.loads(l)
    if first is None: first = d["pos"]
    seen[d["f"]] = d
rows = {}
for f, d in seen.items():
    if d["pos"] is None or d["pos"] <= first + 15: continue          # present when the sampler started: not measured
    key = f if f in at else None
    if key is None and f.endswith(".json"): key = f
    if key not in at: continue
    cls = f.split("/")[0] + "/" + f.split("/")[1]
    rows.setdefault(cls, []).append(d["pos"] - at[key])
out = {}
for k, l in sorted(rows.items()):
    l.sort(); out[k] = {"n": len(l), "min": round(l[0], 1), "median": round(statistics.median(l), 1), "p95": round(l[int(.95 * (len(l) - 1))], 1), "max": round(l[-1], 1)}
meta = {}
for ev in builds["events"].values():
    for e in ((ev.get("stories") or {}).get("new") or []): meta[e["id"]] = e
txs = [(t["horizon"], at.get("transactions/releases/" + t["release"])) for ev in builds["events"].values() for t in [ev.get("transactions")] if t and t.get("horizon") and at.get("transactions/releases/" + t["release"]) is not None]
before = 0; trade = []
for iid, m in meta.items():
    f = "stories/items/%s.json" % iid
    if f not in seen or seen[f]["pos"] is None or seen[f]["pos"] <= first + 15: continue
    cov = [t for h, t in txs if h >= m["step"]]
    if not cov: continue
    cf = [seen["transactions/releases/" + ev["transactions"]["release"] + "/" + n]["pos"] for ev in builds["events"].values() if ev.get("transactions") and ev["transactions"].get("horizon", "") >= m["step"] and at.get("transactions/releases/" + ev["transactions"]["release"]) == min(cov) for n in ["transactions/S001.json"] if "transactions/releases/" + ev["transactions"]["release"] + "/" + n in seen]
    if cf:
        lag = seen[f]["pos"] - cf[0]
        if lag < -6: before += 1                                   # more than the sampling interval before it
        if m["kind"] == "trade": trade.append(lag)
rep = {"surfaces": out, "stories_first_seen_before_covering_release_by_more_than_6s": before, "trade_story_after_release_s": ({"n": len(trade), "min": round(min(trade), 1), "median": round(statistics.median(trade), 1), "max": round(max(trade), 1)} if trade else None)}
print(json.dumps(rep, indent=1))
if a.report: open(a.report, "w").write(json.dumps(rep, indent=1))
