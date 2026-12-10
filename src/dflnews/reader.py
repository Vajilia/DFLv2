"""The only way the generator reads league facts: a journal SLICE (a SQLite file that physically holds nothing past the horizon) and, for a game story, that one game's own
row. The reader is incremental (`sync` reads the rows appended since the last sync) so a long run does not re-read the past for every story, and it indexes games by season,
club, pair and week so every derived fact is cheap. It refuses a slice with a row past the declared horizon.
"""
import json
import sqlite3

from dflsite import journal as J


class HorizonError(Exception):
    pass


class Reader:
    def __init__(self, slice_path):
        self.path = slice_path
        self.horizon = None
        self.last_n = 0
        self.rows_seen = 0
        self.own = None
        self._club = {}       # (season, club) -> regular-season game rows in journal order
        self._pair = {}       # frozenset({a, b}) -> regular-season game rows, every season
        self._week = {}       # (season, week) -> game rows of every stat group
        self._tx = {}         # (season, club) -> transaction rows
        self._trades = {}     # (season, week) -> trade rows
        self._ident = {}      # player id -> {name, pos}, the first identity row wins
        self._awards = []

    def sync(self, horizon):
        """Read the rows appended to the slice since the last sync; the slice may not hold anything later than `horizon`."""
        J.check_step(horizon)
        if self.horizon is not None and horizon < self.horizon:
            raise HorizonError(f"horizon {horizon} is earlier than {self.horizon}")
        db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        try:
            for n, step, kind, season, body in db.execute("SELECT n, step, kind, season, body FROM journal WHERE n>? ORDER BY n", (self.last_n,)):
                if step > horizon:
                    raise HorizonError(f"the slice holds a row past the horizon {horizon}: {step}")
                self._index({"n": n, "step": step, "kind": kind, "season": season, "data": json.loads(body)})
                self.last_n = n
        finally:
            db.close()
        self.horizon = horizon
        return self

    def _index(self, r):
        self.rows_seen += 1
        k, d = r["kind"], r["data"]
        if k == "game":
            self._week.setdefault((r["season"], int(r["step"][6:8])), []).append(r)
            if d["stat_group"] == "regular":
                for c in (d["home"], d["away"]):
                    self._club.setdefault((r["season"], c), []).append(r)
                self._pair.setdefault(frozenset((d["home"], d["away"])), []).append(r)
        elif k == "transaction":
            for c in {d["club"], d.get("to_club")} - {None}:
                self._tx.setdefault((r["season"], c), []).append(r)
            if d["type"] == "trade":
                self._trades.setdefault((r["season"], d["week"]), []).append(r)
        elif k == "identity":
            self._ident.setdefault(d["id"], {"name": d["name"], "pos": d["pos"]})
        elif k == "award":
            self._awards.append(r)

    def with_game(self, row):
        """A view that also holds one game's own row (the overlay), and nothing else beyond the slice."""
        J.check_row(row)
        if row["kind"] != "game":
            raise HorizonError("the overlay must be one game row")
        if self.horizon is not None and row["step"] < self.horizon:
            raise HorizonError("the overlay game is earlier than the horizon")
        v = Reader.__new__(Reader)
        v.__dict__.update(self.__dict__)
        v.own = row
        return v

    # ---- raw views
    def week_games(self, season, week):
        rows = list(self._week.get((season, week), ()))
        if self.own and self.own["season"] == season and int(self.own["step"][6:8]) == week:
            rows.append(self.own)
        return rows

    def box(self, gid):
        if self.own and self.own["data"]["gid"] == gid:
            return self.own["data"]["box"]
        s = int(gid[1:4])
        for rows in (self._week.get((s, wk)) for wk in range(1, 30)):
            for r in rows or ():
                if r["data"]["gid"] == gid:
                    return r["data"]["box"]
        raise KeyError(gid)

    def game_row(self, gid):
        if self.own and self.own["data"]["gid"] == gid:
            return self.own
        raise KeyError(gid)

    def awards(self):
        return list(self._awards)

    def trades(self, season, week):
        return list(self._trades.get((season, week), ()))

    def identity(self, pid):
        """{name, pos} as first made public, or None; a name that was withheld is None."""
        return self._ident.get(pid)

    def transactions(self, club, season):
        return list(self._tx.get((season, club), ()))

    # ---- derived facts (each a pure function of the rows in view)
    def games_of(self, club, season):
        rows = list(self._club.get((season, club), ()))
        o = self.own
        if o and o["season"] == season and o["data"]["stat_group"] == "regular" and club in (o["data"]["home"], o["data"]["away"]):
            rows.append(o)
        return rows

    @staticmethod
    def result(row, club):
        """'W', 'L' or 'T' for `club` in a game row."""
        b = row["data"]["box"]
        if b["tie"]:
            return "T"
        side = "home" if row["data"]["home"] == club else "away"
        return "W" if b["winner"] == side else "L"

    def record(self, club, season, through_gid=None):
        """(wins, losses, ties) of regular-season games for `club`; with `through_gid`, up to and including that game."""
        w = l = t = 0
        for r in self.games_of(club, season):
            x = self.result(r, club)
            w, l, t = w + (x == "W"), l + (x == "L"), t + (x == "T")
            if through_gid and r["data"]["gid"] == through_gid:
                break
        return (w, l, t)

    def streak(self, club, season):
        kind, n = None, 0
        for r in self.games_of(club, season):
            x = self.result(r, club)
            if x == kind:
                n += 1
            else:
                kind, n = x, 1
        return kind, n

    def series(self, a, b):
        """(a's wins, b's wins, ties) in all regular-season meetings in view, every season."""
        rows = list(self._pair.get(frozenset((a, b)), ()))
        o = self.own
        if o and o["data"]["stat_group"] == "regular" and {o["data"]["home"], o["data"]["away"]} == {a, b}:
            rows.append(o)
        wa = wb = t = 0
        for r in rows:
            x = self.result(r, a)
            wa, wb, t = wa + (x == "W"), wb + (x == "L"), t + (x == "T")
        return wa, wb, t

    def standing(self, clubs_in_group, season):
        """Clubs ordered by win percentage, then wins, then abbreviation (a deterministic public order, not the league's tiebreak rules)."""
        def key(c):
            w, l, t = self.record(c, season)
            n = w + l + t
            return (-((w + 0.5 * t) / n if n else 0.0), -w, c)
        return sorted(clubs_in_group, key=key)
