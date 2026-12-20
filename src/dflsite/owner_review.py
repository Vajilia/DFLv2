"""The league owner's private review notes ("mark this moment").

Logic only, no network; `tools/owner_control.py` puts it behind the owner page's token. Nothing here is part of the public site bundle and nothing is written to the public tree.

A note is one JSON line in store/owner_control/review/notes.jsonl: an append-only file. What a note records is what the viewer was SHOWING when the owner pressed the button
(run, game, play, the exact viewed position, mode, surface), never the live clock, plus the owner's own category and text. A correction is a new line that names the earlier mark's id;
nothing is edited or removed.

Rules (each has a test in tests/test_owner_review.py):
* Schema. Version 1 only; fields are checked one by one (type, size, characters); unknown fields are refused, so the line cannot carry anything the viewer was not meant to send.
* Run and game. If the control is given the run on air, a mark for another run is refused; if the public schedule is readable, the game must be in it.
* Durable first. The answer "saved" is given only after the line is written, flushed and fsynced and the directory is fsynced.
* Idempotent. The same mark id with the same content answers `duplicate` with the same sequence number and writes nothing; the same id with different content is refused (a correction is a new id that
  names the old one). Overlapping requests are serialised by one lock (and a file lock across processes).
* Private. Text is stored as text only and is escaped wherever it is shown; the note text and ids are in no log line the control writes.
"""
import fcntl
import json
import os
import re
import time

from .owner_control import Refused, _fsync_dir

REVIEW_DIR = "review"
NOTES = "notes.jsonl"
MAX_TEXT = 2000
MODES = ("live", "behind", "held", "final")
SURFACES = ("2d", "3d")
CATEGORIES = ("wrong", "great", "confusing", "slow", "idea", "other")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
GID_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.:/-]{0,95}$")          # the broadcast's own game ids, e.g. S001/reg:w02:g01
RUN_RE = re.compile(r"^[A-Za-z0-9._-]{0,64}(:[0-9]{1,4})?$")
MARK_FIELDS = {"v", "run", "gid", "play", "pos", "mode", "surface", "id"}


def clean_mark(m):
    """The mark exactly as it may be stored, or Refused(400)."""
    if not isinstance(m, dict) or set(m) - MARK_FIELDS or MARK_FIELDS - set(m):
        raise Refused(400, "the mark has missing or unknown fields")
    if m["v"] != 1 or isinstance(m["v"], bool):
        raise Refused(400, "unknown mark version")
    if not isinstance(m["run"], str) or not RUN_RE.match(m["run"]):
        raise Refused(400, "bad run")
    if not isinstance(m["gid"], str) or not GID_RE.match(m["gid"]) or ".." in m["gid"]:
        raise Refused(400, "bad game id")
    p = m["play"]
    if p is not None and (isinstance(p, bool) or not isinstance(p, int) or p < 0 or p > 100000):
        raise Refused(400, "bad play")
    pos = m["pos"]
    if isinstance(pos, bool) or not isinstance(pos, (int, float)) or pos != pos or pos < 0 or pos > 1e7:
        raise Refused(400, "bad position")
    if m["mode"] not in MODES or m["surface"] not in SURFACES:
        raise Refused(400, "bad mode or surface")
    if not isinstance(m["id"], str) or not ID_RE.match(m["id"]):
        raise Refused(400, "bad mark id")
    return {"v": 1, "run": m["run"], "gid": m["gid"], "play": p, "pos": round(float(pos), 3), "mode": m["mode"], "surface": m["surface"], "id": m["id"]}


class Review:
    def __init__(self, store, public=None, run=None, clock=time.time):
        self.dir = os.path.join(os.path.abspath(store), "owner_control", REVIEW_DIR)
        self.public, self.run, self.now = public, run, clock
        os.makedirs(self.dir, exist_ok=True)
        self.path = os.path.join(self.dir, NOTES)
        self.lock = os.path.join(self.dir, "lock")

    def _games(self):
        if not self.public:
            return None
        try:
            with open(os.path.join(self.public, "broadcast", "schedule.json"), "rb") as f:
                sched = json.loads(f.read())
            return {g["gid"] for w in sched["windows"] for g in w["games"]}
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _read(self):
        out = []
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        out.append(json.loads(line))
                    except ValueError:       # a line torn by a crash is never an acknowledged note (the answer is given only after fsync): it is skipped, not repaired
                        continue
        except FileNotFoundError:
            pass
        return out

    def list(self):
        return self._read()

    def save(self, mark, category, text, corrects=None):
        mark = clean_mark(mark)
        if category not in CATEGORIES:
            raise Refused(400, "bad category")
        if not isinstance(text, str) or len(text) > MAX_TEXT or any(ord(c) < 32 and c not in "\n\t" for c in text):
            raise Refused(400, "bad text")
        if corrects is not None and (not isinstance(corrects, str) or not ID_RE.match(corrects)):
            raise Refused(400, "bad correction reference")
        if self.run is not None and mark["run"] != self.run:
            raise Refused(409, "this mark is from another run than the one on air")
        games = self._games()
        if games is not None and mark["gid"] not in games:
            raise Refused(409, "this game is not in the public schedule")
        body = {"mark": mark, "category": category, "text": text, "corrects": corrects}
        fd = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)               # serialises overlapping saves, also across processes
            notes = self._read()
            for n in notes:
                if n["mark"]["id"] == mark["id"]:
                    if {k: n[k] for k in body} == body:
                        return {"result": "duplicate", "seq": n["seq"]}
                    raise Refused(409, "this mark id was already saved with other content; make a correction instead")
            if corrects is not None and not any(n["mark"]["id"] == corrects for n in notes):
                raise Refused(409, "the correction names a mark that was never saved")
            seq = (notes[-1]["seq"] + 1) if notes else 1
            line = json.dumps(dict(body, seq=seq, at=round(self.now(), 3)), sort_keys=True, ensure_ascii=False) + "\n"
            new = not os.path.exists(self.path)
            with open(self.path, "ab+") as f:
                f.seek(0, os.SEEK_END)
                if f.tell():
                    f.seek(-1, os.SEEK_END)
                    if f.read(1) != b"\n":                  # a torn last line from a crash: end it, so this note starts on its own line
                        f.write(b"\n")
                f.write(line.encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
            if new:
                _fsync_dir(self.dir)
            return {"result": "saved", "seq": seq}
        finally:
            os.close(fd)
