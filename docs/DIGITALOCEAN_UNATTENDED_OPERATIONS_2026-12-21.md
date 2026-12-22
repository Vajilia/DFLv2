# DigitalOcean hosting: unattended-operations design, sizing and cost (design only)

Status: design only, written 2026-12-21. Jeph chose to stay with DigitalOcean (the Hetzner evaluation is closed and its figures are historical). Nothing here is approved or done: no account change, credential, secret, workflow activation, spend, provisioning, resize, deletion, new run or league generation. Candidate 5 is untouched. No league results of any franchise appear in this note.

Provider facts below came from DigitalOcean and GitHub public documentation read on 2026-12-21 (some pages were "stored copies", so prices can lag). Items marked **[VALIDATE]** must be re-checked on the live pages before any approval. Prices are USD before tax.

## 1. Facts that shape the design
- Jeph already owns a DigitalOcean account and a Droplet that serves the current public website (Ubuntu 24.04, 1 vCPU, 2 GiB, 50 GiB, per `docs/WEBSITE_DEPLOYMENT_PLAN.md`). The rehearsal server must be a separate Droplet in a separate project, and nothing may touch the website Droplet.
- A powered-off Droplet is still billed; only destroying it ends billing. Billing is per second with a 60-second minimum.
- API tokens cannot be limited to one project or one Droplet (scopes are per endpoint; the docs read do not offer a per-resource limit **[VALIDATE]**). A token that can delete Droplets in the website's team can delete the website's Droplet. This is the main reason the recommendation below creates no delete token.
- No chat is an operator. Whatever must happen while both chats are closed has to be done by Jeph or by a scheduler Jeph owns.

## 2. Recommended single path (low maintenance, no delete power anywhere)
**Who runs the backup:** a scheduled workflow in a private GitHub repository owned by Jeph (his own account is the accountable runner). Every 15 minutes it pulls the newest cut from the rehearsal server, verifies it, assembles it off host on the runner, records a heartbeat, and stops. It never holds a DigitalOcean credential.

**Where the verified independent copy survives:** as release assets in the same private repository (each file under 2 GiB, GitHub states no total release size limit; the final generation of about 2 to 2.5 GB is split). The workflow stores them with its built-in repository token, so no extra secret or paid store is needed. Rule: keep the newest three verified generations; delete an older one only after a newer one is verified; the baseline (about 414 MB) is stored once. This copy is independent of DigitalOcean, which is the failure being guarded against; it is not independent of GitHub, so Jeph may also keep one hand-made copy on his own storage after the season (optional). Spaces ($5 a month) stays a fallback if GitHub storage proves unsuitable **[VALIDATE]**.

**How alerts work with both chats closed (all go to Jeph's e-mail):**
1. The workflow is made to fail on purpose when the newest verified point is older than a threshold or when the season deadline has passed; a failed scheduled run e-mails the repository's notification recipient **[VALIDATE who receives it]**.
2. A DigitalOcean Uptime check on a public health address of the rehearsal server (e-mail or Slack; the first check each month is free, extra checks are $1 a month; the website may already use the free one).
3. DigitalOcean Insights alerts on CPU and disk for the rehearsal Droplet (metric alerts are free; whether memory and disk alerts need the metrics agent **[VALIDATE]**).
4. A spend alert on the account budget (the documentation page for setting this up could not be read **[VALIDATE]**).
Thresholds (alert age, spend figure) are for ChatGPT to set before approval; none is chosen here.

**How shutdown works with both chats closed:** Jeph destroys the rehearsal Droplet in his own console, prompted by a calendar reminder set for the end of the 48-hour season plus a margin, and by the failing-workflow e-mail. The one-page checklist (section 6) says exactly what to click and what to confirm first (the latest "verified" point is newer than the last season event). If he forgets, the cost is about $0.43 a day on the recommended size, capped at the plan's monthly price ($12). That is why automatic deletion is not worth a delete token in the first rehearsal: it would save at most that, and it would add a credential that can reach the website.

**What needs Jeph (nothing now):** approve the rehearsal and its size; create the private repository and the pull credential himself (never typed into a chat); set the calendar reminder; log in to DigitalOcean once to create the separate project and Droplet after approval, and once to destroy it. He is not needed to log in until a provisioning approval exists.

**Open design gap (unproven):** the runner pulls from the server through the sign-in layer, which needs a non-interactive credential. Issuing, storing and rotating it is not tested. Fallback if it fails: the server pushes cuts to a Spaces bucket with a key limited to that bucket, but Spaces keys offer only Read or Read/Write/Delete per bucket, so a push key could also delete the copy; that weakens independence and needs bucket-level protections **[VALIDATE]**.

## 3. Smallest suitable Droplet (host requirement, from measurements)
Measured on the local rehearsal host (2 cores, 8 GB): daemon peak about 32 MB; monitor about 34 MB (grows by season); supervisor plus builder about 204 to 217 MB; exporter about 205 to 217 MB; a game-week event about 82 s of CPU. Worst case with builder and exporter overlapping is about 0.5 GB for the league processes. The operating system, web server and agent are not measured; allowing 0.3 to 0.4 GB is an estimate. The server has no swap in this design.

Disk: package store 1.90 GB allocated, public folder about 0.13 GB, a cut 65 to 125 MB, operating system an estimated 4 to 5 GB; about 8 GB for one season (final-generation growth in later seasons not measured).

**Rehearsal-only needs, not host requirements:** the 2.1 GB retained set, the assembly work area (about 3.4 GB), the 1+ GB trace log and the RAM-backed folders belong to the off-host runner or to the local rehearsal.

| Plan | vCPU / RAM / disk | $/hour | $/month | Verdict |
|---|---|---|---|---|
| Basic 1 GiB | 1 / 1 GiB / 25 GiB | 0.00893 | 6 | Disk fits; RAM headroom about zero in the worst case, no swap. Smallest by arithmetic, not suitable. |
| **Basic 2 GiB** | **1 / 2 GiB / 50 GiB** | **0.01786** | **12** | **Smallest I would call suitable: about 2x RAM headroom; disk for several seasons. Not yet measured on 1 vCPU or a real disk.** |
| Basic 2 GiB, 2 vCPU | 2 / 2 GiB / 60 GiB | 0.02679 | 18 | First upgrade. |
| Basic 4 GiB | 2 / 4 GiB / 80 GiB | 0.03571 | 24 | Second upgrade. |

Challenge to the "start smallest" instruction: the $6 plan saves $0.43 over 48 hours and risks an out-of-memory failure that would cost far more than that in wasted rehearsal; I recommend $12 as the starting size, and ChatGPT may overrule on evidence.

## 4. Estimated cost (pre-tax; recommended size unless stated)
| Item | 1 hour | 48 hours | One month (30-day review window) |
|---|---|---|---|
| Droplet $12 plan | $0.018 (60 s minimum applies) | $0.86 | $12.00 (capped at the plan price) |
| Same on $6 plan / $18 plan | $0.009 / $0.027 | $0.43 / $1.29 | $6 / $18 |
| Public IPv4 | $0.00 (introductory, may change) | $0.00 | $0.00 **[VALIDATE]** |
| Transfer (1,000 to 2,000 GiB included, inbound free, $0.01 per GiB over) | $0 | $0 | $0 |
| Uptime check (one free per month, else $1) | $0 to $1 | $0 to $1 | $0 to $1 |
| Insights alerts | $0 | $0 | $0 |
| Weekly or daily Droplet backups (20% or 30% of the plan) | not used | not used | $2.40 or $3.60 if added; not recommended (same account, not season-aware) |
| Final snapshot, optional ($0.06 per GB-month) | n/a | n/a | about $0.42 per month if billed on used size, about $3 if on disk size **[VALIDATE]** |
| GitHub private-repository workflow | $0 | $0 | $0 (2,000 free minutes; about 200 to 600 minutes for 48 hours at 15-minute runs, plus assemblies) |
| Spaces, only if used as fallback | n/a | up to $5 **[VALIDATE]** proration | $5 (includes 250 GiB, 1 TiB transfer) |
Expected cost of the 48-hour rehearsal: about $0.86 to $1.86 plus tax. Tax and any card pre-authorisation are unknown.

## 5. Upgrade option, incremental cost and triggers
Option A (CPU): $12 to $18 plan, +$0.00893 an hour, +$6 a month, +$0.43 per 48 hours. Option B (RAM and CPU): $12 to $24 plan, +$0.01785 an hour, +$12 a month, +$0.86 per 48 hours. Resizing needs a power-off and a pause of roughly one minute per GB of used disk (about 8 minutes at 8 GB), and DigitalOcean advises a snapshot first. A disk increase cannot be undone; CPU and RAM only can be done with the keep-storage-fixed option, which does not lower the price. Whether billing changes during the resize is not stated **[VALIDATE]**. Extra disk is better added as a volume than as a resize. Any resize is a paid action that needs Jeph's explicit approval.

Proposed measured triggers (proposals for ChatGPT to confirm before the rehearsal, none are acceptance criteria yet):
- Any out-of-memory kill, or available memory under 25% for more than a few minutes (measured league-process peak is about 14% of 2 GiB, excluding the operating system).
- Event build wall time not finishing before the next scheduled release (the builder uses about 96% of one CPU, so 1 vCPU contention is the likeliest limit).
- A cut or viewer pause on the real disk well beyond the 23.4 s tmpfs measurement (re-measure; the real figure is unknown).
- Disk use above about 70% of 50 GiB.
- A season hour in which the Insights CPU alert fires repeatedly.

## 6. Provider-specific assumptions needing fresh validation
Spend-alert setup and who is notified; token scope names and whether a token can be limited to one project; Insights alert types and the metrics agent; whether the Uptime free check is already used by the website; whether snapshots are billed on used or disk size; resize billing; public IPv4 pricing; per-team Droplet limits; the 60-second minimum and monthly cap; tax. GitHub: scheduled-workflow delays (documented as variable, with community reports of long delays on new repositories), the 5-minute minimum interval, who receives failure e-mails, runner CPU, memory and disk (about 2 vCPU, 7 GB, 14 GB assumed), the 2,000 free minutes, release-asset limits and terms for large private releases. Also unproven locally: the non-interactive pull credential, and every timing on a real disk-backed 1-vCPU server.

## 7. Not done
Hosting remains on hold for Jeph. The earlier one-hour test (Decision 2 of `docs/OWNER_DECISION_HOSTING_TEST.md`) and the 48-hour rehearsal (T2) each still need his explicit approval of provider, region, size, charge basis, shutdown responsibility and cleanup.

## 8. Addendum 2026-12-22: scope change and memory reconciliation
- Jeph says game results are disposable. For the rehearsal and the first review season, losing progress or restarting is acceptable. Exact game-state recovery, routine backup pauses and a full off-host archive workflow are NOT prerequisites for those runs; sections 2 and 6 about GitHub release storage are not pursued, and the open design gap on the pull credential is parked. Existing recovery tools and evidence stay intact. Kept as requirements: monitoring, cost control, shutdown responsibility (no delete token; manual destruction with a named deadline and confirmation), access isolation (separate project, website out of scope) and spoiler checks. Jeph's notes and diagnostic bundles are kept separately and without results (`docs/OWNER_PROPOSAL_ONE_HOUR_TEST_2026-12-21.md`).
- ChatGPT's direction: no builder runs on the serving host; the proposed thresholds are investigation signals only; diagnose before proposing upgrades.
- Reconciling "0.5 GB" with "about 14% of 2 GiB": 14% is the sum of the measured peaks of supervisor plus builder (204 to 217 MB), daemon (32 MB) and monitor (34 MB), about 0.28 GB, which is 13% of 2 GiB. 0.5 GB is that sum plus a second 205 to 217 MB exporter peak if it overlapped the builder, about 23% of 2 GiB. I wrote the 25% threshold next to the 14% figure, which understated how close the worst case is; the two figures describe different overlap assumptions, and whether builder and exporter overlap was not measured.
- With no builder and (now) no routine exporter on the serving host, the resident league processes are about 66 MB (daemon plus monitor) plus the web server, so the RAM argument for 2 GiB over 1 GiB weakens to operating-system headroom and unmeasured behaviour. The 2 GiB approval stands, but if the builder is off host, 1 GiB may be adequate; the probe measures memory behaviour on the real plan first. Open architecture question, not designed: how a built season reaches a host that does not build it (the built store was 1.90 GB for a season) and where the builder then runs.
