/* DFL 3D replay: development toy (not part of the site). Reads published playback files only (format dfl-public-playback v1) from ./data/ and draws them with three.js.
   Rules it keeps: AWAY ALWAYS ATTACKS EAST (screen right), HOME WEST (screen left), at every quarter and after every change of possession; read-only, GET only, one game file at a time;
   only plays up to the one on screen feed any display (no later play, score or text is ever read into the page); player looks are PLACEHOLDERS derived from the public player id. */
import * as THREE from './vendor/three.module.js';

const LEN = 100, EZ = 10, WID = 160 / 3, MARGIN = 4, FIELD_L = LEN + 2 * EZ, FIELD_W = WID + 2 * MARGIN;
const HUDDLE_S = 2.0, HOLD_S = 1.2, CARD_S = 2.6, SPEEDS = [0.25, 0.5, 1, 2, 4];
const RUBY = '#9B111E';                                   // placeholder DFL lettering colour named in the direction note; not an approved palette
const SAC = 'SAC';                                        // the one club with its own field marks (subdued midfield mark, ruby DFL lettering, four corner hexagons)
const q = new URLSearchParams(location.search);
const BASE = q.get('base') || 'data/';
const $ = id => document.getElementById(id);

// ------------------------------------------------------------------------------------------------------------------------------- data
function b64i16(s) { const bin = atob(s), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return new Int16Array(u.buffer); }
function columns(s, n, ncol) {                              // column-delta: for each column n values, the first absolute, then changes; hundredths of a yard
  const a = b64i16(s), out = [];
  for (let c = 0; c < ncol; c++) { const col = new Float32Array(n); let run = 0; for (let i = 0; i < n; i++) { run += a[c * n + i]; col[i] = run / 100; } out.push(col); }
  return out;
}
// field coordinates: x yards from the offence's own goal line, y across (to the offence's LEFT). World: X east (+), Z south (+), centred on midfield.
function world(off, x, y) { return off === 'away' ? { x: x - LEN / 2, z: WID / 2 - y } : { x: LEN / 2 - x, z: y - WID / 2 }; }
function hash(n) { let h = (Number(n) * 2654435761) >>> 0; h ^= h >>> 15; h = Math.imul(h, 2246822519) >>> 0; return h ^ (h >>> 13); }
const SKIN = ['#f1c9a5', '#e0ac82', '#c68642', '#a1683a', '#7a4a2a', '#4f3322'], HAIR = ['#1b1410', '#3b2a1c', '#6b4a2b', '#b5651d', '#d9b46a', '#8a8a8a'];
function look(id) { const h = hash(id); return { skin: SKIN[h % 6], hair: HAIR[(h >> 4) % 6], style: (h >> 8) % 4, placeholder: true }; }
const ease = u => u * u * (3 - 2 * u);

function prepare(g) {                                       // decode every trace once, in world coordinates; nothing here reads beyond the file's own plays
  const plays = g.plays.map((p, i) => ({ p, i, tr: null }));
  for (const pl of plays) {
    const t = pl.p.trace; if (!t) continue;
    const n = t.n, pc = columns(t.pos, n, 44), bc = columns(t.ball, n, 3), ids = t.ids, off = pl.p.off;
    const slots = [];
    for (let k = 0; k < 22; k++) {
      const xs = pc[2 * k], ys = pc[2 * k + 1], X = new Float32Array(n), Z = new Float32Array(n);
      for (let i = 0; i < n; i++) { const w = world(off, xs[i], ys[i]); X[i] = w.x; Z[i] = w.z; }
      slots.push({ id: ids[k], role: t.roles[k], team: k < 11 ? off : (off === 'home' ? 'away' : 'home'), X, Z });
    }
    const BX = new Float32Array(n), BZ = new Float32Array(n), BY = new Float32Array(n);
    for (let i = 0; i < n; i++) { const w = world(off, bc[0][i], bc[1][i]); BX[i] = w.x; BZ[i] = w.z; BY[i] = bc[2][i]; }
    pl.tr = { n, dt: t.dt, t_end: t.t_end, slots, BX, BZ, BY, ball_from: t.ball_from || 0, los: world(off, t.los, WID / 2).x };
  }
  return plays;
}

// ------------------------------------------------------------------------------------------------------------------------------- field
function drawField(home, away) {
  const PPY = 16, W = FIELD_L * PPY, H = Math.round(FIELD_W * PPY);
  const c = document.createElement('canvas'); c.width = W; c.height = H; const x = c.getContext('2d');
  const X = yd => (yd + FIELD_L / 2) * PPY, Y = yd => (yd + FIELD_W / 2) * PPY;      // world yards -> pixels (top = north)
  const sac = home.abbr === SAC, c0 = home.colors[0] || '#28443A', c1 = home.colors[1] || '#ffffff';
  x.fillStyle = '#1f4f2c'; x.fillRect(0, 0, W, H);
  for (let i = -LEN / 2; i < LEN / 2; i += 5) { x.fillStyle = ((i / 5) & 1) ? '#2b6a39' : '#31753f'; x.fillRect(X(i), Y(-WID / 2), 5 * PPY, WID * PPY); }
  x.globalAlpha = .9; x.fillStyle = c0; x.fillRect(X(-LEN / 2 - EZ), Y(-WID / 2), EZ * PPY, WID * PPY); x.fillRect(X(LEN / 2), Y(-WID / 2), EZ * PPY, WID * PPY); x.globalAlpha = 1;
  x.strokeStyle = '#f4f4ef'; x.fillStyle = '#f4f4ef'; x.lineWidth = 3;
  x.strokeRect(X(-LEN / 2 - EZ), Y(-WID / 2), FIELD_L * PPY, WID * PPY);
  for (let i = -LEN / 2; i <= LEN / 2; i += 5) { x.lineWidth = (i % 10 === 0) ? 4 : 2; x.beginPath(); x.moveTo(X(i), Y(-WID / 2)); x.lineTo(X(i), Y(WID / 2)); x.stroke(); }
  x.lineWidth = 2;
  for (let i = -LEN / 2 + 1; i < LEN / 2; i++) for (const zz of [-3.1, 3.1, -WID / 2, WID / 2 - 1]) { x.beginPath(); x.moveTo(X(i), Y(zz)); x.lineTo(X(i), Y(zz + (Math.abs(zz) > 10 ? 1 : 1))); x.stroke(); }
  x.font = (3 * PPY) + 'px system-ui, sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle';
  for (let i = -40; i <= 40; i += 10) { if (i === 0) continue; const n = String(50 - Math.abs(i)); for (const s of [-1, 1]) { x.save(); x.translate(X(i), Y(s * (WID / 2 - 9))); x.rotate(s > 0 ? Math.PI : 0); x.fillText(n, 0, 0); x.restore(); } }
  // end zone lettering: the home club's own mark, read from the sideline; Sacramento: ruby DFL lettering
  x.font = 'bold ' + (5.2 * PPY) + 'px system-ui, sans-serif';
  for (const s of [-1, 1]) { x.save(); x.translate(X(s * (LEN / 2 + EZ / 2)), Y(0)); x.rotate(s * -Math.PI / 2); x.fillStyle = sac ? RUBY : c1; if (sac) { x.strokeStyle = '#f4f4ef'; x.lineWidth = 4; x.strokeText('DFL', 0, 0); } x.fillText(sac ? 'DFL' : home.abbr, 0, 0); x.restore(); }
  // midfield mark
  x.save(); x.translate(X(0), Y(0));
  if (sac) { x.globalAlpha = .22; x.strokeStyle = '#f4f4ef'; x.lineWidth = 5; x.beginPath(); x.arc(0, 0, 6 * PPY, 0, 2 * Math.PI); x.stroke(); }
  else { x.globalAlpha = .9; x.fillStyle = c0; x.beginPath(); x.arc(0, 0, 6 * PPY, 0, 2 * Math.PI); x.fill(); x.strokeStyle = c1; x.lineWidth = 5; x.stroke(); x.fillStyle = c1; x.font = 'bold ' + (3.2 * PPY) + 'px system-ui, sans-serif'; x.fillText(home.abbr, 0, 0); }
  x.restore(); x.globalAlpha = 1;
  if (sac) for (const sx of [-1, 1]) for (const sz of [-1, 1]) {            // four corner hexagons
    x.save(); x.translate(X(sx * (LEN / 2 + EZ - 4)), Y(sz * (WID / 2 - 4))); x.strokeStyle = RUBY; x.fillStyle = 'rgba(155,17,30,.35)'; x.lineWidth = 5; x.beginPath();
    for (let k = 0; k < 6; k++) { const a = Math.PI / 6 + k * Math.PI / 3; x.lineTo(Math.cos(a) * 3 * PPY, Math.sin(a) * 3 * PPY); } x.closePath(); x.fill(); x.stroke(); x.restore();
  }
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8; return tex;
}

// ------------------------------------------------------------------------------------------------------------------------------- scene
const canvas = $('gl');
let renderer = null;
try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true }); } catch (e) { renderer = null; }
if (!renderer || !renderer.getContext()) {                                     // no WebGL (or the context could not start): say so instead of showing a blank canvas, and stop here
  canvas.style.display = 'none'; const fb = $('fallback'); fb.hidden = false;
  fb.textContent = 'The 3D view could not start in this browser (WebGL is not available). Nothing is wrong with the league or the data. A short recording of the viewer is on the preview page, and the viewer works in a browser with WebGL turned on.';
  $('controls').style.display = 'none'; $('ticker').style.display = 'none';
  window.__v3d = { fallback: true };
  throw new Error('webgl-unavailable');
}
renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
const scene = new THREE.Scene(); scene.background = new THREE.Color('#0b0f0c');
const camera = new THREE.PerspectiveCamera(42, 1, 0.5, 400);
scene.add(new THREE.HemisphereLight('#ffffff', '#2a4a2e', 1.05)); const sun = new THREE.DirectionalLight('#ffffff', 1.0); sun.position.set(-30, 60, 40); scene.add(sun);
let fieldMesh = null, fieldTex = null; const posts = new THREE.Group(); scene.add(posts);
const slab = new THREE.Mesh(new THREE.BoxGeometry(FIELD_L + 6, 0.6, FIELD_W + 6), new THREE.MeshLambertMaterial({ color: '#17301d' })); slab.position.y = -0.34; scene.add(slab);
for (const s of [-1, 1]) {                                                    // goal posts at the back of each end zone
  const m = new THREE.MeshLambertMaterial({ color: '#f2d43a' }), g = new THREE.Group();
  const base = new THREE.Mesh(new THREE.CylinderGeometry(.15, .15, 4, 8), m); base.position.y = 2; g.add(base);
  const bar = new THREE.Mesh(new THREE.CylinderGeometry(.12, .12, 6.2, 8), m); bar.rotation.x = Math.PI / 2; bar.position.y = 3.2; g.add(bar);
  for (const z of [-3.1, 3.1]) { const up = new THREE.Mesh(new THREE.CylinderGeometry(.1, .1, 5, 8), m); up.position.set(0, 5.6, z); g.add(up); }
  g.position.x = s * (LEN / 2 + EZ - .5); posts.add(g);
}
function numberTexture(n, color) {
  const c = document.createElement('canvas'); c.width = 64; c.height = 64; const x = c.getContext('2d'); x.font = 'bold 44px system-ui'; x.textAlign = 'center'; x.textBaseline = 'middle';
  x.lineWidth = 6; x.strokeStyle = 'rgba(0,0,0,.8)'; x.strokeText(String(n), 32, 34); x.fillStyle = color; x.fillText(String(n), 32, 34); return new THREE.CanvasTexture(c);
}
const bodyGeo = new THREE.CapsuleGeometry(.34, .8, 4, 10), headGeo = new THREE.SphereGeometry(.25, 14, 10), capGeo = new THREE.SphereGeometry(.275, 14, 8, 0, Math.PI * 2, 0, Math.PI / 2),
      tailGeo = new THREE.CapsuleGeometry(.09, .5, 3, 6), longGeo = new THREE.BoxGeometry(.5, .75, .2), pantGeo = new THREE.CapsuleGeometry(.27, .5, 3, 8);
const slots = [];
for (let k = 0; k < 22; k++) {
  const g = new THREE.Group(), body = new THREE.Mesh(bodyGeo, new THREE.MeshLambertMaterial()), pants = new THREE.Mesh(pantGeo, new THREE.MeshLambertMaterial({ color: '#dddddd' })),
        head = new THREE.Mesh(headGeo, new THREE.MeshLambertMaterial()), hairM = new THREE.MeshLambertMaterial(), cap = new THREE.Mesh(capGeo, hairM), tail = new THREE.Mesh(tailGeo, hairM), long = new THREE.Mesh(longGeo, hairM);
  pants.position.y = .45; body.position.y = 1.15; head.position.y = 1.95; cap.position.y = 1.97; tail.position.set(0, 1.85, -.3); tail.rotation.x = .5; long.position.set(0, 1.7, -.2);
  const spr = new THREE.Sprite(new THREE.SpriteMaterial({ transparent: true, depthWrite: false })); spr.scale.set(1.1, 1.1, 1); spr.position.y = 2.75;
  g.add(pants, body, head, cap, tail, long, spr); g.scale.setScalar(1.12); g.visible = false; scene.add(g);
  slots.push({ g, body, pants, head, hairM, cap, tail, long, spr, id: null, team: null, shown: null });
}
const ball = new THREE.Mesh(new THREE.SphereGeometry(.3, 12, 8), new THREE.MeshLambertMaterial({ color: '#7a4a24' })); ball.scale.set(1, .62, .62); ball.visible = false; scene.add(ball);

// ------------------------------------------------------------------------------------------------------------------------------- state
const S = { index: null, gid: null, game: null, plays: [], segs: [], total: 0, t: 0, playing: true, speed: 2, cam: 0, camX: 0, home: null, prevEnd: null, loadToken: 0, err: null };
const CAMS = ['sideline', 'end zone', 'top'];

function buildSegments() {
  S.segs = []; let t = 0;
  for (const pl of S.plays) {
    if (pl.tr) { S.segs.push({ i: pl.i, ph: 'huddle', t0: t, t1: t + HUDDLE_S }); t += HUDDLE_S; S.segs.push({ i: pl.i, ph: 'trace', t0: t, t1: t + pl.tr.t_end }); t += pl.tr.t_end; S.segs.push({ i: pl.i, ph: 'hold', t0: t, t1: t + HOLD_S }); t += HOLD_S; }
    else { S.segs.push({ i: pl.i, ph: 'card', t0: t, t1: t + CARD_S }); t += CARD_S; }
  }
  S.total = t;
}
function segAt(t) { let lo = 0, hi = S.segs.length - 1; while (lo < hi) { const m = (lo + hi + 1) >> 1; if (S.segs[m].t0 <= t) lo = m; else hi = m - 1; } return S.segs[lo]; }
function endPositions(upTo) {                                  // where each player id stood when the last traced play before `upTo` ended
  for (let i = upTo - 1; i >= 0; i--) { const pl = S.plays[i]; if (!pl.tr) continue; const m = {}; for (const s of pl.tr.slots) m[s.id] = { x: s.X[pl.tr.n - 1], z: s.Z[pl.tr.n - 1] }; return m; }
  return null;
}
function bench(team, id) { const h = hash(id); return { x: -20 + (h % 40), z: (team === 'home' ? 1 : -1) * (WID / 2 + 3.5) }; }
function sample(a, dt, t) { const f = Math.min(Math.max(t / dt, 0), a.length - 1), i = Math.floor(f), j = Math.min(i + 1, a.length - 1); return a[i] + (a[j] - a[i]) * (f - i); }

function dress(sl, s, g) {
  const team = g.teams[s.team], c0 = team.colors[0] || '#888888', c1 = team.colors[1] || '#ffffff', ro = g.roster[String(s.id)] || {}, l = look(s.id);
  sl.id = s.id; sl.team = s.team; sl.body.material.color.set(c0); sl.pants.material.color.set(c1); sl.head.material.color.set(l.skin); sl.hairM.color.set(l.hair);
  sl.cap.visible = l.style !== 0; sl.tail.visible = l.style === 2; sl.long.visible = l.style === 3; sl.look = l;
  if (sl.spr.material.map) sl.spr.material.map.dispose(); sl.spr.material.map = numberTexture(ro.number ?? '', '#ffffff'); sl.spr.material.needsUpdate = true;
}

let dressedFor = -1;
function pose(t) {
  const seg = segAt(t), pl = S.plays[seg.i], g = S.game, out = { seg, pl };
  if (pl.tr) {
    if (dressedFor !== pl.i) { pl.tr.slots.forEach((s, k) => dress(slots[k], s, g)); dressedFor = pl.i; }
    const tr = pl.tr, prev = endPositions(pl.i);
    const u = (t - seg.t0) / (seg.t1 - seg.t0);
    tr.slots.forEach((s, k) => {
      const sl = slots[k]; let x, z, vx = 0, vz = 0;
      if (seg.ph === 'huddle') {
        const from = (prev && prev[s.id]) || bench(s.team, s.id), e = ease(Math.min(u, 1)), mill = (1 - e) * .35;
        x = from.x + (s.X[0] - from.x) * e + Math.sin(t * 2.3 + k) * mill; z = from.z + (s.Z[0] - from.z) * e + Math.cos(t * 1.9 + k * 1.7) * mill; vx = s.X[0] - from.x; vz = s.Z[0] - from.z;
      } else if (seg.ph === 'trace') {
        const tt = t - seg.t0; x = sample(s.X, tr.dt, tt); z = sample(s.Z, tr.dt, tt); const t2 = sample(s.X, tr.dt, tt + .2) - x, z2 = sample(s.Z, tr.dt, tt + .2) - z; vx = t2; vz = z2;
      } else { x = s.X[tr.n - 1]; z = s.Z[tr.n - 1]; }
      sl.g.position.set(x, 0, z); sl.g.visible = true; sl.x = x; sl.z = z;
      const sp = Math.hypot(vx, vz), atk = pl.p.off === 'away' ? Math.PI / 2 : -Math.PI / 2;           // standing players face the way their side is attacking or defending (away east, home west)
      sl.g.rotation.y = sp > .15 ? Math.atan2(vx, vz) : (s.team === pl.p.off ? atk : -atk);
      sl.g.rotation.x = Math.min(sp * .02, .25); sl.g.position.y = seg.ph === 'trace' ? Math.abs(Math.sin(t * 9 + k)) * Math.min(sp, 8) * .018 : 0;
    });
    let bx = null, bz = 0, by = 0;
    if (seg.ph === 'trace') { const tt = t - seg.t0; if (tt / tr.dt >= tr.ball_from) { bx = sample(tr.BX, tr.dt, tt); bz = sample(tr.BZ, tr.dt, tt); by = sample(tr.BY, tr.dt, tt); } }
    else if (seg.ph === 'huddle') { bx = tr.los; bz = 0; by = 0; }
    else { bx = tr.BX[tr.n - 1]; bz = tr.BZ[tr.n - 1]; by = tr.BY[tr.n - 1]; }
    if (bx === null) ball.visible = false; else { ball.visible = true; ball.position.set(bx, .3 + Math.max(by, 0), bz); }
    out.ball = bx === null ? null : { x: bx, z: bz };
  } else { slots.forEach(sl => { sl.g.visible = false; }); ball.visible = false; dressedFor = -1; out.ball = null; }
  return out;
}

function teamsScore(i, ph, u) {                                // score shown: the score after every play BEFORE this one; this play's score appears when it ends
  const pl = S.plays[i], prev = i > 0 ? S.plays[i - 1].p.score : { away: 0, home: 0 };
  const done = ph === 'hold' || (ph === 'card' && u > .25) || (ph === 'trace' && u >= .999);
  return done ? pl.p.score : prev;
}
function clockOf(pl, ph, tt) {
  const c = pl.p.clock; if (ph === 'trace') return Math.max(0, c - tt); if (ph === 'hold') return Math.max(0, c - pl.tr.t_end); return c;
}
const mmss = s => { s = Math.max(0, Math.round(s)); return Math.floor(s / 60) + ':' + ('0' + (s % 60)).slice(-2); };
const ORD = ['', '1st', '2nd', '3rd', '4th'];
function hud(o, t) {
  const g = S.game, seg = o.seg, pl = o.pl, u = (t - seg.t0) / (seg.t1 - seg.t0), sc = teamsScore(pl.i, seg.ph, u), p = pl.p;
  const clk = clockOf(pl, seg.ph, t - seg.t0), per = p.period <= g.periods ? 'Q' + p.period : 'OT';
  const sb = $('scoreboard'); sb.textContent = '';
  const mk = (cls, txt) => { const e = document.createElement('span'); e.className = cls; e.textContent = txt; return e; };
  const mid = document.createElement('span'); mid.className = 'mid';
  mid.append(mk('', per + ' ' + mmss(clk)), document.createElement('br'), mk('', p.down ? ORD[p.down] + ' & ' + p.dist : ((seg.ph === 'card' || seg.ph === 'hold') ? (p.kind || '') : '')));
  sb.append(mk('team', g.teams.away.abbr), mk('score', String(sc.away)), mid, mk('score', String(sc.home)), mk('team', g.teams.home.abbr));
  const on = $('ticker').querySelector('button.on'); if (on) { const want = g.teams.away.abbr + ' ' + sc.away + ' - ' + sc.home + ' ' + g.teams.home.abbr; if (on.textContent !== want) on.textContent = want; }
  $('banner').textContent = (seg.ph === 'hold' || seg.ph === 'card') ? p.text : '';
  const ended = seg.ph === 'hold' || (seg.ph === 'card' && u > .25) || (seg.ph === 'trace' && u >= .999);
  const done = S.plays.slice(0, ended ? pl.i + 1 : pl.i), last = done.filter(x => x.p.pts).slice(-1)[0], facts = [];             // nothing from the play on screen, or later, until that play has ended
  facts.push(sc.away === sc.home ? 'Tied ' + sc.away + '-' + sc.home : (sc.away > sc.home ? g.teams.away.name : g.teams.home.name) + ' lead ' + Math.max(sc.away, sc.home) + '-' + Math.min(sc.away, sc.home));
  facts.push('Plays completed: ' + done.length + ' · ' + done.filter(x => x.tr).length + ' with recorded movement so far'); if (last) facts.push('Last scoring play: ' + last.p.text);
  $('facts').textContent = facts.join('   ·   ');
  $('status').textContent = g.gid + ' · ' + seg.ph + ' · ' + S.speed + 'x · camera ' + CAMS[S.cam];
}

// ------------------------------------------------------------------------------------------------------------------------------- loop
function resize() { const w = canvas.clientWidth, h = canvas.clientHeight; if (canvas.width !== Math.floor(w * renderer.getPixelRatio()) || canvas.height !== Math.floor(h * renderer.getPixelRatio())) renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); }
let last = performance.now(), cur = null;
function frame(now) {
  const dt = Math.min((now - last) / 1000, .25); last = now; resize();
  if (S.game) { if (S.playing) S.t = Math.min(S.t + dt * S.speed, S.total - .001); cur = pose(S.t); hud(cur, S.t); }
  const tx = cur && cur.ball ? cur.ball.x : 0; S.camX += (Math.max(-45, Math.min(45, tx)) - S.camX) * Math.min(1, dt * 3);
  const narrow = camera.aspect < 1.1, k = narrow ? 1.5 : 1;
  if (S.cam === 0) { camera.position.set(S.camX, 26 * k, 46 * k); camera.lookAt(S.camX, 0, 0); }
  else if (S.cam === 1) { camera.position.set(S.camX - 48 * k, 22 * k, 0); camera.lookAt(S.camX + 10, 0, 0); }
  else { camera.position.set(S.camX, 80 * k, .01); camera.lookAt(S.camX, 0, 0); }
  renderer.render(scene, camera); requestAnimationFrame(frame);
}

async function getJSON(url) { const r = await fetch(url, { cache: 'no-store' }); if (!r.ok) throw new Error(url.split('/').pop() + ' ' + r.status); return r.json(); }
function setPlaying(v) { S.playing = !!v; $('play').textContent = S.playing ? 'Pause' : 'Play'; }
function ticker() {                                                              // a replay prototype, not a live-score ticker: matchups only; the selected game's score is on the scoreboard
  const el = $('ticker'); el.textContent = '';
  (S.index.games || []).forEach(e => { const b = document.createElement('button'); b.type = 'button'; b.dataset.gid = e.gid; b.className = e.gid === S.gid ? 'on' : '';
    b.textContent = e.away + ' at ' + e.home; b.addEventListener('click', () => setGame(e.gid)); el.append(b); });
  const on = el.querySelector('button.on'); if (on && on.scrollIntoView) on.scrollIntoView({ block: 'nearest', inline: 'center' });
}
function clearScreen() {                                                         // nothing of the old game survives a switch: players, ball, scoreboard, banner, facts, demonstration label, errors
  S.game = null; S.plays = []; S.segs = []; S.total = 0; S.t = 0; dressedFor = -1; cur = null; slots.forEach(sl => { sl.g.visible = false; }); ball.visible = false;
  for (const id of ['banner', 'scoreboard', 'facts', 'demo', 'status']) $(id).textContent = '';
  $('retry').hidden = true;
}
function disposeField() {                                                        // release the old field's geometry, material and texture
  if (!fieldMesh) return;
  scene.remove(fieldMesh); fieldMesh.geometry.dispose(); fieldMesh.material.dispose(); if (fieldMesh.material.map) fieldMesh.material.map.dispose(); fieldTex = null; fieldMesh = null;
}
async function setGame(gid) {
  const token = ++S.loadToken, e = (S.index.games || []).find(x => x.gid === gid); if (!e) return;
  setPlaying(false); S.gid = gid; clearScreen(); ticker(); S.pendingGid = gid;
  $('status').textContent = 'loading ' + e.away + ' at ' + e.home + '…';
  let g;
  try { g = await getJSON(BASE + e.file); } catch (err) {
    if (token !== S.loadToken) return;                                           // a failure of a game that is no longer wanted says nothing
    S.err = 'could not load this game'; $('status').textContent = S.err + ' (' + err.message + ')'; $('retry').hidden = false; return;
  }
  if (token !== S.loadToken) return;
  if (g.format !== 'dfl-public-playback' || g.format_version !== 1 || g.gid !== gid) { S.err = 'unreadable game file'; $('status').textContent = S.err; $('retry').hidden = false; return; }
  S.game = g; S.plays = prepare(g); buildSegments(); S.t = 0; S.err = null; S.pendingGid = null; $('status').textContent = '';
  $('demo').textContent = typeof g.demo_label === 'string' ? g.demo_label : '';
  disposeField();
  fieldTex = drawField({ abbr: g.teams.home.abbr, colors: g.teams.home.colors }, g.teams.away);
  fieldMesh = new THREE.Mesh(new THREE.PlaneGeometry(FIELD_L, FIELD_W), new THREE.MeshLambertMaterial({ map: fieldTex })); fieldMesh.rotation.x = -Math.PI / 2; scene.add(fieldMesh);
  setPlaying(true);
}
$('retry').addEventListener('click', () => { if (S.gid) setGame(S.gid); });
$('play').addEventListener('click', () => setPlaying(!S.playing));
$('slower').addEventListener('click', () => { S.speed = SPEEDS[Math.max(0, SPEEDS.indexOf(S.speed) - 1)]; $('speed').textContent = S.speed + 'x'; });
$('faster').addEventListener('click', () => { S.speed = SPEEDS[Math.min(SPEEDS.length - 1, SPEEDS.indexOf(S.speed) + 1)]; $('speed').textContent = S.speed + 'x'; });
$('cam').addEventListener('click', () => { S.cam = (S.cam + 1) % 3; $('cam').textContent = 'Camera: ' + CAMS[S.cam]; });
$('full').addEventListener('click', () => { if (document.fullscreenElement) document.exitFullscreen(); else $('stage').requestFullscreen(); });
addEventListener('keydown', e => { if (e.key === ' ') { e.preventDefault(); $('play').click(); } });

(async () => {
  try {
    S.index = await getJSON(BASE + 'index.json'); S.speed = 1; $('speed').textContent = '1x'; ticker();
    const want = q.get('game'); const first = (S.index.games || []).find(x => x.gid === want) || (S.index.games || [])[0];
    if (first) await setGame(first.gid); else $('status').textContent = 'no replays published yet';
  } catch (e) { $('status').textContent = 'could not load: ' + e.message; }
  requestAnimationFrame(frame);
})();

// test hooks: read-only views of what is drawn, and a seek that never reads past the play shown
window.__v3d = {
  state() {
    const o = cur; if (!o) return { gid: S.gid, play: null, phase: null, players: [], loading: true, playing: S.playing, scoreText: $('scoreboard').textContent, banner: $('banner').textContent, facts: $('facts').textContent };
    const seg = o.seg, pl = o.pl;
    return { gid: S.gid, play: pl.i, phase: seg.ph, off: pl.p.off, traced: !!pl.tr, t: S.t, total: S.total, playing: S.playing, cam: CAMS[S.cam], fullscreen: !!document.fullscreenElement, ball: o.ball,
      players: pl.tr ? slots.map((s, k) => ({ id: s.id, team: s.team, role: pl.tr.slots[k].role, x: s.x, z: s.z, look: s.look })) : [], scoreText: $('scoreboard').textContent, banner: $('banner').textContent, facts: $('facts').textContent,
      home: S.game && S.game.teams.home.abbr, away: S.game && S.game.teams.away.abbr, fieldHome: S.game && S.game.teams.home.abbr };
  },
  seek(i, ph, u) { const s = S.segs.find(x => x.i === i && x.ph === ph); if (!s) return false; setPlaying(false); S.t = s.t0 + (s.t1 - s.t0) * (u ?? 0) + 1e-6; return true; },
  playsInfo() { return S.plays.map(p => ({ i: p.i, off: p.p.off, traced: !!p.tr, period: p.p.period, kind: p.p.kind, los: p.tr ? p.tr.los : null })); },
  setGame, pause() { setPlaying(false); }, resume() { setPlaying(true); },
  memory() { const m = renderer.info.memory; return { geometries: m.geometries, textures: m.textures, programs: renderer.info.programs.length, children: scene.children.length }; },
  at(t) { setPlaying(false); S.t = Math.min(Math.max(t, 0), S.total - .001); if (S.game) { cur = pose(S.t); hud(cur, S.t); } renderer.render(scene, camera); return S.t; },        // for filming: one drawn frame at a chosen time
  segTimes(i) { const a = S.segs.filter(x => x.i === i), nx = S.segs.filter(x => x.i === i + 1); return { start: a[0].t0, end: a[a.length - 1].t1, card_end: nx.length ? nx[nx.length - 1].t1 : a[a.length - 1].t1 }; },
  retryVisible() { return !$('retry').hidden; }, demoLabel() { return $('demo').textContent; }, requests() { return performance.getEntriesByType('resource').map(r => r.name); },
};
