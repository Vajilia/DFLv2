"use strict";
// <clocksync>
// Server time from the HTTP Date header (whole seconds). A response says: the server's clock read D (an integer) at some moment inside the request [s, e] (monotonic seconds), so the
// offset O (server time minus monotonic time) is in [D - e, D + 1 - s). Several samples intersect: once two of them straddle a rollover of the Date second the interval is as narrow as the
// gap between them plus the round trips (so sampling gaps AND latency are both counted); with one sample the midpoint is the old estimate (D + .5 - (s + e) / 2). Samples that cannot all be
// true (a clock step, a cached answer) start the estimate over from the newest one.
function makeClockSync(maxSamples, maxAgeS) {
  var samples = [];
  function bounds() {
    var lo = -Infinity, hi = Infinity;
    samples.forEach(function (x) { lo = Math.max(lo, x.d - x.e); hi = Math.min(hi, x.d + 1 - x.s); });
    return {lo: lo, hi: hi};
  }
  return {
    add: function (d, s, e) {
      samples = samples.filter(function (x) { return e - x.e <= maxAgeS; });
      samples.push({d: d, s: s, e: e});
      if (samples.length > maxSamples) samples.shift();
      var b = bounds();
      if (b.lo > b.hi) samples = [{d: d, s: s, e: e}];
    },
    offset: function () { var b = bounds(); return (b.lo + b.hi) / 2; },
    halfWidth: function () { var b = bounds(); return (b.hi - b.lo) / 2; },
    count: function () { return samples.length; }
  };
}
// </clocksync>

// A protocol demonstration, not the site: it shows what any viewer can compute from the public files alone.
var sync = makeClockSync(40, 120), clockBurst = false, legacy = /[?&]sync=date\b/.test(location.search), offset = 0, clock = null, sched = null, cur = null, games = {}, tick = 0;
function $(i) { return document.getElementById(i); }
function pos() {
  if (!clock) return null;
  if (clock.state !== "running") return clock.anchor_pos;
  var now = legacy ? Date.now() / 1000 + offset : performance.now() / 1000 + sync.offset();
  var limit = Math.min(clock.lease_until, clock.ready_until == null ? Infinity : clock.anchor_wall + clock.ready_until - clock.anchor_pos);
  return clock.anchor_pos + Math.max(0, Math.min(now, limit) - clock.anchor_wall);
}
function getJSON(url) {
  return fetch(url, {cache: "no-store"}).then(function (r) {
    if (!r.ok) { var e = new Error(url + " " + r.status); e.status = r.status; throw e; }
    return r.json().then(function (j) { return {j: j, date: r.headers.get("Date")}; });
  });
}
function sampleClock() {
  var t0 = Date.now(), s = performance.now() / 1000;
  return getJSON("/broadcast/clock.json").then(function (r) {
    var e = performance.now() / 1000;
    clock = r.j;
    if (r.date) {
      var rtt = (Date.now() - t0) / 2000; offset = new Date(r.date).getTime() / 1000 + 0.5 + rtt - Date.now() / 1000;   // the old estimate (?sync=date keeps it for comparison)
      sync.add(Math.floor(new Date(r.date).getTime() / 1000), s, e);
    }
  }).catch(function () {});
}
function syncClock() {
  var first = !clockBurst;
  return sampleClock().then(function () {
    if (!first || legacy) return;
    clockBurst = true;
    var deadline = 0, left = 8;
    function more() {
      if (left-- <= 0 || performance.now() > deadline || sync.halfWidth() <= 0.1) return;
      return new Promise(function (ok) { setTimeout(ok, 150); })
        .then(function () { return Promise.race([sampleClock(), new Promise(function (ok) { setTimeout(ok, 1000); })]); }).then(more);
    }
    setTimeout(function () { deadline = performance.now() + 1400; more(); }, 3000);          // 3 s after the first load, in the background
  });
}
function G(gid) { return games[gid] || (games[gid] = {gid: gid, head: null, segs: {}, man: null, end: null, plays: []}); }
function load(g) {
  var base = "/broadcast/live/" + g.gid.replace(/[\/:]/g, "-") + "/";
  return getJSON(base + "manifest.json").then(function (m) {
    g.man = m.j;
    var jobs = [];
    if (!g.head) jobs.push(getJSON(base + "head.json").then(function (r) { g.head = r.j; }));
    for (var i = 0; i < g.man.segments; i++) (function (i) {
      if (!g.segs[i]) { g.segs[i] = "wait"; jobs.push(getJSON(base + "s" + ("000" + i).slice(-4) + ".json").then(function (r) { g.segs[i] = r.j; rebuild(g); }).catch(function () { delete g.segs[i]; })); }
    })(i);
    if (g.man.state === "final" && !g.end) jobs.push(getJSON(base + "end.json").then(function (r) { g.end = r.j; }));
    return Promise.all(jobs);
  }).catch(function (e) { if (e.status !== 404) throw e; g.man = null; });
}
function rebuild(g) {
  var p = []; Object.keys(g.segs).sort().forEach(function (k) { if (g.segs[k] && g.segs[k] !== "wait") p = p.concat(g.segs[k].plays); });
  g.plays = p;
}
function render() {
  var p = pos(); if (p === null) return;
  $("clock").textContent = p.toFixed(1) + " s" + (clock.state === "running" ? "" : " (paused)");
  document.body.setAttribute("data-pos", p.toFixed(2));
  if (!cur || !sched) return;
  var g = G(cur), w = null;
  sched.windows.forEach(function (x) { x.games.forEach(function (q) { if (q.gid === cur) w = x; }); });
  var rel = p - w.start_s;
  if (rel < 0) { $("status").textContent = "kickoff in " + Math.ceil(-rel) + " s"; $("board").textContent = "-"; $("play").textContent = "upcoming"; document.body.setAttribute("data-play", "-1"); return; }
  if (!g.man || !g.head) { $("status").textContent = "loading"; return; }
  var tau = rel - g.man.delay_s, idx = -1, shown = null;
  for (var i = 0; i < g.plays.length; i++) if (g.plays[i].t0 <= tau) idx = i;
  var teams = g.head.teams;
  if (idx >= 0) shown = g.plays[idx];
  var ended = shown && g.end && g.end.plays === idx + 1 && tau >= shown.t0 + shown.dur;
  var sc = shown ? shown.score : {away: 0, home: 0};
  $("board").textContent = teams.away.abbr + " " + sc.away + " - " + sc.home + " " + teams.home.abbr;
  $("play").textContent = shown ? shown.text : "kickoff";
  $("status").textContent = ended ? "final" : "live";
  document.body.setAttribute("data-play", String(idx));
  document.body.setAttribute("data-state", ended ? "final" : "live");
  $("meta").textContent = "game time " + Math.max(0, tau).toFixed(1) + " s; segments released " + g.man.segments + "; speed " + g.man.speed;
}
function pick(gid) {
  cur = gid;
  Array.prototype.forEach.call($("games").children, function (b) { b.setAttribute("aria-current", b.getAttribute("data-gid") === gid ? "true" : "false"); });
}
function start() {
  syncClock().then(function () { return getJSON("/broadcast/schedule.json"); }).then(function (r) {
    sched = r.j;
    sched.windows.forEach(function (w) { w.games.forEach(function (g) {
      var b = document.createElement("button"); b.textContent = g.away + " @ " + g.home; b.setAttribute("data-gid", g.gid);
      b.onclick = function () { pick(g.gid); }; $("games").appendChild(b);
    }); });
    if (sched.windows.length) pick(sched.windows[0].games[0].gid);
    setInterval(syncClock, 2000);   // a viewer must re-read the clock well inside the lease (90 s in production: every 15 s is plenty)
    setInterval(function () { if (cur) load(G(cur)); }, 1000);
    setInterval(render, 200);
  });
}
start();
