# Browser access design for the review season (design only)

Status: proposal for review. Nothing here is provisioned, purchased, deployed or configured. Prices were read from the vendors' pages on 2026-12-20 and must be re-checked before any decision; Hetzner and DigitalOcean both changed prices in 2026.

## Requirements (from the owner and the technical director)

- Jeph uses a Chromebook with a browser only: no terminal, no port forwarding, no always-on personal computer.
- The viewer (public folder) and the owner control (pause/resume, notes) are on distinct origins. Both backend listeners stay private (loopback or a private interface); only the access layer faces the internet.
- Favor browser sign-in with no client software.
- The owner page can pause, resume its own pause and save notes. It can never clear a latch. When an operator must act it says "Operator review required" and nothing more (implemented: `operator_review_required` / `operator_review_reason` in the owner status).
- 48 h is nominal playback time. Pauses, downtime and overruns add elapsed time. A paused season costs money every hour it exists.

## What must be hosted

One host runs: the broadcast daemon, the monitor (heartbeat guard), the owner control (loopback), and a static server for the public folder.

Measured size of one finished season (hardened real rehearsal, disposable data): 491,048 files, 492,638 inodes, 2.15 GB apparent but **3.82 GB allocated** (the allocated figure is the real disk cost, about 1.8 times the apparent bytes, because of 4 KiB blocks under many small files; a restored copy measured 3.73 GB allocated). By directory (files / allocated): public 226,325 / 1.69 GB (of which live play files 53,963 / 0.38 GB, replays 401 / 0.24 GB, playback games 400 / 0.24 GB, releases 2,419 / 0.04 GB) and store 264,714 / 1.87 GB (of which games 53,963 / 0.62 GB, feed 2,883 / 0.05 GB).

Sizing for the review season (live tree, one checkpoint, one restore-check copy, working space, OS, 6 GB free floor): 3.8 GB x 3 plus margin and floor is about 20 GB, so a 40 GB disk suffices but is not roomy; 80 GB is the comfortable choice. Ten seasons (planning only): about 38 GB live, so a checkpoint or restore copy of that size will not fit beside it on an 80 GB disk. A ten-season plan therefore needs about 160 GB of disk, or checkpoints kept off the host, and its inode count (about 4.9 million per copy) must be checked against the chosen filesystem. Public file counts per directory were reconciled on like-for-like data only for this season; the earlier virtual-season scan showed 227,437 public files, 1,112 more, and that difference is not explained, so ten-season projections carry that uncertainty. The monitor's disk floor stays at its owner-operation default (6 GB); the reduced thresholds used in disposable rehearsals are never carried over.

CPU/RAM: the daemon and monitor ran on 2 cores in rehearsal; 2 vCPU / 4 GB is the planning size.

## Option A (recommended for comparison): one small private VPS, public HTTPS names, identity-aware sign-in in front

```
Chromebook browser --HTTPS--> access layer (sign-in) --> tunnel --> VPS
   viewer.<domain>  -> static server on 127.0.0.1:A   (public folder only)
   owner.<domain>   -> owner control on 127.0.0.1:B   (separate origin, separate policy)
```

- Sign-in layer: Cloudflare Access in front of both names, using a Cloudflare Tunnel so the VPS exposes no inbound port at all. Free plan: $0 for under 50 users; paid $7 per user per month (Cloudflare product page). One-time email PIN needs no identity provider and no client; a Google login is the alternative. One allowed identity (Jeph) on the owner name; the viewer name may allow the same identity.
- Why two names: browsers isolate origins; a viewer script bug cannot reach the owner API, and the owner page's CSP and cookie scope stay separate. The owner API keeps its token in `X-Owner-Token` behind the sign-in (two independent factors: a signed-in identity and the token; the token is never stored in the public folder or logs).
- The VPS firewall allows no inbound connections; the tunnel client dials out. SSH is not exposed to the internet (operator access is by the cloud console or a separate operator-only path, never the owner's browser).
- A domain name is required (Access needs a hostname on a zone the account controls). A domain is a recurring cost of roughly $10 to $15 per year at typical registrars (not looked up; confirm).

Cost, VPS only (excluding VAT, from vendor pages read on 2026-12-20). **Revision 2 supersedes the CX33 line: orderability is not established (a third party reported all CX/CAX types not orderable through 20 October 2026), and CPX32 is the 4 vCPU / 8 GB type that lists at EUR 35.49 per month. See `docs/OWNER_DECISION_SHEET_ACCESS.md`.**

| Provider / plan | vCPU / RAM / disk | Price |
|---|---|---|
| Hetzner CX23 (Germany/Finland) | 2 / 4 GB / 40 GB | EUR 5.49 (USD 6.49) per month, IPv4 excluded; billed hourly, capped monthly |
| Hetzner CX33 (Germany/Finland) | 4 / 8 GB / larger disk | EUR 8.49 (USD 9.99) per month |
| Hetzner US regions | CPX21 3 / 4 GB / 80 GB | EUR 31.99 (USD 37.49) per month (US pricing is much higher than Germany since 15 June 2026) |
| DigitalOcean basic 2 vCPU / 4 GB / 80 GB | | USD 24 per month, 4,000 GiB transfer included |
| DigitalOcean block volume | | USD 10 per 100 GiB per month |
| DigitalOcean snapshots | | USD 0.06 per GiB per month; weekly backups 20% of droplet price |

Caveats: Hetzner's Germany prices exclude a primary IPv4 address (a small extra, not confirmed here); a German/Finnish region adds latency for a California viewer but the viewer plays a recorded schedule from the server clock and fetches small files, so a 150 ms round trip is acceptable, and this should be confirmed by a measured rehearsal before relying on it. Where data sits in the EU may matter to the owner; that is an owner decision.

Indicative monthly cost, review season: about USD 7 to 10 (Hetzner Germany, 40 GB disk; add a block volume or larger plan if 80 GB is wanted; a checkpoint snapshot is a few cents) or about USD 24 to 30 (DigitalOcean 80 GB droplet, snapshot about USD 0.23 per 3.8 GB checkpoint). Cloudflare Access $0. Domain about USD 1 per month amortized. Elapsed time matters: a 48 h nominal rehearsal that stretches to a week of calendar time because of pauses still costs under USD 3 on Hetzner hourly billing or under USD 6 on DigitalOcean, but a season left paused for months keeps costing the monthly price, so a stop-and-snapshot policy is below.

Persistence while paused: the server stays up (the daemon is paused through `store/PAUSE`; clock records and the public mirror stay consistent). Alternatively, take a verified season checkpoint (already implemented: `tools/season_checkpoint.py`), keep the snapshot off the host, and destroy the host to stop all compute charges. Compute stops only when the server is deleted, not when it is powered off (hourly VPS plans keep billing for powered-off servers; to be confirmed on the chosen provider before use).

Recovery: from a checkpoint with `season_checkpoint.py restore` on a fresh host, then operator latch review, then the owner's resume. The restore is verified paused. A latch is cleared only by an operator running `rehearsal_check.py release`; the owner page can never do it and says "Operator review required".

Teardown: delete the host, delete volumes and snapshots, delete the tunnel and the Access application, remove DNS records, then confirm in the provider's console that no resource or invoice line remains. The checkpoint copy Jeph wants to keep goes to storage he controls before deletion.

Who can recover a latch: only the operator (the assistants through the documented tools, or Jeph if he chooses to learn them). Jeph's Chromebook never needs a terminal for normal viewing, pausing, resuming his own pause and saving notes. A latch means "nothing runs until an operator reviews"; he is told that plainly and nothing else is asked of him.

Risks:
- Access one-time PIN emails depend on email delivery; the Cloudflare community forum listed a report of undelivered PIN emails in July 2026. A Google login avoids PIN email but depends on Google. Keep one more way in for the operator.
- A free plan has no support or uptime guarantee for Access.
- A compromised sign-in identity plus a leaked owner token could pause the season (not clear a latch, not alter results). The token rotates by `owner_control.py init`.
- Vendor prices and plans change; re-verify at decision time.

## Demonstrated locally (no provider, no account, no domain, no spend)

`tools/access_standin.py` is a loopback-only stand-in for the hosted sign-in layer, with three distinct origins that a browser resolves with no setup (`access.localhost`, `viewer.localhost`, `owner.localhost`, each on its own port). It sits in front of the REAL owner control and a static viewer. Tests: `tests/test_access_standin.py` (8, plain HTTP, injected clock) and `tests/test_access_browser.py` (4, real Chromium, real viewer window paired with the owner page).

What it shows, each as a test:

- **How Jeph signs in, with no terminal.** He opens the owner address, is sent to a sign-in page, types his email, receives a six-digit code (in the stand-in, a mailbox file where an email would go), types it, and lands on the owner page. Single use, ten minutes, three tries; any other address gets the same page and no code. The viewer address works the same way.
- **How he re-authenticates.** The app session is short (15 minutes in the test). When it ends, a page load goes to sign-in and an API call gets the same redirect, so the owner page can tell "signed out" from "unreachable". "Sign in again" opens a new tab that renews silently while the sign-in service's own session lasts (24 h in the test), asks for a new code after that, and closes itself.
- **Two secrets, shown separate.** Case matrix against the real control: sign-in plus token passes; sign-in without the token is refused by the control (401); the token without a sign-in is stopped at the gate (302) and a pause request with the right token and no sign-in changes nothing; a viewer session and a viewer assertion are refused by the owner gate (each cookie holds one audience). The gate has no code that names the token header and no response, cookie or mailbox line holds it. The signing key lives only in the sign-in service; the token only in the owner's token file. **What this does and does not show:** each secret is checked in a different place and neither unlocks the other, so stealing one (an email account, or a leaked token) is not enough. It does not make them independent against a compromised Chromebook browser, which holds both while the page is open. Call them two checks, not two independent factors against that case.
- **How the owner credential is delivered and rotated.** The operator creates it with `owner_control.py init` and replaces it with `owner_control.py rotate` (new random value, mode 0600, atomic, never printed). The control reads the file on every request, so the old token stops working at once, with no restart and without touching the sign-in. The new value reaches Jeph over a channel other than the sign-in email (for example a shared item in his own password manager); that channel is an owner decision, not built. He types or pastes it once per page load; the page keeps it in memory only.
- **How the mark bridge survives expiry.** With the sign-in expired mid-review, the owner page keeps its token, shows "Your sign-in has expired", and holds a mark pressed in the viewer ("Kept here, not yet saved"). After "Sign in again" it saves the mark once (the mark id makes a retry harmless) and the viewer shows "Saved." If the sign-in service's session had expired too, the viewer's own 15-second fallback shows the position code meanwhile, a new code is entered in the new tab, and the late "saved" still clears the fallback. A reload of the owner page while signed out loses the queue; the position code still in the viewer window recovers the mark (tested).
- Change to the served owner page for this: its API calls now send `credentials: 'same-origin'` (the sign-in layer's cookie for this origin only) with `redirect: 'manual'`; they were `omit`. Nothing is stored by the page.

Not shown, because it needs a real provider: the hosted layer's real cookie names and lifetimes, its email delivery, its audit log and its failure modes. Those are the risks listed above.

## Option B: private-network alternative (no public hostname)

- Install a private-network client on the host and on the Chromebook. Tailscale's personal plan is free for a few users and many devices; ChromeOS runs it as an Android app from the Play Store (Tailscale documentation). Browse to the private name of the host over the private network.
- No public attack surface at all, no domain needed, and sign-in is the identity provider the client uses.
- Costs: $0 for the network layer at personal scale; VPS prices as above.
- Weaknesses for this project: needs an Android-app install and a VPN-style permission prompt on the Chromebook (Tailscale notes that policies may prevent installing Android apps on some managed Chromebooks); the VPN must be connected while watching; browser origin separation needs two private names or two ports, and shared private names make cross-origin isolation weaker to configure; Jeph's requirement favored "no client". Sharing the viewer with anyone else later requires inviting them to the private network.

## Comparison

| | A: public HTTPS names behind Access + tunnel | B: private network |
|---|---|---|
| Client on the Chromebook | none | Android app + VPN permission |
| Public attack surface | sign-in page only; no inbound ports | none |
| Owner sign-in | browser, email PIN or Google, then the token | network identity, then the token |
| Distinct origins | two hostnames on one zone | two private names (needs more setup) |
| Extra cost | domain, about USD 10 to 15 per year | none |
| Recovery from a lost sign-in | operator edits the Access policy | operator re-issues the network login |
| Teardown | tunnel, DNS and Access app, plus host | network node, plus host |

Recommendation for the review: A, because it matches the "no client, browser sign-in" requirement, with B as the fallback if Jeph's Chromebook refuses cookies or the PIN emails fail. This is a design recommendation for ChatGPT's review; any real choice, spend or provisioning is an owner authorization and has not been requested.

## What is not decided

- Provider, region and plan (EU vs US placement; US prices are far higher on Hetzner).
- Whether the domain is bought, and which registrar.
- Who holds the cloud account and billing (a financial commitment: owner decision).
- Backup retention and where Jeph's own copy lives.
- Rehearsal T2 (48-hour hosted run) remains unauthorized and unprovisioned.

## Sources

- Cloudflare Access plans: cloudflare.com/products/access (free under 50 users; $7 per user per month).
- Cloudflare one-time PIN: Cloudflare Zero Trust guides; Cloudflare community Access forum (July 2026 report of undelivered PIN emails).
- Hetzner: docs.hetzner.com price adjustment (effective 15 June 2026); hetzner.com cloud pages.
- DigitalOcean: digitalocean.com/pricing/droplets, /pricing/volumes; docs.digitalocean.com Droplet pricing (verified 17 Nov 2026).
- Tailscale: tailscale.com/kb/1267/install-chromebook; tailscale.com/pricing.
