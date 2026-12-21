# Owner decision sheet: browser access for the review season (DRAFT, revision 2)

Draft for the technical director's review. It asks Jeph for nothing yet. No account exists, nothing is ordered or provisioned, and Jeph's viewing season is untouched. The design and its tests are in `docs/BROWSER_ACCESS_DESIGN.md`.

Sources and how far to trust them: Hetzner's own price-adjustment page (list prices valid from 15 June 2026, in EUR, excluding VAT and excluding IPv4; the copy read here was a stored copy, undated), Hetzner's IPv4 price page, Hetzner's billing FAQ, and Cloudflare's plan pages. **Whether a given server type can be ordered today is not established**: a third-party tracker reported the "create" button disabled for every cost-optimized (CX and CAX) type on four dates between 2 September and 20 October 2026, and only an account's order page can answer it now. Nothing below is a quote.

## The plan to approve (one recommendation, one fallback)

**Recommended: a small private cloud server in Germany or Finland, reached from the Chromebook browser through Cloudflare Access (free plan, up to 50 users), with two separate addresses (viewer, owner).** The server carries no provider credential. The server's outbound tunnel is the only way in.

- Server: **CX33** (4 vCPU / 8 GB / 80 GB, EUR 8.49 per month or EUR 0.0136 per hour) if it can be ordered; otherwise **CPX32** (same 4 vCPU / 8 GB, regular performance, EUR 35.49 per month or EUR 0.0569 per hour). The United States regions list no CX type, and their CPX31 is EUR 62.49 per month. Plan size: one season is 3.8 GB allocated, so 80 GB suffices.
- Sign-in: Cloudflare Access free plan, one allowed identity, emailed one-time code. The owner page also needs the owner token, delivered by a different route and rotatable. These two checks are not independent factors against a compromised browser on the same Chromebook (design doc says so).
- Fallback: a private network (Tailscale personal plan, free) with an app install on the Chromebook; same server. Not re-priced here.
- A second provider (DigitalOcean) was named in revision 1 at $24 per month; that figure is not re-verified and is dropped from this sheet until it is.

## What it costs (EUR, excluding VAT; domain in USD as Cloudflare lists it)

Hetzner bills hourly, capped at the monthly price (the cap is reported by third parties; confirm on the order page). The IPv4 address is EUR 0.50 per month on top, and is billed separately from the server. Hetzner bills usage afterwards; whether a new account needs a card check or a prepayment first is not known.

| Cumulative | CX33 (if orderable) | CPX32 (otherwise) |
|---|---|---|
| 7 days: server | 168 h x 0.0136 = 2.28 | 168 h x 0.0569 = 9.56 |
| 7 days: IPv4 | about 0.12 | about 0.12 |
| **7 days total** | **about 2.40** | **about 9.68** |
| 30 days: server | capped at 8.49 | capped at 35.49 |
| 30 days: IPv4 | 0.50 | 0.50 |
| **30 days total** | **about 8.99** | **about 35.99** |

Add once, up front, to either column: **a domain name**, which Cloudflare Registrar sells at cost "starting at $7.85" for the cheapest names (the price of a .com is UNVERIFIED), paid by card when registered; set auto-renew off so the next-year charge is a decision, not a surprise. Taxes: VAT is excluded above and may be added; unknown for a United States customer.

Not in the table, because they depend on a choice below: a **backup**. Hetzner Backups cost 20 percent of the server price (EUR 1.70 per month on CX33, EUR 7.10 on CPX32), keep 7 daily slots, and **are deleted with the server**, and Hetzner snapshots stay in the same account, so neither protects against losing the account. An independent copy needs storage Jeph controls (his own cloud drive, no extra charge; a paid bucket would be extra and is not priced).

**Separate T2** (the 48-hour hosted rehearsal, not authorized): its own project and server; 48 h costs about EUR 0.65 (CX33) or EUR 2.73 (CPX32) plus a little IPv4. It does not share a host, tree or checkpoint with Jeph's season.

**Stopping playback is not stopping charges.** A paused season on a running server costs the same per hour. A powered-off server is still billed; only deleting the server (and its IPv4 and any volume or snapshot) ends the charge. Hetzner's billing alerts are email notices, "a convenience feature rather than a spending limit".

## Automatic teardown (corrected: a reminder is not a cost cap)

Status: a design, not built and not tested against a real provider. Nothing here may be called complete before a throw-away dry run on a real server (about one hour, cents).

- **A separate Hetzner project** holds only this season's resources. API tokens are scoped to one project, but a Read and Write token has no finer scope, so it can delete anything in that project; the project contains nothing else.
- **The token never lives on the playback host.** It lives in an independent scheduler outside the host and outside Hetzner (proposal: a scheduled workflow in a private GitHub repository holding the token as an encrypted secret). This needs Jeph's authorization (a financial control and a credential).
- **The scheduled job does, in order:** one hour before the deadline pull the evidence bundle off the host (the job holds the only SSH key, and the host authorizes that key for a read-only copy of the evidence folder), store it outside the host, check its checksums; at the deadline delete the server through the API; wait; list the project's servers, primary IPs, volumes, snapshots and firewalls and **fail loudly if anything remains** (orphan check; the failure is the notice); retry hourly.
- **If evidence export fails**, the first run does not delete. A backstop run 24 hours later deletes regardless, because the cost bound outranks the evidence, and records that the export failed. Jeph can move that bound.
- **Expiry failure handling:** the scheduler can itself fail (workflow disabled after inactivity, expired token). Mitigation: the job runs on a daily schedule from the day of creation, and the 7-day sheet total above is the exposure if it never fires; a billing alert at twice that sum is set as a second, weaker net.
- Credentials held by Jeph (the account login and the sign-in identity) stay with Jeph. No one is assumed to be on call.

## Recovery, and what it cannot do

Real authorized recovery path: **Jeph, signed in to his own provider console, can always delete the server** (stopping the charge) and read the dashboard. Everything else needs an operator who can run the documented tools; if no operator is available, the season simply stays stopped and the last backups are kept. Nothing resumes by itself.

Demonstrated this session on disposable midseason data (a labelled accelerated setup, real daemon, monitor and owner page, not Jeph's season): a recovery set was taken **while the daemon was running**, deep-verified, restored into a new directory, a new monitor and a restored daemon were started on it, and the restored broadcast stood **paused at the position the backup held** (80030.0, epoch unchanged), with the owner note saved before the backup present and its viewed position intact. Limits, precisely:
- **Notes saved after the last backup are lost** with a lost host (a note saved after the backup was absent after restore). The backup interval is the exposure.
- **Position:** a restored running clock stands paused at the end of its last lease or published coverage, never after the hours of loss. Proved by a new unit test; on real processes only the paused case was run.
- The season-end checkpoint tool takes only a stopped, complete season; the midseason backup uses the recovery-set tool, which has no one-command restore wrapper that adds the pause and runs the checks: the pause file and the new monitor were added by hand in this rehearsal. That wrapper is not yet built.
- A relaunch that would replace the monitor binding of a bound store is now refused unless an operator gives a reviewed reason; a recovery set does not carry the binding, so a restore starts unbound and binds on its first launch.
- The rehearsal wrote only one note (a second one was rejected by my own harness: a category name that does not exist). The note chain and duplicate retry were covered in the earlier terminal rehearsal.

## What Jeph is asked to decide (when the technical director clears this sheet)

1. Region: is Germany or Finland acceptable? (The United States has no CX and costs about 1.8 times CPX32.)
2. Who holds the cloud account and pays, and may a separate project and a token for it be created? (A financial commitment; nothing is opened.)
3. Whether a domain name may be bought, and whether the scheduler may hold the project token.
4. Where his own backup copy lives, and how often one is taken during a season (the exposure above).
5. Which route the owner token takes to him.

## Not decided and not done

No account, domain, purchase, DNS change, deployment, T2, merge or permanent generation. Prices above are published list prices, orderability is unverified, and the teardown design has not met a real provider.
