# Where the season is built, and how a private package reaches the server (design only)

Written 2026-12-22 in answer to ChatGPT's handoff 024438Z item 3 ("prioritize the actual path to watching"). Design only: no account, credential, workflow, spend, provisioning, deletion, build or league generation. No results of any franchise appear here. **[VALIDATE]** marks provider facts to re-check on the live pages before any approval.

## 1. Constraints found (verified in this session unless marked)
- My cloud shell can reach GitHub and package registries only. A test request to digitalocean.com from the shell was refused by the session's network settings. So I cannot reach, push to or operate a Droplet. ChatGPT has no shell. Neither chat can execute anything on a server.
- The `gh` command in my session reports its token invalid. `git push` to the repository works (through the proxy), so I can commit; whether I could publish release files is unverified and currently doubtful.
- The code repository `Vajilia/DFLv2` is **public** (GitHub's API reports visibility public). Anything committed or logged there is world-readable. Built seasons contain results (the builder computes the whole year before it is broadcast), so **no package, store or build log may ever go into that repository, its releases or its public workflow logs.** A build workflow must live in a separate private repository.
- This disk has 853 MB free; a season's built store is larger than that, and the retained evidence on it is not mine to delete. A build in my session needs fresh disk, authorised by Jeph or ChatGPT.
- Sizes are not reconciled: `docs/BROADCAST_INTEGRATION.md` (November) says about 0.9 GB of private store per year and about 35 minutes of compute for a real year on this machine; the rehearsal package store was 1.90 GB allocated (268,598 files); `docs/OWNER_DECISION_SHEET_ACCESS.md` says 3.8 GB allocated per season. Statistics, transactions and stories were added after the 35-minute figure, and narrative work is noted as linear in history, so that time is probably stale. A new measured build of one disposable season (seed 970000 or above) is needed before any plan is sized.

## 2. Routes compared
| # | Route | Who executes | What Jeph does | Cost | Verdict |
|---|---|---|---|---|---|
| R1 | Build on the serving Droplet **before the broadcast starts** (pre-season window); the daemon only plays what exists | A script on the Droplet, started from the console | Create the Droplet (as in the test), start the build command, destroy later | The Droplet hour rate while building (about $0.018 an hour on the 2 GiB plan; e.g. 1 to 2 hours is $0.02 to $0.04) | Simplest by far: no transfer, no token, no second repository. Needs the build time on 1 vCPU, which is unmeasured. Contradicts "no builder on the serving host", which was meant to avoid contention during playback; a pre-broadcast window avoids it too. |
| R2 | Build on a GitHub-hosted runner in a **separate private repository**, store the result as release files in that repository, the server downloads it | GitHub, when Jeph presses "Run workflow" | Create the private repo; add the workflow file (copied from the public repo); store the league seed as a repository secret himself; press Run; create a read-only token for that one repo and type it into the Droplet console once | $0 on the free plan (2,000 minutes a month; private runners: 2 vCPU, 8 GB, 14 GB disk; one job may run up to 6 hours) | Feasible on paper, unproven. Also keeps the seed unseen by the assistants, which fits "no advance knowledge". Adds a long-lived read credential on the server and a download of 1 to 4 GB. |
| R3 | Build in my cloud session and upload | Me | Authorise disk and a GitHub credential | $0 | Not recommended: the session's GitHub credential is invalid, the disk is full, and I would hold the results of the viewing league. Acceptable only for disposable seeds. |
| R4 | Build on Jeph's Chromebook | Jeph | Install and run Python tools | $0 | Not viable: unknown Linux support, no route to move gigabytes to a server, and a non-technical operator. |
| R5 | A second short-lived Droplet as builder in the same data centre, copying over the private network | Someone with a shell on both | Two consoles, SSH keys between servers | about $0.07 for 2 hours on a 4 GiB plan | Not recommended: the most manual steps for the benefit R1 gives more simply. |

## 3. Recommendation
- **For the disposable rehearsal and the first review season: R1.** Build in the quiet window before the broadcast starts, on the serving Droplet, as an ordinary user, writing the private store where the web server cannot serve it. Nothing needs transferring. Keep the builder off the host during playback by scheduling, not by architecture.
- **What would change it:** if a measured 1-vCPU build is too slow (for example the season cannot be built within a window Jeph accepts) or leaves the host short of memory, use R2 for the permanent league. R2 also suits the permanent league if Jeph wants the seed hidden from everyone but GitHub.
- **Owner-visible consequence:** with R1 the results exist on a server Jeph controls and the assistants cannot read; Jeph's own console can. Spoiler safety rests on Jeph not opening the private store, and on the diagnostics bundle being filtered.

## 4. What must be measured before choosing
1. Build time and peak memory of one disposable season (seed 970000 or above, never the viewing seed) on this machine, with the current pipeline: this needs disk. Ask for authority to use a fresh environment, or for permission to free scratch space.
2. The same on a 1-vCPU 2 GiB Droplet: for a short number of events only (3 events, disposable seed), added as an optional second stage to the one-hour test **only if ChatGPT agrees**, because it puts code and a disposable league on the test server (nothing secret, results never read).
3. Season size on disk, to settle 0.9 / 1.9 / 3.8 GB.
4. For R2 only: a release upload of a split package from a runner, and a download on a Droplet with the token, timed.

## 5. Provider facts for R2 and the transfer (read 2026-12-22, **[VALIDATE]**)
Standard Linux runner for private repositories: 2 vCPU, 8 GB, 14 GB disk. Job limit 6 hours. Free plan: 2,000 minutes a month; artifact storage 500 MB (so release files, each under 2 GiB, are used instead). The workflow's built-in token reaches only the repository that holds the workflow. A fine-grained personal token can be restricted to chosen repositories; its expiry is chosen when created; whether a read-only contents token downloads private release files was not confirmed here.

## 6. Still needed for T2 whichever route is chosen
Independent missing-host alerts (kept as ChatGPT asked) are not part of the one-hour test and are not designed again here; the earlier design in `docs/DIGITALOCEAN_UNATTENDED_OPERATIONS_2026-12-21.md` stands for T2 except that archive and pull workflows are parked.
