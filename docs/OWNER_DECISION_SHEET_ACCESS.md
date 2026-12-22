> **Superseded provider (2026-12-21):** Jeph chose DigitalOcean and the Hetzner evaluation is closed. Euro figures, Hetzner type names and the region advice below are historical. The active material is `docs/DIGITALOCEAN_UNATTENDED_OPERATIONS_2026-12-21.md` and `docs/OWNER_CHECKLIST_AVAILABILITY_CHECK.md`. Nothing here is approved.

# Owner decision sheet: browser access for the review season (DRAFT, revision 3)

Draft for the technical director's review. It asks Jeph for nothing yet. No account exists, nothing is ordered or provisioned, and Jeph's viewing season is untouched. The design and its tests are in `docs/BROWSER_ACCESS_DESIGN.md`.

Sources and how far to trust them: Hetzner's own price-adjustment page (list prices valid from 15 June 2026, in EUR, excluding VAT and excluding IPv4; the copy read here was a stored copy, undated), Hetzner's IPv4 price page, Hetzner's billing FAQ, and Cloudflare's plan pages. **Whether a given server type can be ordered today is not established**: a third-party tracker reported the "create" button disabled for every cost-optimized (CX and CAX) type on four dates between 2 September and 20 October 2026, and only an account's order page can answer it now. Nothing below is a quote.

## The plan to approve (one recommendation, one fallback)

**Recommended: a small private cloud server in Germany or Finland, reached from the Chromebook browser through Cloudflare Access (free plan, up to 50 users), with two separate addresses (viewer, owner).** The server carries no provider credential. The server's outbound tunnel is the only way in.

- Server: **CX33** (4 vCPU / 8 GB / 80 GB, EUR 8.49 per month or EUR 0.0136 per hour) if it can be ordered; otherwise **CPX32** (same 4 vCPU / 8 GB, regular performance, EUR 35.49 per month or EUR 0.0569 per hour). The United States regions list no CX type, and their CPX31 is EUR 62.49 per month. Plan size: one season is 3.8 GB allocated, so 80 GB suffices.
- Sign-in: Cloudflare Access free plan, one allowed identity, emailed one-time code. The owner page also needs the owner token, delivered by a different route and rotatable. These two checks are not independent factors against a compromised browser on the same Chromebook (design doc says so).
- Fallback: a private network (Tailscale personal plan, free) with an app install on the Chromebook; same server. Not re-priced here.
- **Comparison only, not a recommendation:** DigitalOcean's Basic Droplet with 2 vCPU / 4 GiB / 80 GiB lists at $24.00 per month or $0.03571 per hour (USD), 4,000 GiB transfer and a public IPv4 included, per-second billing with a monthly cap, backups 20 percent weekly or 30 percent daily, snapshots $0.06 per GB per month (the page was fetched on 2026-12-20; it is a smaller server than the Hetzner pair, so the prices are not like for like). Nothing in this sheet depends on it.
- **No automatic change of server.** If CX33 cannot be ordered, the sheet does not assume CPX32: that is a larger spend, so it comes back to Jeph as its own decision with its own figures below.

## What it costs (EUR, excluding VAT; domain in USD as Cloudflare lists it)

Hetzner bills hourly and caps each calendar month at the monthly price (reported by third parties; confirm on the order page). **A season that crosses a month boundary is capped per month, not once**, so the upper bound for 30 days is the full hourly sum (720 h), not the monthly price. The IPv4 address is EUR 0.50 per month on top. Hetzner bills afterwards; whether a new account needs a card check or a prepayment first is not known.

| Item | CX33 (if orderable) | CPX32 (otherwise) |
|---|---|---|
| Rehearsal T2, 48 h (separate project, not authorized) | 2 x 24 x 0.0136 = 0.65 | 2.73 |
| Viewing, 7 days, server | 2.28 | 9.56 |
| Viewing, 30 days, inside one month (cap) | 8.49 | 35.49 |
| Viewing, 30 days, across a month boundary (worst case, 720 h) | 9.79 | 40.97 |
| IPv4, 30 days | 0.50 | 0.50 |
| Hetzner backup, if wanted (20 percent of the server, per month; deleted with the server) | 1.70 | 7.10 |
| Independent copy on Jeph's own storage | no charge if his own drive; a paid bucket is not priced | same |
| Scheduler holding the deletion token (a private GitHub workflow) | unverified whether free-plan minutes cover it; the sheet does not assume a price | same |
| Domain, once | from $7.85 (USD, cheapest names; a .com is UNVERIFIED); set auto-renew off | same |
| VAT or other tax | excluded; unknown for a United States customer | same |

**Cumulative reading, 30-day viewing only, worst case, no backup, T2 not run:** CX33 about 10.3 plus the domain; CPX32 about 41.5 plus the domain. **With T2 first and the optional Hetzner backup:** CX33 about 12.6, CPX32 about 51.3, plus the domain. Rehearsal and viewing are different projects and are charged separately; nothing here is a quote.

**Stopping playback is not stopping charges.** A paused season on a running server costs the same per hour. A powered-off server is still billed; only deleting the server (and its IPv4 and any volume or snapshot) ends the charge. Hetzner's billing alerts are email notices, "a convenience feature rather than a spending limit".

**What an extra day costs while nobody acts:** about EUR 0.34 per day on CX33 and EUR 1.38 on CPX32 (server plus IPv4), except that once a calendar month's cap is reached, further days in the same month add nothing and the next month starts the meter again.

## Teardown (corrected: no unconditional deletion)

An earlier revision let a backstop job delete the server 24 hours after a failed export "regardless". **That is withdrawn.** The only recoverable copy may not be deleted by a timer.

Rules, modelled locally (`tools/teardown_model.py`, 26 tests, with fake resources and an independent watchdog; mutations of the verified-final delete and of the approval check fail tests):
- Nothing is deleted unless a **verified final copy** exists: periodic export, then quiesce the daemon, pull a final delta, and verify the checksums against the quiesced host. **A copy counts only if it also passed deep verification**; bytes that match but failed (or never reported) deep verification are rejected, alerted, and leave the previous verified generation untouched. (A review found that the first version of this model let such a copy authorize deletion; it is fixed, with regression tests and mutation checks, and the defect is reproduced on the earlier commit.)
- **At the moment of deletion** the job reads the independent copy again and requires it to equal the verified final generation exactly; if it cannot be read, is missing or differs, it does not delete (it keeps the server, alerts, and pulls and verifies again).
- It deletes **only resources whose project, kind and id were all recorded when they were created** (a second review found the first version matched bare ids, so a look-alike with the same id but another kind or project would have been deleted; reproduced, fixed, tested); any other resource is reported and kept, and a plan with no recorded resources or project deletes nothing.
- **A first deletion also needs a durable write freeze still in place and the host's files equal to the verified final generation** (a second review found a host restart or a late owner note after verification would have been deleted with the server and absent from the copy; reproduced, fixed, tested). On a mismatch, or if the freeze or the manifest cannot be read, the source is kept, an alert is raised, and the job freezes, pulls and verifies again.
- A **retry after a confirmed partial teardown** (the listing shows at least one recorded resource gone) is a separate case: the host may be gone, so it needs only the independent copy and the recorded targets, not the host.
- **Owner playback does not start until a verified independent starting copy exists and is still readable**; playback running without one is an immediate alert, not one after an age limit.
- The job tracks the **age of the newest deep-verified off-host recovery point** (a copy that arrives but fails verification does not advance it); the independent watchdog alerts when that age passes a limit Jeph sets (12 hours in the model) or when no verified point exists at all.
- A failed export, failed verification or failed quiesce **keeps the server and raises an alert**; the cost keeps running at the daily figure above.
- An **emergency deletion** happens only if Jeph has approved it in advance, in words, with the four items he must see: **the deadline, the extra cost until then, the last verified recovery point, and what could be lost.** `approved_by_owner is True` is checked exactly. Without that, the answer is to keep paying and keep the server.
- Orphans (servers, primary IPs, volumes, snapshots, firewalls left after deletion) are failures that alert; a separate watchdog alerts on a stale heartbeat or a server past its deadline, so a failed scheduler does not stay silent.
- A real one-hour paid dry run of the whole chain is **not done and needs Jeph's approval** (cents, but a real account and token).

Read-only export route (`tools/export_readonly.py`, 6 route tests and 5 generation tests): the host listens on loopback only (a non-loopback bind is refused), serves a manifest and files with a bearer token that can read and nothing else, refuses credential-looking names, symbolic links and any path outside the chosen folders, and accepts no verb that writes. A sealed recovery set is served with `--set` (refused if unfinished); only then are the set's own dot-files (`store/files/feed/.export_inputs.json`, `.publish.lock`) served, because a set is incomplete without them: the first run of the new test found exactly that, and it is why the check is "exact manifest plus deep verification", not "the log files arrived".
The off-host job **never overwrites its only copy**: each pull stages a new generation (unchanged files are hard-linked, read-only), requires the staged tree to equal the manifest exactly (an omitted or a stale file fails), deep-verifies the set, and only then moves a `CURRENT` pointer atomically. Tested on a real set: interrupt after one changed file (the previous generation stays current and restores, a retry succeeds), omit a required file (four cases, each refused), a stale file in an old generation (not carried forward) and one planted in staging (rejected, kept as `.rejected`); mutations of the deep check and of the exact check fail tests. The client refuses any URL but `http` to a loopback address before sending the token (HTTPS is not supported: a remote client needs verified TLS and its own access-layer authentication). Limits: hard links share bytes, so silent disk corruption would touch every generation (a second independent copy remains necessary); no generation is ever deleted by this tool; a set is about 23,000 files and 0.5 GB in the test fixture, a full season about 3.8 GB, transfer times for that were not measured. **Proven only locally.** That the host needs no inbound port assumes the outbound tunnel carries this route behind its own Access policy and service token: a design, never tested with a provider.

## Recovery, and what it cannot do

Authorized path: **Jeph, signed in to his own console, can always delete the server** (stopping the charge). Everything else needs an operator who can run the documented tools; with no operator the season stays stopped and the last copies are kept. Nothing resumes by itself.

Demonstrated on disposable midseason data (accelerated labelled setup, real daemon, real monitor, real owner page; not Jeph's season; code at commit 361cfa9):
- A recovery set was taken **while the clock advanced**. The clock captured was 80000.0 with coverage to 80088.0. After a loss of the whole host at 80174.5, the restore (one guarded command, deep verify first, pause file before anything serves, a fresh credential, binding to a reviewed new guard) stood **paused at 80088.0**. **Maximum rollback in this run: 86.5 s of broadcast.**
- Notes: two distinct notes saved before the cut and a duplicate retry returned the same answer; a third note saved after the cut was on the source and **absent after restore** (the cutoff is the backup time; the backup interval is the exposure).
- An unguarded first launch and a launch under the old guard were both refused (exit 78). A restore without a written review reason was refused. The owner page reported that it could not resume (403) and that an operator review was required.
- The operator step, shown end to end: the restored guard held a latch (the earlier stop had not been accounted for), so resume was **refused** (exit 3, correct). After the operator released the latch with a written reason and accounted for the stop, resume worked and the clock ran from 80088.0. The owner page cannot clear a latch.
- Disclosed corrections: the first midseason attempt used an invalid note category and a wrong flag and was redone; the harness' first resume call used an option the command does not take.
- Unproven: the restore wrapper has been run on a small recovery set and this run only; a long accumulated season restore has not been timed beyond the earlier checkpoint rehearsals.

## What Jeph is asked to decide (when the technical director clears this sheet)

1. Region: is Germany or Finland acceptable? (The United States has no CX type and costs about 1.8 times CPX32.)
2. If CX33 cannot be ordered: is CPX32 (about four times the cost) acceptable, or should the plan wait?
3. Who holds the cloud account and pays, and may a separate project and a token for it be created? (A financial commitment; nothing is opened.)
4. Whether a domain name may be bought, and whether the scheduler may hold the project token.
5. Where his own backup copy lives, and how often one is taken (the exposure above).
6. Whether any emergency-deletion policy is acceptable, and with which deadline (default: none; the server is kept and the cost accrues).
7. Which route the owner token takes to him.

## Not decided and not done

No account, domain, purchase, DNS change, deployment, T2, real provider test, merge or permanent generation. Prices are published list prices, orderability is unverified, and the teardown chain has not met a real provider.
