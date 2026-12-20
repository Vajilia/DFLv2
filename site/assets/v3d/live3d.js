/* DFL live 3D view (opt-in, development). A renderer for the Watch now page with the SAME handle as the 2D live viewer: create({entry, live:true, load}) returns
   {node, present(play, elapsed, previousScore, ctx), setTickers({scores, facts, onPick}), state(), destroy()}. It has no clock, no fetch and no storage of its own:
   the page decides what moment is shown and hands over only plays up to the one on screen (an unfinished play arrives with its result masked); everything drawn here comes from
   those arguments. Fixed orientation: away attacks EAST (screen right), home WEST, at every quarter and after every change of possession. Player looks are PLACEHOLDERS derived
   from the public player id, and the field uses only the team colours in the public header: no approved identities or palettes are implied. */
import * as THREE from './vendor/three.module.js';

const LEN = 100, EZ = 10, WID = 160 / 3, MARGIN = 4, FIELD_L = LEN + 2 * EZ, FIELD_W = WID + 2 * MARGIN;
const CAMS = ['sideline', 'end zone', 'top'];
const HOLD_S = 1.2, CARD_S = 2.6;                                // the page's own durations after a traced play and for an event card
const RUBY = '#9B111E';                                           // placeholder lettering colour for the one club with its own field marks; not an approved palette
const ease = u => u * u * (3 - 2 * u);

export function webglAvailable() {
  try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); } catch (e) { return false; }
}
function b64i16(s) { const bin = atob(s), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return new Int16Array(u.buffer); }
function columns(s, n, ncol) {
  const a = b64i16(s), out = [];
  for (let c = 0; c < ncol; c++) { const col = new Float32Array(n); let run = 0; for (let i = 0; i < n; i++) { run += a[c * n + i]; col[i] = run / 100; } out.push(col); }
  return out;
}
function world(off, x, y) { return off === 'away' ? { x: x - LEN / 2, z: WID / 2 - y } : { x: LEN / 2 - x, z: y - WID / 2 }; }
function hash(n) { let h = (Number(n) * 2654435761) >>> 0; h ^= h >>> 15; h = Math.imul(h, 2246822519) >>> 0; return h ^ (h >>> 13); }
const SKIN = ['#f1c9a5', '#e0ac82', '#c68642', '#a1683a', '#7a4a2a', '#4f3322'], HAIR = ['#1b1410', '#3b2a1c', '#6b4a2b', '#b5651d', '#d9b46a', '#8a8a8a'];
function look(id) { const h = hash(id); return { skin: SKIN[h % 6], hair: HAIR[(h >> 4) % 6], style: (h >> 8) % 4 }; }
function sample(a, dt, t) { const f = Math.min(Math.max(t / dt, 0), a.length - 1), i = Math.floor(f), j = Math.min(i + 1, a.length - 1); return a[i] + (a[j] - a[i]) * (f - i); }
const mmss = s => { s = Math.max(0, Math.round(s)); return Math.floor(s / 60) + ':' + ('0' + (s % 60)).slice(-2); };
const ORD = ['', '1st', '2nd', '3rd', '4th'];
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

const decoded = new WeakMap();                                  // one decode per trace object
function decode(p) {
  const t = p && p.trace; if (!t) return null;
  if (decoded.has(t)) return decoded.get(t);
  const n = t.n, pc = columns(t.pos, n, 44), bc = columns(t.ball, n, 3), slots = [];
  for (let k = 0; k < 22; k++) {
    const xs = pc[2 * k], ys = pc[2 * k + 1], X = new Float32Array(n), Z = new Float32Array(n);
    for (let i = 0; i < n; i++) { const w = world(p.off, xs[i], ys[i]); X[i] = w.x; Z[i] = w.z; }
    slots.push({ id: t.ids[k], team: k < 11 ? p.off : (p.off === 'home' ? 'away' : 'home'), X, Z });
  }
  const BX = new Float32Array(n), BZ = new Float32Array(n), BY = new Float32Array(n);
  for (let i = 0; i < n; i++) { const w = world(p.off, bc[0][i], bc[1][i]); BX[i] = w.x; BZ[i] = w.z; BY[i] = bc[2][i]; }
  const d = { n, dt: t.dt, t_end: t.t_end, slots, BX, BZ, BY, ball_from: t.ball_from || 0 };
  decoded.set(t, d); return d;
}

function drawField(home) {
  const PPY = 16, W = FIELD_L * PPY, H = Math.round(FIELD_W * PPY);
  const c = document.createElement('canvas'); c.width = W; c.height = H; const x = c.getContext('2d');
  const X = yd => (yd + FIELD_L / 2) * PPY, Y = yd => (yd + FIELD_W / 2) * PPY;
  const c0 = (home.colors && home.colors[0]) || '#28443A', c1 = (home.colors && home.colors[1]) || '#ffffff', sac = home.abbr === 'SAC';
  x.fillStyle = '#1f4f2c'; x.fillRect(0, 0, W, H);
  for (let i = -LEN / 2; i < LEN / 2; i += 5) { x.fillStyle = ((i / 5) & 1) ? '#2b6a39' : '#31753f'; x.fillRect(X(i), Y(-WID / 2), 5 * PPY, WID * PPY); }
  x.globalAlpha = .9; x.fillStyle = c0; x.fillRect(X(-LEN / 2 - EZ), Y(-WID / 2), EZ * PPY, WID * PPY); x.fillRect(X(LEN / 2), Y(-WID / 2), EZ * PPY, WID * PPY); x.globalAlpha = 1;
  x.strokeStyle = '#f4f4ef'; x.fillStyle = '#f4f4ef'; x.lineWidth = 3; x.strokeRect(X(-LEN / 2 - EZ), Y(-WID / 2), FIELD_L * PPY, WID * PPY);
  for (let i = -LEN / 2; i <= LEN / 2; i += 5) { x.lineWidth = (i % 10 === 0) ? 4 : 2; x.beginPath(); x.moveTo(X(i), Y(-WID / 2)); x.lineTo(X(i), Y(WID / 2)); x.stroke(); }
  x.lineWidth = 2;
  for (let i = -LEN / 2 + 1; i < LEN / 2; i++) for (const zz of [-3.1, 3.1, -WID / 2, WID / 2 - 1]) { x.beginPath(); x.moveTo(X(i), Y(zz)); x.lineTo(X(i), Y(zz + 1)); x.stroke(); }
  x.font = (3 * PPY) + 'px system-ui, sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle';
  for (let i = -40; i <= 40; i += 10) { if (i === 0) continue; const n = String(50 - Math.abs(i)); for (const s of [-1, 1]) { x.save(); x.translate(X(i), Y(s * (WID / 2 - 9))); x.rotate(s > 0 ? Math.PI : 0); x.fillText(n, 0, 0); x.restore(); } }
  x.font = 'bold ' + (5.2 * PPY) + 'px system-ui, sans-serif';
  for (const s of [-1, 1]) { x.save(); x.translate(X(s * (LEN / 2 + EZ / 2)), Y(0)); x.rotate(s * -Math.PI / 2); x.fillStyle = sac ? RUBY : c1; if (sac) { x.strokeStyle = '#f4f4ef'; x.lineWidth = 4; x.strokeText('DFL', 0, 0); } x.fillText(sac ? 'DFL' : (home.abbr || ''), 0, 0); x.restore(); }
  // midfield mark: the home club's own, or for the one club with its own marks a subdued ring, plus four corner hexagons
  x.save(); x.translate(X(0), Y(0));
  if (sac) { x.globalAlpha = .22; x.strokeStyle = '#f4f4ef'; x.lineWidth = 5; x.beginPath(); x.arc(0, 0, 6 * PPY, 0, 2 * Math.PI); x.stroke(); }
  else { x.globalAlpha = .9; x.fillStyle = c0; x.beginPath(); x.arc(0, 0, 6 * PPY, 0, 2 * Math.PI); x.fill(); x.strokeStyle = c1; x.lineWidth = 5; x.stroke(); x.fillStyle = c1; x.font = 'bold ' + (3.2 * PPY) + 'px system-ui, sans-serif'; x.fillText(home.abbr || '', 0, 0); }
  x.restore(); x.globalAlpha = 1;
  if (sac) for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
    x.save(); x.translate(X(sx * (LEN / 2 + EZ - 4)), Y(sz * (WID / 2 - 4))); x.strokeStyle = RUBY; x.fillStyle = 'rgba(155,17,30,.35)'; x.lineWidth = 5; x.beginPath();
    for (let k = 0; k < 6; k++) { const a = Math.PI / 6 + k * Math.PI / 3; x.lineTo(Math.cos(a) * 3 * PPY, Math.sin(a) * 3 * PPY); } x.closePath(); x.fill(); x.stroke(); x.restore();
  }
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8; return tex;
}
function numberTexture(n, color) {
  const c = document.createElement('canvas'); c.width = 64; c.height = 64; const x = c.getContext('2d'); x.font = 'bold 44px system-ui'; x.textAlign = 'center'; x.textBaseline = 'middle';
  x.lineWidth = 6; x.strokeStyle = 'rgba(0,0,0,.8)'; x.strokeText(String(n), 32, 34); x.fillStyle = color; x.fillText(String(n), 32, 34); return new THREE.CanvasTexture(c);
}

export function create(opts) {
  const root = el('div', 'v3d'), canvas = el('canvas', 'v3d-gl');
  const sb = el('div', 'v3d-sb'), banner = el('div', 'v3d-banner'), tick = el('div', 'v3d-tick'), facts = el('div', 'v3d-facts'), ctl = el('div', 'v3d-ctl'),
        camBtn = el('button', 'pb-btn', 'Camera: sideline'), fsBtn = el('button', 'pb-btn', 'Fullscreen'), note = el('span', 'v3d-note', '3D view (beta) · player looks are placeholders');
  camBtn.type = fsBtn.type = 'button'; sb.setAttribute('aria-live', 'polite'); tick.setAttribute('aria-label', 'Scores in other games');
  ctl.append(camBtn, fsBtn, note); root.append(canvas, sb, tick, banner, facts, ctl);
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true }); } catch (e) { renderer = null; }
  if (!renderer || !renderer.getContext()) throw new Error('webgl-unavailable');
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  const scene = new THREE.Scene(); scene.background = new THREE.Color('#0b0f0c');
  const camera = new THREE.PerspectiveCamera(42, 1, 0.5, 400);
  scene.add(new THREE.HemisphereLight('#ffffff', '#2a4a2e', 1.05)); const sun = new THREE.DirectionalLight('#ffffff', 1.0); sun.position.set(-30, 60, 40); scene.add(sun);
  const owned = [];                                              // everything created here, released on destroy
  const own = o => { owned.push(o); return o; };
  const slab = new THREE.Mesh(own(new THREE.BoxGeometry(FIELD_L + 6, 0.6, FIELD_W + 6)), own(new THREE.MeshLambertMaterial({ color: '#17301d' }))); slab.position.y = -0.34; scene.add(slab);
  const postMat = own(new THREE.MeshLambertMaterial({ color: '#f2d43a' }));
  for (const s of [-1, 1]) {
    const g = new THREE.Group();
    const base = new THREE.Mesh(own(new THREE.CylinderGeometry(.15, .15, 4, 8)), postMat); base.position.y = 2; g.add(base);
    const bar = new THREE.Mesh(own(new THREE.CylinderGeometry(.12, .12, 6.2, 8)), postMat); bar.rotation.x = Math.PI / 2; bar.position.y = 3.2; g.add(bar);
    for (const z of [-3.1, 3.1]) { const up = new THREE.Mesh(own(new THREE.CylinderGeometry(.1, .1, 5, 8)), postMat); up.position.set(0, 5.6, z); g.add(up); }
    g.position.x = s * (LEN / 2 + EZ - .5); scene.add(g);
  }
  const bodyGeo = own(new THREE.CapsuleGeometry(.34, .8, 4, 10)), headGeo = own(new THREE.SphereGeometry(.25, 14, 10)), capGeo = own(new THREE.SphereGeometry(.275, 14, 8, 0, Math.PI * 2, 0, Math.PI / 2)),
        tailGeo = own(new THREE.CapsuleGeometry(.09, .5, 3, 6)), longGeo = own(new THREE.BoxGeometry(.5, .75, .2)), pantGeo = own(new THREE.CapsuleGeometry(.27, .5, 3, 8));
  const slots = [];
  for (let k = 0; k < 22; k++) {
    const mat = () => own(new THREE.MeshLambertMaterial()), g = new THREE.Group(), body = new THREE.Mesh(bodyGeo, mat()), pants = new THREE.Mesh(pantGeo, mat()), head = new THREE.Mesh(headGeo, mat()),
          hairM = mat(), cap = new THREE.Mesh(capGeo, hairM), tail = new THREE.Mesh(tailGeo, hairM), long = new THREE.Mesh(longGeo, hairM);
    pants.position.y = .45; body.position.y = 1.15; head.position.y = 1.95; cap.position.y = 1.97; tail.position.set(0, 1.85, -.3); tail.rotation.x = .5; long.position.set(0, 1.7, -.2);
    const spr = new THREE.Sprite(own(new THREE.SpriteMaterial({ transparent: true, depthWrite: false }))); spr.scale.set(1.1, 1.1, 1); spr.position.y = 2.75;
    g.add(pants, body, head, cap, tail, long, spr); g.scale.setScalar(1.12); g.visible = false; scene.add(g);
    slots.push({ g, body, pants, head, hairM, cap, tail, long, spr, id: null, team: null });
  }
  const ball = new THREE.Mesh(own(new THREE.SphereGeometry(.3, 12, 8)), own(new THREE.MeshLambertMaterial({ color: '#7a4a24' }))); ball.scale.set(1, .62, .62); ball.visible = false; scene.add(ball);

  const S = { head: null, ready: false, dead: false, cam: 0, camX: 0, field: null, fieldTex: null, play: null, el: 0, rate: 1, at: performance.now(), prevAt: 0, prevEl: null, prevPlayI: null,
              prevScore: { away: 0, home: 0 }, ctx: null, dressedFor: null, lastEnd: null, onPick: null, raf: 0, lost: false, tickKey: '' };
  const headReady = Promise.resolve(opts.load ? opts.load() : null).then(h => {
    if (S.dead) return; S.head = h; S.ready = true;
    S.fieldTex = own(drawField({ abbr: h.teams.home.abbr, colors: h.teams.home.colors }));
    S.field = new THREE.Mesh(own(new THREE.PlaneGeometry(FIELD_L, FIELD_W)), own(new THREE.MeshLambertMaterial({ map: S.fieldTex }))); S.field.rotation.x = -Math.PI / 2; scene.add(S.field);
    return h;
  });
  function dress(sl, s) {
    const g = S.head, team = g.teams[s.team], c0 = (team.colors && team.colors[0]) || '#888888', c1 = (team.colors && team.colors[1]) || '#ffffff', ro = (g.roster && g.roster[String(s.id)]) || {}, l = look(s.id);
    sl.id = s.id; sl.team = s.team; sl.body.material.color.set(c0); sl.pants.material.color.set(c1); sl.head.material.color.set(l.skin); sl.hairM.color.set(l.hair);
    sl.cap.visible = l.style !== 0; sl.tail.visible = l.style === 2; sl.long.visible = l.style === 3;
    if (sl.spr.material.map) sl.spr.material.map.dispose(); sl.spr.material.map = numberTexture(ro.number ?? '', '#ffffff'); sl.spr.material.needsUpdate = true;
  }
  function placeAt(d, off, tt, still) {                          // players and ball at time tt of a decoded trace (still: its last frame)
    d.slots.forEach((s, k) => {
      const sl = slots[k]; if (sl.id !== s.id || sl.team !== s.team) dress(sl, s);
      let x, z, vx = 0, vz = 0;
      if (still) { x = s.X[d.n - 1]; z = s.Z[d.n - 1]; } else { x = sample(s.X, d.dt, tt); z = sample(s.Z, d.dt, tt); vx = sample(s.X, d.dt, tt + .2) - x; vz = sample(s.Z, d.dt, tt + .2) - z; }
      sl.g.position.set(x, 0, z); sl.g.visible = true;
      const sp = Math.hypot(vx, vz), atk = off === 'away' ? Math.PI / 2 : -Math.PI / 2;
      sl.g.rotation.y = sp > .15 ? Math.atan2(vx, vz) : (s.team === off ? atk : -atk); sl.g.rotation.x = Math.min(sp * .02, .25);
      sl.g.position.y = still ? 0 : Math.abs(Math.sin(tt * 9 + k)) * Math.min(sp, 8) * .018;
    });
    let bx = null, bz = 0, by = 0;
    if (still) { bx = d.BX[d.n - 1]; bz = d.BZ[d.n - 1]; by = d.BY[d.n - 1]; } else if (tt / d.dt >= d.ball_from) { bx = sample(d.BX, d.dt, tt); bz = sample(d.BZ, d.dt, tt); by = sample(d.BY, d.dt, tt); }
    if (bx === null) ball.visible = false; else { ball.visible = true; ball.position.set(bx, .3 + Math.max(by, 0), bz); }
    return bx;
  }
  // The time between plays (the hold after a traced play, the second half of an event card): players mill about where the last movement left them and, when the page
  // has handed over the NEXT play's opening formation (nothing else of it), walk into it so the next snap starts where they already stand. `u` is 0..1 through the walk.
  function settle(dq, q, u, t, form) {
    const want = new Map(); if (form) form.slots.forEach(f => want.set(f.id + '|' + f.team, { x: f.X[0], z: f.Z[0] }));
    dq.slots.forEach((s, k) => {
      const sl = slots[k]; if (sl.id !== s.id || sl.team !== s.team) dress(sl, s);
      const fx = s.X[dq.n - 1], fz = s.Z[dq.n - 1], w = want.get(s.id + '|' + s.team), e = ease(Math.min(Math.max(u, 0), 1)), mill = (1 - e) * .35;
      const tx = w ? w.x : fx, tz = w ? w.z : fz;
      const x = fx + (tx - fx) * e + Math.sin(t * 2.3 + k) * mill, z = fz + (tz - fz) * e + Math.cos(t * 1.9 + k * 1.7) * mill, vx = tx - fx, vz = tz - fz;
      sl.g.position.set(x, 0, z); sl.g.visible = true;
      const sp = Math.hypot(vx, vz) * (u > 0 && u < 1 ? 1 : 0), atk = (form ? form.off : q.off) === 'away' ? Math.PI / 2 : -Math.PI / 2;
      sl.g.rotation.y = sp > .5 ? Math.atan2(vx, vz) : (s.team === (form ? form.off : q.off) ? atk : -atk); sl.g.rotation.x = 0; sl.g.position.y = 0;
    });
    const bx = dq.BX[dq.n - 1], bz = dq.BZ[dq.n - 1], by = dq.BY[dq.n - 1]; ball.visible = true; ball.position.set(bx, .3 + Math.max(by, 0), bz); return bx;
  }
  // the opening formation of the next play only: a one-frame trace the page cut for us (it never hands over the movement, the ball or the result)
  function decodeFormation(next) { if (!next || !next.trace || next.trace.n !== 1) return null; const d = decode(next); return d ? { slots: d.slots, off: next.off } : null; }
  function lastTraced(ctx) { if (!ctx) return null; for (let i = ctx.plays.length - 1; i >= 0; i--) { const q = ctx.plays[i]; if (q.trace) return q; } return null; }
  let cur = null, curBallX = 0;
  function drawFrame(now) {
    if (!S.ready || !S.play) return;
    const p = S.play, d = decode(p);
    // between two hand-overs the moment moves at the rate the page itself is advancing (0 when the view is paused), never past the end of the movement
    const adv = Math.min(.25, Math.max(0, (now - S.at) / 1000)) * S.rate;
    let e = S.el + adv;
    const form = S.ctx && S.ctx.next ? decodeFormation(S.ctx.next) : null;
    if (d) {
      const hold = e - d.t_end;                                   // the page hands over up to HOLD_S past the end of the movement: that time is the settle
      if (hold > 1e-6) curBallX = settle(d, p, (hold - .15) / (HOLD_S - .3), now / 1000, form) ?? curBallX;
      else { e = Math.min(e, d.t_end); curBallX = placeAt(d, p.off, e, e >= d.t_end - 1e-6) ?? curBallX; }
      e = Math.min(e, d.t_end);
    } else {                                                      // an event card: the players stay where the last movement left them and move on in its last HOLD_S
      const q = lastTraced(S.ctx), dq = q && decode(q), age = S.ctx && Number.isFinite(S.ctx.age) ? S.ctx.age + adv : 0;
      if (dq) curBallX = settle(dq, q, (age - (CARD_S - HOLD_S) - .15) / (HOLD_S - .3), now / 1000, form) ?? curBallX; else { slots.forEach(sl => { sl.g.visible = false; }); ball.visible = false; }
    }
    cur = { d, e };
    hud(p, d ? Math.min(e, d.t_end) : 0);
  }
  function hud(p, e) {
    const g = S.head, sc = p.score || S.prevScore, per = p.period <= g.periods ? 'Q' + p.period : 'OT', c = p.clock;
    const clk = p.trace ? Math.max(0, c - e) : c, key = [g.teams.away.abbr, sc.away, sc.home, g.teams.home.abbr, per, mmss(clk), p.down, p.dist, p.kind].join('|');
    if (key !== S.hudKey) {
      S.hudKey = key; sb.textContent = '';
      const mid = el('span', 'mid'); mid.append(el('span', '', per + ' ' + mmss(clk)), document.createElement('br'), el('span', '', p.down ? ORD[p.down] + ' & ' + p.dist : (!p.trace && p.kind && p.kind !== 'snap' ? p.kind : '')));
      sb.append(el('span', 'team', g.teams.away.abbr), el('span', 'score', String(sc.away)), mid, el('span', 'score', String(sc.home)), el('span', 'team', g.teams.home.abbr));
    }
    const text = p.text && p.text !== 'Play in progress.' ? p.text : ''; if (banner.textContent !== text) banner.textContent = text;
  }
  function resize() {
    const w = canvas.clientWidth, h = canvas.clientHeight, pr = renderer.getPixelRatio();
    if (w && h && (canvas.width !== Math.floor(w * pr) || canvas.height !== Math.floor(h * pr))) { renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); }
  }
  let last = performance.now();
  function frame(now) {
    if (S.dead || S.lost) return;
    const dt = Math.min((now - last) / 1000, .25); last = now; resize(); drawFrame(now);
    S.camX += (Math.max(-45, Math.min(45, curBallX || 0)) - S.camX) * Math.min(1, dt * 3);
    const narrow = camera.aspect < 1.1, k = narrow ? 1.5 : 1;
    if (S.cam === 0) { camera.position.set(S.camX, 26 * k, 46 * k); camera.lookAt(S.camX, 0, 0); }
    else if (S.cam === 1) { camera.position.set(S.camX - 48 * k, 22 * k, 0); camera.lookAt(S.camX + 10, 0, 0); }
    else { camera.position.set(S.camX, 80 * k, .01); camera.lookAt(S.camX, 0, 0); }
    renderer.render(scene, camera); S.raf = requestAnimationFrame(frame);
  }
  canvas.addEventListener('webglcontextlost', e => { if (S.dead) return; e.preventDefault(); S.lost = true; if (opts.onLost) opts.onLost(); });      // our own release of the context on destroy is not a loss
  camBtn.addEventListener('click', () => { S.cam = (S.cam + 1) % 3; camBtn.textContent = 'Camera: ' + CAMS[S.cam]; });
  fsBtn.addEventListener('click', () => { if (document.fullscreenElement) document.exitFullscreen(); else if (root.requestFullscreen) root.requestFullscreen(); });
  S.raf = requestAnimationFrame(frame);

  return {
    node: root,
    present(play, seconds, previousScore, liveCtx) {
      if (S.dead || !S.ready) return;
      const now = performance.now();
      // the page says how fast its view is moving (0 when held, paused, buffering or waiting); only without that is the rate inferred, and a first sample never assumes motion
      if (liveCtx && Number.isFinite(liveCtx.rate)) S.rate = Math.max(0, Math.min(1.2, liveCtx.rate));
      else if (S.prevPlayI === play.i && S.prevEl !== null && now > S.prevAt) S.rate = Math.max(0, Math.min(1.2, (seconds - S.prevEl) / ((now - S.prevAt) / 1000)));
      else S.rate = 0;
      S.prevAt = now; S.prevEl = seconds; S.prevPlayI = play.i;
      S.play = play; S.el = seconds; S.at = now; S.prevScore = previousScore || S.prevScore; S.ctx = liveCtx || null;
    },
    setTickers(t) {
      S.onPick = t && t.onPick; const rows = (t && t.scores) || [], fs = (t && t.facts) || [];
      const key = JSON.stringify([rows, fs]); if (key === S.tickKey) return; S.tickKey = key;
      tick.textContent = '';
      rows.forEach(r => {
        const b = el('button', 'pb-btn', r.away + ' ' + r.away_score + ' - ' + r.home_score + ' ' + r.home + (r.status ? ' · ' + r.status : '')); b.type = 'button';
        b.addEventListener('click', () => { if (S.onPick) S.onPick(r.gid); }); tick.append(b);
      });
      tick.hidden = !rows.length; facts.textContent = fs.join('   ·   '); facts.hidden = !fs.length;
    },
    state() { return { loaded: S.ready, index: 0, plays: S.play ? 1 : 0, renderer: '3d', playI: S.play ? S.play.i : null, kind: S.play ? S.play.kind : null, traced: !!(S.play && S.play.trace), t: S.el, playing: false, speed: 1, view: CAMS[S.cam] }; },
    inspect() {                                                   // read-only view of what is drawn, for tests
      return { score: sb.textContent, banner: banner.textContent, facts: facts.textContent, ticker: Array.from(tick.querySelectorAll('button')).map(b => b.textContent), cam: CAMS[S.cam],
        players: slots.filter(s => s.g.visible).map(s => ({ id: s.id, team: s.team, x: s.g.position.x, z: s.g.position.z })), ball: ball.visible ? { x: ball.position.x, z: ball.position.z } : null,
        ctx: S.ctx && { plays: S.ctx.plays.length, idx: S.ctx.idx, next: S.ctx.next ? { i: S.ctx.next.i, n: S.ctx.next.trace && S.ctx.next.trace.n, keys: Object.keys(S.ctx.next) } : null },
        memory: { geometries: renderer.info.memory.geometries, textures: renderer.info.memory.textures }, off: S.play && S.play.off, el: cur && cur.e };
    },
    destroy() {
      S.dead = true; cancelAnimationFrame(S.raf);
      if (S.field) scene.remove(S.field);
      slots.forEach(sl => { if (sl.spr.material.map) sl.spr.material.map.dispose(); });
      owned.forEach(o => { if (o && o.dispose) o.dispose(); });
      renderer.dispose(); if (renderer.forceContextLoss) renderer.forceContextLoss();
      root.textContent = '';
    },
    ready: headReady,
  };
}
