#!/usr/bin/env python3
"""Generate the narrative of a journal (tools/build_narrative_journal.py) privately, before anything is broadcast.

  run_narrative.py --journal JOURNAL.json --out DIR [--seasons N]

Writes DIR/narrative.db (the append-only narrative archive) and prints one JSON object: items by kind and outlet count, seconds, archive bytes and the content digest of the
narrative (the same journal always gives the same narrative). The generator is the isolated worker of src/dflnews: it is handed only a growing slice of the journal.
No network, no model call, no randomness outside the seeded story engine. Nothing is published here.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflnews import archive as A  # noqa: E402
from dflnews import pipeline as PL  # noqa: E402
from dflnews import profiles as P  # noqa: E402
from dflnews import source as S  # noqa: E402
from dflsite import journal as J  # noqa: E402


def generate(journal_path, out, seasons=None):
    j = S.FileSource(journal_path)                                  # read from the file: memory does not grow with the number of seasons
    have = sorted({r["season"] for r in j.game_stubs()})
    closes = tuple(s for s in have if seasons is None or s <= seasons)
    if os.path.exists(out):
        raise SystemExit(f"{out} already exists; a narrative archive is append-only and is never regenerated in place")
    os.makedirs(os.path.join(out, "work"))
    clubs = P.load_clubs(os.path.join(ROOT, "data", "season1"))
    t0 = time.time()
    PL.run(j, os.path.join(out, "narrative.db"), os.path.join(out, "work"), clubs, P.outlets(clubs), close_seasons=closes)
    secs = time.time() - t0
    arc = A.Archive(os.path.join(out, "narrative.db"))
    items = arc.items()
    arc.close()
    shutil.rmtree(os.path.join(out, "work"), ignore_errors=True)
    by_kind, outlets = {}, set()
    h = hashlib.sha256()
    for i in items:
        by_kind[i["kind"]] = by_kind.get(i["kind"], 0) + 1
        outlets.add(i["outlet"])
        h.update(json.dumps(i, sort_keys=True, separators=(",", ":")).encode())
    return {"items": len(items), "by_kind": by_kind, "outlets": len(outlets), "seconds": round(secs, 1), "archive_bytes": os.path.getsize(os.path.join(out, "narrative.db")),
            "narrative_digest": h.hexdigest(), "seasons": len(closes)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--journal", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seasons", type=int)
    a = ap.parse_args(argv)
    print(json.dumps(generate(a.journal, a.out, a.seasons), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
