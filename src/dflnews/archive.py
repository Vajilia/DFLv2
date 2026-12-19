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
        self.db.execute("CREATE INDEX IF NOT EXISTS items_outlet_kind_step ON items (outlet, kind, step)")          # an index only: no item is touched; makes `memory` independent of history length
        self.db.commit()

    def commit(self):
        self.db.commit()

    def close(self):
        self.db.close()

    def last_step(self):
        r = self.db.execute("SELECT step FROM items ORDER BY n DESC LIMIT 1").fetchone()
        return r[0] if r else None

    def add(self, body, commit=True):
        """Append one item. `commit=False` leaves the insert in the open transaction (the caller commits a batch: one disk sync per batch instead of one per item; a crash loses only the uncommitted
        tail, never a hole, because the rows of one connection commit together and in order)."""
        body = dict(body)
        body.pop("id", None)
        iid = item_id(body)
        last = self.last_step()
        if last and body["step"] < last:
            raise ArchiveError(f"step {body['step']} is earlier than the archive's last step {last}: coverage is appended in order")
        if self.db.execute("SELECT 1 FROM items WHERE id=?", (iid,)).fetchone():
            raise ArchiveError(f"item {iid} already exists")
        self.db.execute("INSERT INTO items (id, outlet, step, kind, season, body) VALUES (?,?,?,?,?,?)", (iid, body["outlet"], body["step"], body["kind"], body["season"], canonical(body)))
        if commit:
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

    def _refresh(self):
        """Decode, once, the calls, resolutions and weekly seasons written since the last look. The archive is append-only and its steps never decrease, so for any horizon the
        items at or before it are a prefix of each outlet's list: `memory` then costs nothing that grows with history (it used to decode every call again at every step)."""
        c = self.__dict__.setdefault("_mem", {"n": 0, "pred": {}, "res": {}, "wk": {}})
        for n, outlet, kind, step, season, iid, body in self.db.execute(
                "SELECT n, outlet, kind, step, season, id, body FROM items WHERE n>? AND kind IN ('prediction','resolution','weekly') ORDER BY n", (c["n"],)):
            c["n"] = n
            if kind == "weekly":
                c["wk"].setdefault(outlet, []).append((step, season))
            else:
                c["pred" if kind == "prediction" else "res"].setdefault(outlet, []).append((step, dict(json.loads(body), id=iid)))
        return c

    def memory(self, outlet, upto):
        """What an outlet knows of its own past, read back from its own items at or before `upto`: calls still open, its latest resolution, the calls it has made, and the
        seasons in which it has already run a weekly story. Nothing else of its past coverage (recaps especially) is carried."""
        # Only calls and resolutions are read; the weekly stories contribute only their seasons, and the (far more numerous) recaps and trades nothing.
        c = self._refresh()
        preds = [dict(x) for st, x in c["pred"].get(outlet, ()) if st <= upto]
        res = [dict(x) for st, x in c["res"].get(outlet, ()) if st <= upto]
        resolved = {x["subject"]["prediction"] for x in res}
        weekly = {sn for st, sn in c["wk"].get(outlet, ()) if st <= upto}
        return {"open": [x for x in preds if x["id"] not in resolved], "last_resolution": res[-1] if res else None,
                "made": [[x["season"], x["subject"]["club"]] for x in preds], "weekly_seasons": sorted(weekly)}
