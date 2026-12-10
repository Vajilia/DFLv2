# Long-term architecture: private multi-season generation, chronological narrative, controlled broadcast

Status: **design, partly prototyped on branches; nothing deployed.** Written for the owner's decisions of 2026-12-10 (`docs/OWNER_DECISIONS_2026-12-10.md`). Changes to the validated simulation or archive (the journal, draft recording) wait for baseline validation.

## Components and what each may touch

```
 simulation engine ──writes──▶ PRIVATE SIMULATION ARCHIVE (games, traces, records, journal)   never leaves the private side
                                        │ public journal (public facts only, in order)
                                        ▼
                         HORIZON SLICER ──▶ public slice (a file that physically holds only what is public up to a horizon)
                                        │
                                        ▼
                CHRONOLOGICAL NARRATIVE GENERATOR ──writes──▶ PRIVATE NARRATIVE ARCHIVE (items, outlet memory)
                                        │                                │
                                        ▼                                ▼
                 BROADCAST CONTROLLER (durable cursor; reads both archives, releases by broadcast step)
                                        │ release store (immutable, hash-named)
                                        ▼
                 PUBLICATION SERVICE ──▶ INDEPENDENT SPECTATOR WEBSITE (static files only; never sees private data)
                 REUSABLE ASSET LIBRARY (manifests, sprites, fields) feeds the website and the controller
```

* The **website** is static files from the release store plus the asset library. It has no path to either archive.
* The **simulation** need not run during broadcasts. The controller only reads archives.
* The **narrative generator** never imports the simulation. Its only input is a public slice. Its output never flows back.

## The public journal (new; a recording change, so after validation)

The runner appends, in the same transaction as each event, a **journal** row for every *public* fact: game finals and records, draft picks (once recorded), transactions, awards, governance developments, and the **identity** (`id, name, position`) of every player at her first public appearance. Rows hold no hidden attribute. Each row has an order number and a **publication step id** (below). Why it is needed: today the public feed is built from the live league ("the feed never moves backwards"), so once a league is 100 seasons ahead, what was public in season 12 week 3 cannot be reconstructed. Retired players are also removed from the ledger and their names are released for reuse (`World.purge`), so identity has to be captured while they are active.

Stage 1 (no baseline change, available now): a journal **adapter** reads the existing ledger event log and the archive of a generated league, so feeds and the narrative can be developed and tested on test leagues. Stage 2 (after validation): the runner writes the journal itself.

## Publication steps and the horizon rule

The broadcast timeline is a sequence of **publication steps**: weekly activities (in their established order), then the kickoff groups (Saturday afternoon Ambassador, Saturday night, Sunday morning, afternoon, evening, Monday night), with the offseason and honors segments around them. Game durations are variable and games overlap under soft gates, so the order in which concurrent games finish is **not known in advance**. A deterministic pre-generated narrative therefore may not depend on it. The rule:

* **Game-local item** (recap of game G, a milestone reached in G, a prediction before G): its information set is the public state at the **last hard gate before G's group**, plus G's own final record. Nothing from another game of the same hard-gate segment, even an earlier soft group, because that game may still be on the air when G ends.
* **Segment item** (standings, week summary, power ranking, opinion about the week): information set is the state **after the segment's hard gate closes** (every started game finished). Published then, not before.
* **Season and history items** (retrospectives, dynasties, award stories): information set is the state at their own step.
* Predictions use only the information set of their publication step and are stored with it; resolutions are written later, by a later item, never by editing the old one.

So the narrative for a step depends only on the schedule structure and recorded facts, never on how long anything takes on air. The controller, which does know presentation durations privately, never publishes them in advance.

## Enforcement, not instruction

1. **Physical slice.** The slicer copies into a fresh file only journal rows with `step <= horizon` (for segment items) or the game-local set above. The generator process opens only that file. A mistake in the generator cannot read later data because it is not in the file.
2. **Process boundary.** The generator runs as a separate process whose command line receives the slice path, never the archive path (and, on a real server, without filesystem access to the archive).
3. **Isolation test (required, automated).** Build a league with N seasons; generate coverage; then alter any event after a chosen horizon (change results, transactions, awards, later seasons, even delete them); regenerate; the earlier coverage must be **byte-identical**. Run at several horizons, including mid-segment.
4. **Immutability.** Narrative items are content-hashed and stored append-only; a published item is never rewritten. Corrections are new items that cite the old one.
5. **No back-channel.** The narrative archive is not readable by the simulation; the runner has no import of it; a test greps the dependency graph.

## Eleven outlets, one engine

One shared engine plus eleven persistent **editorial profiles** (data, not agents): eight divisional (loyal to their six clubs), two conference (loyal to 24), one league-wide (the institution's prestige, history, significance). A profile sets story-selection weights, emphasis, interpretive and predictive tendencies, tone words, and which clubs get warmth or skepticism. Loyalty changes **what is chosen and how it is framed, never a fact**. Items carry a type: `fact`, `analysis`, `opinion`, `prediction`, each visibly labeled. Facts carry fact tags that resolve in the journal. **Institutional memory** per outlet is a table of its own past items, predictions (with the step they were made and their later resolution) and standing opinions; the engine reads it when writing (for example, "we said in Week 4 that…").

## Controlled broadcast

Much of this exists for one year at a time: `src/dflsite/broadcast.py` and `season.py` keep a private store and a public tree, release finished data by a broadcast clock with a lease, pause, resume and crash repair, and extend a window when a game runs long (`docs/BROADCAST_PLAN.md`). The work is to extend it to many seasons, to the 20/25-minute pacing with soft and hard gates, and to the horizon rule above; not to replace it.

* **Durable cursor.** The controller's state (current step, per-game presentation offsets, pause flag, last released step) is one small file written atomically before each release. Releases are idempotent, so a crash and restart repeats nothing and skips nothing.
* **Pause and resume.** The broadcast clock freezes during a pause (as in `BROADCAST_PLAN.md`); resume continues from the same cursor.
* **Private durations.** Per-game presentation plans are deterministic functions of the recorded game; the controller computes them privately and publishes only the stream up to the cursor.
* **Gates.** The scheduler is a pure function over durations (soft gate: 21 minutes after the previous group started; hard gates wait for all started games and required activities). It is tested without a browser.

## Storage, performance, and what I will measure

The test league's spatial archive averages about 0.35 MB per game (with traces). A year has about 400 games, so 100 years could be tens of gigabytes before compression choices. Measurements planned, in order: archive size per game and per season with and without traces; generation time per season on both engines; journal and release-store growth; time to build and verify a release; narrative generation time and size per season; and how each scales to 100 seasons. Meaningful history (traces included) is kept unless you decide otherwise; any extra storage is a purchase I will ask you to authorize with a figure.

## What is built so far

Stats exporter (`dflsite.stats`) reading the archive; the isolation approach is designed here and prototyped in the narrative foundation (see `docs/NARRATIVE_ARCHITECTURE.md` when present). Nothing else is implemented.
