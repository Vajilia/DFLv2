# Public stories (`dfl-public-story` and `dfl-public-stories`, version 1)

Status: **implemented and tested on fixtures and on disposable generated leagues (seeds 970304, 970305); not deployed; narrative philosophy and outlet voices are the owner's decisions and are not changed here.**

A public story is only what a reader sees. The private narrative archive (`src/dflnews`) keeps claims, journal steps and horizons for every item; none of that is public.

## Files (all under the public root; every file is immutable once shown except the lists, which only grow)

```
stories/items/<id>.json      one story
stories/S<season>/W<week>.json    the shown stories of a week, in a fixed order
stories/S<season>/index.json      the weeks of the season that have a shown story, with counts
stories/index.json                the seasons that have a shown story, with counts
```

## Story (`dfl-public-story`)

Exactly the fields `format`, `format_version`, `id`, `outlet`, `kind`, `season`, `week`, `headline`, `text`. `id` is opaque and alphanumeric (the archive's content hash, which depends on nothing later than the story). `kind` is one of `recap`, `weekly`, `prediction`, `resolution`, `trade`, `honors`. No claims, internal steps, horizons, release times or counts of unshown stories are published.

## Lists (`dfl-public-stories`)

Entries are `{id, outlet, kind, headline}`. A list names only stories that are already shown. A week or season with no shown story has no file and no entry: no early file, count or link.

## When a story is shown (the broadcast rule, `src/dflsite/season.py`)

A story is shown no earlier than all of the following: every game at or before its journal step is over on air; the public transactions surface covers its step; its own event's release is public; its scheduled release time (a lower bound from `src/dflnews/release.py`). A story whose condition cannot be evaluated (unknown games, unbuilt event, uncovered step) is held and leaves no trace. A season-ending story (resolutions, honors) exists only once that season's year close is inside the closed journal horizon.

## Tested properties

Closed-slice isolation (the narrative from the closed slice equals the full run below the closure and does not change when later games or transactions change); every committed story reproduces byte-identically at every later event; exactly-once publication across a season hand-over; nothing early under pauses, failed publication, restart and a builder that is behind (whole-season daemon check, public-tree rules).

Known limits: stories are regenerated from the closed slice at every event (cost grows with history; an incremental builder is not yet written); a story is not yet held until the public honors index (`broadcast/honors/index.json`) lists the honors document it follows (the honors stories are gated like the others, on games, transactions and event).
