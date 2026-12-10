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
* Not built: milestones, rivalry and dynasty stories, career retrospectives, governance coverage, cross-outlet disagreement and criticism, league-wide predictions, postseason and Ambassador Bowl stories (their journal steps are not defined yet).
* Draft coverage is impossible until the league records drafts.
* The outlets' editorial traits and names are untested taste; the 15 percent repetition ceiling and the 60-to-180-word range are measured, not targets, and the engine does not pad to reach them.
* Tested on a synthetic league and eleven real box scores. A run over a real multi-season league is the next test.
