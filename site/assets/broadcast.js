/* Read-only scheduled broadcasts. No simulation calls and no access to full live replays.
   Public protocol: docs/BROADCAST_FRONTEND_CONTRACT.md. */
(function () {
  'use strict';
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

  function node(tag, text, cls) {
    var e = document.createElement(tag);
    if (text != null) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }
  function slug(gid) {
    if (!/^[A-Za-z0-9][A-Za-z0-9_:/-]{0,160}$/.test(gid || '')) throw new Error('Invalid broadcast game ID');
    return gid.replace(/[/:]/g, '-');
  }
  function duration(s) {
    s = Math.max(0, Math.ceil(s));
    return Math.floor(s / 3600) + ':' + ('0' + Math.floor(s / 60) % 60).slice(-2) + ':' + ('0' + s % 60).slice(-2);
  }
  function clockLimit(c) {
    return Math.min(c.lease_until, c.ready_until == null ? Infinity : c.anchor_wall + c.ready_until - c.anchor_pos);
  }
  function clockPosition(c, now) {
    return c.anchor_pos + (c.state === 'running' ? Math.max(0, Math.min(now, clockLimit(c)) - c.anchor_wall) : 0);
  }
  var GAP_S = 2;                    // a pause in the page's own ticks longer than this (sleep, a background tab, a dead connection) is a gap, never skipped over
  var SAVE_EVERY_MS = 5000, OFFER_MIN_S = 15;
  function create(opts) {
    var base = opts.base.replace(/\/?$/, '/'), root = node('section', null, 'broadcast');
    var title = node('h1', 'Watch now'), health = node('p', 'Connecting to the broadcast…', 'notice');
    health.setAttribute('role', 'status');
    var nowList = node('div', null, 'bc-games'), upcoming = node('div', null, 'bc-games'), doneList = node('div', null, 'bc-games');
    var stage = node('div', null, 'bc-stage'), message = node('p', 'Choose a game to watch.', 'notice');
    var pause = node('button', 'Pause my view', 'pb-btn'), jump = node('button', 'Jump to live', 'pb-btn'), rewind = node('input'), view3d = node('button', '3D view (beta)', 'pb-btn');
    pause.type = jump.type = view3d.type = 'button'; view3d.hidden = true;
    rewind.type = 'range'; rewind.min = '0'; rewind.max = '0'; rewind.step = '0.1'; rewind.value = '0';
    rewind.setAttribute('aria-label', 'Broadcast position within this game');
    var controls = node('div', null, 'bc-controls'); controls.append(pause, rewind, jump, view3d);
    var behind = node('span', '', 'muted'); controls.appendChild(behind);
    if (opts.ownerOrigin && window.DFLOwnerBridge) {            // only a site configured for its owner has this; an ordinary viewer never does
      ownerBridge = window.DFLOwnerBridge.create({origin: opts.ownerOrigin, capture: function () { return lastShown ? {run: opts.run ? opts.run() : '', gid: lastShown.gid, play: lastShown.play, pos: Math.round(lastShown.pos * 1000) / 1000, mode: lastShown.mode, surface: lastShown.surface} : null; }});
      controls.appendChild(ownerBridge.node);
    }
    var leaveBox = node('div', null, 'bc-leave card'), leaveText = node('p', 'Other pages show the results released so far, which may be ahead of where you are watching. Leave anyway?', 'muted'), leaveYes = node('button', 'Leave anyway', 'pb-btn'), leaveNo = node('button', 'Stay here', 'pb-btn'), leaveGo = null;
    var offerBox = node('div', null, 'bc-offer card'), offerText = node('p', '', 'muted'), resumeBtn = node('button', 'Resume where I left off', 'pb-btn'), liveBtn = node('button', 'Jump to live', 'pb-btn');
    resumeBtn.type = liveBtn.type = 'button'; offerBox.append(offerText, resumeBtn, liveBtn); offerBox.hidden = true;
    var gapNote = node('p', '', 'notice'); gapNote.hidden = true;
    // When the game being watched is final, the view STAYS on it (its replay, at this viewer's own pace). This box only OFFERS the games on the air at the viewed position; nothing here ever moves the view by itself.
    var choiceBox = node('div', null, 'bc-choice card'), choiceHead = node('p', '', 'muted'), choiceList = node('div', null, 'bc-games'), choiceNext = node('p', '', 'muted'), choiceKey = '';
    choiceBox.append(choiceHead, choiceList, choiceNext); choiceBox.hidden = true;
    var note3d = node('p', '', 'notice'); note3d.hidden = true;
    leaveYes.type = leaveNo.type = 'button'; leaveBox.setAttribute('role', 'alertdialog'); leaveBox.append(leaveText, leaveYes, leaveNo); leaveBox.hidden = true;
    root.append(title, health, leaveBox, offerBox, node('h2', 'On now'), nowList, message, stage, choiceBox, note3d, gapNote, controls, node('h2', 'Coming up'), upcoming, node('h2', 'Completed broadcasts'), doneList);
    var clock = null, sync = makeClockSync(40, 120), clockBurst = false, schedule = null, library = [], selected = opts.gid || null;
    var dead = false, busy = false, games = {}, viewer = null, viewerGid = null, viewerMode = null, lastShown = null, ownerBridge = null;
    var lastLists = '', error = '', ticks = 0, ac = new AbortController();
    // ONE viewing position for everything on the page (the field, scores, ticker, facts, lists, final badges). Three states:
    //   follow: the view IS the shared broadcast position;
    //   held:   paused by the viewer at an absolute position (the league and the other viewers carry on);
    //   neither: running behind live from vp at normal speed (after Resume, a rewind, or a gap). Never faster than 1x, never skipping.
    var follow = true, held = null, vp = null, lastMono = null, lastLive = null, gapSeen = false, offered = false, saveTimer = 0, viewRate = 0;
    var storeKey = 'dfl.watch.v1:' + base, key3d = 'dfl.watch.3d:' + base, want3d = false, mod3d = null, loading3d = false, viewerKind = null;
    try { want3d = !!opts.playback3d && localStorage.getItem(key3d) === '1'; } catch (e) { want3d = false; }
    function request(path) {
      return fetch(base + path, {cache: 'no-store', signal: ac.signal}).then(function (r) {
        if (!r.ok) { var e = new Error('Broadcast data unavailable (HTTP ' + r.status + ')'); e.status = r.status; throw e; }
        return r.json().then(function (data) { return {data: data, date: r.headers.get('Date')}; });
      });
    }
    function serverNow() { return performance.now() / 1000 + sync.offset(); }
    function livePos() { return clock ? clockPosition(clock, serverNow()) : null; }
    function position() { return livePos(); }
    function windowFor(gid) {
      var found = null;
      (schedule ? schedule.windows : []).forEach(function (w) { w.games.forEach(function (g) { if (g.gid === gid) found = w; }); });
      return found;
    }
    // The furthest position the SELECTED game can be shown at with the segments already received: segment n holds the plays that start in [n*seg_s, (n+1)*seg_s).
    function coveredPos(gid) {
      var w = windowFor(gid), g = games[gid];
      if (!w || !g || !g.man || !g.head || !g.loaded) return Infinity;
      if (g.loaded >= g.man.segments && g.man.state === 'final') return Infinity;
      return w.start_s + g.man.delay_s + g.loaded * g.man.seg_s - 0.001;
    }
    // Advance the view by the time that really passed: never more, never past live, never past what has been received. A long gap in this page's own ticks (sleep, a
    // background tab, a dead connection) is a gap: the view waits where it was and carries on from there, in order.
    function stepView() {
      var l = livePos(), now = performance.now();
      if (l === null) return;
      var dt = lastMono === null ? 0 : (now - lastMono) / 1000, gap = dt > GAP_S, target;
      lastMono = now;
      if (vp === null) { vp = l; lastLive = l; viewRate = 0; return; }
      if (held !== null) { vp = Math.min(held, l); lastLive = l; viewRate = 0; return; }
      var from = vp;
      if (follow) {
        target = l;
        if (gap && lastLive !== null && l - lastLive > .5) { target = lastLive + .1; gapSeen = true; }
      } else {
        target = vp + (gap ? .1 : dt);
        if (gap && l - vp > .5) gapSeen = true;
      }
      target = Math.min(target, l);
      var cap = selected ? coveredPos(selected) : Infinity;
      if (target > cap) target = Math.max(Math.min(vp, target), cap);        // the data for the next moment has not arrived: wait for it, never jump over it
      var wasFollow = follow;
      follow = target >= l - .05;
      vp = target; lastLive = l;
      if (dt > .001 && !gap) viewRate = Math.max(0, Math.min(1.2, (vp - from) / dt));      // how fast the view really moves now (0 when paused, stalled or waiting for data)
      if (wasFollow && !follow) storeSave();          // falling behind live (a gap, a stall) is remembered at once
    }
    function viewPos() { var l = livePos(); if (l === null) return null; return follow ? l : held !== null ? Math.min(held, l) : Math.min(vp === null ? l : vp, l); }
    function atLive() { return follow && held === null; }
    function setView(pos) { var l = livePos(); pos = Math.max(0, Math.min(pos, l)); if (held !== null) held = pos; vp = pos; follow = held === null && pos >= l - .05; }
    function choose(gid) { selected = gid; lastLists = ''; render(); pollGame(gid); storeSave(); }
    // A finished game counts as finished only when this VIEW has reached its end (a provable time from its released plays and end.json); otherwise it is still on the air for this viewer.
    function endPos(gid) {
      var w = windowFor(gid), g = games[gid];
      if (!w || !g || !g.man || !g.end || g.plays.length < g.end.plays || !g.end.plays) return null;
      var last = g.plays[g.end.plays - 1];
      return w.start_s + g.man.delay_s + last.t0 + last.dur;
    }
    function doneAt(gid, pos) {
      if (!library.some(function (e) { return e.gid === gid; })) return false;
      if (atLive()) return true;
      var ep = endPos(gid);
      return ep !== null && pos >= ep;
    }
    function button(g, completed) {
      var text = g.away + ' at ' + g.home;
      if (completed) text += ' · ' + completed.final.away + '–' + completed.final.home + ' · Replay';
      var b = node('button', text, 'bc-game'); b.type = 'button'; b.dataset.gid = g.gid;
      b.setAttribute('aria-pressed', String(selected === g.gid)); b.onclick = function () { choose(g.gid); };
      return b;
    }
    function lists(pos) {
      var doneKey = library.filter(function (g) { return doneAt(g.gid, pos); }).map(function (g) { return g.gid; }).join(',');
      var key = selected + '|' + doneKey + '|' + schedule.windows.map(function (w) {
        return w.start_s + ':' + w.slot_s + ':' + (pos >= w.start_s ? 1 : 0) + ':' + w.games.map(function (g) { return g.gid; }).join(',');
      }).join('|');
      if (key === lastLists) return;
      lastLists = key; nowList.textContent = ''; upcoming.textContent = ''; doneList.textContent = '';
      var done = {}; library.forEach(function (g) { if (doneAt(g.gid, pos)) done[g.gid] = g; });
      schedule.windows.forEach(function (w) {
        var list = pos < w.start_s ? upcoming : nowList;
        var available = w.games.filter(function (g) { return !done[g.gid]; });
        if (!available.length && w.games.length) return;
        var group = node('div', null, 'card'), label = node('h3', w.label); group.appendChild(label);
        if (pos < w.start_s) { var count = node('p', '', 'muted'); count.dataset.start = w.start_s; group.appendChild(count); }
        if (!w.games.length) group.appendChild(node('p', 'Participants to be announced.', 'muted'));
        available.forEach(function (g) { group.appendChild(button(g)); }); list.appendChild(group);
      });
      library.slice().reverse().forEach(function (e) {
        if (!done[e.gid]) return;
        var w = windowFor(e.gid), g = w && w.games.find(function (x) { return x.gid === e.gid; });
        if (g) doneList.appendChild(button(g, e));
      });
      if (!nowList.children.length) nowList.appendChild(node('p', 'No games are broadcasting right now.', 'muted'));
      if (!upcoming.children.length) upcoming.appendChild(node('p', 'No further kickoffs announced.', 'muted'));
      if (!doneList.children.length) doneList.appendChild(node('p', 'Completed games will appear here after their broadcast.', 'muted'));
    }
    // Games on the air AT THE VIEWED POSITION (never at live when the view is behind it): started, and not finished for this viewer. Team names only; a result is not shown for any of them.
    function onAirAt(pos) {
      var out = [];
      schedule.windows.forEach(function (w) { if (w.start_s <= pos) w.games.forEach(function (g) { if (g.gid !== selected && !doneAt(g.gid, pos)) out.push(g); }); });
      return out;
    }
    function offerChoices(pos) {
      var list = onAirAt(pos), next = schedule.windows.find(function (w) { return w.start_s > pos; });
      var key = selected + '|' + list.map(function (g) { return g.gid; }).join(',') + '|' + (next ? next.start_s : '');
      if (key !== choiceKey) {
        choiceKey = key; choiceList.textContent = ''; choiceNext.textContent = '';
        choiceHead.textContent = list.length ? 'This game is final and you are staying on it. Other games on the air at this point in the broadcast:' : 'This game is final and you are staying on it. No other game is on the air at this point in the broadcast.';
        list.forEach(function (g) { choiceList.appendChild(button(g)); });
        if (next) { choiceNext.dataset.start = next.start_s; choiceNext.textContent = 'Kickoff in ' + duration(next.start_s - pos); }
      }
      choiceBox.hidden = false;
    }
    function destroyViewer() { if (viewer) viewer.destroy(); viewer = null; viewerGid = viewerMode = viewerKind = null; lastShown = null; stage.textContent = ''; }
    // The 3D view is opt-in and never required: any failure (no WebGL, the module cannot load, the renderer cannot start, a lost context) drops back to the standard view with a plain note.
    function fail3d(e) {
      want3d = false; note3d.textContent = 'The 3D view could not start here (' + ((e && e.message) || 'unknown reason') + '). The standard view is showing instead; nothing is wrong with the broadcast.'; note3d.hidden = false;
      try { localStorage.setItem(key3d, '0'); } catch (x) { /* ignore */ }
      destroyViewer(); if (!dead) render();
    }
    function load3d() {
      if (loading3d || mod3d) return; loading3d = true;
      Promise.resolve().then(opts.playback3d).then(function (m) { loading3d = false; mod3d = m; if (!dead) render(); }).catch(function (e) { loading3d = false; fail3d(e); });
    }
    var webglOk = null;      // probed once: each probe creates a graphics context, which is limited and slow to give back
    function webgl() { if (webglOk === null) { try { var c = document.createElement('canvas'), x = c.getContext('webgl2') || c.getContext('webgl'); webglOk = !!x; if (x && x.getExtension && x.getExtension('WEBGL_lose_context')) x.getExtension('WEBGL_lose_context').loseContext(); } catch (e) { webglOk = false; } } return webglOk; }
    function sampleClock() {
      var s = performance.now() / 1000;
      return request('clock.json').then(function (r) {
        var e = performance.now() / 1000, c = r.data, date = Date.parse(r.date);
        if (c.format !== 'dfl-broadcast-clock' || !['running', 'paused'].includes(c.state) ||
            !['anchor_pos', 'anchor_wall', 'lease_until', 'epoch'].every(function (k) { return Number.isFinite(c[k]); }) || !Number.isFinite(date) || (c.ready_until != null && !Number.isFinite(c.ready_until))) throw new Error('Broadcast clock is unavailable or incompatible');
        if (clock && c.epoch < clock.epoch) return;
        sync.add(Math.floor(date / 1000), s, e);
        clock = c;
      });
    }
    // 3 s after the first load, a few quick extra samples are taken in the background (at most 8 requests in 1.4 s, each cut off after 1 s) so that two of them straddle a rollover of the
    // Date second: the server time is then known to a fraction of a second instead of plus or minus half a second. Nothing waits for them (the position may move by at most half a second when
    // they land), and the ordinary loads every 2 s keep adding samples. Pause, epoch, lease and release limits are read from the clock file exactly as before; only the estimate changed.
    function loadClock() {
      var first = !clockBurst;
      return sampleClock().then(function () {
        if (!first) return;
        clockBurst = true;
        var deadline = 0, left = 8;
        function more() {
          if (left-- <= 0 || performance.now() > deadline || sync.halfWidth() <= 0.1 || dead) return;
          return new Promise(function (ok) { setTimeout(ok, 150); })
            .then(function () { return Promise.race([sampleClock(), new Promise(function (ok) { setTimeout(ok, 1000); })]); })
            .then(more, function () { /* a failed extra sample is only a sample not taken; the ordinary 2 s loads go on */ });
        }
        setTimeout(function () { deadline = performance.now() + 1400; more(); }, 3000);          // 3 s after the first load, in the background: the first load, the schedule and the library do not wait for it (the position may move by at most half a second when it ends)
      });
    }
    function loadSchedule() {
      return request('schedule.json').then(function (r) {
        if (r.data.format !== 'dfl-broadcast-schedule' || r.data.format_version !== 1 || !Array.isArray(r.data.windows)) throw new Error('Unsupported broadcast schedule');
        r.data.windows.forEach(function (w) {
          if (!Number.isFinite(w.start_s) || !Number.isFinite(w.slot_s) || !Array.isArray(w.games)) throw new Error('Invalid broadcast window');
          w.games.forEach(function (g) { slug(g.gid); });
        });
        schedule = r.data;
      });
    }
    function loadLibrary() {
      return request('replays/index.json').then(function (r) {
        if (r.data.format !== 'dfl-broadcast-replays' || r.data.format_version !== 1) throw new Error('Unsupported broadcast replay index');
        library = r.data.games || []; lastLists = '';
      }).catch(function (e) { if (e.status !== 404) throw e; });
    }
    // How many segments this view needs. At live: everything released. Behind live or paused: only up to the view's own position (a paused view fetches nothing newer,
    // a running one fetches the next bucket just before it is needed), so a held browser never downloads results only to hide them.
    function needSegs(gid) {
      var w = windowFor(gid), g = games[gid], v = viewPos();
      if (!w || !g || !g.man) return 0;
      if (atLive()) return g.man.segments;
      var tau = v - w.start_s - g.man.delay_s;
      if (tau < 0) return 0;
      var k = Math.floor(tau / g.man.seg_s) + 1;
      if (held === null && tau % g.man.seg_s > g.man.seg_s - 2) k++;
      return Math.min(k, g.man.segments);
    }
    function pollGame(which) {
      var gid = which || selected, w = windowFor(gid), pos = viewPos();
      if (dead || !w || pos === null || pos < w.start_s) return Promise.resolve();
      var g = games[gid] || (games[gid] = {plays: [], loaded: 0}), path = 'live/' + slug(gid) + '/';
      if (g.loading) return Promise.resolve();
      g.loading = true;
      // a held view that already knows the game does not even re-read the manifest
      var known = held !== null && g.man && g.head ? Promise.resolve() : request(path + 'manifest.json').then(function (r) {
        var m = r.data;
        if (m.gid !== gid || !Number.isInteger(m.segments) || m.segments < 0 || m.segments > 20000 || m.speed !== 1 || !Number.isFinite(m.delay_s) || !(m.seg_s > 0)) throw new Error('Unsupported live manifest');
        g.man = m;
        return g.head ? null : request(path + 'head.json').then(function (r) {
          if (r.data.gid !== gid || r.data.kind !== 'live-game' || r.data.format_version !== 1) throw new Error('Unsupported live header');
          g.head = r.data;
        });
      });
      return known.then(async function () {
        // Bounded parallel reads, contiguous commits. Missing segments never cause a jump ahead.
        var want = needSegs(gid);
        while (!dead && g.loaded < want) {
          var count = Math.min(8, want - g.loaded), jobs = [];
          for (var i = 0; i < count; i++) jobs.push(request(path + 's' + String(g.loaded + i).padStart(4, '0') + '.json'));
          var chunks = await Promise.all(jobs);
          chunks.forEach(function (r) {
            if (r.data.gid !== gid || r.data.n !== g.loaded || !Array.isArray(r.data.plays)) throw new Error('Invalid broadcast segment');
            g.plays = g.plays.concat(r.data.plays); g.loaded++;
          });
        }
        // the ending is read only once every released segment is in, so a view that is still mid-game never asks for it
        if (g.man.state === 'final' && !g.end && g.loaded >= g.man.segments) g.end = (await request(path + 'end.json')).data;
        if (!which) render();
      }).catch(function (e) { if (!dead && !which && e.name !== 'AbortError') { error = e.status === 404 ? 'Waiting for the next released broadcast data.' : e.message; render(); } }).finally(function () { g.loading = false; });
    }
    // A saved position belongs to one run and one season: the page's own run identity (league and season) plus the shape of the schedule it is looking at, so a fresh run that reuses game ids never inherits it.
    // The first frame of a trace as a trace of its own (n = 1): the 44 player coordinates and the 3 ball values at the first instant.
    function formationOf(t) {
      try {
        if (!t || !(t.n >= 1) || typeof t.pos !== 'string' || typeof t.ball !== 'string') return null;
        var take = function (s, cols) { var bin = atob(s), u = new Uint8Array(bin.length), a, out = new Int16Array(cols); for (var i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); a = new Int16Array(u.buffer); for (var c = 0; c < cols; c++) out[c] = a[c * t.n]; return out; };
        var enc = function (a) { var u = new Uint8Array(a.buffer), s = ''; for (var i = 0; i < u.length; i++) s += String.fromCharCode(u[i]); return btoa(s); };
        return {n: 1, dt: t.dt, t_end: 0, ids: t.ids, pos: enc(take(t.pos, 44)), ball: enc(take(t.ball, 3)), ball_from: 0};
      } catch (e) { return null; }
    }
    function runKey() {
      if (!schedule) return null;
      var first = schedule.windows[0] && schedule.windows[0].games[0];
      return [opts.run ? opts.run() : '', schedule.year, schedule.windows.length, first ? first.gid : ''].join('|');
    }
    function storeSave() {
      var v = viewPos(), rk = runKey();
      if (v === null || !selected || dead || rk === null) return;
      try { localStorage.setItem(storeKey, JSON.stringify({v: 2, run: rk, gid: selected, pos: Math.floor(v * 1000) / 1000, held: held !== null, behind: held === null && !follow})); } catch (e) { /* storage may be unavailable */ }
    }
    function considerOffer() {
      offered = true;
      var saved = null, l = livePos();
      try { saved = JSON.parse(localStorage.getItem(storeKey) || 'null'); } catch (e) { saved = null; }
      if (!saved || saved.v !== 2 || saved.run !== runKey() || !Number.isFinite(saved.pos) || saved.pos < 0 || l === null) return;      // another run, or nothing saved
      if (saved.pos > l + 3) {      // the SAME run, but the broadcast now stands EARLIER than this view did: it was restored from a backup. Stay paused at the restored point, say so, show nothing later, never jump to live
        selected = opts.gid && windowFor(opts.gid) ? opts.gid : windowFor(saved.gid) ? saved.gid : selected;
        vp = l; follow = false; lastLists = ''; held = l;
        offerText.textContent = 'This broadcast was restored from a backup that is behind where you were watching (you had seen ' + duration(saved.pos - l) + ' beyond the restored point). Your view is paused at the restored point and nothing later is shown. Resume from here, or jump to live.';
        offerBox.hidden = false;
        return;
      }      // a little ahead of the first clock sample is the same moment
      saved.pos = Math.min(saved.pos, l);
      var lag = l - saved.pos;
      // an explicit pause comes back at any lag, even zero; a view that was running behind keeps running behind; a view that was at live is offered only after a real absence
      if (!saved.held && !saved.behind && lag < OFFER_MIN_S) return;
      // the pinned time belongs to the whole broadcast, not to one game: a game named by the address wins, otherwise the one that was on screen
      selected = opts.gid && windowFor(opts.gid) ? opts.gid : windowFor(saved.gid) ? saved.gid : selected;
      vp = saved.pos; follow = false; lastLists = '';
      held = saved.behind ? null : saved.pos;
      offerText.textContent = saved.held ? 'You paused your view ' + (lag < 1 ? 'at live' : duration(lag) + ' before live') + '. Resume from exactly there, or jump to live.' :
        saved.behind ? 'You were watching ' + duration(lag) + ' behind live. It carries on from where you stopped; jump to live to skip ahead.' :
        'You stopped watching ' + duration(lag) + ' before live. Pick up exactly where you left off, or jump to live.';
      offerBox.hidden = false;
    }
    function render() {
      if (dead) return;
      stepView();
      var live = livePos(), pos = viewPos();
      if (live === null || !schedule) { health.textContent = error || 'Connecting to the broadcast…'; return; }
      var frozen = clock.state === 'paused' || serverNow() >= clockLimit(clock);
      var sl = opts.season && opts.season(), word = sl && (sl.kind === 'complete' ? 'Season complete' : sl.kind === 'finishing' ? 'Season finishing' : null);
      health.textContent = sl && sl.kind === 'unavailable' ? sl.text + ' · season clock ' + duration(live) + (error ? ' · ' + error : '') :
        (word || (frozen ? 'Broadcast paused' : 'Broadcast running')) + ' · season clock ' + duration(live) + (error ? ' · ' + error : '');
      gapNote.hidden = !gapSeen || atLive();
      if (!gapNote.hidden) gapNote.textContent = 'Playback paused while this page was away or offline; it carries on from where you stopped, in order. Jump to live to skip ahead.';
      lists(pos);
      root.querySelectorAll('[data-start]').forEach(function (e) { e.textContent = 'Kickoff in ' + duration(+e.dataset.start - pos); });
      if (!selected) {
        var active = schedule.windows.find(function (w) { return w.start_s <= pos && w.games.some(function (g) { return !doneAt(g.gid, pos); }); });
        if (active) { selected = active.games[0].gid; lastLists = ''; }
      }
      var w = windowFor(selected), g = games[selected];
      controls.hidden = true; choiceBox.hidden = true;
      if (!w) { message.textContent = 'Choose a game to watch.'; return; }
      if (pos < w.start_s) { if (viewer) destroyViewer(); message.textContent = 'Kickoff in ' + duration(w.start_s - pos); return; }
      if (!g || !g.man || !g.head) { if (viewer && viewerGid !== selected) destroyViewer(); message.textContent = 'Waiting for released broadcast data…'; return; }
      var liveTau = Math.max(0, live - w.start_s - g.man.delay_s), tau = pos - w.start_s - g.man.delay_s;
      var idx = -1;
      if (tau >= 0) g.plays.forEach(function (p, i) { if (p.t0 <= tau) idx = i; });
      if (idx < 0) { if (viewer) destroyViewer(); message.textContent = 'Kickoff coverage is starting…'; return; }       // before the first snap: the pregame, never play zero
      var play = g.plays[idx], elapsed = tau - play.t0;
      var ended = g.end && idx + 1 === g.end.plays && tau >= play.t0 + play.dur;
      if (ended) {
        message.textContent = 'Final · broadcast complete. Watch the replay at your own pace.';
        if (viewerGid !== selected || viewerMode !== 'replay') {
          destroyViewer(); viewerGid = selected; viewerMode = 'replay';
          if (!/^[A-Za-z0-9_-]+\.[a-f0-9]{10}\.json$/.test(g.end.replay)) { message.textContent = 'Invalid replay filename'; return; }
          viewer = opts.playback.create({entry: {gid: selected}, load: function () { return request('replays/' + g.end.replay).then(function (r) { return r.data; }); }});
          stage.appendChild(viewer.node);
        }
        lastShown = {gid: selected, play: null, pos: pos, mode: 'final', surface: '2d'};
        offerChoices(pos);
        controls.hidden = false; view3d.hidden = true; rewind.max = liveTau; rewind.value = liveTau; pause.hidden = true; behind.textContent = atLive() ? 'At live' : duration(Math.max(0, live - pos)) + ' behind live';
        return;
      }
      pause.hidden = false;
      var away = Math.max(0, live - pos);
      message.textContent = held !== null ? 'Paused for you · the broadcast itself carries on' + (frozen ? ' (and is paused for everyone right now)' : '') + '.' : frozen ? 'Broadcast paused · playback will resume automatically.' : atLive() ? 'Live · synchronized with the broadcast' : 'Watching earlier coverage';
      pause.textContent = held !== null ? 'Resume from here' : 'Pause my view';
      controls.hidden = false; rewind.max = liveTau; rewind.value = Math.min(tau, liveTau);
      behind.textContent = atLive() ? 'At live' : duration(away) + ' behind live';
      view3d.hidden = !(opts.playback3d && webgl()); view3d.textContent = want3d ? 'Standard view' : '3D view (beta)'; view3d.setAttribute('aria-pressed', String(want3d));
      var kind = want3d && mod3d ? '3d' : '2d';
      if (want3d && !mod3d) load3d();
      if (viewerGid !== selected || viewerMode !== 'live' || viewerKind !== kind) {
        destroyViewer(); viewerGid = selected; viewerMode = 'live'; viewerKind = kind;
        var waiting = {i: -1, kind: 'coverage', text: 'Coverage starting', score: {away: 0, home: 0}, period: 1, clock: 900, trace: null};
        var head = Object.assign({}, g.head, {kind: 'game', plays: [waiting], periods: 4, traced_plays: 0});
        var spec = {entry: {gid: selected}, live: true, load: function () { return head; }, onLost: function () { fail3d(new Error('graphics context lost')); }};
        try { viewer = (kind === '3d' ? mod3d : opts.playback).create(spec); } catch (e) { if (kind === '3d') { fail3d(e); return; } throw e; }
        stage.appendChild(viewer.node);
        if (kind === '3d' && viewer.ready) viewer.ready.catch(fail3d);
      }
      if (viewer.state && !viewer.state().loaded) return;      // the renderer is still starting: nothing is on screen yet, so nothing is marked as shown
      // What the renderer may see: this play (its result masked until its movement is over), the plays before it, and nothing later.
      var prev = idx > 0 ? g.plays[idx - 1].score : {away: 0, home: 0};
      var inProgress = !!(play.trace && elapsed < play.trace.t_end);
      var shown = inProgress ? Object.assign({}, play, {kind: 'snap', text: 'Play in progress.', score: prev}) : play;
      var ctx = {plays: g.plays.slice(0, idx).concat([shown]), idx: idx, rate: viewRate, frozen: viewRate === 0, age: Math.max(0, Math.min(elapsed, play.dur))};
      // After a play's result is on screen the renderer may walk the players into the NEXT play's opening formation: only that one frame, never its movement, ball, text or result.
      var nxt = g.plays[idx + 1];
      if (!inProgress && nxt && nxt.trace) { var f = formationOf(nxt.trace); if (f) ctx.next = {i: nxt.i, off: nxt.off, trace: f}; }
      viewer.present(shown, play.trace ? Math.min(elapsed, play.trace.t_end + 1.2) : 0, prev, ctx);
      lastShown = {gid: selected, play: play.i, pos: pos, mode: held !== null ? 'held' : atLive() ? 'live' : 'behind', surface: kind === '3d' ? '3d' : '2d'};      // the last frame actually displayed: what a mark records
      tickers(pos, w);
      root.dataset.gid = selected; root.dataset.play = play.i; root.dataset.position = pos.toFixed(2);
    }
    // Tickers inside the viewer: other games on now (clickable; each at its own broadcast time) and a rotating line of history for the two clubs on screen.
    // Everything is evaluated at the VIEW position. History facts qualify at ANY position, but only from seasons before the one on air (see historyFacts): those never change while this season is being watched.
    function seasonOf(gid) { var m = /^S(\d+)\//.exec(gid || ''); return m ? +m[1] : NaN; }
    function tickers(pos, w) {
      if (!viewer || !viewer.setTickers || !window.DFLStage) return;
      var done = {}; library.forEach(function (e) { if (doneAt(e.gid, pos)) done[e.gid] = true; });
      var scores = window.DFLStage.liveTicker(schedule, games, done, pos, selected);
      var g0 = w && w.games.find(function (x) { return x.gid === selected; });
      viewer.setTickers({scores: scores, facts: g0 && history ? window.DFLStage.historyFacts(history, g0.away, g0.home, 4, seasonOf(selected)) : [], onPick: choose});
    }
    var history = null;
    if (opts.history) Promise.resolve().then(opts.history).then(function (h) { history = h; }).catch(function () {});
    view3d.onclick = function () { want3d = !want3d; note3d.hidden = true; try { localStorage.setItem(key3d, want3d ? '1' : '0'); } catch (e) { /* ignore */ } if (want3d && !mod3d) load3d(); destroyViewer(); render(); };
    leaveYes.onclick = function () { var go = leaveGo; leaveGo = null; leaveBox.hidden = true; storeSave(); if (go) go(); };
    leaveNo.onclick = function () { leaveGo = null; leaveBox.hidden = true; };
    jump.onclick = liveBtn.onclick = function () { held = null; follow = true; vp = null; gapSeen = false; offerBox.hidden = true; pollGame(); render(); storeSave(); };
    pause.onclick = function () { stepView(); if (held !== null) { held = null; follow = false; } else { held = viewPos(); vp = held; follow = false; } offerBox.hidden = true; render(); pollGame(); storeSave(); };
    resumeBtn.onclick = function () { held = null; follow = false; offerBox.hidden = true; render(); pollGame(); storeSave(); };
    rewind.oninput = function () {
      var w = windowFor(selected), g = games[selected]; if (!w || !g || !g.man) return;
      stepView(); setView(w.start_s + g.man.delay_s + Math.min(+rewind.value, +rewind.max)); offerBox.hidden = true; render(); pollGame(); storeSave();
    };
    async function pollOthers() {          // the other games on the air, for the score ticker (their released plays only, a few at a time)
      var pos = viewPos(), todo = [];
      if (pos === null || !schedule) return;
      schedule.windows.forEach(function (w) { if (pos >= w.start_s) w.games.forEach(function (g) { if (g.gid !== selected && !doneAt(g.gid, pos)) todo.push(g.gid); }); });
      for (var i = 0; i < Math.min(todo.length, 16) && !dead; i++) await pollGame(todo[i]);
    }
    async function poll() {
      if (dead || busy) return;
      busy = true;
      try {
        if (!clock || ticks % 2 === 0) await loadClock();
        if (!schedule || ticks % 15 === 0) { await loadSchedule(); await loadLibrary(); }
        if (!offered && schedule && clock) considerOffer();
        error = ''; render(); await pollGame();
        if (ticks % 5 === 2) await pollOthers();
      } catch (e) { if (!dead && e.name !== 'AbortError') { error = e.message; render(); } }
      finally { ticks++; busy = false; }
    }
    var timer = setInterval(poll, 1000), paint = setInterval(render, 100);
    saveTimer = setInterval(storeSave, SAVE_EVERY_MS);
    function onHide() { storeSave(); }
    window.addEventListener('pagehide', onHide); document.addEventListener('visibilitychange', onHide);
    poll();
    return {node: root, destroy: function () { storeSave(); dead = true; ac.abort(); clearInterval(timer); clearInterval(paint); clearInterval(saveTimer); window.removeEventListener('pagehide', onHide); document.removeEventListener('visibilitychange', onHide); destroyViewer(); if (ownerBridge) ownerBridge.destroy(); },
      // True while this view is held or behind live: other pages would show results this view has not reached.
      behind: function () { return held !== null || !follow; },
      askLeave: function (go) { leaveGo = go; leaveBox.hidden = false; leaveBox.scrollIntoView && leaveBox.scrollIntoView({block: 'nearest'}); },
      inspect: function () { return viewer && viewer.inspect ? viewer.inspect() : null; },
      state: function () { return {renderer: viewerKind, want3d: want3d, position: livePos(), view: viewPos(), selected: selected, play: root.dataset.play, held: held !== null, follow: follow,
        paused: !!clock && (clock.state === 'paused' || serverNow() >= clockLimit(clock))}; }};
  }
  window.DFLBroadcast = {create: create, clockPosition: clockPosition};
})();
