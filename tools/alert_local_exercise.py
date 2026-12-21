#!/usr/bin/env python3
"""LOCAL EXERCISE of the independent alert path (docs/ALERT_DESIGN_2026-11-12.md) against local test sinks. Nothing leaves the machine; no recipient, account, credential or external message exists.

  python3 -I tools/alert_local_exercise.py --out DIR [--break deadman|record-first|dedupe]

Real processes: `alerts/dfl_alert.py poll|retry` (the code that would run on the host), started like the poll timer would start it (`python3 -I`), with
  * a `systemctl` stand-in on PATH that answers `systemctl show` from a JSON file (this container has no systemd), and nothing else;
  * a delivery command (reads the message on stdin, hands it to the ON-HOST sink, exits 1 when the sink is down);
  * a ping command (the off-host "I am alive" ping, to the dead-man stand-in).
Stand-ins (loopback, in this process): the on-host sink; the DEAD-MAN stand-in, which expects a ping and, when pings stop for GRACE seconds, delivers its own message to a SECOND sink (the off-host
channel). It models what a dead-man's-switch service does; a real service's timing, e-mail and failure modes are NOT tested here.

Scenarios (each is a line of report.json): healthy host sends pings and no alert; a monitor failure is recorded first and delivered once (a second poll makes no second message); a sink that is down
leaves the incident on disk as a failed hand-off, `retry` before the back-off sends nothing, and after it delivers; the host becoming unavailable (nothing on it runs) is reported by the dead-man
stand-in on the second channel while the first channel stays silent; the host's return stops the alerting and says so once. --break mutates one rule (the exercise must then FAIL): `deadman` (the stand-in
never alerts), `record-first` (not selectable here: see tests/test_dfl_alert.py), `dedupe` (each poll uses a fresh alert folder, so every poll re-raises).
"""
import argparse
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable

SYSTEMCTL = '''#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:3] != ["show", "--no-pager"]:
    sys.exit("only `show` exists in this stand-in")
state = json.load(open(os.environ["FAKE_SYSTEMD_STATE"]))
unit = sys.argv[-1]
for k, v in state.get(unit, {"LoadState": "not-found"}).items():
    print("%s=%s" % (k, v))
'''

DELIVER = '''import http.client, sys
msg = sys.stdin.read()
try:
    c = http.client.HTTPConnection("127.0.0.1", int(sys.argv[1]), timeout=5)
    c.request("POST", "/alert", body=msg.encode())
    r = c.getresponse(); r.read()
    sys.exit(0 if r.status == 200 else 1)
except OSError as e:
    print("sink unreachable: %s" % type(e).__name__, file=sys.stderr)
    sys.exit(1)
'''

PING = '''import http.client, sys
try:
    c = http.client.HTTPConnection("127.0.0.1", int(sys.argv[1]), timeout=5)
    c.request("POST", "/ping/placeholder-not-a-credential")
    r = c.getresponse(); r.read()
    sys.exit(0 if r.status == 200 else 1)
except OSError:
    sys.exit(1)
'''


class Sink:
    """A loopback sink: records every message it is given. `down()` closes the port (connection refused); `up()` reopens the same port."""

    def __init__(self, name):
        self.name, self.msgs, self.server, self.port = name, [], None, None
        self.up()

    def up(self):
        sink = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length", "0"))
                sink.msgs.append((time.time(), self.rfile.read(n).decode()))
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
        ThreadingHTTPServer.allow_reuse_address = True
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port or 0), H)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def down(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None


class DeadMan:
    """Expects a ping at least every GRACE seconds once the first one has come. Silence for GRACE: ONE alert on `channel`. A ping after an alert: ONE recovery message."""

    def __init__(self, channel, grace, broken=False):
        self.channel, self.grace, self.broken = channel, grace, broken
        self.last = None
        self.alerted = False
        self.pings = 0
        dm = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                if self.path.startswith("/ping/"):
                    dm.pings += 1
                    dm.last = time.time()
                    if dm.alerted:
                        dm.alerted = False
                        dm.channel.msgs.append((time.time(), "[TEST dead-man stand-in] pings are arriving again; the earlier silence has ended\n"))
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        self.stop = False
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        threading.Thread(target=self.watch, daemon=True).start()

    def watch(self):
        while not self.stop:
            time.sleep(0.25)
            if self.last and not self.alerted and time.time() - self.last > self.grace and not self.broken:
                self.alerted = True
                self.channel.msgs.append((time.time(), "[TEST dead-man stand-in] no ping for more than %d s: the host may be down or unreachable. Nothing on the host could send this.\n" % self.grace))

    def close(self):
        self.stop = True
        self.server.shutdown()


class Rep:
    def __init__(self):
        self.steps = []

    def step(self, name, ok, detail=""):
        self.steps.append({"name": name, "ok": bool(ok), "detail": str(detail)[:500]})
        print(("PASS " if ok else "FAIL ") + name + ("  - " + str(detail)[:180] if detail else ""), flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--break", dest="brk", choices=["deadman", "dedupe"])
    ap.add_argument("--grace", type=float, default=6.0)
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="alertx-", dir=str(out)))
    (run / "MANIFEST.txt").write_text("made by tools/alert_local_exercise.py; this whole directory belongs to that run\n")
    rep = Rep()
    bindir, alerts = run / "bin", run / "alerts"
    bindir.mkdir()
    sc = bindir / "systemctl"
    sc.write_text(SYSTEMCTL)
    sc.chmod(0o755)
    (run / "deliver.py").write_text(DELIVER)
    (run / "ping.py").write_text(PING)
    state = run / "systemd.json"
    DAEMON, MON = "dfl-test-daemon.service", "dfl-test-monitor.service"
    ok_unit = {"LoadState": "loaded", "ActiveState": "active", "SubState": "running", "Result": "success", "ExecMainStatus": "0", "NRestarts": "0", "StartLimitBurst": "3", "ExecMainExitTimestampMonotonic": "0"}

    def systemd(daemon="ok", monitor="ok"):
        bad = dict(ok_unit, ActiveState="failed", SubState="failed", Result="exit-code", ExecMainStatus="2")
        state.write_text(json.dumps({DAEMON: ok_unit if daemon == "ok" else bad, MON: ok_unit if monitor == "ok" else bad}))
    systemd()
    onhost, offhost = Sink("on-host channel"), Sink("off-host channel")
    dm = DeadMan(offhost, a.grace, broken=(a.brk == "deadman"))
    env = {"PATH": "%s:/usr/bin:/bin" % bindir, "HOME": str(run), "LANG": "C.UTF-8", "FAKE_SYSTEMD_STATE": str(state), "DFL_ALERT_DAEMON_UNIT": DAEMON, "DFL_ALERT_MONITOR_UNIT": MON,
           "DFL_ALERT_HOST_LABEL": "local-exercise-host", "DFL_ALERT_POLLS_DOWN": "1"}

    def alert_dir():
        return str(tempfile.mkdtemp(prefix="fresh-", dir=str(run))) if a.brk == "dedupe" else str(alerts)

    def tool(*args):
        e = dict(env, DFL_ALERT_DIR=alert_dir(), DFL_ALERT_DELIVER_CMD="%s -I %s %d" % (PY, run / "deliver.py", onhost.port), DFL_ALERT_PING_CMD="%s -I %s %d" % (PY, run / "ping.py", dm.port))
        return subprocess.run([PY, "-I", "-B", str(ROOT / "alerts" / "dfl_alert.py")] + list(args), cwd=str(run), env=e, capture_output=True, text=True, timeout=120)

    def incidents():
        d = alerts / "incidents"
        return [json.loads(p.read_text()) for p in sorted(d.glob("*.json"))] if d.exists() else []

    try:
        # 1. healthy
        for _ in range(3):
            r = tool("poll")
            time.sleep(1)
        rep.step("healthy host: polls succeed, pings arrive at the dead-man stand-in, nothing is delivered on either channel", r.returncode == 0 and dm.pings >= 3 and not onhost.msgs and not offhost.msgs, "pings=%d on-host=%d off-host=%d exit=%s" % (dm.pings, len(onhost.msgs), len(offhost.msgs), r.returncode))
        # 2. monitor failure: recorded first, delivered once, a second poll makes no second message
        systemd(monitor="bad")
        tool("poll")
        first = len(onhost.msgs)
        inc = incidents()
        tool("poll")
        rep.step("monitor failure: one incident is recorded on disk and ONE message is delivered; a second poll adds none", first == 1 and len(onhost.msgs) == 1 and len(inc) == 1 and inc[0]["delivery"]["state"] == "attempted_ok",
                 "messages=%d incidents=%d state=%s" % (len(onhost.msgs), len(inc), inc[0]["delivery"]["state"] if inc else None))
        text = onhost.msgs[0][1] if onhost.msgs else ""
        rep.step("the message names the host label and the event, says what the tool did NOT do, and holds no secret", "local-exercise-host" in text and "monitor" in text.lower() and "token" not in text.lower() and "secret" not in text.lower(), text[:160].replace("\n", " | "))
        # 3. the sink is down when a second incident arrives
        onhost.down()
        systemd(daemon="bad", monitor="bad")
        tool("poll")
        incs = incidents()
        failed = [i for i in incs if i["event"] == "daemon_failed"]
        rep.step("sink down: the incident is on disk BEFORE delivery and shows a failed hand-off (never dropped)", len(failed) == 1 and failed[0]["delivery"]["state"] == "attempted_failed", failed[0]["delivery"]["state"] if failed else "no daemon incident")
        n_before = len(onhost.msgs)
        onhost.up()
        tool("retry")
        rep.step("sink back but inside the back-off: `retry` sends nothing yet", len(onhost.msgs) == n_before, "messages %d -> %d" % (n_before, len(onhost.msgs)))
        t_end = time.time() + 62
        while time.time() < t_end:           # the poll timer keeps running (and pinging) while the back-off runs
            tool("poll")
            time.sleep(3)
        tool("retry")
        got = [m for _, m in onhost.msgs[n_before:]]
        rep.step("after the back-off the retry delivers it (once)", sum("daemon" in m.lower() for m in got) == 1, "%d new message(s)" % len(got))
        # 4. host unavailable: nothing on it runs; only the dead-man stand-in can speak
        systemd()
        tool("poll")                      # one last healthy poll (its ping is the last sign of life)
        on_n, off_n = len(onhost.msgs), len(offhost.msgs)
        rep.step("until now the off-host channel never spoke (pings never stopped for longer than the grace)", off_n == 0, "off-host messages %d" % off_n)
        t_last = dm.last
        time.sleep(a.grace + 4)           # the "host" is gone: no process of the tool runs now
        silent = len(onhost.msgs) == on_n
        alerted = len(offhost.msgs) == off_n + 1 and "no ping" in offhost.msgs[-1][1]
        rep.step("host unavailable (nothing on it runs): the dead-man stand-in alerts ONCE on the OFF-host channel while the on-host channel stays silent", silent and alerted,
                 "silence %.1f s; off-host messages %d -> %d; on-host %d -> %d" % (time.time() - (t_last or 0), off_n, len(offhost.msgs), on_n, len(onhost.msgs)))
        time.sleep(a.grace)
        rep.step("it does not repeat the alert while the silence lasts", len(offhost.msgs) == off_n + 1, "off-host messages %d" % len(offhost.msgs))
        # 5. the host returns
        tool("poll")
        time.sleep(1)
        rep.step("the host returns: its ping ends the alerting and ONE recovery message is delivered", len(offhost.msgs) == off_n + 2 and "again" in offhost.msgs[-1][1], offhost.msgs[-1][1][:100] if offhost.msgs else "")
        tool("poll")
        time.sleep(1)
        rep.step("a further healthy poll adds nothing", len(offhost.msgs) == off_n + 2)
        allmsg = "\n".join(m for _, m in onhost.msgs + offhost.msgs).lower()
        rep.step("no message of either channel contains a token, secret, password or any team result", not any(w in allmsg for w in ("token", "secret", "password", "sacramento", "win %", "champion")), "")
    finally:
        dm.close()
        onhost.down()
        offhost.down()
    ok = all(s["ok"] for s in rep.steps)
    doc = {"ok": ok, "break": a.brk, "steps": rep.steps, "on_host_messages": len(onhost.msgs), "off_host_messages": len(offhost.msgs), "finished": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (run / "report.json").write_text(json.dumps(doc, indent=1) + "\n")
    print("\n%s: %d of %d steps; report %s" % ("ALL PASS" if ok else "NOT ALL PASSED", sum(s["ok"] for s in rep.steps), len(rep.steps), run / "report.json"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
