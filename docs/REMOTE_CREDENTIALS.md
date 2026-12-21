# Remote credentials: binding, expiry, rotation, revocation (design and local tests; nothing hosted exists)

Two credentials are always separate (`tools/export_readonly.py` refuses if they are the same secret): the **machine credential** for the access layer (an id and a secret) and the **export token** that the export route itself checks. The provider adapter's API token, if one is ever made, is a third, separate credential with the same rules.

**Binding.** Each credential is a private file (mode 0600) holding JSON that names its kind, the exact `https://host:port` origin it was issued for, `not_before`, `not_after` and the value (`tools/credential_binding.py`). The client refuses, before any connection, a credential bound to a different origin (no suffix or look-alike match), of the wrong kind, not yet valid, expired, or with a lifetime over 30 days. A refusal never prints the value. The files live only where the off-host job runs, never on the host and never in a recovery set or repository.

**Expiry.** Short by default (a few days, never over 30). An expired credential stops working at the client and, for the machine credential, at the access layer; the job's watchdog alerts when its newest verified recovery point gets too old, which is how a silently expired credential shows up.

**Rotation (planned, not an emergency).** Issue a new credential with its own id, valid from now. Put the new files in place, run one real pull with them, check it promoted a verified generation, and only then revoke the old one at the access layer. The old and the new work side by side only for that short overlap (tested locally).

**Revocation (suspected leak).** Revoke at the access layer first (the gate answers 403 and nothing reaches the export route; tested locally), then rotate the export token on the host, then issue a replacement credential. A revoked credential is a refusal with an alert, never a retry.

**What is NOT shown:** a real provider's token model, its revocation latency, or how an owner creates these credentials in a real console. Those need Decision 1 (an availability check) and, later, a real account; none is requested.
