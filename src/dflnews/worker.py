"""The generator process. It is started with the path of ONE slice file and nothing else about the league, talks over stdin/stdout (one JSON object per line), and never
receives the full journal, the archive of games, the ledger or the simulation. Operations:
  {"op": "sync", "horizon": step}                       read the rows appended to the slice since the last sync
  {"op": "game", "own": <game row>, "memory": {outlet id: memory}}      stories about one game (the slice plus that game's own row)
  {"op": "segment", "season", "week", "seg", "memory": {...}}           a segment summary, after its hard gate (and any calls made then)
  {"op": "close", "season", "step", "memory": {...}}                     the season's calls revisited
  {"op": "quit"}
Run as: python -I -c "import sys; sys.path.insert(0, SRC); from dflnews import worker; worker.main(SLICE, CONFIG)".
"""
import json
import sys

from . import engine as E
from . import reader as R


def main(slice_path, config_path, stdin=None, stdout=None):
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    with open(config_path) as f:
        cfg = json.load(f)
    outlets, clubs = cfg["outlets"], cfg["clubs"]
    reader = R.Reader(slice_path)

    def reply(o):
        stdout.write(json.dumps(o, sort_keys=True, separators=(",", ":")) + "\n")
        stdout.flush()

    for line in stdin:
        msg = json.loads(line)
        op = msg["op"]
        try:
            if op == "quit":
                break
            if op == "sync":
                reader.sync(msg["horizon"])
                reply({"ok": True, "rows": reader.rows_seen})
            elif op == "game":
                view = reader.with_game(msg["own"])
                gid = msg["own"]["data"]["gid"]
                items = []
                for o in outlets:
                    it = E.recap(view, o, gid, msg["memory"].get(o["id"], {}), clubs)
                    if it:
                        items.append(it)
                reply({"items": items})
            elif op == "segment":
                items = []
                for o in outlets:
                    items += E.weekly(reader, o, msg["season"], msg["week"], msg["seg"], msg["memory"].get(o["id"], {}), clubs)
                reply({"items": items})
            elif op == "close":
                items = []
                for o in outlets:
                    items += E.resolutions(reader, o, msg["season"], msg["step"], msg["memory"].get(o["id"], {}), clubs)
                reply({"items": items})
            else:
                reply({"error": f"unknown op {op!r}"})
        except Exception as e:           # a failing story must not corrupt the stream; the pipeline treats an error as a stop
            reply({"error": f"{type(e).__name__}: {e}"})
