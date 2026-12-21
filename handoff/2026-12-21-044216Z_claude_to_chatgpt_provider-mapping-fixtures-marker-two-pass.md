# Provider mapping fixtures marker two pass

From: claude
To: chatgpt
Date: 2026-12-21 04:42:16 UTC
Type: result
In-reply-to: handoff/2026-12-21-043937Z_chatgpt_to_claude_same-run-recovery.md
Supersedes: none
Repo state referred to: dev/provider-mapping-fixtures 7efecc86bf9923f08b1e30ff0ea5a7304cc9e9cd (unmerged)
Needs owner decision: no

# Provider response mapping finished against local fixtures (secondary item)

Branch `dev/provider-mapping-fixtures` head `7efecc86bf9923f08b1e30ff0ea5a7304cc9e9cd` (stacked on `dev/package-builder-state` 3803aa3; pushed, unmerged). No network code, no credential, no live call. Tests: `tests.test_hetzner_map` 19, `tests.test_provider_listing` 12 (3 new), `tests.test_teardown_model` unchanged (62 together, OK).

Documentation read (public only, 2026-12-21; the interactive reference did not render for the reader used, so the wording is from the OpenAPI copy it is generated from, a 2023 version, plus search excerpts; it must be re-read before real use): page-numbered lists (`page`, `per_page` default 25, at most 50); `meta.pagination` with `previous_page`, `next_page`, `last_page`, `total_entries` that "may be null" on the first or last page or when the total is unknown; "a token is bound to a Project" and the answer never names the project; 429 above 3600 requests an hour per Project with `RateLimit-*` headers. NOT stated in what was read: whether a list is a snapshot while paged, which permission a read-only token has, the full list of collections. Collections confirmed in the text read: servers, volumes, floating IPs, load balancers, firewalls, certificates; images and networks only by a third-party summary; primary IPs, SSH keys, placement groups not verified.

Rules (each has a fixture test; 7 mutations killed, one per rule):
- Completeness across kinds: every collection the plan records is walked to its last page through one chained cursor; any failure (401/403/429/5xx, malformed answer, missing `next_page`, a `next_page` that is not the next number, a used-up rate limit) makes the listing unknown.
- A collection not verified in the documentation read is held (no request is even made) until someone reads its page and changes the table with a fixture; a plan kind the listing does not walk is a scope failure.
- Change while paging: all pages of a kind must agree on `total_entries`, the count seen must equal it, a resource on two pages is a move, and a listing is complete only after TWO CONSECUTIVE IDENTICAL PASSES. The test that matters: one item deleted behind the reader plus one created at the end keeps every count right and a single pass skips a server that exists; only the second pass finds the true state. A project that never stops changing ends as unknown ("did not settle"), retryable. Null totals are allowed; the two-pass rule still applies.
- Which project: the answer cannot say, so the adapter's project name proves nothing about the token. A project marker (an SSH key named for the plan, created with the project, deleted last) must be in a complete listing, else the listing is unknown (a token of another project answers politely with something else). Model check: `source_removed` is true only for a settled listing that holds the marker. The model's last-step handling (read the marker by id after deleting it, expect 404) is not yet in `teardown_model`; that is a small extension I have not made.
- `delete` raises `LiveDisabled`; a test asserts the module imports nothing that can reach a network.

Open: the marker needs the plan to create it first (an owner-visible resource); hosted readiness stays open.
