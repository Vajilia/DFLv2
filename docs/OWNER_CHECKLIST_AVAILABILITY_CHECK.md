# Checklist for Jeph: the no-order availability check (Chromebook, about 15 minutes)

This is Decision 1 of `docs/OWNER_DECISION_HOSTING_TEST.md`, nothing more. It is not approved yet: do not start until you say so in your own words. Nothing is bought, nothing is entered for you, no season data and no league is involved.

## Before you start (your choices)
1. Which provider's console and order page you will look at (the cost estimates so far use one candidate).
2. Which region (the sheet recommends Germany or Finland; the stored price table has no cheap type in its US column).

## What to look up and write down
1. Can the cheap server type be ordered today in that region? (Write the type's name exactly as the page shows it; "sold out" or "not available" is an answer.)
2. The price the order page shows: per hour, per month, extra for a public address, and whether tax is shown.
3. Does a new account ask for a card check, a prepayment (how much) or an identity document?
4. Does the price match the stored list in the sheet? (The sheet's figures: cheap type about EUR 9 to 10 for a 30-day BUDGET window, which is a cost bound for the review, not the season: one season is 48 hours of broadcast plus pauses; waiting costs about EUR 0.34 a day.) Just say "matches", "higher", "lower" or "cannot tell".

## Stop points (stop and tell the assistant; do not go on)
- Any page that wants a card number, bank details, a prepayment, an identity document, a phone number or a one-time code: you decide whether to go on; the check is complete without it.
- Any button that says Order, Create, Buy, Pay, Subscribe, Confirm purchase or Start trial.
- Creating an account, accepting terms, or turning on billing: that is your decision, not part of this check; if the order page cannot be seen without it, stop and report exactly that.
- Anything unexpected (a warning, a different provider, a request to install something).

## Never paste into a chat
Passwords, tokens, API keys, card digits, account numbers, your e-mail address or name from the page, and screenshots that show them. Describe what you saw instead.

## Redacted reply template (copy, fill in, send)
```
Provider: ____   Region: ____
Cheap type shown: ____   Orderable today: yes / no / unclear
Price shown: per hour ____  per month ____  public address extra ____  tax shown: yes / no  (currency ____)
New account asks for: card check yes/no; prepayment yes/no (amount ____); ID document yes/no
Matches the sheet's stored list: matches / higher / lower / cannot tell
I stopped at: ____ (or "did not stop")
Anything surprising (no names, e-mail, card digits, tokens): ____
```

## Open dependency, flagged: who runs the off-host jobs while neither chat is running
Nobody is established. The jobs (pull a cut, verify, assemble a recovery set, guarded restore, the deletion scheduler and its watchdog) are Python tools that need a machine that is on, with disk and memory (the local rehearsal used about 2.1 GB of disk and several GB of memory, and the assembly took about 33 minutes under the audit trace).
- Only while a chat is open: ChatGPT's session on the Chromebook, or this assistant's cloud session. Neither runs on its own.
- Jeph by hand: he can always delete the server in his own console; he cannot be assumed to run the Python tools (whether the Chromebook can run them is unknown).
- A scheduler (the sheet names a private GitHub workflow holding the deletion token): unverified whether free-plan minutes cover it; holding the project token there is an open owner decision (sheet, item 4); a non-interactive pull through the sign-in layer would need its own credential, which is not designed.
- Where the independent copy lives (Jeph's own drive) and whether it is reachable when the jobs run is unresolved; so is who receives the watchdog's alert.
The local machine-credential prototype exists, but issuing, storing, rotating and using a credential by an independent runner is unproven. Neither chat is an unattended operator. Before the 48-hour hosted rehearsal (T2) we need four things named: an accountable runner, an independent backup destination, an alert recipient and a shutdown plan.
Until this is settled, with no operator the season stays stopped and the last copies are kept, as the sheet already says. No account, spending or hosting is requested by this note.
