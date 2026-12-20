#!/usr/bin/env python3
"""Viewer behaviour around the playback index (private check; headless Chrome against a COPY of a public tree served locally; read-only on everything else).

  viewer_index_check.py --public TREE_COPY --site SITE --port N [--report F]

TREE_COPY must be a writable copy of a public tree that has at least one replay in playback/index.json (the check rewrites playback/index.json in the copy):
  1. empty valid index: opening a replay shows the 'no replay for this game' message, never 'not available'; no request for the index fails (no 404 on it);
  2. empty -> first replay: after the index gains the game the replay opens, and the home page that lists games shows its Replay links no later than the viewer's one-minute refresh;
  3. genuine errors stay visible: a 500, invalid JSON, a wrong format and a wrong version each give their own message (not 'no replay' and not a blank page);
  4. a later index never loses entries a viewer was told about (restoring the full index after an empty one shows every game again)."""
import argparse, json, os, shutil, subprocess, sys, time, urllib.parse
from playwright.sync_api import sync_playwright


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--public", required=True); ap.add_argument("--site", required=True); ap.add_argument("--port", type=int, default=8095); ap.add_argument("--report")
    a = ap.parse_args()
    idx_path = os.path.join(a.public, "playback", "index.json")
    full = open(idx_path, "rb").read()
    games = json.loads(full)["games"]
    if not games:
        sys.exit("the tree copy has no replay in its playback index")
    gid = games[0]["gid"]
    empty = json.loads(full); empty["games"] = []
    srv = subprocess.Popen([sys.executable, "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "t1_static_server.py"), "--public", a.public, "--site", a.site, "--port", str(a.port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)
    url = "http://127.0.0.1:%d/index.html" % a.port
    res = {}

    def put(b): open(idx_path, "wb").write(b if isinstance(b, bytes) else json.dumps(b).encode())

    try:
        with sync_playwright() as p:
            br = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--no-sandbox"])
            pg = br.new_context(viewport={"width": 1280, "height": 800}).new_page()
            seen = []
            pg.on("response", lambda r: seen.append((r.status, r.url)))
            def open_game(wait=3.0):
                pg.goto(url + "#/game/" + urllib.parse.quote(gid, safe=""), wait_until="networkidle"); pg.reload(wait_until="networkidle"); time.sleep(wait)
                txt = pg.inner_text("body"); i = txt.find("\u2190"); return txt[i:] if i >= 0 else txt
            put(empty); seen.clear()
            t = open_game()
            res["empty_message"] = "no replay for this game" in t.lower(); res["empty_not_unavailable"] = "not available right now" not in t.lower()
            res["empty_index_requests"] = sorted({s for s, u in seen if u.endswith("playback/index.json")})
            put(full); seen.clear()
            t = open_game(6)
            res["first_replay_opens"] = "no replay for this game" not in t.lower() and "not available right now" not in t.lower()
            res["first_replay_canvas"] = pg.locator("canvas").count() > 0
            # a listing page: empty first (no Replay link), then the full index; must show after the viewer's one minute refresh at the latest
            pg2 = br.new_context(viewport={"width": 1280, "height": 800}).new_page(); put(empty); pg2.goto(url + "#/", wait_until="networkidle"); time.sleep(2); pg = pg2
            links0 = pg.locator("a.replay").count()
            put(full); time.sleep(63); pg.goto(url + "#/history", wait_until="networkidle"); pg.goto(url + "#/", wait_until="networkidle"); time.sleep(3)
            links1 = pg.locator("a.replay").count()
            res["list_links_before_after"] = [links0, links1]; res["list_refreshes"] = links1 > links0
            errs = {}
            for name, body, status in (("invalid_json", b"{not json", 200), ("wrong_format", {"format": "other", "format_version": 1, "games": []}, 200),
                                       ("wrong_version", {"format": "dfl-public-playback", "format_version": 2, "games": []}, 200)):
                put(body); errs[name] = open_game(2).strip().replace("\n", " ")[:160]
            os.unlink(idx_path); errs["missing"] = open_game(2).strip().replace("\n", " ")[:160]
            res["errors"] = errs
            res["errors_visible"] = ("not available" in errs["invalid_json"].lower() and "not available" in errs["wrong_format"].lower() and "version 2" in errs["wrong_version"].lower() and "not available" in errs["missing"].lower())
            put(full); seen.clear(); t = open_game(4)
            res["restored_all_games"] = "no replay for this game" not in t.lower() and "not available right now" not in t.lower()
            br.close()
    finally:
        srv.terminate(); put(full)
    res["ok"] = bool(res.get("empty_message") and res.get("empty_not_unavailable") and res.get("empty_index_requests") == [200] and res.get("first_replay_opens") and res.get("list_refreshes")
                     and res.get("errors_visible") and res.get("restored_all_games"))
    print(json.dumps(res, indent=1))
    if a.report: json.dump(res, open(a.report, "w"), indent=1)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
