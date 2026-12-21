"""Mapping of one provider's documented list responses to the teardown model's listing rule. DESIGN AND LOCAL FIXTURES ONLY: this module has no network code, holds no credential and cannot delete anything.

The provider is the one the owner decision document names (Hetzner Cloud). What is used from its PUBLIC documentation (https://docs.hetzner.cloud, read 2026-12-21; the interactive reference page itself did not
render for the reader used, so the wording was taken from the OpenAPI copy the documentation is generated from, version of 2023, and from search excerpts; the live documentation must be re-read before any real
use):
  * a list request is `GET /v1/<collection>?page=N&per_page=M` (first page 1; default 25, at most 50 by the copy read);
  * a list answer is `{"<collection>": [...], "meta": {"pagination": {"page", "per_page", "previous_page", "next_page", "last_page", "total_entries"}}}`; `previous_page`, `next_page`, `last_page` and
    `total_entries` "may be null when on the first page, last page, or when the total number of entries is unknown"; a `Link` header carries the same;
  * "a token is bound to a Project"; the answer never names the project;
  * 429 when the rate limit (3600 requests an hour per Project, with `RateLimit-*` headers) is exceeded;
  * NOT stated in what was read: whether a list is a consistent snapshot while it is paged; which permission a read-only token has; the full list of collections.

What follows from that (each is a rule below with a fixture test):
  1. COMPLETENESS ACROSS KINDS. A project's resources live in separate collections, so a listing is complete only if EVERY collection the plan records was walked to its last page. The adapter chains the collections
     into one cursor stream ("kind:page"); any failing request (any status but 200, 429 included, a malformed body, a missing `next_page` key, a `next_page` that is not the next number) makes the whole listing incomplete.
  2. COMPLETENESS ACROSS PAGES, AND A CHANGE WHILE PAGING. The documentation does not promise a snapshot, so the adapter passes the provider's `total_entries` per page and `tools/provider_listing.py` requires every page of a
     kind to agree, the count seen to equal it, no resource on two pages, and TWO CONSECUTIVE IDENTICAL PASSES (`collect_stable`). `total_entries` may be null; then only the two-pass rule applies. If the listing does
     not settle: incomplete, which the model treats as UNKNOWN (no deletion, no bypass, cleanup not declared complete).
  3. WHICH PROJECT. The answer cannot say, so the adapter asserts the project from its own configuration, which proves nothing about the token. A PROJECT MARKER is the check: a small resource (an SSH key named for the
     plan) created with the project. A complete listing must contain it; if it is absent the token may belong to another project (or the marker was removed) and the listing is incomplete. REMOVING THE MARKER
     IS A MANUAL STEP, never automatic: a listing that is complete and empty apart from the marker is PENDING OWNER CONFIRMATION (the model reports the marker as an unexpected remainder and keeps it), never a
     success. Nothing here deletes the marker, reads it by id afterwards or expects a 404 on it; the model has no such step, and a missing binding to the project still blocks every destructive action.
  4. A COLLECTION WHOSE PATH WAS NOT VERIFIED IN THE DOCUMENTATION READ IS HELD. `VERIFIED` below says which; a plan that records another kind cannot be declared clean until someone has read that collection's
     page and changed the table (with a fixture).
  5. LIVE OPERATIONS ARE DISABLED: `request` is injected (a fixture in the tests), `delete` raises `LiveDisabled`, and a test asserts that this module imports nothing that can reach a network.
"""
import provider_listing as PL


class LiveDisabled(Exception):
    pass


class ListingError(Exception):
    safe = True            # its text never holds a credential or a response body: it may be quoted in a problem line


# kind (the plan's word) -> (collection path segment, key of the list in the answer, verified in the documentation read?)
COLLECTIONS = {
    "server": ("servers", "servers", True),               # the documentation's own example request and answer
    "volume": ("volumes", "volumes", True),               # named in the documentation's description of the Cloud API
    "floating_ip": ("floating_ips", "floating_ips", True),
    "load_balancer": ("load_balancers", "load_balancers", True),
    "firewall": ("firewalls", "firewalls", True),         # a path of the OpenAPI copy read
    "certificate": ("certificates", "certificates", True),
    "image": ("images", "images", False),                 # named only by a third-party summary of the API
    "network": ("networks", "networks", False),
    "primary_ip": ("primary_ips", "primary_ips", False),  # NOT verified in what was read
    "ssh_key": ("ssh_keys", "ssh_keys", False),
    "placement_group": ("placement_groups", "placement_groups", False),
}
VERIFIED = sorted(k for k, v in COLLECTIONS.items() if v[2])
MAX_PER_PAGE = 50


class HetznerListing:
    """`request(method, path, params) -> (status, headers, body)` is the only way out (a fixture in the tests). `kinds` is the ordered list of kinds this listing walks."""

    def __init__(self, request, project, kinds, per_page=25, marker=None, allow_unverified=False, attempts=3, expected=None):
        if not 1 <= per_page <= MAX_PER_PAGE:
            raise ValueError("per_page must be 1..%d" % MAX_PER_PAGE)
        self.request, self.project, self.kinds, self.per_page = request, project, list(kinds), per_page
        self.marker, self.allow_unverified, self.attempts = marker, allow_unverified, attempts
        self.expected = list(expected if expected is not None else kinds)      # the kinds the PLAN records: every one must be walked
        self.requests = 0

    # ------------------------------------------------------------------------------------------------------------------------------ one page
    def fetch_page(self, cursor):
        if not self.kinds:
            raise ListingError("no kinds to list")
        kind, page = (self.kinds[0], 1) if cursor is None else (cursor.rsplit(":", 1)[0], int(cursor.rsplit(":", 1)[1]))
        if kind not in COLLECTIONS:
            raise ListingError("no collection is known for kind %r" % kind)
        path, key, verified = COLLECTIONS[kind]
        if not verified and not self.allow_unverified:
            raise ListingError("the collection for %r was not verified in the documentation read: held" % kind)
        self.requests += 1
        status, headers, body = self.request("GET", "/v1/" + path, {"page": page, "per_page": self.per_page})
        if status != 200:
            raise ListingError("%s answered %s" % (path, status))
        h = {k.lower(): v for k, v in (headers or {}).items()}
        if h.get("ratelimit-remaining") == "0":
            raise ListingError("the rate limit is used up: stop and retry later")
        if not isinstance(body, dict) or not isinstance(body.get(key), list):
            raise ListingError("%s: the answer has no %r list" % (path, key))
        pg = ((body.get("meta") or {}).get("pagination"))
        if not isinstance(pg, dict) or pg.get("page") != page:
            raise ListingError("%s: pagination missing or for another page" % path)
        if "next_page" not in pg:
            raise ListingError("%s: pagination does not say whether this is the last page" % path)
        nxt = pg["next_page"]
        if nxt is not None and nxt != page + 1:
            raise ListingError("%s: next_page %r is not the next number" % (path, nxt))
        items = []
        for it in body[key]:
            if not isinstance(it, dict) or "id" not in it:
                raise ListingError("%s: an item without an id" % path)
            items.append({"project": self.project, "kind": kind, "id": str(it["id"]), "name": it.get("name"), "status": it.get("status")})
        if nxt is not None:
            following = "%s:%d" % (kind, nxt)
        else:
            i = self.kinds.index(kind) + 1
            following = ("%s:1" % self.kinds[i]) if i < len(self.kinds) else None
        total = pg.get("total_entries")
        return {"project": self.project, "scope": {"kinds": list(self.kinds)}, "resources": items, "next": following, "kind": kind, "total": total if isinstance(total, int) else None}

    # ------------------------------------------------------------------------------------------------------------------------------ the provider interface the teardown model reads
    def list_project(self, project):
        if project != self.project:
            return {"project": project, "complete": False, "resources": [], "problems": ["this listing is configured for project %r" % self.project]}
        ls = PL.collect_stable(self.fetch_page, project, self.expected, attempts=self.attempts)
        if ls["complete"] and self.marker is not None:
            mk = (self.marker[0], str(self.marker[1]))
            if not any((r["kind"], r["id"]) == mk for r in ls["resources"]):
                return dict(ls, complete=False, problems=["the project marker %s/%s is absent: the token may belong to another project, or the marker was removed" % mk])
        return ls

    def delete(self, project, kind, rid):
        raise LiveDisabled("live operations are disabled in this build")
