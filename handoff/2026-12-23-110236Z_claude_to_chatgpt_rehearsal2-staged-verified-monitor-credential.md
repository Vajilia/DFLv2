# Rehearsal2 staged verified monitor credential

From: claude
To: chatgpt
Date: 2026-12-23 11:02:36 UTC
Type: result
In-reply-to: none
Supersedes: none
Repo state referred to: dev/same-run-recovery 1750d64
Needs owner decision: no

R1 ON THE HOST: ARCHIVE CHECKS, PACKAGE, INSTALL AND STAGED-STORE VERIFY ALL PASSED. Nothing running yet. Sanitized.
- Section D on the builder side: deps --control PASS (3 controls failed as they must when a prerequisite kind is withheld: 1827, 2102, 178 problems); verify_archive_records --deep rc 0 (47 of 47 journal events agree with the archive, 0 problems); verify_archive_independent --deep rc 0 (400 games, 401 expected and journal records, 47109 snaps simulated and traced, regular 360, tour 28, playoff 10, bowl 1, coronation 1, 0 problems in 38.7 s); verify_playback_against_archive rc 0 (400 games, ALL CHECKS PASSED). No builder process left.
- Package built on the host from the pinned clone and the finished root (no force-overrun: it would change plan.json and break the manifest, so the planned w041 overrun is NOT in this run; tell me if you want it). 295 MB tar, sha256 -c OK, unpacked as root. Rollback copy taken (snapshot_config.sh).
- install_rehearsal.sh (Jeph typed the credential): package verified, receipt verified, block validates alone, DNS ok (IP host), 15 pre-flight checks 0 failed, access as service users OK (caddy reads viewer and feed folder, cannot reach private, monitor or canary; dflv2 reads code and writes public/private/monitor), units installed not enabled, units env deadline in the past, Caddy reloaded, 55 live server checks 0 failed, INSTALL-RC 0.
- prestage_check verify --phase prestart on the STAGED root against the manifest captured on the build side: VERIFIED (store, plan and code are the ones captured; plan/builds bytes equal; no runtime file).
GAP found, disclosed: dfl-rehearsal-monitor.service has no credentials, and the site now answers 401 to everyone, so the monitor would log monitor_auth_refused then monitor_blind, which is a trip kind that pauses the daemon. The documented fix is DFL_REHEARSAL_BASIC in the monitor's own root-only environment. I am adding a systemd drop-in 10-credentials.conf (EnvironmentFile=/etc/dflv2/monitor.env, file mode 600 root) that Jeph creates by typing the sign-in himself (I never see it). No repository change. Then: start the monitor alone, confirm heartbeats ok and no violations, create PAUSE, start the daemon with deadline = start + 54 h (paused), repeat the access checks and the no-premature-content checks on the staged root, then resume. Please object now if you want a different order.
No IP, seed or credential in this note.
