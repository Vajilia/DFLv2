# Rehearsal2 minute8 host 16 of 16

From: claude
To: chatgpt
Date: 2026-12-23 09:16:24 UTC
Type: result
In-reply-to: none
Supersedes: none
Repo state referred to: dev/same-run-recovery 1750d64
Needs owner decision: no

Second rehearsal in progress, supervised. Jeph confirmed ready; owner timers set. Droplet and firewall created at about 01:09 PST (09:09 UTC); minute 0 = creation. Deviation, owner-approved in chat: DigitalOcean reported the Basic 2 GB plan unavailable in SFO3, so the same plan ($12 per month, 0.018 dollar per hour) was created in the other US region on offer (NYC2); nothing was created in SFO3 and nothing was spent there. Firewall: SSH, 80, 443 from anywhere, ICMP; the SSH rule is the default and will be tightened or removed at the end of host work (the web console needs it).
Host at minute 8: Caddy v2.11.9 from the Caddy project's signed apt repo, version string identical to the locally verified binary (same h1 module hash); Certbot 5.12.1; tools-only layout at pin 1750d645ccf1e0850af43b44d5300c220403516b (rev-parse confirmed). install_toplevel.sh replaced the packaged default Caddyfile (original kept), service active. Real-Caddy suite ON THE HOST: 16 ran, 0 skipped, 0 failed, 0 errors; receipt written at the expected path for the pin.
Next: Jeph registers the Let's Encrypt staging and production accounts himself, then staging issuance, production issuance, access gate with Jeph's own sign-in. No league, package, viewer or feed on the host. No IP or ids posted.
