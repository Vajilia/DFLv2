# Milestones one and two: plan (planning only)

Status: plan for review. Nothing here is started, provisioned, deployed or generated. Keeps Candidate 5 untouched, no permanent league, no hosting, no spending, no T2, no merge. Direction: ChatGPT notes `103757Z` (milestone two) and `113825Z` (live integration), Jeph's own milestones.

## Milestone one: one complete private season on the site, owner review, fixes
Goal: Jeph watches one fresh season on the website and in the animated viewer without advance knowledge, reviews it, and the issues he finds are fixed. The season ends in a restorable checkpoint; continue-or-restart stays open.

What is already in place (all on the integrated pin 9a6f217 unless noted)
- The broadcast daemon, monitor and guard; one shared pausable clock; the owner-control prototype (loopback only; rehearsed against a running daemon).
- The Watch Now page with a single viewing position, saved position, leave-guard, opt-in 3D view with 2D fallback.
- Release-gap, rollover and full virtual-season checks repeated on the pin with 0 violations (reports are private, league-wide only).

What is still to do before Jeph's season can start
1. Owner access from Jeph's own devices. Not designed. Options (loopback only on the host plus a private tunnel, a private network, or running on Jeph's own computer per `RUN_ON_OWNER_COMPUTER.md`) have different costs and risks; this is a hosting and expenditure choice, so it goes to Jeph through ChatGPT, not decided here.
2. Season length. The broadcast is paced at 172,800 s (48 h) of real time. Jeph needs to be told that one season is two days of wall time, and whether he wants to pause often; the pause is already the owner's.
3. The review route: a private page or route where Jeph can leave notes by season, game and play (the play position is the viewer's existing position), stored privately, never public. Needs a short design review before it is built.
4. End-of-season checkpoint: after the season completes, a verified copy of the private store, the league database and the public tree, with a manifest of digests, plus a recorded restore procedure that has been executed once on an isolated copy. Builds on `BACKUP_RUNBOOK.md` and `PUBLIC_BACKUP.md`; the restore must be tested, not only written.
5. Viewer fixes already noted as open: second ticker fed with league facts, the 3D renderer being rebuilt on each game switch, whether the viewer auto-advances after a finished game (awaiting ChatGPT).
6. A fresh season: the permanent league is not generated until Jeph and ChatGPT authorize it; rehearsals continue on disposable seeds only.

Acceptance (proposed)
- The pin's integrated checks pass again on the final revision before the season starts.
- No spoiler reaches a viewer before its release time on any surface, and a held or behind viewer never sees a later result (the existing viewer tests plus the monitor's oracle).
- The checkpoint restores on an isolated copy to a byte-identical public tree and a broadcast that resumes at the recorded position.

## Milestone two: ten consecutive seasons on the website
Planning only. Constraints from the documents already in the repo: about 59,000 public files per season (about 590,000 for ten), so inode count, backup time and the public-folder size limit need measuring before ten seasons, not after.

Per season, record: build time and wall time per phase, public file count and bytes, publication delay (release time against file time), memory, restarts, held and tripped intervals, and the status page's own verdict.
Across turns, verify: transfers, retirements and identities remain consistent; awards and historical stats agree with the games; replays of earlier seasons still play with the current viewer; the saved position of a viewer from an earlier season is not offered in the wrong one (the run key already separates league and season).
Issue log: one file per season with game and play references; disruptive tests (faults, restarts, restore drills) run only on isolated copies, never on Jeph's viewing clock.
Backups: a verified checkpoint at each season end, with one restore drill per three seasons on an isolated copy.
Scaling work to learn from season one: the measurements above decide whether the per-season public-folder limit, the index sizes, the viewer's history pages and the build pipeline need work.

## Decisions that are not mine
- Hosting and access for Jeph's devices (cost): owner decision.
- Starting the permanent league and its seed: owner decision.
- Continue the first season's history or start fresh after review: owner decision, kept open by the checkpoint.
- Anything touching league rules or franchise identities: owner decision.
