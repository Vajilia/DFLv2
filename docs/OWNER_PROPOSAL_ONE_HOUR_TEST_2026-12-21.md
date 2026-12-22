# Proposal for Jeph: a one-hour, hand-supervised DigitalOcean test (approved for the hardware test only; relayed by ChatGPT, handoff 031000Z)

Revision 4 (2026-12-22), after ChatGPT's third review. Owner approved this supervised hardware test only; it is operated by you at the console. No privileged override exists. Plain language. Saying yes to this does not approve the 48-hour rehearsal (T2), a league, an alert setup, or anything touching your website. Game results are disposable (your decision), so this test only asks whether a small rented server is fast enough to watch football on, what it costs, and whether the steps are workable from your Chromebook.

## What you would approve (all of these, in your own words)
| Item | Proposal |
|---|---|
| Account | Your existing DigitalOcean account. No new account, token, access key, payment method, domain or DNS change. |
| Where | A NEW project named `dfl-test-0001`. Exact identifiers: project `dfl-test-0001`, Droplet `dfl-test-0001-droplet`, firewall `dfl-test-0001-fw`. If your inventory already shows any of these names, use the next number (`0002`) for all three before creating anything. Your website's server and project are not opened, changed or deleted. |
| Server | One Droplet: Basic, Ubuntu 24.04, 1 vCPU, 2 GiB, 50 GiB ($0.01786 an hour), named `dfl-test-0001-droplet`. Region: your choice (default: the website's). Backups off. No uptime check and no alerts in this test. |
| Cost | About $0.02 for a 60-minute test (60-second minimum), plus tax; about $0.04 at the 2-hour hard limit. Not a cap. A card pre-authorisation or prepayment is unknown until you see the page. |
| Shutdown responsibility | You destroy the Droplet yourself by a deadline you name now: ____ (local time, no more than 2 hours after creation). Powering off does NOT stop the charge; only destroying does. If you miss it: about $0.43 a day, up to $12 for the month; a new month starts the cap again. A reminder cannot enforce a deadline; if enforcement while you are away is required, this test does not provide it. |
| Confirmation | You tell the chat "destroyed" and fill the cleanup check below. Until then the test is not finished. |

## Timeline and deadlines
Target: the whole test takes **60 minutes** from the moment the Droplet is created. **Cleanup begins by minute 45 whatever state the test is in** (finished, half-done or failed). **Hard manual deadline: the Droplet is destroyed within 2 hours of creation, even if everything failed.** You write the creation time and the deadline time on paper before you click Create.

## Rules that never change
- **Confirm the plan before creating anything.** Before the Droplet exists, you tell the chat "plan confirmed", having read the table above, the identifiers, the deadline and the stop conditions. Creating the project is harmless; creating the Droplet waits for that confirmation.
- **Never touch any pre-existing resource.** Only the three named things (project, Droplet, firewall) are created and deleted. Anything else in the account, including something unused, something with a similar name, or your website's server, firewall or project, is left exactly as it is. If cleanup seems to need anything else, stop and ask.
- Payment, sign-in and teardown stay with you. The assistants do not open a session on the server or in your account.

## Facts this plan rests on (DigitalOcean documentation, read 2026-12-22)
- The Droplet Console (the browser terminal) needs no password or key typed by you, but it connects over SSH, so **both** the cloud firewall and the server's own firewall must allow SSH on the port the server uses, and the server must be able to reach DigitalOcean's metadata address (169.254.169.254) outbound. It works only on DigitalOcean's own Ubuntu, Debian, CentOS or Fedora images with the Droplet agent installed. My understanding, not verified in this session and checked during the test, is that DigitalOcean's Ubuntu 24.04 image has the agent and no host firewall switched on, and that a new Droplet allows all outbound traffic.
- The documentation does not say whether the console works on a Droplet created with a password only, nor which user it logs in as. **This is verified during the test; if the console will not open, that is a stop condition.**
- The Recovery Console (the fallback) needs a password and does not fully support copy and paste, so it is not a workable route for this test.
- Chosen to resolve the password/key question: **a password**, because generating an SSH key on a Chromebook is not assumed. It is a long random throwaway (20 or more characters, from your password manager), used for nothing else, never typed into a chat. Because SSH must be open for the console, the server is reachable from the internet with that password for about an hour (never more than 2 hours); with no data on it and the strong password I judge the risk small, but it is a risk you accept.

## What happens (about 45 minutes of your attention)
1. **Inventory first** (5 min, read only). Write down, without details: the number and names of your projects, Droplets, firewalls, SSH keys, volumes, snapshots, reserved addresses, and whether your website loads. This list is what cleanup is compared against.
2. **Create** (10 min). You sign in yourself, create project `dfl-test-0001`, then the Droplet above. Create a cloud firewall named `dfl-test-0001-fw` that allows inbound TCP 22 only and attach it to that Droplet only. You read the confirmation page (plan and total) and click Create yourself.
3. **Get the probe onto the server without giving it repository access** (5 min). Open the Droplet Console. You arrive as the administrator, usually `root`; if the prompt already shows an ordinary user, stop and abort. The probe is one standard-library Python file in a public repository, pinned to one exact commit, so the server needs no login or token. Type these lines one at a time. The first creates a brand-new ordinary user (if it says the user already exists, abort). The second becomes that user in its own empty home folder. The third must print exactly `probe`; if it prints `root` or anything else, abort. The probe also refuses to run as `root`, and there is no override.
   ```
   adduser --disabled-password --gecos "" probe
   su - probe
   id -un
   curl -fsSL -o hosting_probe.py https://raw.githubusercontent.com/Vajilia/DFLv2/b4721824b86c57b0d68d69d11df49fa55fcbb845/tools/hosting_probe.py
   echo "72c90d816a5b5f9c6664b8f15218e8170dffaf9797c1a45c083c8c5b5b9c5e3a  hosting_probe.py" | sha256sum -c -
   ```
   The last line must print `hosting_probe.py: OK`. ChatGPT checks the digest of the same file independently, and I downloaded the same address here and got the same digest. If `curl` fails, or the check prints anything other than `OK`, **abort** (see below): there is no other way to get the file onto the server, and nothing is pasted by hand.
4. **Measure** (about 20 to 25 min). Still as user `probe`:
   ```
   echo "72c90d816a5b5f9c6664b8f15218e8170dffaf9797c1a45c083c8c5b5b9c5e3a  hosting_probe.py" | sha256sum -c - && python3 -I hosting_probe.py --dir "$HOME/probe_work" --out "$HOME/probe_result.json"
   ```
   (The digest check is repeated in the same line, so the file is run only if it still matches, and the program itself refuses to run as root. The work folder and result file are new names in the new user's own home; the probe refuses to start if either exists.)
   It uses invented files only (no league data, no network, no credentials), changes no system setting, works inside one new private folder and deletes only that folder, and writes one new result file (it refuses to overwrite anything). If it is still running at minute 40 after creation, press Ctrl-C (it cleans up); that is itself a finding, and cleanup begins by minute 45 regardless. It prints a short result without names or addresses; select it and paste it into the chat. If anything was skipped (for example the memory test), the output says `SKIPPED:` and why.
5. **Cleanup** (5 min; begins by minute 45). Destroy the Droplet; delete the firewall `dfl-test-0001-fw` and the project `dfl-test-0001`. Delete nothing else. Compare against your inventory: every count must be exactly what it was, and the website must still load. Later, note the charge on the billing page.

## What it can prove
- A Droplet of this size can be ordered on your account today at the shown price and boots; the Droplet Console works on it (or not).
- The exact standalone probe can be fetched and its digest verified from the Droplet Console without giving the server repository access.
- Real-disk numbers on 1 vCPU: small-write delay, sequential speed, time to create and copy a public-tree-sized set (59,290 files) and a store-sized set (268,598 files), and the allocated size of each, checked against measured figures. The local numbers came from RAM-backed disks.
- Whether CPU steal (a shared server slowed by neighbours) or memory pressure shows up on this plan, in a 60-second CPU test and a 600 MB memory touch.
- The real charge, and that destroying the Droplet ends it and leaves the account as it was.

## What it cannot prove
- Viewer pause. The "reader stall" figure is a synthetic reader touching one tiny file every 20 ms while a copy runs; it is not a measurement of what a viewer would see.
- Cached reads: sequential read speed may come partly from memory, so treat it as an upper bound.
- The real application, the builder, build time on 1 vCPU, a season, your sign-in layer, a domain or tunnel, any alert path to you, any backup or pull credential, spoiler checks on real data, 1 GiB suitability (results on 2 GiB cannot qualify 1 GiB), or unattended shutdown.

## Abort and cleanup on failure
If anything fails or surprises you at any step (the console will not open, the user already exists, the digest differs, a download fails, the probe refuses or errors, you are unsure what you are looking at, or the deadline arrives): stop typing commands, do not retry more than once, and do the cleanup. Nothing on the server needs saving. Cleanup is the same as step 5: destroy `dfl-test-0001-droplet`, delete firewall `dfl-test-0001-fw`, delete project `dfl-test-0001`, compare with the inventory, check the website loads, then tell the chat what stopped, in words, with no addresses, no account details, no screenshots and no logs. A failed test is still a useful result.

## Stop conditions
The 2 GiB plan is not orderable (no substitute without asking you); a price, prepayment or card request differs from the above; the console will not open; the digest does not match or the user is not `probe`; any page asks for something outside the list; anything touching your website's server, DNS or settings; minute 45 or the 2-hour deadline arrives (clean up first, report after).

## Keeping your notes and diagnostics, separate and spoiler-free
- **Your observations** (what you saw, what felt wrong, timestamps) go in one note you own, outside any server: a Google Doc or notes app. Nothing about results goes on a server.
- **Diagnostics** are operational signals only: durations, memory, disk, release lag, health states; no scores, standings or team outcomes. For this test the probe's printed result is the whole bundle (a few KB). For the later rehearsal a small bundle is exported by the owner page and a spoiler check refuses any file containing results.
- Neither is a backup of game results, which are disposable.

## Nothing public
Do not post account details, Droplet addresses, screenshots or logs anywhere public, including GitHub. The probe's printed result contains none and is the only thing to paste, into the private chat.

## Cleanup check (fill in after destroying)
```
Created and deleted (identifiers as in the table): Droplet yes/no, firewall yes/no, project yes/no
Counts now equal the inventory (projects, Droplets, firewalls, SSH keys, volumes, snapshots, reserved addresses): yes / no
Website still loads: yes / no      Digest matched: yes / no      Console opened: yes / no
Probe finished: yes / interrupted / not run      Skipped parts reported: ____
Charge shown on billing page: ____ (or "not shown yet")     Anything surprising: ____
```
