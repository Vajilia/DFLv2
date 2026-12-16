"""Where the pipeline reads the journal from. `MemSource` wraps a loaded `Journal` (tests and small leagues). `FileSource` reads a journal file directly and keeps only a thin
index in memory (step, season, game id, trade weeks), copying rows into the generator-facing slice with SQL, so the memory of the generating process does not grow with the
number of seasons. Both give the pipeline exactly the same rows and the same slice bytes (a body in the file was written with the same canonical JSON the feeder writes)."""
import json
import sqlite3


class MemSource:
    def __init__(self, journal):
        self.journal = journal

    def game_stubs(self):
        return [r for r in self.journal.rows if r["kind"] == "game"]

    def full(self, row):
        return row

    def trade_weeks(self):
        return {(r["season"], r["data"]["week"]) for r in self.journal.rows if r["kind"] == "transaction" and r["data"]["type"] == "trade"}

    def advance(self, feeder, horizon):
        return feeder.advance(self.journal, horizon)


class FileSource:
    def __init__(self, path):
        self.path = path
        self._stubs, self._trade_weeks = [], set()
        db = self._open()
        try:
            for n, step, season, gid in db.execute("SELECT n, step, season, json_extract(body, '$.gid') FROM journal WHERE kind = 'game' ORDER BY n"):
                self._stubs.append({"n": n, "step": step, "kind": "game", "season": season, "data": {"gid": gid}})
            for season, week in db.execute("SELECT season, json_extract(body, '$.week') FROM journal WHERE kind = 'transaction' AND json_extract(body, '$.type') = 'trade'"):
                self._trade_weeks.add((season, week))
        finally:
            db.close()

    def _open(self):
        return sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)

    def game_stubs(self):
        return list(self._stubs)

    def full(self, row):
        db = self._open()
        try:
            n, step, kind, season, body = db.execute("SELECT n, step, kind, season, body FROM journal WHERE n = ?", (row["n"],)).fetchone()
        finally:
            db.close()
        return {"n": n, "step": step, "kind": kind, "season": season, "data": json.loads(body)}

    def trade_weeks(self):
        return set(self._trade_weeks)

    def advance(self, feeder, horizon):
        return feeder.advance_file(self.path, horizon)
