"""Grow the generator-facing slice. One SQLite file is only ever appended to, never past the horizon asked for, and only while no worker is reading it (the pipeline is
sequential), so the file physically contains nothing later than the horizon at the moment a worker runs. The processing order (docs/LONG_TERM_ARCHITECTURE.md) makes the
horizon non-decreasing; asking for an earlier one is an error."""
import json
import os
import sqlite3

from dflsite import journal as J


class Feeder:
    def __init__(self, path):
        if os.path.exists(path):
            raise J.JournalError(f"{path} already exists")
        self.path = path
        self.horizon = None
        self.count = 0
        db = sqlite3.connect(path)
        db.execute(J.SCHEMA)
        db.commit()
        db.close()

    def advance(self, journal, horizon):
        """Append the journal rows with step <= horizon that the slice does not hold yet. Returns the number appended."""
        J.check_step(horizon)
        if self.horizon is not None and horizon < self.horizon:
            raise J.JournalError(f"horizon {horizon} is earlier than the slice's {self.horizon}")
        new = [r for r in journal.rows[self.count:] if r["step"] <= horizon]
        if new and new[0]["n"] != self.count + 1:
            raise J.JournalError("the journal is not a prefix-extension of the slice")
        # the rows of a journal are ordered by step, so what is not yet held and is <= horizon is contiguous
        db = sqlite3.connect(self.path)
        try:
            db.executemany("INSERT INTO journal VALUES (?,?,?,?,?)", [(r["n"], r["step"], r["kind"], r["season"], json.dumps(r["data"], sort_keys=True, separators=(",", ":"))) for r in new])
            db.commit()
        finally:
            db.close()
        self.count += len(new)
        self.horizon = horizon
        return len(new)

    def advance_file(self, src_path, horizon):
        """As `advance`, from a journal file: the rows are copied by SQL, never decoded. The rows are the same bytes `advance` would write."""
        J.check_step(horizon)
        if self.horizon is not None and horizon < self.horizon:
            raise J.JournalError(f"horizon {horizon} is earlier than the slice's {self.horizon}")
        db = sqlite3.connect(self.path)
        try:
            db.execute("ATTACH DATABASE ? AS src", (src_path,))
            first = db.execute("SELECT MIN(n) FROM src.journal WHERE n > ? AND step <= ?", (self.count, horizon)).fetchone()[0]
            if first is not None and first != self.count + 1:
                raise J.JournalError("the journal is not a prefix-extension of the slice")
            cur = db.execute("INSERT INTO main.journal SELECT n, step, kind, season, body FROM src.journal WHERE n > ? AND step <= ? ORDER BY n", (self.count, horizon))
            added = cur.rowcount
            db.commit()
            db.execute("DETACH DATABASE src")
        finally:
            db.close()
        self.count += added
        self.horizon = horizon
        return added
