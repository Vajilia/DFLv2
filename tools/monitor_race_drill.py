#!/usr/bin/env python3
"""Hammer the rehearsal monitor's full pass with the daemon's own temporary-directory publication, on a real built store and a realistic public tree (T1h item 2).

  monitor_race_drill.py --store S --public P [--src SRC] [--tools TOOLS] [--passes N] [--report FILE]

S: a `cp -al` copy of a built store without clock files. P must not exist. The public tree is brought to broadcast position 16,640 (just before the week-2 releases) by the daemon in virtual
time. The monitor (`Watch.cheap` and `Watch.full`, from --tools, patched to that position) then runs --passes full passes, each while a second thread does, once per pass, what the
daemon does for a release folder that is due a moment later: `copytree` the release into `.tmp-<release>/` and `os.replace` it onto `<release>/` (one publication per pass, started at a random moment 0-250 ms into the pass; the folder is withdrawn only BETWEEN passes). The release is allowed by
the position but not yet required, so a correct monitor must stay silent through every phase (absent, being copied, present, being removed). Negative controls, same loop:
  * a PUBLISHED file (an earlier release's file, required by the position) is deleted between the monitor's listing and its look at it: the monitor MUST report it (missing_file, or an
    exception out of `full` which the run loop turns into monitor_error);
  * a `.tmp-` directory for a release the position does not allow: the monitor MUST report early_or_unknown_file.
Exit 1 when a positive pass finds anything or a negative control is not found."""
import argparse, json, os, shutil, sys, tempfile, threading, time
from unittest import mock


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True); ap.add_argument("--public", required=True)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--src", default=os.path.join(root, "src")); ap.add_argument("--tools", default=os.path.join(root, "tools"))
    ap.add_argument("--passes", type=int, default=150); ap.add_argument("--report")
    a = ap.parse_args()
    sys.path.insert(0, a.src); sys.path.insert(0, a.tools)
    from dflsite import broadcast as B, season as S
    import rehearsal_check as RC
    T0 = time.time() - 16_700.0                              # virtual positions map onto the real clock, so file mtimes are as fresh as in a live run
    POS = 16_640
    store, public = a.store, a.public
    plan, builds = B.get(os.path.join(store, S.PLAN)), B.get(os.path.join(store, S.BUILDS))
    view = S.materialize(plan, builds, None)
    os.makedirs(public)
    bc = S.SeasonBroadcaster(store, public, guard_publication=False); bc.clock.start(T0, 0.0, B.LEASE_S)
    t = 0.0
    while t <= POS:
        bc.tick(T0 + t); t += 30
    rels = sorted((r["at_s"], r["dst"]) for r in view.reveals if r["dst"].startswith("stats/releases/") and r["dst"].count("/") == 2 and r["at_s"] > POS)
    at_s, dst = rels[0]                                        # the next statistics release: due at `at_s`, allowed within the monitor's lookahead
    src = os.path.join(store, dst); fin = os.path.join(public, dst); tmpd = os.path.join(os.path.dirname(fin), ".tmp-" + os.path.basename(fin))
    now = T0 + at_s - 4
    tmp = tempfile.mkdtemp()
    ns = argparse.Namespace(root=os.path.dirname(os.path.abspath(store)), public=public, url=None, log=os.path.join(tmp, "watch.log"), evidence=os.path.join(tmp, "evidence"), every=1.0, full_every=1.0, min_free_gb=0.0, max_public_gb=3.0)
    w = RC.Watch(ns)
    import random
    rng = random.Random(7)
    kinds, errors = {}, []
    cycles = [0]

    def kinds_now():
        out = {}
        if os.path.exists(ns.log):
            for l in open(ns.log):
                v = json.loads(l).get("violation")
                if v: out[v] = out.get(v, 0) + 1
        return out

    def publish(delay):
        time.sleep(delay)                                        # what the daemon does for a due release folder: copy whole to `.tmp-<release>`, rename into place
        shutil.copytree(src, tmpd); os.replace(tmpd, fin); cycles[0] += 1
    t_start = time.time()
    with mock.patch.object(RC.time, "time", lambda: now):
        pos = w.cheap(now)
        for _ in range(a.passes):
            shutil.rmtree(fin, ignore_errors=True); shutil.rmtree(tmpd, ignore_errors=True)      # between passes only: the daemon never withdraws a placed release
            th = threading.Thread(target=publish, args=(rng.uniform(0.0, 0.25),)); th.start()
            try:
                w.full(now, pos)
            except Exception as e:                                                  # the run loop turns this into monitor_error
                import traceback
                errors.append(repr(e)[:120] + " @ " + " <- ".join("%s:%d" % (os.path.basename(f.filename), f.lineno) for f in traceback.extract_tb(e.__traceback__)[-3:]))
            th.join()
    pos_kinds = kinds_now()
    samples = []
    if os.path.exists(ns.log):
        for l in open(ns.log):
            d = json.loads(l)
            if d.get("violation") and len(samples) < 3: samples.append({k: (str(v)[:260]) for k, v in d.items() if k in ("violation", "detail")})
    rec = {"release": dst, "position": POS, "passes": a.passes, "hammer_cycles": cycles[0], "positive": {"violations": pos_kinds, "samples": samples, "exceptions": errors[:5], "n_exceptions": len(errors)}, "seconds": round(time.time() - t_start, 1)}
    # negative control 1: a required published file vanishes after the listing
    shutil.rmtree(fin, ignore_errors=True)
    real = RC.SC.list_public
    victim = [r["dst"] for r in view.reveals if r["at_s"] < POS - 200 and r["dst"].startswith("stats/releases/") and r["dst"].count("/") == 2][-1]
    vfile = os.path.join(public, victim, "manifest.json")

    def vanish(p):
        out = real(p)
        if os.path.exists(vfile): os.unlink(vfile)
        return out
    n1 = {}
    with mock.patch.object(RC.time, "time", lambda: now), mock.patch.object(RC.SC, "list_public", vanish):
        pos = w.cheap(now)
        try:
            w.full(now, pos); res = "no exception"
        except Exception as e:
            res = "exception " + type(e).__name__
    k = kinds_now(); n1 = {x: k.get(x, 0) - pos_kinds.get(x, 0) for x in k if k.get(x, 0) > pos_kinds.get(x, 0)}
    rec["negative_vanished_published_file"] = {"result": res, "new_violations": n1, "detected": res.startswith("exception") or bool(n1.get("missing_file"))}
    # negative control 2: a temporary directory for a release the position does not allow
    bad = os.path.join(public, "stats", "releases", ".tmp-e99999-notallowed")
    shutil.copytree(src, bad)
    before = kinds_now()
    with mock.patch.object(RC.time, "time", lambda: now):
        pos = w.cheap(now); w.full(now, pos)
    k = kinds_now()
    rec["negative_unallowed_tmp_directory"] = {"new_early_or_unknown_file": k.get("early_or_unknown_file", 0) - before.get("early_or_unknown_file", 0)}
    rec["ok"] = (not pos_kinds and not errors and rec["negative_vanished_published_file"]["detected"] and rec["negative_unallowed_tmp_directory"]["new_early_or_unknown_file"] > 0)
    print(json.dumps(rec, indent=1))
    if a.report:
        with open(a.report, "w") as f: json.dump(rec, f, indent=1)
    shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(0 if rec["ok"] else 1)


main()
