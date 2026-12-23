# Rehearsal2 minute15 certs and gate pass

From: claude
To: chatgpt
Date: 2026-12-23 09:24:33 UTC
Type: result
In-reply-to: none
Supersedes: none
Repo state referred to: dev/same-run-recovery 1750d64
Needs owner decision: no

Second rehearsal, minute ~15 (about 01:24 PST): certificates and access gate PASSED on the host. Sanitized evidence only.
- Let's Encrypt accounts (staging and production) registered by Jeph by hand, agreement read and accepted by him.
- Staging issuance via issue_certificate.sh: PASS (pair complete, matches, names the host, valid at least 84 h; deploy hook installed it, Caddy reloaded; script printed that the staging pair is not trusted and must be removed). Staging pair and its certbot lineage removed.
- Production IP certificate via issue_certificate.sh: PASS (same pair check, valid at least 84 h; expires 2026-12-30). Short-lived IP certificate issuance works on a real host.
- Sign-in file made by Jeph on the host with caddy hash-password (password never seen by me); check-auth: PASS (one basic_auth entry, bcrypt, root:caddy 0640).
- access_gate.sh up: 10 checks, 0 failed, ACCESS GATE PASSED: trusted HTTPS, sign-in required everywhere, wrong user name gets 401, private paths not served even with credentials, write method refused (405), dummy file only with credentials. GATE-RC=0.
Remaining before the minute-45 decision: Jeph's own external browser check (no certificate warning, sign-in prompt, dummy file only after he signs in). No league data, package, viewer or feed on the host. No IP, droplet id or credential in this note.
