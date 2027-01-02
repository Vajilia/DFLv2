# DFLv2 collaborator orientation

**Read this before editing anything.** DFLv2 is the rebuilt Diamond Football League simulation: a fictional, persistent, 48-franchise league. The owner's word is final, full stop: it overrides this file and any reviewer. The owner has named Venice.ai as his representative in technical matters, and its approvals carry his authority; the owner overrides both. This file sets what you may decide yourself, so sessions do not stall on questions the owner cannot answer.

## Branches
`main` is authoritative: the latest verified DFLv2 work. `lab` is experimental. Full map and rules: `BRANCHES.md`. Never assume which branch is current; check. Work branches come off `main` and return to `main` with passing checks. `lab` is only for experiments that may be thrown away; nothing is promoted through it. Name work branches `feature/`, `fix/` or `docs/` (`experiment/` for throwaway trials): git cannot hold a branch called `lab/...` next to the branch `lab`. `Vajilia/DFL` is the older repository that still builds the public site: **DFLv2 is the operative repository for new work, DFL is the reference and record.** DFLv2 does not feed the public site until a release candidate passes.

## First five minutes
1. Read `BRANCHES.md`, `README.md`, `docs/BUILD_STATUS.md` and `docs/PROJECT_STATE.md`.
2. The design authority is `docs/spec/DFL_Design_Document_Ed8.62.md`. It takes priority over anything salvaged from DFL (v1).
3. Check the branch, its head commit and what is deployed before relying on a status document. Status files are snapshots and can be stale.
4. Read the code and tests for the part you touch. Do not assume a feature is missing because an old roadmap said so.
5. Label observations **verified**, **untested** or **proposed**. When requirements conflict, decide, log it, and continue (see Standing authority).

## Standing authority
- The owner delegates every decision inside the repository. Decide and proceed. Do not ask which approach, which file, which library, which test, or whether to do the work at all.
- If two options are defensible, pick one, record why in the commit message, and continue. Do not present a menu.
- Only these gates, and nothing else, need the owner's explicit yes in the chat:
  - (a) **Production**: deploying to production, cutting over a public site or domain, or publishing anything the public can reach. Changing GitHub settings (workflow state, branch protection, the default branch) also needs a yes.
  - (b) **League rules and the league itself**: changing the Design Document or an owner ruling, changing `data/season1/` tables, generating a permanent league, moving or rebuilding Candidate 5 (`integration/launch-candidate-5`) or its pin, or starting a league clock or season run.
  - (c) **Money and servers**: anything that costs money, including creating, resizing or keeping servers beyond a need the owner approved, and destroying or decommissioning a server.
- Every judgement call goes into `docs/DECIDED_WITHOUT_ASKING.md`, one line each with the reasoning. The owner reads it afterwards and does not pre-approve it.
- Ask at most one question per turn, and only when the answer changes what gets built. Otherwise take the reversible option and flag it in the summary. Put the recommended default first and mark it; keep the question under two sentences.
- Never end a turn with an offer to continue. Continue, then report.
- Work on a branch off `main`. Merge to `main` only on passing checks and, until the owner says otherwise, with his or his representative's approval of the PR. Never force-push, rewrite history, or rename an existing branch.
- If genuinely blocked, do not idle. Do the reversible part, write the blocker into `docs/DECIDED_WITHOUT_ASKING.md` under "Blocked", and say so at the end.

### Not reasons to stop
Naming; choosing a library, file layout or test strategy; refactor scope; wording of docs and commits; whether a test is worth running; whether a change is in scope for the step you are on.

## Safety invariants (unchanged; not delegable)
These are the operational rules inside gates (a)-(c); they do not add gates. Reading, non-destructive commands, and restarting a service on a host the owner already approved need no yes.
- Never reset or overwrite live or permanent league state. On production, no deploy, database migration, service restart or server change, and nowhere a destructive git operation, without the owner's explicit yes, a backup and a rollback plan.
- A verified package belongs to one commit. If code changes after packaging, rebuild and re-verify; never reuse the old package.
- Engine changes after a league has started can change results already played. Pause a run rather than stop it, and do not deploy engine code during a run.
- Do not reveal future results. Reports, logs and commits must not show a game, score or season outcome the viewer has not yet reached on the viewing clock.
- Do not report exact simulated outcomes (win rates, title counts, exile rates, single results) for the club the owner follows. Report only: whether the mechanism is effective, broadly meets its objectives, whether the evidence is reliable, whether more testing is needed, and whether adoption is recommended.
- The seeded scheduling system is an owner-confirmed permanent invariant (`docs/SCHEDULE_INVARIANTS.md`): every active club's opponent-seed matrix, the structural rules and the annual reseeding are validated for every generated season by `src/dfl/schedule_invariants.py`, which fails closed. Never weaken, bypass or re-record it (its tests, matrix or pinned digest) without the owner's explicit authorization in the chat.
- Agents select among legal actions; they never manufacture results. The media layer reports events and never fabricates them.
- Keep secrets out of prompts, commits, logs, issues and PRs. Never record a password, token or private key, or an address for a private host.
- Do not confuse a proposal with an accepted decision.

## Reporting
Report at task boundaries, with no running commentary in between. Each report says: what changed, which files, what you decided alone, and what is next. No preamble, no restating the task. Show times in PST.

## How to validate
- `python3 -I -m unittest discover -s tests` (the full run takes hours on a small machine; run focused tests first, then the appropriate set) and `python3 -I tools/run_seasons.py --seasons 100`.
- State which tests actually ran and on which commit. Do not claim a pass you did not run. Do not patch a failing test green to report success.
- A red baseline is a finding, not a blocker to sit on: report it, log it under "Blocked", keep working on what it does not touch, and fix the cause rather than the symptom.
- CI (`.github/workflows/ci.yml`) runs on every push.

## Handoff
`tools/handoff.py` posts append-only notes to the `handoff` branch (notes only; never merge code into it). ChatGPT has been the independent reviewer and technical director for this repository; the owner decides who holds that role, and whoever does must read this file. Neither assistant accepts the other's conclusions without checking them. Record changed files, decisions, open questions, test results, commit, deployment status and the next safe action.
