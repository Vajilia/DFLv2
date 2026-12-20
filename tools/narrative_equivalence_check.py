#!/usr/bin/env python3
"""Bounded narrative equivalence: the stories the live builder committed event by event must equal the stories one single full generation over the finished journal gives
(same ids, same public bytes, same journal step), for the seasons that are closed. Read-only on the store; the generation runs in a temporary folder.

  narrative_equivalence_check.py --store STORE [--season 1] [--report FILE]

Exit 0 only when identical. Missing, extra and differing ids are listed (first few). Bounded: one league, the seasons named, no more."""
import argparse, json, os, shutil, sqlite3, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflnews import archive as A  # noqa: E402
from dflnews import pipeline as PL  # noqa: E402
from dflnews import profiles as PR  # noqa: E402
from dflnews import source as SRC  # noqa: E402
from dflsite import stories as ST  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--store", required=True); ap.add_argument("--season", type=int, nargs="+", default=[1]); ap.add_argument("--report")
    a = ap.parse_args(argv)
    jpath = os.path.join(a.store, "journal", "journal.sqlite")
    builds = json.load(open(os.path.join(a.store, "builds.json")))
    committed = {}
    for rec in builds["events"].values():
        for e in ((rec.get("stories") or {}).get("new") or []):
            if int(e["season"]) in a.season:
                committed[e["id"]] = e["step"]
    work = tempfile.mkdtemp(prefix="dfl-neq-")
    try:
        copy = os.path.join(work, "journal.sqlite")
        shutil.copyfile(jpath, copy)
        db = sqlite3.connect(copy)
        db.execute("DELETE FROM journal WHERE season > ?", (max(a.season),)); db.commit(); db.close()
        clubs = PR.load_clubs(os.path.join(ROOT, "data", "season1"))
        arc_path = os.path.join(work, "narrative.db")
        PL.run(SRC.FileSource(copy), arc_path, os.path.join(work, "w"), clubs, PR.outlets(clubs), close_seasons=tuple(a.season))
        arc = A.Archive(arc_path)
        try:
            full = {i["id"]: (ST.canonical(ST.public_item(i)), i["step"]) for i in arc.items() if int(i["season"]) in a.season}
        finally:
            arc.close()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    sdir = os.path.join(a.store, "stories", "items")
    missing = sorted(i for i in committed if i not in full)
    extra = sorted(i for i in full if i not in committed)
    differ, steps = [], []
    for i in sorted(committed):
        if i not in full:
            continue
        p = os.path.join(sdir, i + ".json")
        if not os.path.isfile(p) or open(p, "rb").read() != full[i][0]:
            differ.append(i)
        if committed[i] != full[i][1]:
            steps.append(i)
    rep = {"seasons": a.season, "committed": len(committed), "full_generation": len(full), "missing_from_full": len(missing), "extra_in_full": len(extra), "bytes_differ": len(differ), "step_differs": len(steps),
           "first_missing": missing[:3], "first_extra": extra[:3], "first_differ": differ[:3]}
    rep["ok"] = not (missing or extra or differ or steps)
    print(json.dumps(rep, indent=1))
    if a.report:
        json.dump(rep, open(a.report, "w"), indent=1)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
