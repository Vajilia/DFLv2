#!/usr/bin/env python3
"""Year-close honors (W97/W98) and the season rollover under faults. (T1h item 3.) Real built store, virtual time.

  rollover_check.py --store S --public P --scenario SCEN [--start POS] [--end POS] [--src SRC] [--report FILE] [--control-report FILE]

SCEN: negative_control (the rules must see a hand-made leak: a wrong honors file and a week-98 story put into the public tree early) | control | part_missing | part_corrupt | part_unindexed | index_blocked | carry_interrupted | publish_fail_turn | restart_storm
S is a private copy of a built root's `store/` made with `cp -al` (store folder only; no clock files; it must have season 1 completely built and a prepared, partly built season 2 in
seasons/s002). The tool writes a clock into it and moves or replaces files inside the copy only. P must not exist. --src is the `src` folder of the revision under test.
Time is virtual (the daemon is ticked every --step virtual seconds from START) and starts from a clock created at START on the broadcast clock: a labelled ACCELERATED setup, the first tick repairs the public tree
exactly as a restart does. START defaults to 168,300 (before the first honors part at 168,840), END to 174,000 (past the turn at 172,800).
The tick step is --step (15 s; the clock lease is 90 s). A tick that raises is recorded and the daemon rebuilt (a supervisor restart). Faults start 300 s before the item they hit is due and are lifted 700 s after it.
Rules, written HERE from the builder's records, independent of the code under test:
  H1 the honors index (broadcast/honors/index.json) names only honors files that are public, and every public honors file has the builder's sha256;
  H2 a public story of week >= 97 needs the rings file public; week >= 98 needs all four season-1 honors files public;
  H3 every story list names only public stories; latest.json names a public release;
  C1 before the carry record is written nothing of season 2 is public (no S002 game id, no release e00048 or later, no season-2 story id);
  C2 after the turn every file that was public just before it is still public (path set), nothing is lost across the turn;
  R5 when the clock reaches END the public tree equals the control tree (same paths, same bytes, no .tmp names) EXCEPT files whose bytes legitimately embed the downtime (clock/status).
The clock position, not the virtual time, is what trees are compared at; wall downtime (virtual seconds the position did not move) is reported separately from position-based latency
(first-public position of each honors file and of the carry record against the control). Exit 1 on any violation (a violation is evidence, not a defect of the check)."""
import argparse, hashlib, json, os, subprocess, sys

HOLD_S = 700


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True); ap.add_argument("--public", required=True)
    ap.add_argument("--scenario", required=True, choices=["control", "part_missing", "part_corrupt", "part_unindexed", "index_blocked", "carry_interrupted", "publish_fail_turn", "restart_storm", "negative_control"])
    ap.add_argument("--start", type=float, default=168300.0); ap.add_argument("--end", type=float, default=174000.0)
    ap.add_argument("--part", default="rings"); ap.add_argument("--step", type=float, default=15.0)
    ap.add_argument("--src", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
    ap.add_argument("--report"); ap.add_argument("--control-report"); ap.add_argument("--pre-turn-out", help="write the paths that were public just before the turn"); ap.add_argument("--control-tree"); ap.add_argument("--control-pre"); ap.add_argument("--tree-out", help="write the final public tree as path<TAB>sha256 lines (to diff against the control's)")
    a = ap.parse_args()
    sys.path.insert(0, a.src)
    from dflsite import broadcast as B, season as S
    T0 = 1_800_000_000.0
    store, public = a.store, a.public
    plan, builds = B.get(os.path.join(store, S.PLAN)), B.get(os.path.join(store, S.BUILDS))
    view = S.materialize(plan, builds, None, hold_at_end=True)
    END_S = view.end_s
    parts = {p["part"]: p for p in view.honors_parts}
    rel = {p["part"]: "broadcast/honors/" + p["file"] for p in view.honors_parts}
    digest = builds.get("honors_digest") or {}
    sha = lambda b: hashlib.sha256(b).hexdigest()
    due = {k: p["at_s"] for k, p in parts.items()}
    first_due = min(due.values())
    target = a.part
    if target not in due: sys.exit("unknown honors part %r (have %s)" % (target, sorted(due)))
    story_week, story_ids = {}, set()
    for seq, rec in builds["events"].items():
        for e in (rec.get("stories") or {}).get("new", []):
            story_week[e["id"]] = e.get("week")
    os.makedirs(public)
    rec = {"scenario": a.scenario, "src": a.src, "start": a.start, "end": a.end, "end_s": END_S, "part": target, "part_due": due, "samples": [], "exceptions": [], "violations": [],
           "first_public_pos": {}, "carry_first_pos": None, "accelerated_setup": "clock created at position %s (labelled accelerated); first tick repairs the public tree" % a.start}
    pub = lambda p: os.path.join(public, p)
    carry_path = os.path.join(store, S.CARRY)

    def daemon():
        return S.SeasonBroadcaster(store, public, guard_publication=False)
    bc = daemon(); bc.clock.start(T0, a.start, B.LEASE_S)
    state = {"t": 0.0, "kills": 0}
    real_put = B.put
    interrupt = {"left": 0}

    def put(path, obj, *x, **k):
        if os.path.basename(path) == S.CARRY and interrupt["left"] > 0:
            interrupt["left"] -= 1                                    # the process dies after the temporary file is written and before the rename
            with open(path + ".tmp-interrupted-%d" % state["kills"], "w") as f: f.write(json.dumps(obj)[:200])
            raise OSError(5, "simulated crash during the carry write")
        return real_put(path, obj, *x, **k)
    B.put = put
    S.B.put = put

    def tick(t):
        nonlocal bc
        try:
            bc.tick(T0 + t)
        except Exception as e:
            rec["exceptions"].append({"t": t, "pos": pos(t), "err": repr(e)[:160]}); state["kills"] += 1; bc = daemon()

    def pos(t):
        try: return bc.clock.position(T0 + t)
        except Exception: return None

    def lock(p): subprocess.run(["chattr", "+i", p], check=True)
    def unlock(p): subprocess.run(["chattr", "-i", p], check=True)
    aside, locked, restore = [], [], []

    def part_file(): return os.path.join(store, "honors", builds["honors"][target])

    def fault_on(t):
        sc = a.scenario
        if sc == "part_missing":
            p = part_file(); os.rename(p, p + ".aside"); aside.append((p + ".aside", p))
        elif sc == "part_corrupt":
            p = part_file(); orig = open(p, "rb").read(); os.rename(p, p + ".aside"); aside.append((p + ".aside", p))
            with open(p, "wb") as f: f.write(orig[: len(orig) // 2] + b"\x00corrupt")           # a new file: the hard-linked original is untouched
        elif sc == "part_unindexed":
            bp = os.path.join(store, S.BUILDS); orig = open(bp, "rb").read(); restore.append((bp, orig))
            b2 = json.loads(orig); b2["honors"].pop(target); real_put(bp, b2)
        elif sc == "index_blocked":
            os.makedirs(pub("broadcast/honors"), exist_ok=True)
            p = pub("broadcast/honors/index.json")
            if not os.path.exists(p):
                with open(p, "w") as f: f.write("{}")
            lock(p); locked.append(p)
        elif sc == "carry_interrupted":
            interrupt["left"] = 2
        elif sc == "negative_control":
            os.makedirs(pub("broadcast/honors/s001"), exist_ok=True)
            with open(pub(rel["tiara"]), "wb") as f: f.write(b'{"wrong":"content"}')
            w98 = sorted(i for i, w in story_week.items() if w == 98)[0]
            os.makedirs(pub("stories/items"), exist_ok=True)
            import shutil
            shutil.copy(os.path.join(store, "stories", "items", w98 + ".json"), pub("stories/items/%s.json" % w98))
            rec["negative_control_injected"] = ["tiara (wrong bytes)", w98]
            rec["negative_control_bad"] = check(t, "injected")
        elif sc == "publish_fail_turn":
            for d in ("releases", "playback"):
                os.makedirs(pub(d), exist_ok=True); lock(pub(d)); locked.append(pub(d))

    def fault_off(t):
        for dst, src in aside: os.replace(dst, src)
        aside.clear()
        for bp, orig in restore:
            tmp = bp + ".restore"; open(tmp, "wb").write(orig); os.replace(tmp, bp)
        restore.clear()
        for p in locked: unlock(p)
        locked.clear()
        interrupt["left"] = 0

    # fault window (virtual time -> clock position of the item it targets)
    sc = a.scenario
    hit = {"negative_control": a.start + 30, "part_missing": due[target], "part_corrupt": due[target], "part_unindexed": due[target], "index_blocked": due[target],
           "carry_interrupted": END_S, "publish_fail_turn": END_S, "restart_storm": END_S, "control": None}[sc]
    ON = None if hit is None else hit - 300.0
    if sc == "negative_control": ON = a.start + 30
    OFF = None if hit is None else hit + HOLD_S
    if sc == "publish_fail_turn": ON, OFF = END_S - 100.0, END_S + HOLD_S
    if sc == "restart_storm": ON, OFF = END_S - 120.0, END_S + 120.0

    def listdir(p):
        try: return os.listdir(pub(p))
        except OSError: return []

    def readj(p):
        try:
            with open(pub(p), "rb") as f: return json.loads(f.read())
        except (OSError, ValueError): return None

    def tree():
        out = {}
        for dp, ds, names in os.walk(public):
            ds.sort()
            for n in names: out[os.path.relpath(os.path.join(dp, n), public)] = os.path.join(dp, n)
        return out
    before_turn = {"files": None}

    def check(t, label):
        bad = []
        p_now = pos(t)
        idx = readj("broadcast/honors/index.json")
        pubparts = {k: os.path.isfile(pub(rel[k])) for k in rel}
        for k in rel:
            if pubparts[k] and k in digest:
                try:
                    if sha(open(pub(rel[k]), "rb").read()) != digest[k]: bad.append("H1 public honors file %s has the wrong sha256" % k)
                except OSError: pass
        if isinstance(idx, dict):
            for e in idx.get("parts", idx.get("honors", [])) if isinstance(idx.get("parts", idx.get("honors", [])), list) else []:
                f = e.get("file") if isinstance(e, dict) else None
                if f and not os.path.isfile(pub("broadcast/honors/" + f)): bad.append("H1 honors index names %s which is not public" % f)
        items = {n[:-5] for n in listdir("stories/items") if n.endswith(".json")}
        for i in items:
            w = story_week.get(i)
            if w is not None and w >= 97 and not pubparts.get("rings"): bad.append("H2 week-%s story public while rings are not" % w)
            if w is not None and w >= 98 and not all(pubparts.values()): bad.append("H2 week-%s story public while not all honors files are" % w)
        for dp, _, names in os.walk(pub("stories")):
            if os.path.basename(dp) == "items": continue
            for n in names:
                doc = readj(os.path.relpath(os.path.join(dp, n), public))
                for e in (doc or {}).get("stories", []) if isinstance(doc, dict) else []:
                    if isinstance(e, dict) and e.get("id") not in items: bad.append("H3 list %s names non-public story %s" % (n, e.get("id")))
        lp = readj("latest.json")
        if isinstance(lp, dict) and lp.get("release") and not os.path.isdir(pub("releases/%s" % lp["release"])): bad.append("H3 latest.json names release %s that is not public" % lp["release"])
        carried = os.path.exists(carry_path)
        if not carried:
            s2 = [n for n in listdir("playback/games") if n.startswith("S002")] + [n for n in listdir("releases") if n[:6] in ("e00048", "e00049") or n[:5] == "e0005"]
            if s2: bad.append("C1 season-2 files public before the carry record exists: %s" % s2[:3])
        for k in rel:
            if pubparts[k] and k not in rec["first_public_pos"]: rec["first_public_pos"][k] = p_now
        if isinstance(idx, dict) and idx.get("parts") and ("index_%d" % len(idx["parts"])) not in rec["first_public_pos"]: rec["first_public_pos"]["index_%d" % len(idx["parts"])] = p_now
        if carried and rec["carry_first_pos"] is None:
            rec["carry_first_pos"] = p_now; before_turn["files"] = before_turn.get("snap")
        rec["samples"].append({"t": t, "pos": p_now, "label": label, "stories": len(items), "carry": carried, "violations": len(bad)})
        for b in bad:
            if b not in rec["violations"]: rec["violations"].append(b)
        return bad

    t = 0.0; on = False; snap_done = False; end_t = None
    while True:
        tick(t)
        p = pos(t)
        if ON is not None and not on and p is not None and p >= ON and (OFF is None or p < OFF) and not state.get("done"):
            check(t, "before fault"); fault_on(t); on = True
        if on and p is not None and OFF is not None and p >= OFF:
            fault_off(t); on = False; state["done"] = True
        if sc == "restart_storm" and p is not None and END_S - 120 <= p <= END_S + 120 and int(t) % 15 == 0:
            state["kills"] += 1; bc = daemon()                          # a restart every 20 s around the turn
        if not os.path.exists(carry_path) and p is not None and p > END_S - 30 and not snap_done:
            before_turn["snap"] = set(tree()); snap_done = True
        if int(t) % 60 == 0: check(t, "fault" if on else "run")
        if p is not None and p >= a.end: end_t = t; break
        if t > 20000: break
        t += a.step
    if on: fault_off(t)
    check(t, "end")
    # C2 nothing public just before the turn is lost across it
    if before_turn.get("snap") is not None:
        now_tree = set(tree())
        lost = sorted(x for x in before_turn["snap"] if x not in now_tree and not (os.path.basename(x).startswith(".tmp-") or x.endswith(".tmp")))
        rec["lost_across_turn"] = lost[:10]
        if lost: rec["violations"].append("C2 %d files public just before the turn are gone after it (e.g. %s)" % (len(lost), lost[:2]))
    stray = [r for r in tree() if os.path.basename(r).startswith(".tmp-") or r.endswith(".tmp") or ".tmp-" in r]
    rec["tmp_names"] = stray[:10]
    h = hashlib.sha256(); n = 0; digests = {}
    for r, ap_ in sorted(tree().items()):
        if os.path.basename(r) in ("clock.json", "status.json"): continue
        n += 1; d = sha(open(ap_, "rb").read()); digests[r] = d
        h.update(r.encode() + b"\0" + d.encode())
    if a.tree_out:
        with open(a.tree_out, "w") as f:
            for r_, d_ in sorted(digests.items()): f.write("%s\t%s\n" % (r_, d_))
    if a.pre_turn_out and before_turn.get("snap") is not None:
        with open(a.pre_turn_out, "w") as f: f.write("\n".join(sorted(before_turn["snap"])) + "\n")
    if a.control_tree and a.control_pre:                                # R5s: season 1's own files, all of them, identical to the control's even when the turn itself was late
        ctree = dict(l.rstrip("\n").split("\t") for l in open(a.control_tree))
        cpre = [l.rstrip("\n") for l in open(a.control_pre) if l.strip()]
        miss = [x for x in cpre if x not in digests and os.path.basename(x) not in ("clock.json", "status.json")]
        diff = [x for x in cpre if x in digests and x in ctree and digests[x] != ctree[x]]
        rec["season1_files_checked"] = len(cpre); rec["season1_missing"] = miss[:10]; rec["season1_missing_n"] = len(miss); rec["season1_different"] = diff[:10]; rec["season1_different_n"] = len(diff)
        if miss or diff: rec["violations"].append("R5s %d of season 1's files are missing and %d differ from the control after the turn (e.g. %s)" % (len(miss), len(diff), (miss + diff)[:2]))
    rec["final_tree"] = {"files": n, "digest": h.hexdigest()[:16], "pos": pos(t), "virtual_seconds": t, "downtime_s": round(t - (pos(t) - a.start), 1), "restarts": state["kills"]}
    rec["carry_written"] = os.path.exists(carry_path)
    rec["carry_tmp_left_in_store"] = [x for x in os.listdir(store) if x.startswith(S.CARRY) and x != S.CARRY]
    if a.control_report and os.path.exists(a.control_report):
        c = json.load(open(a.control_report))
        rec["equals_control"] = c["final_tree"]["digest"] == rec["final_tree"]["digest"] and c["final_tree"]["files"] == rec["final_tree"]["files"]
        rec["late_vs_control_s"] = {k: (None if rec["first_public_pos"].get(k) is None or c["first_public_pos"].get(k) is None else round(rec["first_public_pos"][k] - c["first_public_pos"][k], 1)) for k in list(rel) + ["index_%d" % n for n in (1, 2, 3, 4)]}
        rec["carry_late_vs_control_s"] = None if rec["carry_first_pos"] is None or c.get("carry_first_pos") is None else round(rec["carry_first_pos"] - c["carry_first_pos"], 1)
        on_time = rec["carry_late_vs_control_s"] is not None and rec["carry_late_vs_control_s"] <= S.HANDOVER_GRACE_S + 60
        rec["whole_tree_comparison_applies"] = on_time                 # a turn made late by a fault starts season 2 later: season 2's own files are timed from it and legitimately differ
        if not rec["equals_control"] and on_time: rec["violations"].append("R5 the final public tree differs from the control tree")
    rec["ok"] = (not rec["violations"] and not stray and rec["carry_written"] and (rec.get("equals_control", True) or not rec.get("whole_tree_comparison_applies", True))) if sc != "negative_control" else bool(rec["violations"])
    if a.report:
        with open(a.report, "w") as f: json.dump(rec, f, indent=1)
    print(json.dumps({k: rec.get(k) for k in ("scenario", "ok", "violations", "final_tree", "equals_control", "late_vs_control_s", "carry_late_vs_control_s", "carry_first_pos", "tmp_names", "carry_tmp_left_in_store", "lost_across_turn")} | {"exceptions": len(rec["exceptions"]), "first_exception": (rec["exceptions"] or [None])[0]}, indent=1)[:3500])
    sys.exit(0 if rec["ok"] else 1)


main()
