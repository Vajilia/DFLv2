"""The public awards and accomplishments feed (`dfl-public-awards` v1): Tour Rings, Tiaras and hall entries as the league RECORDS them, from the public journal at a
horizon. Format: docs/PUBLIC_AWARDS_FORMAT.md.

Only what the league records exists here. It records no MVP, All-League team, rookie or coach award, or statistical title; those are never made up (see src/dflsite/honors.py).
A feed for a horizon is a pure function of the journal rows at or before it.
"""
import hashlib
import json

from . import journal as J

FORMAT = "dfl-public-awards"
VERSION = 1
NOT_RECORDED = ["season MVP", "All-League team", "rookie award", "coach award", "statistical title", "staff hall"]
ITEM_KEYS = {"n", "step", "year", "award", "club", "side", "scope", "pos", "recipients", "hall_kind", "player"}


class AwardsError(Exception):
    pass


def canonical(doc):
    return (json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def check_public(doc):
    for it in doc.get("items", []):
        bad = set(it) - ITEM_KEYS
        if bad:
            raise AwardsError(f"item has keys outside the allowlist: {sorted(bad)}")

    def walk(o, path):
        if isinstance(o, dict):
            for k, v in o.items():
                if J.HIDDEN_WORDS.search(str(k)):
                    raise AwardsError(f"{path}/{k}: key names hidden data")
                walk(v, path + "/" + str(k))
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]")
    walk(doc, "")
    return doc


def build(journal, horizon):
    rows = [r for r in journal.upto(horizon) if r["kind"] == "award"]
    by_season, by_player = {}, {}
    for r in rows:
        item = {"n": r["n"], "step": r["step"], **r["data"]}
        by_season.setdefault(r["season"], []).append(item)
        for rec in r["data"]["recipients"]:
            if rec.get("id") is not None:
                by_player.setdefault(rec["id"], []).append({k: v for k, v in item.items() if k != "recipients"} | {"player": rec})
    files = {}
    for season, items in sorted(by_season.items()):
        files[f"awards/S{season:03d}.json"] = canonical(check_public({"format": FORMAT, "format_version": VERSION, "kind": "season", "season": season, "horizon": horizon, "items": items}))
    for pid, items in sorted(by_player.items()):
        files[f"awards/players/{pid}.json"] = canonical(check_public({"format": FORMAT, "format_version": VERSION, "kind": "player", "id": pid, "horizon": horizon, "items": items}))
    files["awards/index.json"] = canonical({"format": FORMAT, "format_version": VERSION, "kind": "index", "horizon": horizon, "seasons": sorted(by_season),
                                            "counts": {s: len(v) for s, v in sorted(by_season.items())}, "not_recorded_by_the_league": NOT_RECORDED, "players": len(by_player)})
    digest = hashlib.sha256(b"".join(k.encode() + files[k] for k in sorted(files))).hexdigest()[:10]
    return files, {"horizon": horizon, "awards": len(rows), "files": len(files), "digest": digest}
