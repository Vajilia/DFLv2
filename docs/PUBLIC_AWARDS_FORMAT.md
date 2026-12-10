# Public awards feed (`dfl-public-awards`, version 1)

Status: **implemented and tested on fixtures; not deployed.** Code: `src/dflsite/awards.py`, `journal.from_honors_docs`; tests: `tests/test_site_transactions.py` (class `Awards`).

Only what the league records: **Tour Rings** (public at the Ambassador Bowl's close, step week 97), **Tiaras** and **hall entries** and the **fan entrant** (public at the year's close, week 98). The league records no season MVP, All-League team, rookie or coach award, statistical title or staff hall; the index lists these under `not_recorded_by_the_league` and they are never made up. Hall values are internal analytics and are not published.

```
awards/index.json              horizon, seasons, counts, not_recorded_by_the_league
awards/S<season>.json          every award item of the season (recipients, including staff without ids)
awards/players/<id>.json       a player's accomplishments, newest last
```

Rows are built only from honors documents whose status is `recorded` (`src/dflsite/honors.py`, already public). Gated by the horizon; a feed for a horizon is the same bytes whatever comes later.
