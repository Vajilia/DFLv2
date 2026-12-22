# Proposal for Jeph: a one-hour, hand-supervised DigitalOcean test (not approved; nothing done)

Plain-language, one page. Saying yes to this does not approve the 48-hour rehearsal (T2), a league, or anything touching your website. Game results are disposable (your decision), so this test is about whether a small rented server behaves well enough to watch football on, what it costs, and whether alerts reach you.

## What you would approve (all of these, in your own words)
| Item | Proposal |
|---|---|
| Account | Your existing DigitalOcean account. No new account, token, access key or payment method. |
| Where | A NEW project made for the test. Your website's server and project are not opened, changed or deleted. |
| Server | One Droplet: Basic, Ubuntu 24.04, 1 vCPU, 2 GiB, 50 GiB ($0.01786 an hour). Region: your choice (default: same as the website). Backups off. |
| Cost | About $0.02 for the hour (60-second minimum), plus tax; the optional uptime check below is free if your monthly free check is unused, otherwise about $1 a month prorated by the hour (a few tenths of a cent). Under $0.10 in total, not a cap. A card pre-authorisation or prepayment is unknown until you see the page. |
| Shutdown responsibility | You destroy the Droplet yourself by a deadline you name now: ____ (local time, no more than 2 hours after creation). Powering off does NOT stop the charge; only destroying does. If you miss it: about $0.43 a day, up to $12 for the month, and a new month starts the cap again. |
| Confirmation | You tell the chat "destroyed" and fill the cleanup check below. Until then the test is not finished. |

## What happens (about 45 minutes of your attention)
1. **Before** (5 min, read only): note your website still loads and how many Droplets the account lists (names, not details).
2. **Create** (10 min): you sign in yourself, create the project, then the Droplet. You read the confirmation page (plan and total) and click Create yourself. Choose a throwaway password or key that you never reuse and never paste into a chat. A cloud firewall allows only web traffic and the console path.
3. **Measure** (15 min): from the Droplet's web console you run one script, `tools/hosting_probe.py`, that ChatGPT reviews first. It uses invented files only (no league data, no network, no credentials), and removes only its own folder. It records: disk and RAM, small-write delay, copy speed, how long a large copy stalls a viewer, CPU steal (a shared server being slowed by neighbours) and memory behaviour. It prints a short result without names or addresses; you paste that into the chat.
4. **Alert test** (10 min): a DigitalOcean uptime check on the Droplet's test page, e-mailing you. You stop the test web server and tell us when your e-mail arrived and how long it took. This is the only check of the alert path to you.
5. **Cleanup** (5 min): destroy the Droplet; delete any uptime check, alert, firewall or key made for the test; delete the project; confirm the Droplets list shows only your website's server; confirm your website still loads. Later, note the charge shown on the billing page.

## What it can prove
- A Droplet of this size can be ordered on your account today at the shown price, and boots.
- Real-disk numbers on 1 vCPU: small-write delay, copy time for a public-tree-sized copy (59,290 files, about 134 MB) and the longest stall a viewer would see while it runs; the same for a store-sized tree (268,598 files, about 1.9 GB). The local figures came from RAM-backed disks and cannot answer this.
- Whether CPU steal or memory pressure shows up on this plan.
- That an alert e-mail reaches you, and how fast.
- The real charge, and that destroying the Droplet ends it and leaves the project empty.

## What it cannot prove
The real application, the builder, a season, a viewer experience, your Chromebook sign-in layer, a domain or tunnel (no DNS change is requested), any GitHub workflow, any backup or pull credential, spoiler checks on real data (none exist in this test), or unattended deadline enforcement (the shutdown is by you).

## Stop conditions
The 2 GiB plan is not orderable (no substitute without asking you); a price, prepayment or card request differs from the above; any page asks for something outside the list; anything touching your website's server or DNS; the Droplet is not destroyed by the deadline (then destroy it first and report after).

## Keeping your notes and diagnostics, separate and spoiler-free
- **Your observations** (what you saw, what felt wrong, timestamps) go in one note you own, outside any server: a Google Doc or a notes app. The assistants never need it unless you paste from it. Nothing about results goes on the server.
- **Diagnostics** are operational signals only: durations, memory, disk, release lag, health states, no scores, standings or team outcomes. For this test the probe's printed result is the whole bundle (a few KB). For the later rehearsal, a small bundle is exported by the owner page and a spoiler check refuses any file containing results.
- Neither is a backup of game results, which are disposable.

## Cleanup check (fill in after destroying)
```
Droplet destroyed: yes / no     Project deleted: yes / no     Uptime check, alert, firewall, key deleted: yes / no
Droplets list shows only the website server: yes / no     Website still loads: yes / no
Charge shown on billing page: ____ (or "not shown yet")     Anything surprising: ____
```
