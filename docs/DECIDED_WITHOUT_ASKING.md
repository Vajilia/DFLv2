# Decided without asking

One line per judgement call, with the reasoning. The owner reads this afterwards and does not pre-approve it. Blockers go under "Blocked".

## Decided without asking
- 2026-12-30: `main` fast-forwarded to the verified head `a68f8c7` and a `lab` branch added, with `BRANCHES.md` as the map. Reason: `main` was a stale docs-only stub while the real work sat on unmerged branches, so no session could tell which branch was current. Plain push, nothing renamed or deleted.
- 2026-12-30: Ported the autonomy contract from `Vajilia/DFL` (PR 43) to DFLv2 as `AGENTS.md` and `.claude/settings.json`, adapted to DFLv2's gates (production and public cutover; league rules, permanent league and run start; money). Reason: DFLv2 had no contract and no tool-level deploy gate. It lands on a branch off `lab`; reaching `main` is the owner's call.
- 2026-12-30: The deploy scripts, sudo, pushes to `main` and `rm -rf` are "ask" at tool level; force-pushes are denied. Reason: this enforces the gates even when a session forgets the document.

## Blocked
None.
