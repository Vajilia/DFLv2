#!/usr/bin/env python3
"""Read-only evaluation of a finished (or partly finished) disposable benchmark league: every step is a separate niced child process measured for wall time, CPU time and peak memory.

  century_evaluate.py --league-dir DIR --out OUTDIR [--seasons N] [--sample 60] [--skip narrative,...]

Steps: integrity (league and archive quick_check), continuity (tools/century_check.py), journal from the real league, eleven-outlet narrative, public feed, public statistics with the public
identity record, a sample of playback files spread over the whole history (also with the identity record), and the sizes of everything. It never writes into DIR (the league
stays as it is) and refuses to start when free disk is under --min-free-gb. Backup and restore are NOT run here: they need a budget decision first (see docs/CENTURY_EVALUATION_RUNBOOK.md).
Results go to OUTDIR/century_eval.json. Only league-wide quantities are written; nothing per franchise.
"""
import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


_LAUNCH = ("import resource,subprocess,sys,json;"
           "p=subprocess.run([sys.executable,'-I']+sys.argv[1:],capture_output=True,text=True);"
           "r=resource.getrusage(resource.RUSAGE_CHILDREN);"
           "sys.stdout.write(json.dumps({'code':p.returncode,'cpu':r.ru_utime+r.ru_stime,'rss_mb':r.ru_maxrss/1024,'out':p.stdout,'err':p.stderr[-300:]}))")


def step(name, argv, rec):
    """Run one tool as its own niced process; the launcher reports that child's own CPU and peak memory (not a running maximum)."""
    t0 = time.time()
    p = subprocess.run(["nice", "-n", "19", sys.executable, "-I", "-c", _LAUNCH, *argv], capture_output=True, text=True)
    r = json.loads(p.stdout)
    rec[name] = {"seconds": round(time.time() - t0, 1), "exit": r["code"], "cpu_s": round(r["cpu"], 1), "peak_rss_mb": round(r["rss_mb"], 1), "stderr_tail": r["err"] if r["code"] else ""}
    return r["out"]


def journal_isolation(path):
    """Chronological sanity of a built journal: every award is for the calendar year of the season it is filed under (the honors module answers for the latest year unless it is told the year), and nothing is filed
    under a season the journal does not have. Returns counts of violations (all must be 0)."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        first_year = None
        bad_year = bad_step = 0
        seasons = {r[0] for r in db.execute("SELECT DISTINCT season FROM journal WHERE kind = 'game'")}
        for step, season, body in db.execute("SELECT step, season, body FROM journal WHERE kind = 'award'"):
            d = json.loads(body)
            if first_year is None:
                first_year = d["year"] - season + 1
            bad_year += d["year"] != first_year + season - 1
            bad_step += season not in seasons or int(step[1:4]) != season
        return {"awards_in_wrong_year": bad_year, "awards_in_wrong_season": bad_step}
    finally:
        db.close()


def unnamed_share(path, ledger_path):
    """Unnamed award recipients and unnamed identities in a journal, split by whether the identity ledger covers the season (a ledger year is a calendar year; season = year - first + 1)."""
    covered = set()
    if ledger_path:
        sys.path.insert(0, HERE)
        import identity_ledger as IL
        covered_years = set(IL.load(ledger_path)["years"])
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        first_year = None
        for season, body in db.execute("SELECT season, body FROM journal WHERE kind = 'award' ORDER BY n LIMIT 1"):
            first_year = json.loads(body)["year"] - season + 1
        if ledger_path and first_year is not None:
            covered = {y - first_year + 1 for y in covered_years}
        out = {"covered": {"award_recipients": 0, "unnamed_award_recipients": 0}, "not_covered": {"award_recipients": 0, "unnamed_award_recipients": 0}}
        for season, body in db.execute("SELECT season, body FROM journal WHERE kind = 'award'"):
            grp = out["covered" if season in covered else "not_covered"]
            for r in json.loads(body)["recipients"]:
                grp["award_recipients"] += 1
                grp["unnamed_award_recipients"] += not r.get("name")
        total = db.execute("SELECT COUNT(*) FROM journal WHERE kind = 'identity'").fetchone()[0]
        named = sum(1 for (b,) in db.execute("SELECT body FROM journal WHERE kind = 'identity'") if json.loads(b).get("name"))
        out["identities"] = {"rows": total, "unnamed": total - named}
        out["ledger_seasons"] = sorted(covered)
        return out
    finally:
        db.close()


def du(path):
    if os.path.isfile(path):
        return os.path.getsize(path)
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(path) for f in fs)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--league-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seasons", type=int, help="closed seasons to use (default: the number of years recorded in bench.jsonl)")
    ap.add_argument("--sample", type=int, default=60)
    ap.add_argument("--skip", default="")
    ap.add_argument("--min-free-gb", type=float, default=15)
    ap.add_argument("--identity-ledger", help="the ledger taken at each year close (tools/identity_ledger.py); names players and past staff the league no longer holds")
    a = ap.parse_args(argv)
    skip = set(filter(None, a.skip.split(",")))
    free = shutil.disk_usage(a.out if os.path.isdir(a.out) else os.path.dirname(os.path.abspath(a.out))).free / 2**30
    if free < a.min_free_gb:
        raise SystemExit(f"refused: {free:.1f} GB free is under {a.min_free_gb} GB")
    os.makedirs(a.out, exist_ok=True)
    league, arch = os.path.join(a.league_dir, "bench.dfl"), os.path.join(a.league_dir, "bench.dfl.archive")
    seasons = a.seasons or sum(1 for _ in open(os.path.join(a.league_dir, "bench.jsonl")) if '"year_index"' in _)
    rec = {"seasons_closed_used": seasons, "free_gb_at_start": round(free, 1)}
    if "integrity" not in skip:
        t0 = time.time()
        rec["integrity"] = {}
        for label, path in (("league", league), ("archive", arch)):
            db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            rec["integrity"][label] = db.execute("PRAGMA quick_check").fetchone()[0]
            db.close()
        rec["integrity"]["seconds"] = round(time.time() - t0, 1)
    if "continuity" not in skip:
        out = step("continuity", [os.path.join(HERE, "century_check.py"), "--archive", arch, "--out", os.path.join(a.out, "century_check.json")], rec)
        try:
            d = json.loads(out)
            rec["continuity"].update(ok=d["ok"], games=d["games"], problems=d["problems"], league_drift=d["league_drift"], league_average=d["league_average"])
        except ValueError:
            pass
    journal = os.path.join(a.out, f"journal_{seasons}.journal")
    if os.path.exists(journal):
        os.remove(journal)
    if "journal" not in skip:
        led = ["--identity-ledger", a.identity_ledger] if a.identity_ledger else []
        out = step("journal", [os.path.join(HERE, "build_narrative_journal.py"), "--league", league, "--out", journal, "--through-season", str(seasons), *led], rec)
        try:
            rec["journal"].update({k: v for k, v in json.loads(out).items() if k in ("rows", "games", "transactions", "awards", "identities", "digest")})
        except ValueError:
            pass
        rec["journal"]["isolation"] = journal_isolation(journal)
        rec["journal"]["unnamed"] = unnamed_share(journal, a.identity_ledger)
    if "prefix" not in skip and seasons >= 4:
        out = step("prefix_check", [os.path.join(HERE, "journal_prefix_check.py"), "--league", league, "--short", str(seasons // 2), "--long", str(seasons), *(["--identity-ledger", a.identity_ledger] if a.identity_ledger else [])], rec)
        try:
            rec["prefix_check"].update(json.loads(out))
        except ValueError:
            pass
    if "narrative" not in skip and os.path.exists(journal):
        nd = os.path.join(a.out, "narrative")
        shutil.rmtree(nd, ignore_errors=True)
        os.makedirs(nd)
        out = step("narrative", [os.path.join(HERE, "run_narrative.py"), "--journal", journal, "--out", os.path.join(nd, "run")], rec)
        try:
            d = json.loads(out)
            rec["narrative"].update(items=d["items"], by_kind=d["by_kind"], archive_bytes=d["archive_bytes"], digest=d["narrative_digest"], seasons=d["seasons"])
        except ValueError:
            pass
    feed = os.path.join(a.out, "feed")
    if "feed" not in skip:
        shutil.rmtree(feed, ignore_errors=True)
        step("feed", [os.path.join(HERE, "export_public_feed.py"), "--out", feed, "--league-name", "DFL evaluation", "--no-status", league], rec)
        rec["feed"]["bytes"] = du(feed)
    if "stats" not in skip and os.path.isdir(feed):
        sd = os.path.join(a.out, "stats")
        shutil.rmtree(sd, ignore_errors=True)
        step("stats", [os.path.join(HERE, "export_stats.py"), "--archive", arch, "--feed", feed, "--out", sd, "--identities", journal], rec)
        rec["stats"]["bytes"] = du(sd)
    if "playback" not in skip and os.path.isdir(feed):
        db = sqlite3.connect(f"file:{arch}?mode=ro", uri=True)
        gids = [r[0] for r in db.execute("SELECT game_id FROM games WHERE engine = 'spatial' AND kind = 'regular' ORDER BY seq")]
        db.close()
        pick = gids[:: max(1, len(gids) // a.sample)][: a.sample]
        pb = os.path.join(a.out, "playback")
        shutil.rmtree(pb, ignore_errors=True)
        args = [os.path.join(HERE, "export_playback.py"), "--archive", arch, "--feed", feed, "--out", pb, "--identities", journal]
        for g in pick:
            args += ["--gid", g]
        step("playback_sample", args, rec)
        rec["playback_sample"]["games"] = len(pick)
        rec["playback_sample"]["bytes"] = du(pb)
        named = total = 0
        for f in os.listdir(os.path.join(pb, "games")) if os.path.isdir(os.path.join(pb, "games")) else []:
            with open(os.path.join(pb, "games", f)) as fh:
                for v in json.load(fh)["roster"].values():
                    total += 1
                    named += bool(v.get("name"))
        rec["playback_sample"]["players_named_share"] = round(named / total, 4) if total else None
    rec["sizes_bytes"] = {"league": du(league), "archive": du(arch), "narrative_archive": du(os.path.join(a.out, "narrative")) if os.path.isdir(os.path.join(a.out, "narrative")) else None}
    with open(os.path.join(a.out, "century_eval.json"), "w") as f:
        json.dump(rec, f, indent=1)
    print(json.dumps(rec, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
