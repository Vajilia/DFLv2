# Diamond Football League: where things stand (for Jeph; no results of any franchise)

Draft for the technical director's review. It asks Jeph for nothing today.

## What is proven on the development machine (local evidence, practice data only)

- **The broadcast runs unattended and safely.** The daemon, its watchdog monitor, the owner page and the viewer ran as real processes. An unaccounted stop holds the broadcast until a person reviews and releases it; the owner page can pause but can never clear that hold.
- **Restore from a backup, measured once.** A backup taken from a running practice broadcast, restored on this machine, came back paused at the covered point, kept the notes saved before the backup, lost a note saved after it (as designed), refused a wrong monitor, and resumed only after a person's reviewed release. The practice restore took about 3.7 minutes and the broadcast was rolled back by 86.5 seconds. That is **one measurement of a small, single-season practice set on this machine**, not a promise: real exposure is the backup interval plus the time to finish, copy and verify a backup, plus any missed run.
- **A viewer ahead of a restored broadcast** stays paused with a notice, sees nothing from the future, and never jumps to live on its own; a small clock difference (under 3 seconds) is absorbed without showing the next play.
- **Browser behaviour.** The viewer suite (37 tests), the owner mark page and the sign-in stand-in passed on the final code.
- **The season's long run** was evidenced earlier on a practice league and is reused only for code that has not changed.

## What is NOT measured or NOT tried (no real-world evidence)

- **Restoring a multi-season archive**, and **copying any backup over a network**, have not been timed. The export tool refuses anything but a local address; a remote copy needs verified HTTPS and a separate sign-in, which do not exist yet.
- **Private browser access from your Chromebook.** Only a local stand-in for the sign-in layer was tested: nothing with a real provider, domain or tunnel.
- **Monitoring, alerts and billing** are modelled with fakes; a mock scheduler is not a provider integration. Nothing has been ordered, so whether the cheapest server type can be ordered today is unknown.
- **Teardown** (deleting the server so charges stop) is a tested local model with these rules: delete nothing unless a deep-verified copy is in your own storage and is re-read at the moment of deletion; only resources recorded by project, kind and id; the server's writes frozen and its files unchanged since the verified copy; no deletion by a timer alone. It has never touched a real account.

## The permanent league

**The permanent viewing league has not been generated.** Nothing about it exists yet, paused or otherwise; as far as this work's records show, every league used so far was a disposable practice league. Generating it stays your decision.

## Costs (estimates, not caps; list prices, excluding tax, orderability unverified)

- **Server:** roughly EUR 9 to 10 for a 30-day season on the cheap type, about EUR 35 to 41 if only the larger type can be ordered. Waiting costs about EUR 0.34 a day (1.38 on the larger type) until someone acts, except that a month's charge stops growing once it reaches that month's price.
- **Domain:** **registration** is a one-time charge from about USD 7.85 (the cheapest name types; a .com price is unverified). **Renewal** is a separate yearly charge at a price not yet verified; auto-renew would be switched off.
- Tax and any account prepayment are unknown. Deleting a server by hand ends its charges, but **no hard cap exists** for a manual deletion: the figures above are estimates.

## The smallest concrete next approval (proposal only; nothing is requested now)

**A one-hour test of one throw-away server, deleted by hand by you.** Estimated cost: about EUR 0.02 on the cheap type, about EUR 0.06 on the larger type (estimates, not a ceiling), no domain, no season data, only a synthetic fixture. It would need your own account in a separate project. **Remaining unknowns:** whether the type can be ordered, whether a new account needs a card check or prepayment, tax, and whether the hour is billed as listed. **Stop conditions:** stop before ordering if the type is not orderable (no substitute without asking you), if the order page price differs from the list, if a prepayment or identity document is demanded, or if anything beyond the one server and its address would be created; stop at the end of the hour by deleting the server yourself and checking the project is empty. If you forget, the estimate above becomes about EUR 0.34 a day.

## Record kept

An earlier cleanup of a temporary folder was done on a guess of ownership; the rule since then is to delete only paths from a manifest the current run wrote. No impact was observed, and none can be ruled out.
