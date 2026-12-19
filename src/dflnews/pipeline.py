"""Generate the narrative for a finished (or partly finished) journal, in the order the league's history happened, and append it to the narrative archive.

Per week: first the week's trades (the league's activities before Saturday, step 0pre), then for each segment A, B, C in turn:
  1. grow the slice to the horizon before the segment's games (physically: rows appended; nothing later exists in the file),
  2. one worker call per game of the segment (each is given that game's own row only),
  3. grow the slice to the segment's close; after the week's last segment, one segment call (the week in review, and predictions).
After a season's last week, one close call (the season's predictions revisited). Items are archived as returned, in this order, so publication follows history and a
published item is never touched again. The worker is a separate process that reads the slice file and nothing else.
"""
import json
import os
import subprocess
import sys

from dflsite import journal as J
from . import horizon as H
from .archive import Archive
from .feeder import Feeder
from .source import FileSource, MemSource

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Worker:
    def __init__(self, slice_path, config_path, workdir):
        code = f"import sys; sys.path.insert(0, {SRC!r}); from dflnews import worker; worker.main({slice_path!r}, {config_path!r})"
        self.p = subprocess.Popen([sys.executable, "-I", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=workdir)

    def call(self, msg):
        self.p.stdin.write(json.dumps(msg, sort_keys=True, separators=(",", ":")) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("the narrative worker exited")
        out = json.loads(line)
        if "error" in out:
            raise RuntimeError(out["error"])
        return out

    def close(self):
        try:
            self.p.stdin.write('{"op":"quit"}\n')
            self.p.stdin.flush()
        except OSError:
            pass
        self.p.wait(timeout=30)
        self.p.stdin.close()
        self.p.stdout.close()


def run(journal, archive_path, workdir, clubs, outlets, close_seasons=()):
    """`journal`: a loaded `Journal`, or a `FileSource` (a journal file read without loading it: memory does not grow with the seasons).
    `close_seasons`: seasons whose regular season is complete, for which the calls are revisited after their last week. Returns the number of items archived."""
    src = journal if hasattr(journal, "game_stubs") else MemSource(journal)
    os.makedirs(workdir, exist_ok=True)
    slice_path, cfg_path = os.path.join(workdir, "slice.db"), os.path.join(workdir, "config.json")
    with open(cfg_path, "w") as f:
        json.dump({"outlets": outlets, "clubs": clubs}, f, sort_keys=True)
    feeder = Feeder(slice_path)
    arc = Archive(archive_path)
    worker = Worker(slice_path, cfg_path, workdir)
    added = 0

    def memory(upto):
        return {o["id"]: arc.memory(o["id"], upto) for o in outlets}

    def archive(items):
        nonlocal added
        for it in items:
            arc.add(it, commit=False)
            added += 1
        arc.commit()                                                                # one disk sync per worker answer, not per item (measured: half of a 2-season rebuild)

    try:
        games = src.game_stubs()
        order = sorted({H.segment_key(r["step"]) for r in games})
        by_seg = {}
        for r in games:
            by_seg.setdefault(H.segment_key(r["step"]), []).append(r)
        trade_weeks = src.trade_weeks()
        seasons = sorted({k[0] for k in order} | {s for s, _ in trade_weeks})
        for season in seasons:
            weeks = sorted({k[1] for k in order if k[0] == season} | {w for s, w in trade_weeks if s == season})
            for week in weeks:
                if (season, week) in trade_weeks:                                  # the week's league activities, published before Saturday
                    pre = J.step_id(season, week, "0pre")
                    src.advance(feeder, pre)
                    worker.call({"op": "sync", "horizon": pre})
                    out = worker.call({"op": "pre", "season": season, "week": week, "memory": memory(pre)})
                    archive(out["items"])
                for key in [k for k in order if k[:2] == (season, week)]:
                    rows = sorted(by_seg[key], key=lambda r: (r["step"], r["data"]["gid"]))
                    hz = H.horizon_before(rows[0]["step"])
                    src.advance(feeder, hz)
                    worker.call({"op": "sync", "horizon": hz})
                    for r in rows:
                        out = worker.call({"op": "game", "own": src.full(r), "memory": memory(H.horizon_before(r["step"]))})
                        archive(out["items"])
                    close = H.segment_close(rows[0]["step"])
                    src.advance(feeder, close)
                    worker.call({"op": "sync", "horizon": close})
                    if key == [k for k in order if k[:2] == key[:2]][-1]:           # the week's last segment: its hard gate closes the week
                        out = worker.call({"op": "segment", "season": key[0], "week": key[1], "seg": key[2], "memory": memory(close)})
                        archive(out["items"])
            if season in close_seasons:
                rings = J.step_id(season, J.RING_STEP_WEEK, "7post")                 # the Ambassador Bowl's close: Tour rings become public
                src.advance(feeder, rings)
                worker.call({"op": "sync", "horizon": rings})
                out = worker.call({"op": "honors", "season": season, "step": rings, "memory": memory(rings)})
                archive(out["items"])
                end = J.step_id(season, 98, "7post")
                src.advance(feeder, end)
                worker.call({"op": "sync", "horizon": end})
                out = worker.call({"op": "close", "season": season, "step": end, "memory": memory(end)})
                archive(out["items"])
    finally:
        worker.close()
        arc.close()
    return added
