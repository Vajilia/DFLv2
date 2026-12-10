"""The public transactions feed (`dfl-public-transactions` v1): signings, releases, waiver claims, trades, injured-reserve moves, promotions, cut-downs and
retirements, from the public journal at a publication horizon. Format: docs/PUBLIC_TRANSACTIONS_FORMAT.md.

Everything here is a pure function of the journal rows at or before the horizon, so a feed built from the full journal, from a slice of it, or from a journal whose later
rows were altered is the same bytes (tests/test_site_transactions.py). Names come from identity rows in the journal; a player without one has a null name.
"""
import hashlib
import json

from . import journal as J

FORMAT = "dfl-public-transactions"
VERSION = 1
ITEM_KEYS = {"n", "step", "year", "week", "type", "club", "from_club", "to_club", "slot", "cap_hit", "players", "gives"}
PLAYER_KEYS = {"id", "name", "pos"}


class TransactionsError(Exception):
    pass


def canonical(doc):
    return (json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def check_public(doc):
    def walk(o, path):
        if isinstance(o, dict):
            for k, v in o.items():
                if J.HIDDEN_WORDS.search(str(k)):
                    raise TransactionsError(f"{path}/{k}: key names hidden data")
                walk(v, path + "/" + str(k))
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]")
    walk(doc, "")
    for it in doc.get("items", []):
        bad = set(it) - ITEM_KEYS
        if bad:
            raise TransactionsError(f"item has keys outside the allowlist: {sorted(bad)}")
    return doc


def build(journal, horizon):
    """-> (files {relative path: bytes}, summary). The horizon is the last publication step whose rows may be shown."""
    rows = journal.upto(horizon)
    ident = {}
    for r in rows:
        if r["kind"] == "identity":
            ident.setdefault(r["data"]["id"], {"id": r["data"]["id"], "name": r["data"]["name"], "pos": r["data"]["pos"]})
    by_season, by_player = {}, {}
    for r in rows:
        if r["kind"] != "transaction":
            continue
        d = dict(r["data"])
        d.pop("event", None)
        item = {"n": r["n"], "step": r["step"], **d}
        if "players" in item:
            item["players"] = [ident.get(p, {"id": p, "name": None, "pos": None}) for p in item["players"]]
        if "gives" in item:
            item["gives"] = {side: [ident.get(p, {"id": p, "name": None, "pos": None}) for p in pl] for side, pl in item["gives"].items()}
        by_season.setdefault(r["season"], []).append(item)
        ids = set(d.get("players", []))
        for pl in d.get("gives", {}).values():
            ids.update(pl)
        for pid in ids:
            by_player.setdefault(pid, []).append(item)
    files = {}
    for season, items in sorted(by_season.items()):
        files[f"transactions/S{season:03d}.json"] = canonical(check_public({"format": FORMAT, "format_version": VERSION, "kind": "season", "season": season, "horizon": horizon, "items": items}))
    for pid, items in sorted(by_player.items()):
        files[f"transactions/players/{pid}.json"] = canonical(check_public({"format": FORMAT, "format_version": VERSION, "kind": "player", "player": ident.get(pid, {"id": pid, "name": None, "pos": None}), "horizon": horizon, "items": items}))
    index = {"format": FORMAT, "format_version": VERSION, "kind": "index", "horizon": horizon, "seasons": sorted(by_season), "counts": {s: len(v) for s, v in sorted(by_season.items())},
             "players": len(by_player)}
    files["transactions/index.json"] = canonical(index)
    digest = hashlib.sha256(b"".join(k.encode() + files[k] for k in sorted(files))).hexdigest()[:10]
    return files, {"horizon": horizon, "transactions": sum(len(v) for v in by_season.values()), "files": len(files), "digest": digest}
