#!/usr/bin/env python3
"""Chronological isolation of the journal builder, on a real league: a journal built only through season A must equal the rows of a journal built through season B > A that
belong to seasons <= A (same rows, same order). If anything in the first A seasons depended on what happened later (an award filed with a later year, a coach shown in a later role),
the two would differ. Both are built from the league file given (read-only copies). Prints the first differing row. Exit 0 only when identical.

  journal_prefix_check.py --league FILE --short A --long B [--identity-ledger LEDGER]
"""
import argparse
import json
import os
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_narrative_journal as B  # noqa: E402


def rows(path, upto):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return [(step, kind, season, body) for step, kind, season, body in db.execute("SELECT step, kind, season, body FROM journal WHERE season <= ? ORDER BY n", (upto,))]
    finally:
        db.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--league", required=True)
    ap.add_argument("--short", type=int, required=True)
    ap.add_argument("--long", type=int, required=True)
    ap.add_argument("--identity-ledger")
    a = ap.parse_args(argv)
    ledger = None
    if a.identity_ledger:
        import identity_ledger as IL
        ledger = IL.load(a.identity_ledger)
    with tempfile.TemporaryDirectory(prefix="prefix_check_") as d:
        s, l = os.path.join(d, "short.journal"), os.path.join(d, "long.journal")
        B.build_to_file(a.league, s, a.short, ledger=ledger)
        B.build_to_file(a.league, l, a.long, ledger=ledger)
        rs, rl = rows(s, a.short), rows(l, a.short)
    rep = {"short_rows": len(rs), "long_rows_in_prefix": len(rl), "identical": rs == rl}
    if rs != rl:
        for i, (x, y) in enumerate(zip(rs, rl)):
            if x != y:
                rep["first_difference"] = {"index": i, "step": x[0], "kind": x[1], "short": x[3][:200], "long": y[3][:200]}
                break
    print(json.dumps(rep, sort_keys=True))
    return 0 if rep["identical"] else 1


if __name__ == "__main__":
    sys.exit(main())
