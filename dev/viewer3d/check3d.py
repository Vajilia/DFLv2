#!/usr/bin/env python3
"""Browser checks for the 3D toy (private; headless Chrome, software WebGL): python3 check3d.py --url http://127.0.0.1:8097/index.html [--report F] [--shots DIR]
Screenshots are taken with the heads-up display hidden whenever a Sacramento field is shown, so no score appears in them."""
import argparse, json, sys, time
from playwright.sync_api import sync_playwright

ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--enable-webgl"]


def ruby_pixels(png_path):
    from PIL import Image
    im = Image.open(png_path).convert("RGB"); px = im.load(); n = 0
    for y in range(0, im.height, 2):
        for x in range(0, im.width, 2):
            r, g, b = px[x, y]
            if r > 90 and g < 55 and b < 70 and r > 2 * g: n += 1
    return n


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--url", required=True); ap.add_argument("--report"); ap.add_argument("--shots", default="/tmp/v3d_shots"); a = ap.parse_args()
    import os; os.makedirs(a.shots, exist_ok=True)
    res = {"checks": {}}; ck = res["checks"]
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=ARGS)
        ctx = br.new_context(viewport={"width": 1280, "height": 720}, accept_downloads=False); pg = ctx.new_page()
        errs, reqs, bad = [], [], []
        pg.on("console", lambda m: errs.append(m.text[:200]) if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: errs.append("pageerror " + str(e)[:200]))
        pg.on("request", lambda r: reqs.append((r.method, r.url)))
        pg.on("response", lambda r: bad.append((r.status, r.url[-60:])) if r.status >= 400 else None)
        pg.goto(a.url, wait_until="networkidle"); ready = False
        for _ in range(150):
            try: ready = pg.evaluate("() => !!(window.__v3d && window.__v3d.state() && window.__v3d.state().gid)")
            except Exception: ready = False
            if ready: break
            time.sleep(.2)
        S = lambda: pg.evaluate("window.__v3d.state()")
        nonfav = [b for b in bad if "favicon" not in b[1]]
        ck["loads_without_errors"] = not nonfav and not [e for e in errs if "GL Driver" not in e and "Failed to load resource" not in e]
        res["only_404_is_favicon"] = bool(bad) and not nonfav
        res["console"] = errs[:5]; res["bad_responses"] = bad[:5]
        ck["read_only_same_origin"] = all(m == "GET" and u.startswith(a.url.rsplit("/", 1)[0]) for m, u in reqs)
        games = [u for _m, u in reqs if "/games/" in u]
        ck["one_game_file_requested_at_start"] = len(games) == 1
        ck["placeholder_note_visible"] = "placeholder" in pg.inner_text("body").lower()
        pg.evaluate("window.__v3d.seek(0,'huddle',0.5)"); time.sleep(.1)
        ticks = pg.evaluate("[...document.querySelectorAll('#ticker button')].map(b=>[b.className,b.textContent])")
        ck["ticker_shows_no_final_scores"] = len(ticks) > 40 and all(not any(ch.isdigit() for ch in t) for c, t in ticks if c != "on") and sum(1 for c, _ in ticks if c == "on") == 1
        res["ticker_sample"] = ticks[:2]
        # orientation over the whole first game: both offences, every quarter
        info = pg.evaluate("window.__v3d.playsInfo()")
        seen = {"away": 0, "home": 0}; periods = set(); wrong = []
        for pi in info:
            if not pi["traced"]: continue
            pg.evaluate("window.__v3d.seek(%d,'huddle',0.999)" % pi["i"]); time.sleep(0.05)
            s = S()
            if s["play"] != pi["i"] or s["phase"] != "huddle": continue
            off = [q for q in s["players"] if q["team"] == pi["off"]]; de = [q for q in s["players"] if q["team"] != pi["off"]]
            mo, md = sum(q["x"] for q in off) / len(off), sum(q["x"] for q in de) / len(de)
            seen[pi["off"]] += 1; periods.add(pi["period"])
            ok = (mo < md) if pi["off"] == "away" else (mo > md)               # away attacks east: its offence stands WEST of the defence; home attacks west
            if not ok: wrong.append({"play": pi["i"], "off": pi["off"], "mo": round(mo, 1), "md": round(md, 1)})
        ck["away_east_home_west_every_play"] = not wrong and seen["away"] > 5 and seen["home"] > 5 and len(periods) >= 3
        res["orientation"] = {"plays_checked": seen, "periods": sorted(periods), "wrong": wrong[:3]}
        # downfield movement: ball gain sign during traced plays (offence moves toward its goal)
        gain = {"away": [], "home": []}
        for pi in info:
            if not pi["traced"] or pi["kind"] not in ("run", "pass"): continue
            pg.evaluate("window.__v3d.seek(%d,'hold',0.5)" % pi["i"]); s = S()
            if s["ball"]: gain[pi["off"]].append(s["ball"]["x"] - pi["los"])
        ck["ball_moves_toward_the_attacked_end_on_average"] = (sum(gain["away"]) / max(1, len(gain["away"])) > 0) and (sum(gain["home"]) / max(1, len(gain["home"])) < 0)
        res["mean_ball_gain_x"] = {k: (round(sum(v) / len(v), 2) if v else None) for k, v in gain.items()}
        # score transitions and no future text
        g = pg.evaluate("window.__v3d.state().gid")
        full = json.loads(pg.evaluate("fetch(%s).then(r=>r.text())" % json.dumps(a.url.rsplit('/', 1)[0] + "/data/index.json")))
        entry = next(e for e in full["games"] if e["gid"] == g)
        game = json.loads(pg.evaluate("fetch(%s).then(r=>r.text())" % json.dumps(a.url.rsplit('/', 1)[0] + "/data/" + entry["file"])))
        # scoring plays (touchdowns and field goals are untraced cards) of a game that has them
        def scoring(gm): 
            pl = gm["plays"]; return [i for i in range(1, len(pl) - 1) if pl[i]["score"] != pl[i - 1]["score"]]
        plays = game["plays"]; chg = scoring(game)
        trans_ok = bool(chg)
        for i in chg[:4]:
            before, after = plays[i - 1]["score"], plays[i]["score"]
            ph = "hold" if plays[i - 1].get("trace") else "card"
            pg.evaluate("window.__v3d.seek(%d,'%s',0.95)" % (i - 1, ph)); time.sleep(.12); st0 = S(); t0 = st0["scoreText"]; body0 = pg.inner_text("body") + st0["facts"]
            pg.evaluate("window.__v3d.seek(%d,'card',0.5)" % i); time.sleep(.12); st1 = S(); t1 = st1["scoreText"]
            trans_ok &= st0["play"] == i - 1 and st1["play"] == i and t0 != t1
            trans_ok &= str(before["away"]) in t0 and str(before["home"]) in t0 and str(after["away"]) in t1 and str(after["home"]) in t1
            trans_ok &= plays[i]["text"] not in body0 and plays[i]["text"] in st1["banner"]
        res["scoring_plays_tested"] = chg[:4]
        ck["score_changes_only_when_the_scoring_play_ends"] = trans_ok
        late = plays[-3]["text"]; pg.evaluate("window.__v3d.seek(2,'trace',0.5)"); time.sleep(.1)
        ck["no_later_play_text_on_screen"] = late not in pg.inner_text("body") and late not in S()["facts"]
        # identity: the same player id keeps the same placeholder look in different plays
        looks = {}; consistent = True
        for pi in [x for x in info if x["traced"]][:25]:
            pg.evaluate("window.__v3d.seek(%d,'hold',0.5)" % pi["i"]); time.sleep(.03)
            for q in S()["players"]:
                k = q["id"]; v = json.dumps(q["look"], sort_keys=True)
                if k in looks and looks[k] != v: consistent = False
                looks[k] = v
        ck["player_look_stable_per_id"] = consistent and len(looks) > 40
        # switching games, including a rapid double switch, without stale state
        others = [e["gid"] for e in full["games"] if e["gid"] != g and not e["gid"].startswith("DEMO")][:2]
        pg.evaluate("window.__v3d.seek(10,'trace',0.5)"); time.sleep(.1)
        pg.evaluate("(g)=>{window.__v3d.setGame(g[0]); window.__v3d.setGame(g[1]);}", others); time.sleep(2.0)
        s = S(); ck["switch_lands_on_the_last_choice_fresh"] = s["gid"] == others[1] and s["play"] == 0 and s["t"] < 3 and pg.inner_text("#ticker button.on") != ""
        ids_new = {q["id"] for q in s["players"]}; ck["no_players_of_the_old_game"] = not (ids_new & set(looks))
        pg.click("#ticker button[data-gid='%s']" % g); time.sleep(1.5); ck["ticker_click_switches"] = S()["gid"] == g
        # fullscreen
        pg.click("#full"); time.sleep(.6); fs_in = S()["fullscreen"]; pg.click("#full"); time.sleep(.6); fs_out = not S()["fullscreen"]
        ck["fullscreen_enter_and_exit"] = fs_in and fs_out
        ck["controls_present"] = all(pg.locator(x).count() == 1 for x in ("#scoreboard", "#ticker", "#facts", "#banner", "#play", "#full", "#cam"))
        # pause / resume
        pg.evaluate("window.__v3d.resume()"); t0 = S()["t"]; time.sleep(1.0); t1 = S()["t"]; pg.click("#play"); ta = S()["t"]; time.sleep(.8); tb = S()["t"]
        ck["play_pause"] = t1 > t0 and abs(tb - ta) < 0.01
        # field style: a Sacramento home field shows ruby lettering and hexagons, another field does not (HUD hidden in these shots)
        pg.add_style_tag(content="#scoreboard,#ticker,#banner,#facts,#note,#controls{display:none!important}") if False else None
        pg.evaluate("window.__v3d.setGame('DEMO/sac-field')"); time.sleep(2.0)
        pg.evaluate("document.querySelectorAll('#scoreboard,#ticker,#banner,#facts,#note,#controls').forEach(e=>e.style.visibility='hidden')")
        pg.click("body", position={"x": 5, "y": 5}) if False else None
        for _ in range(2): pg.evaluate("document.getElementById('cam').click()")
        pg.evaluate("window.__v3d.seek(4,'huddle',0.5)"); time.sleep(.6); sac = a.shots + "/sac_top.png"; pg.screenshot(path=sac)
        ck["sacramento_field_home_is_SAC"] = S()["fieldHome"] == "SAC"
        pg.evaluate("document.querySelectorAll('#ticker,#scoreboard').forEach(e=>e.style.visibility='visible')")
        pg.evaluate("document.querySelectorAll('#scoreboard,#ticker,#banner,#facts,#note,#controls').forEach(e=>e.style.visibility='')")
        pg.evaluate("window.__v3d.setGame(%s)" % json.dumps(g)); time.sleep(2.0)
        pg.evaluate("document.querySelectorAll('#scoreboard,#ticker,#banner,#facts,#note,#controls').forEach(e=>e.style.visibility='hidden')")
        pg.evaluate("window.__v3d.seek(4,'huddle',0.5)"); time.sleep(.6); oth = a.shots + "/other_top.png"; pg.screenshot(path=oth)
        rs, ro = ruby_pixels(sac), ruby_pixels(oth); res["ruby_pixels"] = {"sacramento_field": rs, "other_field": ro}
        ck["ruby_marks_only_on_the_sacramento_field"] = rs > 600 and ro < rs / 5
        pg.evaluate("document.querySelectorAll('#scoreboard,#ticker,#banner,#facts,#note,#controls,#demo').forEach(e=>e.style.visibility='')")
        # the relabelled demonstration game says so persistently; other games do not
        pg.evaluate("window.__v3d.setGame('DEMO/sac-field')"); time.sleep(1.5)
        lab1 = pg.evaluate("window.__v3d.demoLabel()"); pg.evaluate("window.__v3d.seek(4,'huddle',0.5)"); time.sleep(.3); lab2 = pg.evaluate("window.__v3d.demoLabel()")
        vis = pg.evaluate("(()=>{const e=document.getElementById('demo');const r=e.getBoundingClientRect();return getComputedStyle(e).display!=='none'&&r.width>0})()")
        pg.evaluate("window.__v3d.setGame(%s)" % json.dumps(g)); time.sleep(1.5)
        ck["demo_label_persistent_on_the_relabelled_game_only"] = lab1 == lab2 == "Sacramento field demo \u2014 simulated matchup relabelled" and vis and pg.evaluate("window.__v3d.demoLabel()") == ""
        # stale UI is cleared at once on a switch, a failed fetch is local and retryable, a stale failure says nothing, pause button stays in step
        victim = others[0]; ent = next(e for e in full["games"] if e["gid"] == victim); fail = {"on": True}
        def route(r):
            if fail["on"] and ent["file"].split("/")[-1] in r.request.url: r.abort()
            else: r.continue_()
        pg.route("**/games/*", route)
        pg.evaluate("window.__v3d.seek(10,'trace',0.5)"); time.sleep(.1)
        pg.evaluate("window.__v3d.setGame(%s)" % json.dumps(victim)); time.sleep(.5)
        st = S(); ok = pg.inner_text("#facts") == "" and pg.inner_text("#scoreboard") == "" and pg.inner_text("#banner") == "" and st["players"] == [] and st["gid"] == victim
        ok &= pg.evaluate("window.__v3d.retryVisible()") and "could not load" in pg.inner_text("#status") and pg.inner_text("#play") == "Play"
        ck["failed_fetch_clears_the_old_game_and_offers_retry"] = bool(ok)
        fail["on"] = False; pg.click("#retry"); time.sleep(2.0)
        ck["retry_recovers"] = S()["gid"] == victim and S()["play"] == 0 and not pg.evaluate("window.__v3d.retryVisible()") and pg.inner_text("#play") == "Pause"
        fail["on"] = True; pg.evaluate("window.__v3d.setGame('DEMO/sac-field')"); pg.evaluate("window.__v3d.setGame(%s)" % json.dumps(victim)); pg.evaluate("window.__v3d.setGame(%s)" % json.dumps(g)); time.sleep(2.5)
        ck["a_stale_failure_does_not_override_the_last_choice"] = S()["gid"] == g and not pg.evaluate("window.__v3d.retryVisible()") and "could not" not in pg.inner_text("#status")
        fail["on"] = False; pg.unroute("**/games/*")
        # bounded GPU resources over many switches
        gids = [e["gid"] for e in full["games"] if not e["gid"].startswith("DEMO")][:6]
        pg.evaluate("window.__v3d.setGame(%s)" % json.dumps(gids[0])); time.sleep(1.2); pg.evaluate("window.__v3d.seek(10,'trace',0.5)"); time.sleep(.2); m0 = pg.evaluate("window.__v3d.memory()")
        for k in range(30):
            pg.evaluate("window.__v3d.setGame(%s)" % json.dumps(gids[k % 6])); time.sleep(.5)
            pg.evaluate("window.__v3d.seek(%d,'trace',0.5)" % (6 + k % 5)); time.sleep(.05)
        time.sleep(.5); m1 = pg.evaluate("window.__v3d.memory()"); res["gpu_memory"] = {"after_first": m0, "after_30_switches": m1}
        ck["gpu_resources_bounded_over_30_switches"] = m1["geometries"] <= m0["geometries"] + 1 and m1["textures"] <= m0["textures"] + 4 and m1["children"] <= m0["children"] + 1
        pg.evaluate("window.__v3d.setGame(%s)" % json.dumps(g)); time.sleep(1.5)
        # narrow screen
        pg.evaluate("document.querySelectorAll('#scoreboard,#ticker,#banner,#facts,#note,#controls').forEach(e=>e.style.visibility='')")
        pg.set_viewport_size({"width": 390, "height": 844}); time.sleep(1.0)
        box = pg.evaluate("(()=>{const r=document.getElementById('scoreboard').getBoundingClientRect(); const c=document.getElementById('controls').getBoundingClientRect(); return [r.left,r.right,innerWidth,c.bottom,innerHeight]})()")
        ck["narrow_screen_layout_fits"] = box[0] >= 0 and box[1] <= box[2] + 1 and box[3] <= box[4] + 1
        pg.evaluate("document.querySelectorAll('#scoreboard,#ticker,#banner,#facts,#note,#controls').forEach(e=>e.style.visibility='hidden')")
        pg.screenshot(path=a.shots + "/narrow.png")
        from PIL import Image
        im = Image.open(a.shots + "/narrow.png").convert("L"); ck["narrow_canvas_not_blank"] = len(set(im.resize((40, 80)).getdata())) > 15
        br.close()
        nb = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--no-sandbox", "--disable-gpu", "--disable-3d-apis", "--disable-webgl", "--disable-software-rasterizer"])
        np_ = nb.new_page(viewport={"width": 960, "height": 540}); np_.goto(a.url, wait_until="networkidle"); time.sleep(1.0)
        fb = np_.evaluate("(()=>{const f=document.getElementById('fallback');const c=document.getElementById('gl');return {shown:!f.hidden&&f.getBoundingClientRect().width>0,text:f.textContent,canvas:getComputedStyle(c).display}})()")
        ck["no_webgl_shows_a_message_not_a_blank_canvas"] = fb["shown"] and "WebGL" in fb["text"] and fb["canvas"] == "none"
        nb.close()
    res["ok"] = all(ck.values()); print(json.dumps(res, indent=1))
    if a.report: json.dump(res, open(a.report, "w"), indent=1)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
