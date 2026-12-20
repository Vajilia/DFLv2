#!/usr/bin/env python3
"""Film the 3D toy for a private preview (software WebGL, headless Chrome): the page's clock is stepped and one JPEG is taken per frame, then encoded once.
python3 capture3d.py --url http://127.0.0.1:PORT/index.html --out DIR  -> DIR/preview.mp4, DIR/sacramento_demo.png, DIR/frame_*.jpg (kept in DIR/frames)"""
import argparse, json, os, subprocess, sys, time
from playwright.sync_api import sync_playwright

ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--enable-webgl"]
FPS = 15


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--url", required=True); ap.add_argument("--out", required=True); a = ap.parse_args()
    fr = os.path.join(a.out, "frames"); os.makedirs(fr, exist_ok=True); n = [0]
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=ARGS)
        pg = br.new_page(viewport={"width": 960, "height": 540}); pg.goto(a.url, wait_until="networkidle")
        for _ in range(100):
            if pg.evaluate("() => !!(window.__v3d && window.__v3d.state && window.__v3d.state().gid && !window.__v3d.state().loading)"): break
            time.sleep(.2)
        shot = lambda: (pg.screenshot(path=os.path.join(fr, "f%05d.jpg" % n[0]), type="jpeg", quality=82), n.__setitem__(0, n[0] + 1))
        def film(t0, t1, hold_label=None):
            t = t0
            while t < t1:
                pg.evaluate("t => window.__v3d.at(t)", t); time.sleep(0.03); shot(); t += 1.0 / FPS
        info = pg.evaluate("() => window.__v3d.playsInfo()")
        # the scoring pair: a traced play followed by an untraced scoring card
        pairs = [i for i in range(1, len(info)) if not info[i]["traced"] and info[i - 1]["traced"] and info[i]["kind"] and "touchdown" in str(info[i]["kind"]).lower()]
        i = pairs[0] - 1 if pairs else 10
        seg = pg.evaluate("i => window.__v3d.segTimes(i)", i)
        film(seg["start"] - 0.0, seg["card_end"] + 0.5)
        pg.evaluate("window.__v3d.setGame('S001/reg:w01:g03')"); time.sleep(2.0)
        pg.evaluate("() => window.__v3d.at(0)"); film(0.0, 7.0)
        pg.evaluate("window.__v3d.setGame('DEMO/sac-field')"); time.sleep(2.0)
        pg.evaluate("window.__v3d.seek(4,'huddle',0.9)"); time.sleep(0.5); pg.screenshot(path=os.path.join(a.out, "sacramento_demo.png"))
        film(pg.evaluate("window.__v3d.state().t"), pg.evaluate("window.__v3d.state().t") + 2.0)
        br.close()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", os.path.join(fr, "f%05d.jpg"), "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p", "-movflags", "+faststart", os.path.join(a.out, "preview.mp4")], check=True)
    print(json.dumps({"frames": n[0], "seconds": round(n[0] / FPS, 1)}))


if __name__ == "__main__":
    sys.exit(main())
