# Owner decision sheet: browser access for the review season

Draft for the technical director's review. It asks for nothing yet. No account exists, nothing is ordered, nothing is provisioned, and Jeph's viewing season is untouched. Prices are from the vendors' public pages on 2026-12-20 (all excluding VAT); items marked UNVERIFIED could only be confirmed with a provider account and must be checked at order time. The full design, with its tests, is `docs/BROWSER_ACCESS_DESIGN.md`.

## The plan to approve (one recommendation, one fallback)

**Recommended: a small private cloud server, reached by Jeph's Chromebook browser through a free sign-in layer, with two separate addresses (viewer, owner).**

- Server: Hetzner Cloud CX33 in Germany or Finland, billed hourly with a monthly cap: $9.99 per month (EUR 8.49). Plan size 4 vCPU / 8 GB / 80 GB disk is the expected spec, UNVERIFIED. 80 GB covers one review season, its checkpoint and a restore check with room (one season is 3.82 GB allocated; the monitor keeps a 6 GB free-space floor).
- Sign-in layer: Cloudflare Access free plan, $0, one allowed identity, emailed one-time code. No software on the Chromebook.
- Two addresses on one domain name: `viewer.` and `owner.`, separate origins and separate sign-in policies. The owner page additionally needs the owner token (a second secret, delivered to Jeph by a different channel from the sign-in email and rotatable at any time).
- Nothing is open to the internet except the sign-in page; the server accepts no inbound connections (the tunnel dials out).

**Fallback: a private network instead of public names** (Tailscale personal plan, $0, with the Android app on the Chromebook), same server. Costs the same; needs an app install and a VPN permission on the Chromebook.

**Alternative provider if Germany/Finland is not acceptable:** DigitalOcean 2 vCPU / 4 GB / 80 GB droplet, $24 per month. Hetzner's US regions are much dearer since 15 June 2026 (a 3 vCPU / 4 GB plan listed at $37.49; the CX plans are not listed there).

## What it costs

| | First payment | 7 days | 30 days |
|---|---|---|---|
| Server (Hetzner CX33) | billed after use, at the end of the month | about $2.30 | $9.99 |
| IPv4 address on the server | small monthly charge, UNVERIFIED | under $1 | under $1 |
| Domain name | about $10 to $15 for the first year, UNVERIFIED, paid up front to a registrar | included in first payment | included |
| Sign-in layer (Cloudflare Access free) | $0 | $0 | $0 |
| Independent backup copy of the final checkpoint, off the server | $0 if kept in Jeph's own cloud storage; or from $5 per month for a storage bucket (DigitalOcean Spaces starting price) | $0 to $5 | $0 to $5 |
| **Total** | **about $10 to $20 at the start** | **about $3 to $8** | **about $11 to $16** |

Pauses do not reduce the cost. A paused season on a running server costs the same per hour as a playing one. Stopping playback (the pause switch, the deadline) does not stop charges; **charges stop only when the server is deleted**, and an hourly cloud server that is merely powered off is still billed (confirm at order time). A full 48-hour nominal playback that stretches to a week of calendar time because of pauses still costs about $2.30 in server fees.

## Who does what if something goes wrong

- **Jeph, from the browser:** watch, pause, resume his own pause, save notes. Nothing else.
- **A tripped latch or a pause Jeph did not make:** the owner page says only "Operator review required" and has no button for it. The operator (the assistants, through the documented release step, or Jeph if he chooses to learn it) reviews and releases the latch; Jeph then resumes. This is deliberate: the owner can never clear a safety latch from the page.
- **Lost sign-in or lost token:** the operator changes the allowed identity or rotates the token; the old token stops working at once, with no restart.
- **Host lost or damaged:** restore the last verified checkpoint on a fresh host (the restore comes back paused and is checked 14 ways, including the saved notes), then operator review, then Jeph's resume.

## Automatic stop, teardown and evidence

- Automatic **pause**: the daemon already stops the broadcast at a set deadline and on any monitor trip. Not built: an automatic **teardown** that deletes the server to stop charges, because it needs a cloud API key on or near the server. Recommended instead: a calendar reminder at the deadline and a teardown checklist run by the operator, with a spending alert set on the provider account.
- Teardown order: take a verified checkpoint; copy the checkpoint, the logs and the evidence folder off the server to storage Jeph controls; confirm the copy restores in a throw-away check; then delete the server, any volume or snapshot, the tunnel and the sign-in application, and the domain's records; then look in the provider's console for any remaining resource or invoice line. Nothing is deleted before the evidence copy is confirmed.
- Jeph's viewing season and any 48-hour hosted rehearsal (T2) stay separate trees, with separate checkpoints and separate teardown.

## What Jeph is asked to decide (when the technical director clears this sheet)

1. Region: is a server in Germany or Finland acceptable, or does the season have to stay in the United States (about three to four times the server price)?
2. Who holds the cloud account and pays (a financial commitment; nothing has been opened)?
3. Whether a domain name may be bought, and from which registrar.
4. Where his own backup copy lives (his own cloud storage at no cost, or a paid bucket).
5. Which way the owner token reaches him (for example a shared item in his own password manager).

## Not decided and not done

No account, no domain, no purchase, no DNS change, no deployment, no T2, no permanent league generation. Everything above is a plan with measured sizes and unverified prices.
