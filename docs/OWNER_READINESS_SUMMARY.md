# Diamond Football League: where things stand (for Jeph; no results of any franchise)

Written for review by the technical director before it reaches Jeph. Nothing here asks him to decide anything today.

## What is proven on this development machine (local evidence)

- **The broadcast pipeline runs unattended and safely**: the daemon, its watchdog monitor, the owner page and the viewer were exercised as real processes. An unaccounted stop holds the broadcast until a person reviews and releases it; the owner page can pause but can never clear that hold.
- **Recovery after losing the whole machine** works on practice data: a backup taken while the broadcast was running restored paused at the covered point, kept the notes saved before the backup, lost a note saved afterwards (as the design says), refused to start under the wrong monitor, and resumed only after a person's reviewed release. In the one practice run the broadcast was rolled back by 86.5 seconds. That is one observation, not a promise: the real exposure is the backup interval plus the time to finish, copy and verify a backup, plus any missed run.
- **A viewer who was ahead of a restored broadcast** stays paused with a notice, sees nothing from the future, and never jumps to live on its own.
- **Browser behaviour**: the full viewer test suite (37 tests), the owner mark page and the sign-in stand-in passed on the final code.
- **The season's long run** was evidenced earlier on a practice league and is reused only for code that has not changed.

## What is NOT proven (no real-world evidence yet)

- **Private browser access from your Chromebook.** A local stand-in for the sign-in layer works; nothing was tried with a real provider, a real domain or a real tunnel.
- **Remote backup export.** The export tool works only against the same machine; it refuses anything but a local address. A remote client needs verified HTTPS and separate sign-in, which do not exist yet.
- **Monitoring, alerts and billing** are modelled with fakes. A mock scheduler is not a provider integration. Nothing has been ordered, so whether the cheapest server type can even be ordered today is unknown.
- **Teardown** (deleting the server so charges stop) is a tested local model with these rules: never delete unless a deep-verified copy exists in your own storage, re-checked at the moment of deletion; delete only what was recorded as disposable; no deletion by a timer alone. It has never touched a real account.
- **Long-season restore time and transfer time** on a full-size season were not measured.

## Costs (estimates, not caps; list prices, excluding tax, orderability unverified)

A small German or Finnish server would cost roughly EUR 9 to 10 for a 30-day season (about EUR 35 to 41 if only the larger type can be ordered), plus a domain from about USD 7.85 once. A one-hour manual test would cost cents, but that is an **estimate, not a hard spending ceiling**, and nothing will be bought without your approval of a concrete plan. Waiting costs about EUR 0.34 a day (or 1.38 on the larger type) until a person acts, except that a month's charge stops growing once it reaches the monthly price.

## Decisions that will be put to you later (not now)

Region; whether the larger server type is acceptable if the cheap one cannot be ordered; who holds the account and pays; whether a domain may be bought; where your own backup copy lives and how often it is taken; whether any emergency-deletion rule is acceptable (default: none); how the owner token reaches you.

## Your season

Untouched, paused and not yet generated. No result of any franchise appears in any of this.
