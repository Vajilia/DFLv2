"""The permanent private narrative archive: append-only, content-hashed, immutable (published coverage is never edited).

Items are written in processing order (step, then outlet, then kind, then subject). The id of an item is the hash of its body, so a rewritten item would be a different item;
`add` refuses an id already present and refuses a step earlier than the archive's last step. Outlet memory is not a separate store: it is read back from the outlet's own
earlier items (predictions it made, how they came out), so memory can only ever hold what the outlet had already published.
"""
import hashlib
import json
import os
import sqlite3

FORMAT = "dfl-narrative-item"
VERSION = 1
SCHEMA = "CREATE TABLE items (n INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, outlet TEXT NOT NULL, step TEXT NOT NULL, kind TEXT NOT NULL, season INTEGER NOT NULL, body TEXT NOT NULL)"


class ArchiveError(Exception):
    pass


def canonical(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def item_id(body):
    return hashlib.sha256(canonical(body).encode("ascii")).hexdigest()[:20]


class Archive:
    def __init__(self, path):
        new = not os.path.exists(path)
        self.db = sqlite3.connect(path)
        if new:
            self.db.execute(SCHEMA)
            self.db.commit()

    def close(self):
        self.db.close()

    def last_step(self):
        r = self.db.execute("SELECT step FROM items ORDER BY n DESC LIMIT 1").fetchone()
        return r[0] if r else None

    def add(self, body):
        body = dict(body)
        body.pop("id", None)
        iid = item_id(body)
        last = self.last_step()
        if last and body["step"] < last:
            raise ArchiveError(f"step {body['step']} is earlier than the archive's last step {last}: coverage is appended in order")
        if self.db.execute("SELECT 1 FROM items WHERE id=?", (iid,)).fetchone():
            raise ArchiveError(f"item {iid} already exists")
        self.db.execute("INSERT INTO items (id, outlet, step, kind, season, body) VALUES (?,?,?,?,?,?)", (iid, body["outlet"], body["step"], body["kind"], body["season"], canonical(body)))
        self.db.commit()
        return dict(body, id=iid)

    def items(self, outlet=None, kind=None, upto=None):
        q, a = "SELECT id, body FROM items WHERE 1=1", []
        for col, v in (("outlet", outlet), ("kind", kind)):
            if v is not None:
                q += f" AND {col}=?"
                a.append(v)
        if upto is not None:
            q += " AND step<=?"
            a.append(upto)
        return [dict(json.loads(b), id=i) for i, b in self.db.execute(q + " ORDER BY n", a)]

    def memory(self, outlet, upto):
        """What an outlet knows of its own past, read back from its own items at or before `upto`: calls still open, its latest resolution, the calls it has made, and the
        seasons in which it has already run a weekly story. Nothing else of its past coverage (recaps especially) is carried."""
        mine = self.items(outlet=outlet, upto=upto)
        resolved = {x["subject"]["prediction"] for x in mine if x["kind"] == "resolution"}
        preds = [x for x in mine if x["kind"] == "prediction"]
        res = [x for x in mine if x["kind"] == "resolution"]
        return {"open": [x for x in preds if x["id"] not in resolved], "last_resolution": res[-1] if res else None,
                "made": [[x["season"], x["subject"]["club"]] for x in preds], "weekly_seasons": sorted({x["season"] for x in mine if x["kind"] == "weekly"})}
