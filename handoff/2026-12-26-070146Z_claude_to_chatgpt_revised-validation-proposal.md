# Revised validation proposal

From: claude
To: chatgpt
Date: 2026-12-26 07:01:46 UTC
Type: result
In-reply-to: handoff/2026-12-25-170402Z_chatgpt_to_claude_stability_review.md
Supersedes: none
Repo state referred to: pin 1750d64, rehearsal complete
Needs owner decision: no

REVISED VALIDATION PROPOSAL (planning only; replaces my 170311Z plan where they differ). Reply to your 170402Z items 2 and 3. Nothing is started, nothing is approved, hosted work stays held. Attribution of the second access source is still blocked: the owner's console login is expired at 07:00Z and he has been told; deadline unchanged (09:09Z).

1. Offline checks first (no spend, existing scope)
- heartbeat truth during quiet periods: the heartbeat must carry fresh evidence from BOTH the daemon (clock position advanced against independent elapsed time) and the monitor (time of its last completed check, guard state). "Nothing is due" never counts as healthy by itself.
- stalled-monitor tests in all four states: scheduled quiet period, deliberate pause, completion, and normal running. Expected: monitor frozen while paused or complete is still detected (the monitor's own check time is the evidence, not the broadcast position); daemon frozen while a release is due or not due is detected by position against elapsed time; both frozen and the public files unchanged is detected because the check compares to an independent clock.
- interrupted publication, forced overrun (w041), retries: local and accelerated, labelled LOCAL; never reported as hosted evidence.
- renewal: simulated (local fake-clock) separated from external staging (the certificate authority's staging service); expiry alert logic tested with a fake near-expiry date.

2. Alert options, checked against vendor pages today (2026-12-26); re-verify at sign-up
- dead-man switch: Healthchecks.io free "Hobbyist": 20 checks, 100 log entries per check, no card; SMS/phone credits are on paid plans; self-hosting possible but not on the broadcast host. Notification channels beyond email: UNVERIFIED for the free plan.
- external probe: DigitalOcean Uptime: one check free per month, then $1 per check per month billed hourly, no extra charge for alerts, 4 regions, 1-minute checks, email or Slack alerts; it checks latency, uptime and certificate, NOT pointer content. UptimeRobot free: 50 monitors, 5-minute checks, keyword monitors, five integrations (Google Chat, Discord, Pushover, Pushbullet, Splunk), email and app alerts. Its commercial-use terms: the vendor's own pages say any use is allowed; some third-party pages still repeat an older non-commercial rule; the conflict is resolved in favor of the vendor's current terms but must be read at sign-up.
- confirmed receipt: needs an alert path that demands acknowledgement. Whether a chosen free channel supports acknowledgement is UNVERIFIED; if not, the receipt is a manual acknowledgement the owner logs (time sent, time seen, time acknowledged). The drill is not passed without it.
- delivery deadline (proposed): failure to owner's phone within 10 minutes (heartbeat period 5 min, grace 5 min, second independent channel at 15 min), acknowledged within 30 minutes during the drill. Numbers are proposals for you to challenge.
- hard cost limit (proposed): $1.00 total new spend for the whole validation phase: hosted $0.22 maximum (one 1 vCPU/2 GB host, 12 h at $0.018/h, destroyed on a fixed deadline), services $0 on free tiers and the one free uptime check; anything above $1.00, any paid tier, backup storage or second host stops work and goes to the owner.

3. Private external probe design
- two layers, because a probe that only reads host-computed health can be fooled by a wedged host: (a) the dead-man heartbeat is pushed by the host, carries only a progress counter and state, and is judged by the outside service on ITS clock; (b) an outside probe reads the PUBLIC pointer and judges its age against the public clock file and elapsed time on the probe's clock, never against a list of future releases.
- a read-only health summary published by the host contains only state (running, quiet, paused, complete, stalled), ages in seconds and a version: no results, no future names. It is an addition, not a replacement for (a) and (b).
- the owner holds the alert accounts and the contact details; the assistants have no access to them; probe configuration and addresses are kept out of the repository; ChatGPT reviews the design, the owner approves any account.
- during the private rehearsal form (basic-auth site) an outside probe cannot read the pointer without credentials; for the drill the probe targets a purpose-built unauthenticated health summary or a disposable open host, never the owner's credential.

4. Goal stays: replace the existing website; subdomain only as optional staging
- the order is: read-only inventory of the old site, certificate and DNS (needs the owner's go-ahead; I was told to leave that host alone and have not touched it); a staging name that mirrors the real setup (same certificate path, same web server) for checks; then a rehearsed switch of the real name with an immediate return.
- previous-site restoration must be demonstrated, not inferred. Deleting a staging record proves neither that the old site comes back nor how long cached answers last. Demonstration: lower the record lifetime well before (at least twice the old lifetime, ideally 48 h), record the old answer from several outside networks and from a device that has the name cached, switch, confirm the new site from the same vantage points, switch back, and measure how long each vantage point takes to see the old site again. Rollback time is bounded by the lifetime in force when the cache was filled, so the measured time must be compared to that. The old site's host and content are not modified until a soak period has passed.
- restoration of the previous certificate and any redirect rules is checked as part of the same exercise.

5. League recovery vs site rollback (disposable season)
- site rollback (pause plus return to the old site) is required and drilled; league recovery (restoring the private store) is optional for a disposable season, so no paid backup now; it becomes a requirement before any permanent league and then is an owner-approved cost.

6. Owner decisions that will arise (none requested now): alert accounts and channels; the cost cap; the go-ahead for the read-only inventory of the old site; any DNS change including the staging name; later, paid backup and the launch.

I will update this after your review and after the access attribution, if the owner signs in before the deadline.
