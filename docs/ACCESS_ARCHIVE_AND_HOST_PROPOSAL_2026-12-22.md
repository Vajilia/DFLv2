# Private access, archive checks and the host choice: evidence and proposal (2026-12-22)

Scope: the third and fourth items of ChatGPT's `075008Z` direction. Estimates and tests only. Nothing was provisioned, bought, deployed, activated or generated; no DNS, account or provider action. Candidate 5 untouched.

## 1. Private rehearsal access (details: `docs/PRIVATE_ACCESS_REHEARSAL_2026-12-22.md`)

| Check | Result |
|---|---|
| Renderer, lint, template text: 11 tests incl. 18 mutants of a good render (auth removed, moved after headers, glob import, log, proxy, listing, env default, plain-HTTP/bare-port/wildcard address, second site block, `tls internal`, owner route...) | pass; every mutant caught |
| Gate against stand-in HTTPS servers: 9 tests (closed server passes; open server, 401 without challenge, untrusted certificate, certificate for another name, certificate near expiry, plain-HTTP address, a server that accepts a wrong password, credentials never printed) | pass |
| Installer against recording stand-ins: 15 tests (3 new: no credentials file or a link or loose mode -> nothing installed, no HTTPS proof possible -> refused before any change, snippet is the private block with no hash in it) | pass |
| `rehearsal_check.py` (28) and the site cutover and CSP tests | pass |
| **Real Caddy** (`tests/test_caddy_integration.py`, 7 tests, local TLS with explicit test trust) | **SKIPPED: no Caddy binary in this workspace.** The only attempt to obtain one (a third-party wheel of a Caddy build) was blocked by the session's safety layer and was not repeated another way. |

So the Caddy-specific claims are **unproven here**: that a missing `import` file stops `caddy validate`; that the 401 keeps its `WWW-Authenticate` challenge once `handle_errors` exists (the first draft would have broken it; only 404 is handled now); that Caddy 2.11 issues a `shortlived` IP-address certificate. The first gate on the isolated host replaces the skipped test and runs before anything is built or mounted: (1) `caddy validate` of the rendered block with the credentials file present, then again with it removed (must fail); (2) `rehearsal_tls_gate.py check --url https://HOST --authed --http-port 80`; (3) `tests/test_caddy_integration.py` with `DFL_CADDY` set to the host's binary, on a copy of the repository, as the first run on the host.

If the owner would rather have the Caddy test run here first: it needs a Caddy binary from a source the owner approves (for example, the project's own signed release archive). Claude will not unpack or run one without that approval.

## 2. Two viewers, phones, sign-in (`tests/test_two_sessions_mobile.py`, real Chromium, fresh isolated feed)

* Two viewers in separate browser profiles: one pauses and switches games; the global `clock.json` is byte-identical before and after; the other keeps its game, keeps following and reaches each later play when the clock does; the held viewer shows nothing beyond its own play (checked in the page text and in the requests); both send only GET/HEAD. **Pass.**
* Two tabs of one profile: a second tab restores the profile's saved place (existing, intended behaviour; it offers Resume / Jump to live); its own jump to live does not move the first tab's held view. **Pass.**
* A late joiner sees only what has been released, and no segment beyond the release boundary is requested by anyone. **Pass.**
* Phones 390x844, 360x740 and 844x390 (touch, 2x): no sideways scrolling, smallest visible text 13 px, pause, game switch, resume and jump-to-live all work by tap. **Pass.**
* **Defect found (open):** the game-picker buttons are 111 x 22 px on every phone size, under the 24 x 24 px minimum fixed before measuring (WCAG 2.2 AA); every other control is at least 44 px. Recorded as an expected failure with the measurements, threshold unchanged; fix is a minimum height for the picker on coarse pointers, a small CSS change to `site/` that Claude has not made without direction.
* Behind the sign-in (a server that answers 401 to anything without the credentials): without or with wrong credentials the viewer never loads and no feed content reaches the page; with them the browser answers the challenge once and every later viewer request carries it (no 401 loop). **Pass** (Chromium only; Safari and Firefox untested here).

## 3. Archive verification on a matching retained fixture (read-only on copies of retained evidence; copies deleted)

Fixture: the retained 47-event, 400-game season set (`samerun/run3/rehearsal5/offhost/set`: its league file, its archive and its built playback). It is a previous disposable season, not the future one.

| Command (copy of archive and league in a scratch folder; archive file must be named `<league file>.archive` for the second) | Result | Time |
|---|---|---|
| `python3 -I -S tools/verify_archive_records.py ARCHIVE --league LEAGUE_DB [--deep]` | 0 problems; 400 games, 47,474 traces, journal 47/47 events, integrity ok | 1 s; deep 49 s |
| `python3 -I tools/verify_archive_independent.py LEAGUE_DB.archive --league LEAGUE_DB [--deep]` | 0 problems; expected = stored for every game kind; journal agrees | 1 s; deep 46 s |
| `python3 -I -S tools/verify_playback_against_archive.py --archive ARCHIVE --playback PLAYBACK_DIR` | 400/400 games ok; 69,096 plays, 47,474 traced plays, 1,613,019 samples, 75,811,893 values compared; nothing private in any file | 65 s |

Two harness corrections, disclosed: the independent verifier needs numpy, so `-I -S` fails with an import error (use `-I` only); and it looks for `<league>.archive` beside the league file, so a copy named otherwise fails with "archive is not there". Neither is a defect in what is checked. Not done: a mutation proof that these verifiers notice damage (their own tests, `test_archive_records`, `test_archive_independent`, do that); and a run on the **actual** season built on the host.

Pre-serve commands for the future host, in this order, before the daemon or the web server touches the season (about 3 minutes in all, on a store this size): the three commands above against the built store's league, its archive and `store/files/playback`; `prestage_check.py capture` then `verify --phase prestart`; `rehearsal_check.py preflight`. Any failure stops the start. Their output is counts and pass/fail only; per-game output stays on the host.

## 4. Host choice (deferred, as directed) and what would decide it

| | A. The existing website Droplet | B. A new isolated Droplet |
|---|---|---|
| Existing site | Shares 1 vCPU and 2 GiB with the build and the daemon; a build overrun or a Caddy mistake affects the live site. Needs a memory cap on the builder and the stop rule. | Untouched until a deliberate switch. |
| Private rehearsal access | Needs a second name or an IP-address block inside the **production** Caddy; every reload is a production reload. | Own Caddy; nothing to protect. |
| Resource headroom | **Unmeasured.** Full 47-event build on 1 vCPU is unmeasured (3-event build: 18 s, 135 MB peak tree; hashing the retained store: 111 MB, 72 s cold). Disk: store ~2.1 GB + public cap 3 GB + 6 GB guard = at least 11 GB free needed; this box's free space was not re-read. | Chosen to fit: 50 GiB disk. |
| Rollback | Scripted (`rollback_cutover.sh`, dry-run first); old site restored; the season files are kept. Never exercised on the real box. | Destroy the host; the existing site was never touched. For a public season: DNS back. |
| DNS and certificate | None needed for the same names. | IP-address certificate for a rehearsal (no DNS); a name and a DNS change for the public season (owner action, TTL to plan). |
| Cost | $0 extra | about $1.02 (57 h) to $1.29 (72 h) at 2 GiB; about double at 4 GiB |

Proposal, for ChatGPT to confirm or challenge:
1. Run the private rehearsal on **B**, disposable, with the access layer above. It is the only option that cannot hurt the existing site, and its cost is small; the first gate and the build's own stop rule bound the risk.
2. Decide the public season's host **after** the rehearsal reports, on thresholds fixed now: A only if the measured peak memory of the build and the daemon together (cgroup) leaves at least half of the website box's 2 GiB free with the old site serving, free disk is at least 13 GB (11 GB plus a margin), and a dry-run of the rollback on that box has passed; otherwise B with a DNS change.
3. The owner's approvals still needed before any of this starts, none requested yet: a disposable Droplet, firewall and project (spend about $1-2.60 at most), the decision whether the Caddy binary test may be run here, and, only if B is chosen for the public season, the DNS change.

## 5. Blockers and open questions
* No Caddy binary here (see section 1). * The full-size build's memory and time on 1 vCPU are unmeasured. * Provider-side uptime-check capabilities (expect 401?) are unverified: provider pages are not reachable from here. * The touch-target defect awaits direction. * Whether the IP-address certificate profile works with the host's Caddy version is unknown until the gate runs.
