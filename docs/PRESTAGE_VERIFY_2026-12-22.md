# Pre-serve verification of a built season (tools/prestage_check.py)

Written 2026-12-22 for ChatGPT's direction (handoff 071744Z, item 1). Offline, read-only on the store, no network, no spend. No league results appear here.

## What it does
`capture` runs on the BUILD side after the build, before anything is staged. `verify` runs on the SERVING side before the daemon starts (and again after any copy or move). `deps` is the dependency check alone.

| Check | capture | verify |
|---|---|---|
| Repository: exact full commit, no tracked change | records it | must equal the manifest's commit, tree clean |
| `plan.json`, `builds.json` | hash recorded | same bytes (wrong plan, swapped store fail here and in the file list) |
| Every immutable store file (path, size, SHA-256) | listed in `MANIFEST.json.files.gz`, digest in the manifest | nothing missing, altered or extra; first names are printed |
| Symbolic links, special files, `.tmp-` debris | refused | refused |
| Existing store checks (`rehearsal_check.py preflight`: every event, window, release, pointer, game recording and honors file named in `builds.json` exists, never broadcast) | must pass | must pass |
| Story prerequisites (below) | must pass | must pass again |
| Runtime files | none may exist (never broadcast) | none before startup (`--phase prestart`); ignored while running |

The manifest must be written OUTSIDE the root (it would otherwise be part of what it describes). Capture refuses a store that fails any check, so a manifest only ever describes a verified store.

**Named mutable exceptions** (everything else under `store/` is immutable and hashed): runtime files `clock.json`, `clock_log.jsonl`, `PAUSE`, `daemon.lock`, `guard_binding.json`, `guard_binding_history.jsonl`, and the folder `owner_control/`; the staged `CANARY.txt` (allowed, never hashed); the builder's own `identity/` and `journal/` (hashed at capture; on the serving side absent or identical).

## Story prerequisites (`deps`)
The rule is the one the broadcast applies (`src/dflsite/season.py`, `_reveal_stories`), but checked against the COMMITTED store, never against a reveal schedule: a scheduled reveal is not evidence that anything was published or that a prerequisite exists. For every story in every event's record:
- its story file exists, parses as a public story, is in canonical form and names the same id, season and week as `builds.json`;
- its step is below the closure of its own event;
- every game with a recorded journal step is built and sits in a broadcast window; every built game has a recorded step (otherwise stories after it could never be shown);
- some committed transactions release covers its step; the release folder exists, its files match the digest in its name, its index names the committed horizon and its counts add up. **Late coverage** (first covered by a later event than the story's own) fails;
- the honors parts its step needs (`rings` after the Ambassador Bowl closes, the rest after the year close) are built and their files exist.

`deps --control` withholds each kind in memory (all transactions, all game windows, all honors parts) and requires the check to FAIL for it. A kind nothing in the store depends on is reported SKIP, never PASS.

## Evidence (all disposable data)
- `tests/test_prestage_check.py`: 27 tests with tiny fixtures: wrong plan, swapped store, missing, altered and extra files, links, debris, runtime files before and after start, canary and unnamed extras, builder state, wrong commit, dirty tree, tampered file list; and each prerequisite withheld (missing release, altered release, wrong horizon, no cover, late cover, missing/altered story file, story above its closure, game with no window, game with no step, honors part missing). Four mutations of the checker were each caught. OK on Python 3.13 and 3.12.
- Real data, read-only, on the retained 47-event store (seed 970301): 1,801 stories checked, 0 problems; the three controls each fail when their prerequisite is withheld (1,801 / 2,089 / 178 problems). 48 s.
- Hashing that store (266,005 immutable files, 2.1 GB allocated): 72 s on this machine with a cold cache, 111 MB resident. The time on a 1-vCPU Droplet is not measured.

## Limits
- It proves the store, plan and code are the captured ones and that the prerequisites exist and cover; it does not prove the game results are right (the archive checks do that: see `docs/PREBROADCAST_BUILD_PLAN_2026-12-22.md`) and it does not look at the public folder (`rehearsal_check.py watch` does).
- The manifest is only as trustworthy as the place it is kept: it should travel by a different path than the store (for example typed into the checklist digest, or kept in Jeph's own notes), or an attacker who can change the store can change the manifest too.
- Seasons after the first are checked per season folder; a story is only checked against its own season folder's events.
