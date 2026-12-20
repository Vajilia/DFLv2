#!/usr/bin/env python3
"""Stage a private demonstration folder for the 3D toy from a PUBLIC playback folder of a disposable league (read-only on the source).

  stage_demo.py --playback PUBLIC/playback --out DIR

Copies the viewer files and the playback files into DIR (viewer at the top, data under data/). Games of Sacramento are NOT staged (no Sacramento simulated outcome appears in the demonstration);
the Sacramento field style is shown with ONE synthetic demonstration game: a copy of another game whose home club is relabelled Sacramento (id DEMO/sac-field, flagged in its identity note).
Nothing here is ever written into a public folder."""
import argparse, csv, hashlib, json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))


def canonical(o): return (json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=True)).encode()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--playback", required=True); ap.add_argument("--out", required=True); a = ap.parse_args()
    if os.path.exists(a.out): sys.exit("%s exists" % a.out)
    os.makedirs(a.out)
    for n in ("index.html", "viewer3d.js", "viewer3d.css"): shutil.copy(os.path.join(HERE, n), a.out)
    shutil.copytree(os.path.join(HERE, "vendor"), os.path.join(a.out, "vendor"))
    data = os.path.join(a.out, "data"); os.makedirs(os.path.join(data, "games"))
    idx = json.load(open(os.path.join(a.playback, "index.json")))
    keep = [e for e in idx["games"] if "SAC" not in (e["home"], e["away"])]
    for e in keep: shutil.copy(os.path.join(a.playback, e["file"]), os.path.join(data, e["file"]))
    team = next(r for r in csv.DictReader(open(os.path.join(ROOT, "data", "season1", "TEAMS.csv"))) if r["abbr"] == "SAC")
    src = keep[0]; g = json.load(open(os.path.join(a.playback, src["file"])))
    g["gid"] = "DEMO/sac-field"; g["id"] = "demo-sac-field"
    g["teams"]["home"] = {"abbr": "SAC", "name": team["team_city"] + " " + team["team_name"], "colors": [team["primary_hex"], team["secondary_hex"], team["tertiary_hex"]]}
    g["demo_label"] = "Sacramento field demo \u2014 simulated matchup relabelled"
    g["identity_note"] = "DEMONSTRATION COPY: another game with its home club relabelled Sacramento to show the home field style. The score and plays are not a Sacramento result."
    body = canonical(g); name = "games/DEMO-sac-field.%s.json" % hashlib.sha256(body).hexdigest()[:10]
    open(os.path.join(data, name), "wb").write(body)
    entry = dict(src, away_score=None, home_score=None, gid=g["gid"], id=g["id"], file=name, home="SAC", bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
    idx["games"] = keep + [entry]
    open(os.path.join(data, "index.json"), "wb").write(canonical(idx))
    print(json.dumps({"staged_games": len(keep), "sacramento_games_left_out": len(idx["games"]) - 1 - len(keep) + 0, "demo": entry["gid"]}))


if __name__ == "__main__":
    main()
