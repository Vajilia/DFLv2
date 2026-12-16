#!/usr/bin/env python3
"""Export the public statistics release (box scores, player and team statistics, leaderboards, drive summaries) from the permanent game archive.

Read-only on the archive and the feed; stdlib only. Games are limited to those at or before the published feed's event count, so nothing appears
here before the feed shows it. Names come only from the public feed (rosters and the Bowl's All-Star rosters); a player who is on no public roster is
listed by id with a null name. The release is named by its content: exporting the same league state again changes nothing.
Format: docs/PUBLIC_STATS_FORMAT.md.
"""
import argparse
import json
import os
import sqlite3
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)
from dflsite import journal as J  # noqa: E402
from dflsite import playback as P  # noqa: E402
from dflsite import stats as S  # noqa: E402
from export_playback import feed_public, ro  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--archive", required=True)
    ap.add_argument("--feed", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--keep", type=int, default=4, help="releases to keep (default 4)")
    ap.add_argument("--identities", help="a narrative journal file: players who are on no public roster any more are named from its public identity rows (first made public no later than the last exported season)")
    a = ap.parse_args(argv)
    t0 = time.time()
    events, teams, roster, league_id = feed_public(a.feed)
    for name, (ab, cols) in {"Western All-Stars": ("WAS", ["#C9A227", "#222222"]), "Eastern All-Stars": ("EAS", ["#C9A227", "#222222"])}.items():
        teams.setdefault(name, {"abbr": ab, "name": name, "colors": cols})
    ident = {pid: {"name": r["name"], "pos": r["pos"]} for pid, r in roster.items()}
    db = ro(a.archive)
    try:
        gids = [g for (g,) in db.execute("SELECT game_id FROM games WHERE seq <= ? ORDER BY seq, game_id", (events,))]
        if a.identities:
            last = db.execute("SELECT MAX(season) FROM games WHERE seq <= ?", (events,)).fetchone()[0] or 0
            ident = J.merge_public_identities(ident, J.identities_from_file(a.identities), last)

        def games():                                       # one decoded game at a time: memory does not grow with the number of seasons
            for gid, z in db.execute("SELECT game_id, payload FROM games WHERE seq <= ? ORDER BY seq, game_id", (events,)):
                yield json.loads(zlib.decompress(z)), P.feed_id_for(gid, gids)

        files, summary = S.build_release(games(), teams, ident, league_id, events)
    finally:
        db.close()
    os.makedirs(a.out, exist_ok=True)
    rel = S.publish_release(a.out, files, events, league_id, keep=a.keep)
    print(json.dumps(dict(summary, release=rel, feed_events=events, seconds=round(time.time() - t0, 2))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
