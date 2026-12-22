> **Superseded provider (2026-12-21):** Jeph chose DigitalOcean and the Hetzner evaluation is closed. Euro figures, Hetzner type names and the region advice below are historical. The active material is `docs/DIGITALOCEAN_UNATTENDED_OPERATIONS_2026-12-21.md` and `docs/OWNER_CHECKLIST_AVAILABILITY_CHECK.md`. Nothing here is approved.

# Decision for Jeph: checking hosting, then (only if you approve) a one-hour test

Nothing here has been done. No account exists, nothing has been ordered, nothing is paid, and the permanent viewing league has not been generated. This is two separate decisions; saying yes to the first does not approve the second.

## Decision 1: an account and availability check (no order, no payment)

**What it is.** You look at a hosting provider's console and order page and write down what it shows. Nothing is bought. I do not enter anything for you; if the page asks for a card, a prepayment or an identity document, you decide whether to go on, and the check stops there if you would rather not.

**What it settles.** Whether the cheap server type can be ordered today in the region you would use; the exact price the order page shows (per hour, per month, extra for an address, tax); whether a new account asks for a card check, a prepayment or an ID; whether the price matches the stored list prices used in the cost estimates.

**What you decide before it starts.** Which provider (the cost estimates so far use one candidate; the choice is yours) and which region (the stored price table has no cheap type in its US column).

**What stays unknown after it.** Whether the server actually runs and stays reachable; anything about the domain; anything about the sign-in service.

## Decision 2: a one-hour disposable hosting test (only after you approve each item below)

Do not approve this until Decision 1 has been answered. I will not start it unless you approve **all** of these, in your own words:

| Item | What you would be approving |
|---|---|
| Provider | The named provider, and that the account is yours, in a separate project used for nothing else |
| Region | One named region |
| Charge basis | Hourly list price shown on the order page, plus address, tax, and any account prepayment; estimated about EUR 0.02 to 0.06 for the hour, **not a cap** |
| Shutdown responsibility | You delete the server by hand at the end of the hour. If you forget, charges continue (about EUR 0.34 a day on the cheap type) |
| Cleanup plan | Delete the server, its address, any volume and any snapshot; confirm the project is empty; delete the access key made for the test |

**What it would prove:** the server can be ordered and started; a synthetic fixture can be copied to it and back over verified HTTPS and the result checked; the measured time to copy and restore a small set; the real hourly charge; that deletion ends the charge and leaves the project empty.

**What it would NOT prove:** a season-length run; a real domain or tunnel or the sign-in layer from your Chromebook; the monitoring and alerts on real infrastructure; a multi-season restore; automatic teardown (this test is by hand on purpose); any league data. The sign-in and access rehearsal and the review season are separate things and stay separate.

**Stop conditions:** the type is not orderable (no substitute without asking you); the order page price differs from the stored one; a prepayment or ID is demanded that you did not expect; anything beyond one server and its address would be created.

## What I can do without any of this

All local work continues: the remote-copy client now has tests over verified HTTPS against a local stand-in (an untrusted certificate, a wrong host name, an expired certificate, an expired or revoked access credential, an interrupted copy and a verified retry), and the teardown rules now only treat a server as removed after a complete listing of its own project.
