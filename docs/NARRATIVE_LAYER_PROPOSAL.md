# Narrative layer: proposal for owner approval

Status: **proposed. Nothing is implemented. No narrative behavior will be built until you approve the scope and criteria below** (or change them).

Why this needs your decision: it fixes the *narrative philosophy* of the DFL, which is yours to set. I recommend the narrowest version that is useful, because the largest risks are not technical: a narrative layer can contradict the league's results, leak hidden information, or quietly turn into a second source of canon.

## Decision 1: what kind of narrative (pick one)

| Option | What it is | Risk | My recommendation |
|---|---|---|---|
| **A. Factual recaps** | Template-built text from recorded results: game recaps, week and season summaries, standings stories, streaks and records, milestones (a player passing a career mark), transaction notes | Lowest. Every sentence traces to a recorded fact. Text can be repetitive | **Start here** |
| B. Facts plus in-universe color | A plus rule-driven human context already in the league: GM and CEO changes, fan sentiment, recalls (the governance log exists, nothing reads it yet) | Medium. Needs a rule for what color may say, so it never claims causes the engine did not produce | Add later, if A reads well |
| C. Open-ended story | Characters, rivalries and arcs invented beyond the records | Highest. Invents canon, can contradict results, would likely need a language model | Not recommended |

## Architecture (for option A, extendable to B)

* **Read-only consumer.** A separate exporter, like `export_stats.py`: reads the game archive and the public feed, writes immutable, content-named release files, publishes nothing before the feed's published event count. It never writes to the league and never feeds anything back into the simulation, so it cannot change a result or a future season.
* **Deterministic templates.** Text is assembled from a fixed library of phrase templates chosen by recorded facts and a deterministic variation key (game id), with no randomness, no clock and no language model. The same league state always produces the same text, and a fact change shows up as a diff.
* **Fact tags.** Every sentence is stored with the list of fact ids it came from (for example `box:S001/reg:w01:g01#scoring_plays[3]`). A checker can verify each claim against the record.
* **Public-only inputs.** It reads only the `dfl-public-stats` box scores and the public feed. Ratings, traits, memories, ballots and the draft order cannot be reached, so they cannot leak. The existing allowlist and hidden-word net run on the output.
* **Cadence.** Game recaps when the game's broadcast ends; week and season pieces when the week or season event commits; nothing about an event before it commits.
* **Failure mode.** If a fact needed for a sentence is unavailable (a withheld drive list, an unattributed player), the sentence is skipped, never filled in.

## Scope (option A, proposed)

1. Game recap: result sentence, how the game turned (lead changes and the period that decided it, from `scoring_by_period` and scoring plays), top performers by recorded numbers, one notable team stat, injuries only if the public feed already shows them.
2. Week summary: results, standings movement, streaks, close games, upsets defined by standings rank only.
3. Season and tournament summary: champion, final standings, leaders from the leaders files, records set (a single-game or season mark broken, found by comparing against the stats files).
4. Milestone notes: career totals crossing round thresholds (for example 1,000 rushing yards), from career stats.
5. Transaction notes only after transactions are exported (not yet).

Out of scope: predictions, opinion, quotes attributed to real or in-league people, anything about hidden attributes, rivalries or storylines not defined by a recorded rule, any text that affects play.

## Measurable acceptance criteria

| # | Criterion | How it is measured | Pass condition |
|---|---|---|---|
| N1 | Every sentence is traceable | Each sentence has fact tags that resolve in the stats release | 100% of sentences resolve |
| N2 | No false statements | An independent checker recomputes every number and every team and player name in a sentence from the box score | 0 mismatches over all games in a 100-game test corpus |
| N3 | No hidden information | The existing public allowlist, the hidden-word net, and the scramble test (change every hidden value in a league; output must be byte-identical) | 0 violations; output identical |
| N4 | No effect on the league | League state digest before and after exporting | Identical |
| N5 | Determinism | Export twice, and from two machines | Byte-identical release |
| N6 | Gating | Export at every event of a test season | No text mentions a result committed after the gate |
| N7 | Variety | Share of recap sentences that are exact repeats within one week of recaps | At most 15% (the threshold is a proposal; you may set it) |
| N8 | Length and readability | Recap word count | 60 to 180 words; no unfilled placeholders (0 found) |
| N9 | Graceful absence | Games with a withheld drive list or unattributed players | Recap still produced, 0 sentences invented to fill the gap |
| N10 | Your review | You read a sample of 20 recaps and mark each acceptable, or not | At least 18 of 20 acceptable (your standard, your call) |

N1 to N9 are mechanical and I can run them. N7 and N10 depend on your taste; the numbers are proposals.

## Effort and order

About 6 to 8 hours of active work for option A with N1 to N9 tests. It does not need the VM and does not touch the validated baseline. I would build it on its own branch after the stats work, and it does not block the Sacramento study or the viewer plan.

## What I need from you

1. Option A, B or C (my recommendation: A).
2. Whether the thresholds in N7, N8 and N10 are what you want.
3. The tone: neutral wire-service, or a house voice (which would be a franchise-identity and spectator-experience decision, so yours).
