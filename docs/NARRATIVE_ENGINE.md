# Narrative engine: what is built (2026-12-10)

Code: `src/dflnews/`. Tests: `tests/test_news.py` (32, about 3 minutes). Design: `docs/OWNER_DECISIONS_2026-12-10.md` (modified Option B, criteria N1 to N14) and `docs/LONG_TERM_ARCHITECTURE.md`. Nothing here is deployed, nothing touches the simulation, and no generative AI is used (a test scans the package for network or model imports).

## How it runs

The pipeline walks the public journal in the order history happened. For each game it grows one slice file up to the **horizon** (the last hard gate before the game's segment), starts a separate generator process that can read only that file, hands it the game's own final as an overlay, and appends what comes back to an append-only, content-hashed archive. A story about a whole week is written after the week's last hard gate closes. Published items are never rewritten. Memory is read back from an outlet's own earlier items (its open calls and how past calls came out), never from recaps of other games.

## Story types

| Kind | When | Content |
|---|---|---|
| `recap` | after a game | final, halftime, top touchdown scorer, yards, giveaways, records, all-time series (history desks), a call still open; one labeled reading when the desk has a side |
| `weekly` | after the week's last hard gate | the desk's own games, division leader, an occasional labeled opinion, a recall of last season's call (first story of a new season) |
| `prediction` | a division desk, once per club per season, after 3 to 6 games depending on the desk's boldness | above .500 or not; labeled speculation grounded in the record at that moment |
| `resolution` | at the year's close | how each call came out, in the desk's voice (it can be wrong and says so) |
| `trade` | in the week's pre-Saturday activities | who went where, from the transaction record only; no valuations |
| `honors` | Tour rings at the Ambassador Bowl's close, the Tiara at the year's close | who received them |

Every sentence is a claim tagged `fact` (with sources and the values it quotes, recomputed in tests from the journal under the horizon rule), `opinion` (with the facts it rests on) or `speculation` (only in predictions). No quotes, motives or events are invented. Silence is allowed: the league desk covers only one-score games, shutouts and unbeaten clubs; a desk with nothing of its own to report writes nothing. No padding: a recap is as long as its facts.

## The eleven outlets

Eight divisional desks (loyal to their six clubs), two conference desks (24 clubs each), one league desk (no clubs; history and significance). One shared engine; each has a persistent profile of `lens` (what it looks at first), `tone`, `homer` (how strongly it frames from its own clubs' side) and `boldness` (how early and how far its calls go). **Names and traits are placeholders for your review** (narrative philosophy is yours to set): names are "<Division> Division Report" and so on.

Sample (synthetic league, same game, four desks; the facts are identical, order and voice differ):

> **Midland:** St. Louis came away with a 34–10 win over Arizona. St. Louis led 21–0 at halftime. Arizona gave the ball away 2 times to 1. ... St. Louis improved to 1–2. Plenty to be proud of.
> **Southwest:** St. Louis came out on top of Arizona, 34–10! St. Louis led 21–0 at halftime. ... Arizona fell to 0–2. One bad day, nothing more.
> **Western Conference:** St. Louis beat Arizona 34–10. St. Louis out-gained Arizona 243 yards to 216. ... This was not acceptable.

## Known limits (honest list)

* The prose is templated and plain. It is correct, traceable and varied by profile, not literary. Repetition across many seasons has not been measured yet; that needs a longer run.
* Not built: milestones, rivalry and dynasty stories, career retrospectives, governance coverage, cross-outlet disagreement and criticism, league-wide predictions, postseason features beyond the round (series and seeding context, bracket paths, upsets, a champion's season story).
* Draft coverage is impossible until the league records drafts.
* The outlets' editorial traits and names are untested taste; the 15 percent repetition ceiling and the 60-to-180-word range are measured, not targets, and the engine does not pad to reach them.
* Tested on a synthetic league, eleven real box scores, and now a real disposable 3-season play-level league (`tools/build_narrative_journal.py`, `tools/run_narrative.py`): 18,137 journal rows (1,200 games, 11,705 transactions, 5,226 identities, 6 awards), 5,324 stories from 11 outlets in about 6 minutes on a shared core, 16 MB archive. The full isolation/determinism/traceability suite still runs on the synthetic league (about 2.5 minutes); the same classes also run on a real journal (`DFL_REAL_JOURNAL=<journal> python3 -I tests/test_news_real.py`, about 10 minutes for two seasons): isolation (far future, same hard-gate segment, Saturday night), traceability, memory across the season boundary, and determinism all pass on the real 2-season league. Running them on real data exposed two test-side assumptions, now fixed: the real schedule has no games in week 5 of season 2, and a surname such as Morales trips the hidden-word check (a substring match on names, which is only ever applied to field keys in the builders).

## Postseason (2026-12-12)

Game rows carry a `round` (`wild_card`, `divisional`, `conference`, `bowl`, `coronation`), read from the archive game id. Postseason recaps say which round it was and only what the round settled (advance and eliminated; Coronation champions; nothing for the Bowl, which settles nothing in the record). They omit regular-season records. Postseason weeks (23 to 27) get a weekly review listing each game with its round and result, with no standings and no calls. The Ambassador Bowl's two All-Star sides are not member clubs; they are known by their public-box-score names. Every round claim cites the game row (`{"t": "game", "path": "round"}`). `tests/test_news_postseason.py` runs this on the twelve real postseason box scores of a disposable league (`tests/fixtures/journal_postseason_v1`).

## Scaling defect found and fixed (2026-12-12)

A 10-season generation took 57 minutes (about 3 minutes per season at the start, 6 at the end) and profiling a 4-season run showed why: 97 percent of the time was the pipeline asking the archive for each outlet's memory before every segment, and `Archive.memory` decoded **every** item the outlet had ever published (recaps included) to find the few calls, resolutions and weekly seasons it needs. Cost therefore grew with the square of the history. `Archive.memory` now reads only predictions and resolutions in full and the distinct seasons of weekly stories, and the archive has an index on (outlet, kind, step) (an index only: no item is touched). **Output is byte-identical** (the narrative digest of the same 4-season real journal is `f3e86438...` before and after) and the 4-season run went from 430 s to 15 s; the synthetic suite from about 150 s to 30 s. At 100 seasons narrative generation is now roughly linear in the history.


## Real spatial league, 35 seasons (2026-12-16)

The narrative was run over the real disposable spatial benchmark league (35 closed seasons, 14,000 games): 63,164 stories from 11 outlets, 193 MB archive. Two defects surfaced only on real data and are fixed:

* **Recipients with no club.** Real leagues record some Tiara and Tour-ring recipients with no club. The honors desk sorted clubs and crashed on the missing one. The league desk now says how many recipients had no club on record; club desks never mention them. `tests/test_news_honors_noclub.py`.
* **Remaining superlinear cost.** `Archive.memory` decoded every call of an outlet again at every game. It now decodes each call once (items are append-only with non-decreasing steps, so any horizon is a prefix). Output is byte-identical (same digest at 20 and 35 seasons); 35 seasons went from 874 s to 197 s (both with the benchmark running alongside).

The isolation, memory, regeneration and repetition suite (`tests/test_news_long.py`) passes on a 10-season slice of this league.

## Real-league defects found on the 41-season run (2026-12-16)

1. **Honors in the journal were the latest year's, for every season.** `tools/build_narrative_journal.py` asked `honors.build_part` for each past season, but that module answers for the league's latest recorded year whatever season it is given. Every season of a real journal therefore carried the latest year's Tiara, Tour Ring and Hall of Fame recipients and entrants (season 1 announced a year-2041 induction). All earlier honors stories made from a real league were wrong, and the premature-disclosure and isolation checks could not see it because they test the generator, not the journal's construction. Fixed: `build_part(..., year=)` (the live broadcast leaves it out and behaves as before); the builder passes each season's own year; an old Tour Ring side is not guessed (only the latest Bowl's roster is held); recipients the league can no longer name stay blank. After the fix no award in a 41-season journal is in the wrong year (`tools/century_evaluate.py` now checks this on every journal it builds, and the check fails on the old journal). Test: `tests/test_honors_year.py`. A hall entry carries only the year's own entrants; the registers and member counts of the document are current-state values and are not used by the journal.
2. **Memory of the journal build grew about 108 MB per season** (4.5 GB at 41 seasons, 10.8 GB projected at 100, more than the 8 GB of this machine). The builder now streams (`build_to_file`: games decoded one at a time, rows written as merged); 0.5 GB at 41 seasons, identical rows, order, numbering and digest (checked at 5 seasons against the previous builder), and a little faster.
3. **Memory of the narrative run**: the generating process held the whole journal. `run_narrative.py` now reads the journal file through `dflnews.source.FileSource` (rows copied into the slice by SQL); the 41-season run gives an identical archive digest and the largest single process fell from 2.0 GB to 1.25 GB (the worker, which indexes the history it is allowed to see, grows with the seasons: about 3 GB projected at 100).
4. **Memory of the public statistics export** held every decoded game: 3.3 GB at 41 seasons. It now streams one game at a time: 0.36 GB, identical release hash.
