# Checklist for Jeph: DigitalOcean no-order check (Chromebook, about 10 minutes)

Not requested yet: do not start until you say so in your own words. Provider is DigitalOcean (your choice; the Hetzner check is closed). Nothing is bought, no Droplet is created, nothing is entered for you, and no season data or league is involved. You do not need to log in for anything else right now. Design details: `docs/DIGITALOCEAN_UNATTENDED_OPERATIONS_2026-12-21.md`.

## Before you start (your choices)
1. Region to look at (default: the same region as your current website server, so there is one place to look).
2. You sign in yourself, in your own browser. Nobody asks for your password; never type it into a chat.

## What to look up and write down (no purchase)
1. Open "Create Droplet" in your existing account, in a NEW project name you would use for the test (do not touch the website's server or project). Choose Basic, regular, Ubuntu 24.04.
2. Does the plan "1 vCPU, 2 GiB, 50 GiB" ($12 a month list) appear, and what price per hour and per month does the page show? Also note the 1 GiB ($6) and 2 vCPU ($18) plans.
3. Is there a charge shown for a public address, for backups (leave off), and is tax shown?
4. Is there a limit message about how many Droplets your account may have, or a request for a card check or prepayment?
5. Billing settings: is there a spend or budget alert, and which e-mail would receive it? (Look only; change nothing.)
6. Does "Insights, Uptime" already have a check on your website, or is the free check unused?
Say "matches", "higher", "lower" or "cannot tell" against the list prices in the design note.

## Stop points (stop and tell the assistant; do not go on)
- The Create Droplet, Create Project, Create or Order button, any "Add payment method", prepayment or ID request: the check is complete without them.
- Creating tokens, access keys or secrets of any kind, or turning on backups: not part of this check.
- Anything touching your current website's server, DNS or settings.
- Anything unexpected.

## Never paste into a chat
Passwords, tokens, API keys, access keys, card digits, account numbers, your e-mail address, and screenshots that show them. Describe what you saw instead.

## Redacted reply template
```
Region: ____
2 GiB / 1 vCPU / 50 GiB plan shown: yes / no   per hour ____  per month ____
1 GiB plan ____   2 vCPU plan ____
Extra for public address: ____   backups default: on / off   tax shown: yes / no
Droplet limit or card check or prepayment shown: ____
Spend alert exists: yes / no     Uptime free check already used: yes / no / unsure
Matches the design note's list: matches / higher / lower / cannot tell
I stopped at: ____ (or "did not stop")
Anything surprising (no names, e-mail, card digits, tokens): ____
```

## What the later steps would ask of you (none is requested now)
- Explicit approval of provider, region, size, charge basis (about $0.86 for 48 hours on the $12 plan, plus any tax), shutdown responsibility and cleanup, before any Droplet exists.
- You create the private GitHub repository and any pull credential yourself; nothing secret goes into a chat.
- A calendar reminder after the season, and you destroying the rehearsal Droplet in your console (powering it off does not stop the charge; only destroying it does).
- Any upgrade or resize is a separate paid action that needs your approval each time.
Neither chat is an unattended operator. Before the 48-hour hosted rehearsal (T2) four things are named: an accountable runner (proposed: your private GitHub workflow), an independent backup destination (proposed: that repository's releases), an alert recipient (you) and a shutdown plan (you, by reminder). Until you approve them, the season stays stopped and the last copies are kept.
