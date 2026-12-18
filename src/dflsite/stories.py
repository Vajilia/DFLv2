"""Public stories: what the site may show of a narrative item, and the lists that find them (pure; no I/O).

The private narrative archive (src/dflnews) keeps, for every item, its claims, its journal step and its horizon. None of that is public. A public story is only what a reader sees:
an opaque id (the archive's content hash, which depends on nothing later than the story), the outlet, the kind, the season and week, a headline and the text.

Layout, all immutable once shown except the lists, which only ever grow:
  stories/items/<id>.json          one story
  stories/S001/W03.json            the shown stories of one season's week, in a fixed order
  stories/S001/index.json          the weeks of the season that have a shown story, with counts
  stories/index.json               the seasons that have a shown story, with counts
A list names only stories that are already shown; a week with no shown story has no file and no entry (no early file, count or link).
"""
import json

FORMAT = "dfl-public-story"
LIST_FORMAT = "dfl-public-stories"
VERSION = 1
FIELDS = ("format", "format_version", "id", "outlet", "kind", "season", "week", "headline", "text")
KINDS = ("recap", "weekly", "prediction", "resolution", "trade", "honors")


class StoryError(ValueError):
    pass


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def public_item(item):
    """item: a narrative archive item ({"id", "outlet", "kind", "season", "step", "body"...} flattened as `Archive.items()` returns it). -> the public story, or raises."""
    for k in ("id", "outlet", "kind", "season", "week", "headline", "text"):
        if item.get(k) in (None, ""):
            raise StoryError("story %s has no %s" % (item.get("id"), k))
    doc = {"format": FORMAT, "format_version": VERSION, "id": str(item["id"]), "outlet": str(item["outlet"]), "kind": str(item["kind"]), "season": int(item["season"]),
           "week": int(item["week"]), "headline": str(item["headline"]), "text": str(item["text"])}
    check_public(doc)
    return doc


def check_public(doc):
    if set(doc) != set(FIELDS):
        raise StoryError("a public story has exactly the fields %s (got %s)" % (", ".join(FIELDS), ", ".join(sorted(doc))))
    if doc["kind"] not in KINDS:
        raise StoryError("unknown story kind %r" % doc["kind"])
    if not str(doc["id"]).isalnum():
        raise StoryError("story id %r is not opaque alphanumeric" % doc["id"])


def entry(doc):
    return {"id": doc["id"], "outlet": doc["outlet"], "kind": doc["kind"], "headline": doc["headline"]}


def top_index(seasons):
    return canonical({"format": LIST_FORMAT, "format_version": VERSION, "kind": "index", "seasons": sorted(seasons, key=lambda e: e["season"])})


def lists(shown, carried=()):
    """shown: [public story] already shown this season (any order). `carried`: the top-index entries of the earlier seasons, which are not listed again.
    -> {relative path: bytes} of the week lists, the season indexes and the top index for exactly those stories."""
    by = {}
    for d in shown:
        by.setdefault(int(d["season"]), {}).setdefault(int(d["week"]), []).append(d)
    out, top = {}, [dict(e) for e in carried]
    for season in sorted(by):
        weeks = []
        for week in sorted(by[season]):
            items = sorted(by[season][week], key=lambda d: (d["outlet"], d["kind"], d["id"]))
            path = "stories/S%03d/W%02d.json" % (season, week)
            out[path] = canonical({"format": LIST_FORMAT, "format_version": VERSION, "kind": "week", "season": season, "week": week, "stories": [entry(d) for d in items]})
            weeks.append({"week": week, "file": "W%02d.json" % week, "count": len(items)})
        out["stories/S%03d/index.json" % season] = canonical({"format": LIST_FORMAT, "format_version": VERSION, "kind": "season", "season": season, "weeks": weeks})
        top.append({"season": season, "file": "S%03d/index.json" % season, "count": sum(w["count"] for w in weeks)})
    if top:
        out["stories/index.json"] = top_index(top)
    return out


class Lists:
    """The lists of the stories shown so far, built one story at a time: `add` returns the files that change, with their new bytes (only the touched week, its season index and the top index)."""
    def __init__(self, carried=()):
        self.carried = [dict(e) for e in carried]
        self.by = {}

    def add(self, entries):
        touched = {(int(e["season"]), int(e["week"])) for e in entries}
        for e in entries:
            self.by.setdefault(int(e["season"]), {}).setdefault(int(e["week"]), []).append(e)
        out = {}
        for season, week in sorted(touched):
            items = sorted(self.by[season][week], key=lambda d: (d["outlet"], d["kind"], d["id"]))
            out["stories/S%03d/W%02d.json" % (season, week)] = canonical({"format": LIST_FORMAT, "format_version": VERSION, "kind": "week", "season": season, "week": week,
                                                                          "stories": [entry(d) for d in items]})
        for season in sorted({s for s, _ in touched}):
            weeks = [{"week": w, "file": "W%02d.json" % w, "count": len(self.by[season][w])} for w in sorted(self.by[season])]
            out["stories/S%03d/index.json" % season] = canonical({"format": LIST_FORMAT, "format_version": VERSION, "kind": "season", "season": season, "weeks": weeks})
        out["stories/index.json"] = top_index(self.top())
        return out

    def top(self):
        mine = [{"season": s, "file": "S%03d/index.json" % s, "count": sum(len(v) for v in self.by[s].values())} for s in sorted(self.by)]
        return self.carried + mine
