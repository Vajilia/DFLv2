"""The provider adapter's LISTING rule, designed and tested against local fixtures only (no provider is contacted).

The teardown model (tools/teardown_model.py) may treat a server as removed, or a project as clean, only on a COMPLETE listing of the plan's own project. A real adapter supplies `fetch_page(cursor)`
(one HTTP page of the provider's project-scoped listing) and this collector decides whether what it saw can be called complete:

  fetch_page(cursor) -> {"project": P, "scope": {"kinds": [...]}, "resources": [{"project", "kind", "id"}...], "next": CURSOR | None}

`next` must be PRESENT: None means "this was the last page"; a missing key means the adapter does not know, and that is incomplete. The result is
  {"project": P, "complete": True|False, "resources": [...everything seen...], "problems": [...why it is not complete...]}.
It is INCOMPLETE (so unknown: it blocks both the source-removed bypass and declaring cleanup complete) if any page fails or raises; a cursor repeats (a loop, or the same page served twice);
a page names another project or a resource of another project; the scope the token could see does not cover every kind the plan records; a page omits `next`; the same resource appears twice with
different content; or more than `max_pages` pages come back. A source on the LAST page is therefore found, and a listing that stopped early is never called complete.

A provider whose pages are numbered (the one in the public documentation read for this design is) can move while it is read: an item deleted from a page already read pushes the next page's first item
onto the page behind us (a skip), one created does the opposite (a duplicate), and the documentation read does not say that a listing is a consistent snapshot. So, when the adapter fills in the OPTIONAL page
keys `kind` and `total` (the provider's own count for that kind, or None when it does not give one):
  * every page of a kind must carry the same `total`, and the number of resources of that kind seen must equal it;
  * a resource that appears twice, even with the same content, means the listing moved (not "harmless duplicate");
  * these are CHANGED problems (retryable), and `collect_stable` never accepts one pass anyway: a listing is complete only when two consecutive complete passes name exactly the same resources. A change that
    keeps every count right (one item deleted behind us, another created at the end) is caught only by that second pass. If the listing does not settle in `attempts` passes it is incomplete: unknown, hold.
"""
CHANGED = "the listing changed while it was read"



def _close_kind(state, kind, problems):
    st = state.get(kind)
    if not st:
        return
    if len(st["totals"]) > 1:
        problems.append("%s: the provider's total for %s changed between pages (%s)" % (CHANGED, kind, sorted(st["totals"], key=str)))
    elif st["totals"] and None not in st["totals"] and st["count"] != next(iter(st["totals"])):
        problems.append("%s: %d %s resources seen, the provider said %s" % (CHANGED, st["count"], kind, next(iter(st["totals"]))))


def collect(fetch_page, project, expected_kinds, max_pages=50):
    seen, problems, resources, cursor, visited = {}, [], [], None, set()
    kinds_state, last_kind = {}, None
    for n in range(max_pages):
        if cursor in visited:
            problems.append("a page cursor repeated (the listing loops or served a page twice)")
            break
        visited.add(cursor)
        try:
            page = fetch_page(cursor)
        except Exception as e:  # noqa: BLE001
            problems.append("page %d failed (%s%s)" % (n + 1, type(e).__name__, (": " + str(e)[:150]) if getattr(e, "safe", False) else ""))     # only an exception that says its text is safe to show is quoted
            break
        if not isinstance(page, dict) or page.get("project") != project:
            problems.append("page %d is not a listing of project %r" % (n + 1, project))
            break
        kinds = set((page.get("scope") or {}).get("kinds") or [])
        if not set(expected_kinds) <= kinds:
            problems.append("page %d: the credential's scope does not cover %s" % (n + 1, ", ".join(sorted(set(expected_kinds) - kinds))))
            break
        pk = page.get("kind")
        if pk is not None:
            if last_kind is not None and pk != last_kind:
                _close_kind(kinds_state, last_kind, problems)
            last_kind = pk
            st = kinds_state.setdefault(pk, {"totals": set(), "count": 0})
            st["totals"].add(page.get("total"))
        for r in page.get("resources") or []:
            if r.get("project") != project:
                problems.append("page %d holds a resource of another project" % (n + 1))
                break
            k = (r["project"], r["kind"], r["id"])
            if k in seen and seen[k] != r:
                problems.append("a resource appeared twice with different content")
                break
            if k in seen and pk is not None:
                problems.append("%s: a resource appeared on two pages" % CHANGED)
                break
            if pk is not None:
                kinds_state[pk]["count"] += 1
            if k not in seen:
                seen[k] = r
                resources.append(dict(r))
        if problems:
            break
        if "next" not in page:
            problems.append("page %d does not say whether it is the last" % (n + 1))
            break
        if page["next"] is None:
            if last_kind is not None:
                _close_kind(kinds_state, last_kind, problems)
            if problems:
                break
            return {"project": project, "complete": True, "resources": resources, "problems": [], "retryable": False}
        cursor = page["next"]
    else:
        problems.append("more than %d pages" % max_pages)
    return {"project": project, "complete": False, "resources": resources, "problems": problems, "retryable": bool(problems) and all(p.startswith(CHANGED) or CHANGED in p for p in problems)}


def collect_stable(fetch_page, project, expected_kinds, attempts=3, max_pages=50, pause=lambda: None):
    """Complete only when two CONSECUTIVE complete passes name exactly the same resources (kind and id). A hard problem (a failed page, another project, a narrow scope, a loop) is returned at once; a
    change while reading is retried up to `attempts` passes in all; a listing that does not settle is incomplete. `pause()` is called between passes (a real adapter waits there)."""
    prev, last = None, None
    for i in range(max(2, attempts)):
        r = collect(fetch_page, project, expected_kinds, max_pages)
        last = r
        if r["complete"]:
            keys = frozenset((x["kind"], x["id"]) for x in r["resources"])
            if prev is not None and keys == prev:
                return dict(r, passes=i + 1)
            prev = keys
        elif not r["retryable"]:
            return r
        else:
            prev = None
        pause()
    return {"project": project, "complete": False, "resources": (last or {}).get("resources", []), "retryable": True,
            "problems": ["%s and did not settle in %d passes (two identical consecutive passes are required)" % (CHANGED, max(2, attempts))] + list((last or {}).get("problems", []))[:2]}


class PagedProvider:
    """A local fixture standing for a provider's API: a project's resources served in pages. Used by the tests; it can fail, repeat or truncate a page and narrow the scope."""

    def __init__(self, resources, project, page_size=2, kinds=("server", "primary_ip", "volume"), expected=("server", "primary_ip", "volume")):
        self.res, self.project, self.page_size, self.kinds = list(resources), project, page_size, list(kinds)   # kinds: what the credential can SEE; expected: the kinds the plan records
        self.expected = tuple(expected)
        self.fail_page = None
        self.repeat_page = None
        self.drop_next_on = None
        self.foreign = False
        self.calls = 0
        self.deleted = []

    def fetch_page(self, cursor):
        self.calls += 1
        i = int(cursor or 0)
        page_no = i // self.page_size + 1
        if self.fail_page == page_no:
            raise OSError("provider error")
        out = {"project": "someone-else" if self.foreign else self.project, "scope": {"kinds": self.kinds}, "resources": [dict(r) for r in self.res[i:i + self.page_size]]}
        if self.repeat_page == page_no:
            out["next"] = str(i)                                         # points back at itself: the listing loops
        elif self.drop_next_on != page_no:
            out["next"] = str(i + self.page_size) if i + self.page_size < len(self.res) else None
        return out

    def list_project(self, project):
        return collect(self.fetch_page, project, self.expected)

    def delete(self, project, kind, rid):
        self.deleted.append((project, kind, rid))
        self.res = [r for r in self.res if (r["project"], r["kind"], r["id"]) != (project, kind, rid)]
