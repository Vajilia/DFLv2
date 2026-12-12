"""The narrative layer's isolation, traceability, memory and determinism tests, run on a REAL disposable multiseason league instead of the synthetic one.

Opt in with DFL_REAL_JOURNAL=<journal file> (built by tools/build_narrative_journal.py, ideally with --through-season 2 because each generation takes minutes):
    DFL_REAL_JOURNAL=/path/real2.journal.json python3 -I tests/test_news_real.py
Without it the module is skipped. The test classes are the ones in tests/test_news.py, pointed at the real journal and the real clubs."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
PATH = os.environ.get("DFL_REAL_JOURNAL")

if PATH:
    import test_news as T  # noqa: E402
    from dflnews import profiles as P  # noqa: E402
    from dflsite import journal as J  # noqa: E402

    def setUpModule():
        T.CLUBS = P.load_clubs(os.path.join(ROOT, "data", "season1"))
        T.OUTLETS = P.outlets(T.CLUBS)
        T.JOURNAL = J.load(PATH)
        T.BASE = T.generate(T.JOURNAL)
        T.BYGID = {r["data"]["gid"]: r for r in T.JOURNAL.rows if r["kind"] == "game"}
        for r in T.JOURNAL.rows:
            if r["kind"] == "identity":
                T.JOURNAL_IDENT.setdefault(r["data"]["id"], r["data"]["name"])

    def tearDownModule():
        T.tearDownModule()

    @unittest.skipUnless(PATH, "")
    class RealIsolation(T.Isolation):
        SEGMENT_WEEK = 6

    class RealTraceability(T.Traceability):
        pass

    class RealMemory(T.Memory):
        pass

    class RealArchive(T.Archive):
        pass


if __name__ == "__main__":
    if not PATH:
        print("skipped: set DFL_REAL_JOURNAL")
    else:
        unittest.main()
