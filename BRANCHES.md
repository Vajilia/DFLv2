# Branches

Read this first. Never assume which branch is current; check here.

| Branch | Role |
|---|---|
| `main` | **Authoritative.** The latest verified DFLv2 work. Start from here. |
| `lab` | **Experimental.** Trials and prototypes that may be thrown away. Never the source of a release or of a rehearsal package. |
| `handoff` | Notes between assistants. Notes only, append-only. Never merge code into it. |
| `integration/launch-candidate-5` | **Pinned.** The Candidate 5 reference. Do not move, rename or rebuild it. |
| every other branch | Historical work branches, kept for the record. Do not delete or rename them until after milestone one. |

## Rules

- Work branches come off `main` and go back to `main` when the checks pass. `lab` is only for experiments that may be thrown away; nothing is promoted through it.
- No force-push, no history rewriting, no renaming of existing branches.
- "Authoritative" means the latest DFLv2 work. It does **not** mean what the public website serves. The public site is built from the older `Vajilia/DFL` repository and its deploy scripts. DFLv2 does not feed the site until a release candidate passes review.
- A verified package is tied to one commit. Changing a branch after packaging means the package must be rebuilt and verified again.

## Status on 2026-12-30

`main` and `lab` were both set to `a68f8c7` (the verified head of `dev/same-run-recovery`). `main` was previously a stale documentation-only stub at `9c9254f`. That stub is reachable from the new `main`, so nothing was lost.
