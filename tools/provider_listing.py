"""The provider adapter's LISTING rule, designed and tested against local fixtures only (no provider is contacted).

The teardown model (tools/teardown_model.py) may treat a server as removed, or a project as clean, only on a COMPLETE listing of the plan's own project. A real adapter supplies `fetch_page(cursor)`
(one HTTP page of the provider's project-scoped listing) and this collector decides whether what it saw can be called complete:

  fetch_page(cursor) -> {"project": P, "scope": {"kinds": [...]}, "resources": [{"project", "kind", "id"}...], "next": CURSOR | None}

`next` must be PRESENT: None means "this was the last page"; a missing key means the adapter does not know, and that is incomplete. The result is
  {"project": P, "complete": True|False, "resources": [...everything seen...], "problems": [...why it is not complete...]}.
It is INCOMPLETE (so unknown: it blocks both the source-removed bypass and declaring cleanup complete) if any page fails or raises; a cursor repeats (a loop, or the same page served twice);
a page names another project or a resource of another project; the scope the token could see does not cover every kind the plan records; a page omits `next`; the same resource appears twice with
different content; or more than `max_pages` pages come back. A source on the LAST page is therefore found, and a listing that stopped early is never called complete.
"""


def collect(fetch_page, project, expected_kinds, max_pages=50):
    seen, problems, resources, cursor, visited = {}, [], [], None, set()
    for n in range(max_pages):
        if cursor in visited:
            problems.append("a page cursor repeated (the listing loops or served a page twice)")
            break
        visited.add(cursor)
        try:
            page = fetch_page(cursor)
        except Exception as e:  # noqa: BLE001
            problems.append("page %d failed (%s)" % (n + 1, type(e).__name__))
            break
        if not isinstance(page, dict) or page.get("project") != project:
            problems.append("page %d is not a listing of project %r" % (n + 1, project))
            break
        kinds = set((page.get("scope") or {}).get("kinds") or [])
        if not set(expected_kinds) <= kinds:
            problems.append("page %d: the credential's scope does not cover %s" % (n + 1, ", ".join(sorted(set(expected_kinds) - kinds))))
            break
        for r in page.get("resources") or []:
            if r.get("project") != project:
                problems.append("page %d holds a resource of another project" % (n + 1))
                break
            k = (r["project"], r["kind"], r["id"])
            if k in seen and seen[k] != r:
                problems.append("a resource appeared twice with different content")
                break
            if k not in seen:
                seen[k] = r
                resources.append(dict(r))
        if problems:
            break
        if "next" not in page:
            problems.append("page %d does not say whether it is the last" % (n + 1))
            break
        if page["next"] is None:
            return {"project": project, "complete": True, "resources": resources, "problems": []}
        cursor = page["next"]
    else:
        problems.append("more than %d pages" % max_pages)
    return {"project": project, "complete": False, "resources": resources, "problems": problems}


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
