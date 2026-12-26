#!/usr/bin/env python3
"""Two viewers, one broadcast, through REAL local Caddy: how far apart do they show the position, and how far from the truth? (offline; needs Caddy, Playwright and Chromium)

  sync_matrix.py --caddy BIN --sync new|legacy [--delay none|req|resp|both] [--delay-ms 300] [--steady-s 40] --out RESULT.json

One run starts the demo broadcast daemon on a scratch store, real Caddy serving its public tree (`file_server`, so the Date header is Caddy's, as in production) and, in front of
Caddy, a small proxy that delays only clock.json (a random time up to --delay-ms on the request side, the response side, or both: the Date second is stamped by Caddy in between).
Two Chromium contexts open the demo page (viewer 2 joins late); `--sync legacy` loads the page with ?sync=date, the old single-sample estimate, `new` the interval estimate.
Measured, thresholds of tests/e2e_broadcast_demo.py untouched and not applied here:
  steady   every 0.25 s for --steady-s: |position 1 - position 2|, each viewer's error against the truth (computed from clock.json and this machine's clock: the same machine, so
           the true offset is 0), and how often the two viewers show a different play or a different scoreboard (a scoring boundary is a moment the scoreboard changes);
  resume   pause, resume, and at +1, +4, +8 s each viewer's error against the truth and against ITS OWN paused position plus the true time since the resume.
Prints and writes one JSON document (no results of any league: the demo plays a disposable game)."""
import argparse
import http.client
import http.server
import json
import os
import random
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
TOOL = os.path.join(ROOT, "tools", "broadcast_demo.py")
WEB = os.path.join(ROOT, "tools", "broadcast_demo_web")


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class DelayProxy(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

    def __init__(self, port, upstream, mode, max_ms):
        self.upstream, self.mode, self.max_s = upstream, mode, max_ms / 1000.0
        super().__init__(("127.0.0.1", port), self.make_handler())

    def make_handler(self):
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                delayed = self.path.split("?")[0].endswith("/clock.json")
                if delayed and outer.mode in ("req", "both"):
                    time.sleep(random.uniform(0, outer.max_s))
                c = http.client.HTTPConnection("127.0.0.1", outer.upstream, timeout=30)
                c.request("GET", self.path, headers={k: v for k, v in self.headers.items() if k.lower() not in ("host", "connection")})
                r = c.getresponse(); body = r.read(); c.close()
                if delayed and outer.mode in ("resp", "both"):
                    time.sleep(random.uniform(0, outer.max_s))
                self.send_response_only(r.status)                 # no second Date/Server header: Caddy's Date is the one the viewer must see
                for k, v in r.getheaders():
                    if k.lower() not in ("transfer-encoding", "connection", "content-length"):
                        self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        return H


def truth(base_direct):
    """The true broadcast position now, from clock.json read straight from Caddy and this machine's clock (the same machine as the server)."""
    import urllib.request
    c = json.load(urllib.request.urlopen(base_direct + "/broadcast/clock.json"))
    if c["state"] != "running":
        return c["anchor_pos"]
    now = time.time()
    limit = min(c["lease_until"], c["anchor_wall"] + c["ready_until"] - c["anchor_pos"] if c.get("ready_until") is not None else float("inf"))
    return c["anchor_pos"] + max(0.0, min(now, limit) - c["anchor_wall"])


def ideal(clock_json, now):
    """Where a viewer holding this clock file should be at true time `now` (same machine, so the true offset is 0): the estimate's error without the staleness of the file."""
    c = json.loads(clock_json)
    if c["state"] != "running":
        return c["anchor_pos"]
    limit = min(c["lease_until"], c["anchor_wall"] + c["ready_until"] - c["anchor_pos"]) if c.get("ready_until") is not None else c["lease_until"]
    return c["anchor_pos"] + max(0.0, min(now, limit) - c["anchor_wall"])


def stats(xs):
    xs = sorted(xs)
    if not xs:
        return None
    q = lambda p: xs[min(len(xs) - 1, int(p * len(xs)))]
    return {"n": len(xs), "p50": round(q(.5), 3), "p90": round(q(.9), 3), "p99": round(q(.99), 3), "max": round(xs[-1], 3)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--caddy", required=True); ap.add_argument("--sync", choices=("new", "legacy"), required=True)
    ap.add_argument("--delay", choices=("none", "req", "resp", "both"), default="none"); ap.add_argument("--delay-ms", type=float, default=300)
    ap.add_argument("--steady-s", type=float, default=40); ap.add_argument("--slot-s", type=float, default=150); ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    random.seed(a.seed)
    import test_broadcast as T
    from playwright.sync_api import sync_playwright
    tmp = tempfile.mkdtemp(prefix="syncmatrix-")                  # NOT under a folder named private: the Caddy root rules are not used here, but keep it plain
    procs, proxy = [], None
    try:
        game = T.export_real_game(tmp)
        store, public = os.path.join(tmp, "store"), os.path.join(tmp, "public")
        os.makedirs(store)
        gf = os.path.join(tmp, "g.json"); json.dump(game, open(gf, "w"))
        common = ["--store", store, "--public", public]
        sh = lambda *x: subprocess.run([sys.executable, "-I", TOOL, *x], capture_output=True, text=True, check=True)
        sh("prepare", *common, "--slot-s", str(a.slot_s), "--window", "8:" + gf)
        sh("start", *common, "--lease-s", "6")
        daemon = subprocess.Popen([sys.executable, "-I", TOOL, "run", *common, "--tick", "0.3", "--lease-s", "6"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        procs.append(daemon)
        cport, pport = free_port(), free_port()
        cf = os.path.join(tmp, "Caddyfile")
        open(cf, "w").write("{\n\tadmin off\n\tauto_https off\n}\n:%d {\n\tbind 127.0.0.1\n\thandle_path /demo/* {\n\t\troot * %s\n\t\tfile_server\n\t}\n\thandle {\n\t\troot * %s\n\t\tfile_server\n\t}\n}\n" % (cport, WEB, public))
        caddy = subprocess.Popen([a.caddy, "run", "--config", cf, "--adapter", "caddyfile"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        procs.append(caddy)
        direct = "http://127.0.0.1:%d" % cport
        for _ in range(60):
            try:
                import urllib.request
                urllib.request.urlopen(direct + "/broadcast/clock.json"); break
            except OSError:
                time.sleep(0.25)
        proxy = DelayProxy(pport, cport, a.delay, a.delay_ms)
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % pport
        url = base + "/demo/" + ("?sync=date" if a.sync == "legacy" else "")
        pw = sync_playwright().start()
        br = pw.chromium.launch(args=["--disable-renderer-backgrounding", "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows"])
        # the viewer's position computed NOW by the page's own pos() (not the 200 ms-old data-pos), the play and board it shows, and the clock file it holds
        read = "() => [pos(), parseInt(document.body.getAttribute('data-play')), (document.getElementById('board')||{}).textContent, JSON.stringify(clock)]"
        errors = []
        mk = lambda: (lambda pg: (pg.on("pageerror", lambda e: errors.append(str(e)[:200])), pg.on("response", lambda r: r.status >= 400 and errors.append("%d %s" % (r.status, r.url[-80:]))), pg)[2])(br.new_context().new_page())
        p1 = mk(); p1.goto(url)
        time.sleep(10)
        p2 = mk(); p2.goto(url)
        time.sleep(6)
        if os.environ.get("SM_DEBUG"):
            print("DEBUG", p1.evaluate("() => [document.body.outerHTML.slice(0,600), location.href]"), errors[:8], file=sys.stderr)
        rows, ests, t0_run = [], [], time.time()
        end = time.time() + a.steady_s
        while time.time() < end:
            t = truth(direct); x = p1.evaluate(read); y = p2.evaluate(read); now = time.time()
            rows.append((x, y, t, now - t0_run)); ests.append((x[0] - ideal(x[3], now), y[0] - ideal(y[3], now))); time.sleep(0.25)
        if os.environ.get('SM_DEBUG'):
            import urllib.request as U
            print('CLK_V1', rows[0][0][3], '\nCLK_V2', rows[0][1][3], '\nCLK_NOW', U.urlopen(direct + '/broadcast/clock.json').read().decode(), '\nTIME', time.time(), file=sys.stderr)
        dpos = [abs(x[0] - y[0]) for x, y, _, _ in rows]
        err = [abs(x[0] - t) for x, y, t, _ in rows] + [abs(y[0] - t) for x, y, t, _ in rows]
        est = [abs(v) for pair in ests for v in pair]
        play_dis = sum(1 for x, y, _, _ in rows if x[1] != y[1])
        board_dis = sum(1 for x, y, _, _ in rows if x[2] != y[2])
        sh("pause", *common)
        time.sleep(4)
        pa, pb = p1.evaluate(read), p2.evaluate(read)
        t_paused = truth(direct)
        sh("resume", *common, "--lease-s", "6")
        resumes = []
        r0 = time.time()
        for off in (1, 4, 8):
            time.sleep(max(0, r0 + off - time.time()))
            t = truth(direct); x = p1.evaluate(read); y = p2.evaluate(read)
            resumes.append({"at_s": off, "v1_err_vs_truth": round(x[0] - t, 3), "v2_err_vs_truth": round(y[0] - t, 3),
                            "v1_vs_own_paused_plus_true_elapsed": round(x[0] - pa[0] - (t - t_paused), 3), "v2_vs_own_paused_plus_true_elapsed": round(y[0] - pb[0] - (t - t_paused), 3),
                            "v1_v2_gap": round(abs(x[0] - y[0]), 3)})
        result = {"sync": a.sync, "delay": a.delay, "delay_ms": a.delay_ms if a.delay != "none" else 0, "steady_s": a.steady_s, "samples": len(rows),
                  "viewer_gap_s": stats(dpos), "error_vs_truth_s": stats(err), "estimate_error_own_clock_s": stats(est), "series": [[round(r[3], 2), round(r[0][0], 3), round(r[1][0], 3), round(r[2], 3), round(ests[i][0], 3), round(ests[i][1], 3)] for i, r in enumerate(rows)], "gap_over_0_6": sum(1 for d in dpos if d > 0.6), "gap_over_0_8": sum(1 for d in dpos if d > 0.8),
                  "samples_with_different_play": play_dis, "samples_with_different_scoreboard": board_dis, "paused_positions_equal": pa[0] == pb[0],
                  "resume": resumes, "page_errors": errors[:5], "load_1min": os.getloadavg()[0]}
        br.close(); pw.stop()
        print(json.dumps(result, indent=1))
        with open(a.out, "w") as f:
            json.dump(result, f, indent=1)
    finally:
        if proxy:
            proxy.shutdown()
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
        shutil.rmtree(tmp, True)


if __name__ == "__main__":
    main()
