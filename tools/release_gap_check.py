#!/usr/bin/env python3
"""Does anything that depends on a game's result go public before that game's final AND replay are public? (T1h item 1.) Real built store, virtual time.

  release_gap_check.py --store S --public P --scenario control|missing_replay|missing_final|replay_write_denied|story_write_denied [--gid G] [--src SRC_DIR] [--report FILE]

S is a private copy of a built root made with `cp -al` and WITHOUT clock files (the tool writes a clock into it, and moves files aside inside the copy only; the original is never touched).
P must not exist. --src is the `src` folder of the revision under test. The daemon is ticked in virtual time (a tick that raises is recorded and the daemon rebuilt: a supervisor
restart). The fault starts before the first reveal that depends on game G is due and is lifted `HOLD_S` seconds after; at every sample the PUBLIC tree is checked against rules
written HERE from the builder's records, independent of the code under test:
  R1 a public story with journal step >= the step of ANY game whose final or replay is not public is a violation ("every game at or before its step is over and shown");
  R2 a public statistics release through event N, and R3 a public transactions release through event N, need the final and the replay of every game of events 1..N public;
  R4 every story list names only public stories; the feed pointer (latest.json) names a public release;
  R5 after the fault is lifted every reveal that is due appears, exactly once (the public tree equals the control tree: same paths, same bytes; no .tmp- names).
`final` is broadcast/live/<gid>/end.json, `replay` is playback/games/<replay file>. Exit 1 on any violation (a violation is evidence, not a defect of the check)."""
import argparse, hashlib, json, os, shutil, subprocess, sys

HOLD_S = 700


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True); ap.add_argument("--public", required=True)
    ap.add_argument("--scenario", required=True, choices=["control", "missing_replay", "missing_final", "replay_write_denied", "story_write_denied"])
    ap.add_argument("--gid", default="S001-reg-w02-g01")
    ap.add_argument("--src", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
    ap.add_argument("--report")
    a = ap.parse_args()
    sys.path.insert(0, a.src)
    from dflsite import broadcast as B, season as S
    T0 = 1_800_000_000.0
    store, public, G = a.store, a.public, a.gid
    plan, builds = B.get(os.path.join(store, S.PLAN)), B.get(os.path.join(store, S.BUILDS))
    view = S.materialize(plan, builds, None)
    games = {}
    for w in view.windows:
        for g in w["games"]:
            games[g["gid"]] = g["replay"]
    # replay file name in playback/games: the reveal's own name
    play = {}
    for r in view.reveals:
        d = r.get("dst") or ""
        if d.startswith("playback/games/"):
            play[os.path.basename(d).split(".")[0]] = (d, r["at_s"])
    if G not in play:
        sys.exit("game %s has no playback reveal" % G)
    gkey = {k.replace("/", "-"): v["key"] for k, v in builds["games"].items()}
    ev_seq = {rec["key"]: int(seq) for seq, rec in builds["events"].items()}
    gseq = {g: ev_seq[k] for g, k in gkey.items() if k in ev_seq}
    steps = {}
    for seq, rec in builds["events"].items():
        st = rec.get("stories")
        if st:
            steps.update({k.replace("/", "-"): v for k, v in (st.get("game_steps") or {}).items()})
    story_step = {}
    for seq, rec in builds["events"].items():
        for e in (rec.get("stories") or {}).get("new", []):
            story_step[e["id"]] = e["step"]
    rel_seq = {}
    for seq, rec in builds["events"].items():
        if rec.get("stats"): rel_seq["stats/releases/" + rec["stats"]] = int(seq)
        tx = rec.get("transactions")
        if tx and tx.get("release"): rel_seq["transactions/releases/" + tx["release"]] = int(seq)
    due_at = play[G][1]
    t_on, t_off = due_at - 600, due_at + HOLD_S
    os.makedirs(public)
    rec = {"scenario": a.scenario, "gid": G, "src": a.src, "due_s": due_at, "fault_on_s": t_on, "fault_off_s": t_off, "samples": [], "exceptions": [], "violations": []}

    def daemon():
        return S.SeasonBroadcaster(store, public, guard_publication=False)
    bc = daemon(); bc.clock.start(T0, 0.0, B.LEASE_S)

    def tick(t):
        nonlocal bc
        try:
            bc.tick(T0 + t)
        except Exception as e:
            rec["exceptions"].append({"t": t, "err": repr(e)[:160]}); bc = daemon()
    pub = lambda p: os.path.join(public, p)
    aside = []

    def move(src, dst):
        os.rename(src, dst); aside.append((dst, src))

    def lock(p): subprocess.run(["chattr", "+i", p], check=True)
    def unlock(p): subprocess.run(["chattr", "-i", p], check=True)

    def fault_on():
        if a.scenario == "missing_replay":
            p = os.path.join(store, play[G][0]); move(p, p + ".aside")
        elif a.scenario == "missing_final":
            p = os.path.join(store, "games", G, "end.json"); move(p, p + ".aside")
        elif a.scenario == "replay_write_denied":
            os.makedirs(pub("playback/games"), exist_ok=True); lock(pub("playback/games"))
        elif a.scenario == "story_write_denied":
            os.makedirs(pub("stories/items"), exist_ok=True); lock(pub("stories/items"))

    def fault_off():
        for dst, src in aside:
            os.rename(dst, src)
        aside.clear()
        if a.scenario == "replay_write_denied": unlock(pub("playback/games"))
        if a.scenario == "story_write_denied": unlock(pub("stories/items"))

    def listdir(p):
        try: return os.listdir(pub(p))
        except OSError: return []

    def read(p):
        try:
            with open(pub(p), "rb") as f: return json.loads(f.read())
        except (OSError, ValueError): return None

    def check(t, label):
        final_ok = {g for g in games if os.path.isfile(pub("broadcast/live/%s/end.json" % g))}
        replay_ok = {g for g in games if g in play and os.path.isfile(pub(play[g][0]))}
        missing = sorted(g for g in games if g in play and (g not in final_ok or g not in replay_ok))
        items = {n[:-5] for n in listdir("stories/items") if n.endswith(".json")}
        bad = []
        mstep = min((steps[g] for g in missing if g in steps), default=None)
        if mstep is not None:
            early = sorted(i for i in items if story_step.get(i) is not None and story_step[i] >= mstep)
            if early: bad.append("R1 %d stories public with step >= %s while %d game(s) lack final/replay public (e.g. %s)" % (len(early), mstep, len(missing), missing[:2]))
        for kind in ("stats", "transactions"):
            for name in listdir(kind + "/releases"):
                n = rel_seq.get("%s/releases/%s" % (kind, name))
                if n is None or not os.path.isfile(pub("%s/releases/%s/manifest.json" % (kind, name))): continue
                lack = [g for g in missing if gseq.get(g, 10 ** 9) <= n]
                if lack: bad.append("%s %s release %s public (through event %d) while %d of its games lack final/replay public (e.g. %s)" % ("R2" if kind == "stats" else "R3", kind, name, n, len(lack), lack[:2]))
        for dp, _, names in os.walk(pub("stories")):
            if os.path.basename(dp) == "items": continue
            for n in names:
                doc = read(os.path.relpath(os.path.join(dp, n), public))
                for e in (doc or {}).get("stories", []) if isinstance(doc, dict) else []:
                    if isinstance(e, dict) and e.get("id") not in items: bad.append("R4 list %s names non-public story %s" % (n, e.get("id")))
        lp = read("latest.json")
        if isinstance(lp, dict) and lp.get("release") and not os.path.isdir(pub("releases/%s" % lp["release"])): bad.append("R4 latest.json names release %s that is not public" % lp["release"])
        rec["samples"].append({"t": t, "label": label, "stories": len(items), "missing_games": len(missing), "stats_rel": len(listdir("stats/releases")), "tx_rel": len(listdir("transactions/releases")), "violations": len(bad)})
        for b in bad:
            if b not in rec["violations"]: rec["violations"].append(b)
        return bad

    t = 0.0
    while t < t_on:                                  # the clock stands still after a 90 s gap between heartbeats: tick continuously from the start
        tick(t); t += 30
    check(t_on, "before fault")
    fault_on(); on = True
    while t <= t_off + 120:
        tick(t)
        if on and t >= t_off:
            fault_off(); on = False
        if int(t) % 30 == 0 or abs(t - due_at) < 6:
            check(t, "fault" if on else "after")
        t += 5
    # recovery: exactly once, equal to the control tree
    stray = []
    for dp, _, names in os.walk(public):
        stray += [os.path.join(dp, n) for n in names if n.startswith(".tmp-") or n.endswith(".tmp")]
    rec["tmp_names"] = stray[:10]
    rec["missing_after_recovery"] = sorted(g for g in games if g in play and not os.path.isfile(pub(play[g][0])) and play[g][1] <= t)[:5]
    digest = hashlib.sha256()
    n = 0
    for dp, ds, names in sorted(os.walk(public)):
        ds.sort()
        for nm in sorted(names):
            if nm in ("clock.json", "status.json"): continue
            p = os.path.join(dp, nm); n += 1
            digest.update(os.path.relpath(p, public).encode() + b"\0")
            with open(p, "rb") as f: digest.update(hashlib.sha256(f.read()).digest())
    rec["final_tree"] = {"files": n, "digest": digest.hexdigest()[:16], "t": t}
    rec["ok"] = not rec["violations"] and not stray and not rec["missing_after_recovery"]
    print(json.dumps({k: rec[k] for k in ("scenario", "ok", "violations", "final_tree", "tmp_names", "missing_after_recovery")} | {"exceptions": len(rec["exceptions"]), "first_exception": (rec["exceptions"] or [None])[0]}, indent=1)[:3000])
    if a.report:
        with open(a.report, "w") as f: json.dump(rec, f, indent=1)
    sys.exit(0 if rec["ok"] else 1)


main()
