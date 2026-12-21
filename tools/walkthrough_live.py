#!/usr/bin/env python3
"""A short LIVE-CONTROLS recording on disposable data (not part of the league, never the owner season).

Real processes: the broadcast daemon (broadcast_run.py run), the monitor (rehearsal_check.py watch, which writes the heartbeat), the owner control page (owner_control.py code, loopback, token)
and the viewer page (site/assets/broadcast.js) in a headless browser. The owner presses the REAL Pause and Resume buttons. Nothing edits the clock during the recording.
Stand-ins, labelled on every frame: the data (placeholder teams "Demo Team A/B", a disposable fixture game); no sign-in gate is used here (the owner page is opened on loopback with its token, typed
into a masked box and never shown).

  python3 -I tools/walkthrough_live.py --out DIR            # needs playwright and ffmpeg; takes about six minutes; writes DIR/live_controls.mp4 and DIR/frames/
Everything it creates is under a fresh directory made by this run; it stops only the processes it started.
"""
import argparse
import copy
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("src", "tools", "tests"):
    sys.path.insert(0, str(ROOT / p))
from dflsite import broadcast as B  # noqa: E402
import broadcast_demo as D  # noqa: E402
import owner_control as OCT  # noqa: E402
import test_season as TS  # noqa: E402

BANNER = "DEMO DATA  -  DISPOSABLE FIXTURE  -  NOT THE OWNER SEASON  -  real daemon, monitor and owner controls"
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")


REAL_FIXTURE_GAME = TS.fixture_game


def placeholder_game(gid):
    g = REAL_FIXTURE_GAME(gid)
    g["teams"] = {"away": {"abbr": "DMA", "name": "Demo Team A", "colors": ["#8A8F98", "#3B4048", "#C9CDD3"]},
                  "home": {"abbr": "DMB", "name": "Demo Team B", "colors": ["#6E8B74", "#2F4234", "#BFD3C3"]}}
    full = json.loads((TS.FIX / json.loads((TS.FIX / "index.json").read_text())["games"][0]["file"]).read_text())
    g["plays"] = copy.deepcopy(full["plays"][:100])
    for p in g["plays"]:
        p["text"] = "Demo play %d" % p["i"]
    g["final"] = dict(g["plays"][-1]["score"])
    g["winner"] = "home" if g["final"]["home"] > g["final"]["away"] else "away"
    g["tie"] = g["final"]["home"] == g["final"]["away"]
    g["traced_plays"] = sum(bool(p["trace"]) for p in g["plays"])
    return g


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    from playwright.sync_api import sync_playwright
    from PIL import Image, ImageDraw, ImageFont

    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    frames = out / "frames"
    frames.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="walklive-", dir=str(out)))
    root, pub, guard, ev = tmp / "root", tmp / "public", tmp / "guard", tmp / "evidence"
    for d in (root, pub, guard, ev):
        d.mkdir()
    TS.fixture_game = placeholder_game
    rig = TS.Rig(str(root), w0=100)
    store = Path(rig.store)
    subprocess.run([sys.executable, "-I", str(ROOT / "tools/owner_control.py"), "init", "--root", str(root)], check=True, cwd=ROOT, env=ENV, capture_output=True)
    token = Path(OCT.default_token_file(str(root))).read_text().strip()
    procs = {}

    def spawn(name, args):
        procs[name] = subprocess.Popen(args, cwd=ROOT, env=ENV, stdout=open(tmp / (name + ".log"), "ab"), stderr=subprocess.STDOUT, start_new_session=True)

    def clock():
        try:
            return json.loads((pub / "broadcast" / "clock.json").read_text())
        except Exception:
            return None

    def pos():
        c = clock()
        if not c:
            return None
        return c["anchor_pos"] + ((time.time() - c["anchor_wall"]) if c["state"] == "running" else 0.0)

    try:
        spawn("monitor", [sys.executable, "-I", "tools/rehearsal_check.py", "watch", "--root", str(root), "--public", str(pub), "--guard", str(guard), "--log", str(tmp / "watch.jsonl"),
                          "--evidence", str(ev), "--every", "5", "--min-free-gb", "0.2"])
        t0 = time.time()
        while not (guard / "heartbeat").exists() and time.time() - t0 < 60:
            time.sleep(1)
        g = subprocess.run([sys.executable, "-I", "tools/broadcast_run.py", "gate", "--root", str(root), "--public", str(pub), "--guard", str(guard), "--evidence", str(ev)], cwd=ROOT, env=ENV, capture_output=True, text=True)
        if g.returncode:
            raise SystemExit("gate refused: " + (g.stdout + g.stderr)[-300:])
        spawn("daemon", [sys.executable, "-I", "tools/broadcast_run.py", "run", "--root", str(root), "--public", str(pub), "--deadline", str(time.time() + 1500), "--max-public-gb", "1", "--guard", str(guard)])

        # the viewer site and the owner page, both on loopback
        class Handler(D.Handler):
            public = str(pub)

            def _file(self):
                path = self.path.split("?", 1)[0]
                if path == "/":
                    return str(ROOT / "site/index.html")
                if path == "/assets/config.js":
                    return str(tmp / "config.js")
                if path.startswith("/assets/"):
                    name = path[len("/assets/"):]
                    parts = name.split("/")
                    if all(x and not x.startswith(".") for x in parts) and len(parts) <= 3 and (ROOT / "site/assets" / name).is_file():
                        return str(ROOT / "site/assets" / name)
                    return None
                return super()._file()

            def do_GET(self, head=False):
                try:
                    full = self._file()
                    if full and full.endswith(".css"):
                        raw = Path(full).read_bytes()
                        self.send_response(200)
                        self.send_header("Content-Type", "text/css")
                        self.send_header("Content-Length", str(len(raw)))
                        self.end_headers()
                        if not head:
                            self.wfile.write(raw)
                    else:
                        super().do_GET(head)
                except (BrokenPipeError, ConnectionResetError):
                    pass
        (tmp / "config.js").write_text('window.DFL_CONFIG={broadcastOnly:true,broadcast:"/broadcast/"};')
        site = D.Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=site.serve_forever, daemon=True).start()
        vurl = "http://127.0.0.1:%d/" % site.server_address[1]
        osrv, _ = OCT.build_server(str(store), str(pub), str(guard), OCT.default_token_file(str(root)), 0, viewer_url=vurl + "#/watch", run="")
        threading.Thread(target=osrv.serve_forever, daemon=True).start()
        ourl = "http://127.0.0.1:%d" % osrv.server_address[1]
        (tmp / "config.js").write_text('window.DFL_CONFIG={broadcastOnly:true,broadcast:"/broadcast/",ownerOrigin:"%s"};' % ourl)

        # wait for the offseason to end; the recording starts a few seconds before the first game is on the air
        t0 = time.time()
        while (pos() or 0) < rig.t["w0"] - 5 and time.time() - t0 < 200:
            time.sleep(1)
        if (pos() or 0) < rig.t["w0"] - 5:
            raise SystemExit("the daemon's clock did not reach the window: " + str(clock()))

        shots = []
        t_start = time.time()

        def note(s):
            print("%6.1f %s" % (time.time() - t_start, s), flush=True)
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            ctx = br.new_context(viewport={"width": 760, "height": 1000})
            o = ctx.new_page()
            o.goto(ourl + "/")
            o.fill("#token", token)
            o.click("#auth button")
            o.wait_for_selector("#panel", state="visible", timeout=15000)
            with o.expect_popup() as pop:
                o.click("#openviewer")
            v = pop.value
            v.wait_for_selector(".broadcast", timeout=20000)
            v.wait_for_function("DFL_VIEWER.broadcast().state().position !== null", timeout=20000)
            o.wait_for_selector('#pairing:has-text("Paired")', timeout=15000)
            font = lambda s, b=False: ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf" % ("-Bold" if b else ""), s)
            state = {"caption": "", "n": 0}

            def frame():
                try:
                    vi = Image.open(__import__("io").BytesIO(v.screenshot())).convert("RGB")
                    oi = Image.open(__import__("io").BytesIO(o.screenshot())).convert("RGB")
                except Exception as e:  # noqa: BLE001
                    note("frame skipped: %s" % type(e).__name__)
                    return
                W, H = 1560, 1180
                im = Image.new("RGB", (W, H), (10, 18, 16))
                d = ImageDraw.Draw(im)
                d.rectangle([0, 0, W, 40], fill=(120, 80, 0))
                d.text((W // 2, 20), BANNER, font=font(19, True), fill=(255, 226, 140), anchor="mm")
                d.text((20, 50), "VIEWER (what a watcher sees)", font=font(18, True), fill=(205, 220, 212))
                d.text((800, 50), "OWNER PAGE (real Pause / Resume buttons)", font=font(18, True), fill=(205, 220, 212))
                im.paste(vi.crop((0, 0, 760, 1000)), (20, 80))
                im.paste(oi.crop((0, 0, 760, 1000)), (800, 80))
                c = clock()
                p = pos()
                d.text((20, 1092), "published clock: %s, position %s s    |    %s" % (c["state"] if c else "?", "%.1f" % p if p is not None else "?", time.strftime("%H:%M:%S")), font=font(20), fill=(255, 255, 255))
                d.text((20, 1130), state["caption"], font=font(20, True), fill=(255, 226, 140))
                im.save(frames / ("f%05d.jpg" % state["n"]), quality=80)
                state["n"] += 1

            def hold(seconds, caption=None, until=None):
                if caption is not None:
                    state["caption"] = caption
                    note(caption)
                end = time.time() + seconds
                while time.time() < end:
                    frame()
                    time.sleep(0.12)
                    if until and until():
                        return True
                return until() if until else None

            def vpos():
                return v.evaluate("DFL_VIEWER.broadcast().state().position")

            while (pos() or 0) < rig.t["w0"] + 3:
                time.sleep(0.5)
            hold(12, "1. The game is on the air and the clock advances (real daemon).")
            p_before = vpos()
            o.click("#pause")
            hold(40, "2. Owner presses Pause: the request is recorded, then the daemon confirms.", until=lambda: o.inner_text("#conf").strip() not in ("not yet", ""))
            conf = o.inner_text("#conf").strip()
            hold(10, "3. Confirmed by the broadcast (%s). The viewer's position stops." % conf)
            p1 = vpos()
            hold(12, "4. Ten more seconds: the viewer's position does not move.")
            p2 = vpos()
            enabled = o.is_enabled("#resume")
            hold(6, "5. Resume is enabled (the monitor's heartbeat is fresh)." if enabled else "5. Resume is NOT enabled.")
            result = {"position_before_pause": p_before, "position_after_confirm": p1, "position_ten_seconds_later": p2, "resume_enabled": enabled, "confirmed_text": conf}
            if enabled:
                o.click("#resume")
                p3 = None

                def moved():
                    nonlocal p3
                    p3 = vpos()
                    return p3 is not None and p2 is not None and p3 > p2 + 2
                ok = hold(40, "6. Owner presses Resume: the daemon confirms and playback continues from the paused position.", until=moved)
                hold(12, "7. Playback continues.")
                result.update(position_after_resume=vpos(), moved_after_resume=bool(ok))
            br.close()
        result["frames"] = state["n"]
        dur = time.time() - t_start
        fps = max(1.0, state["n"] / dur)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "%.3f" % fps, "-i", str(frames / "f%05d.jpg"), "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", str(out / "live_controls.mp4")], check=True)
        result["seconds"] = round(dur, 1)
        result["fps"] = round(fps, 2)
        (out / "live_controls.json").write_text(json.dumps(result, indent=1))
        print(json.dumps(result, indent=1))
    finally:
        for n, pr in procs.items():
            try:
                os.killpg(pr.pid, signal.SIGTERM)
            except Exception:  # noqa: BLE001
                pass
        for n, pr in procs.items():
            try:
                pr.wait(timeout=15)
            except Exception:  # noqa: BLE001
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
