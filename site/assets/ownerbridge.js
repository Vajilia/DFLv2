/* Optional "Mark this moment" bridge for the league owner. Loaded only when the site's config names an owner origin (window.DFL_CONFIG.ownerOrigin); an ordinary viewer never loads it.

   What it can do: at a button press, take the last frame the viewer actually displayed (game, play, exact viewed position, mode, surface: handed in by the Watch Now page, never the live
   clock or a saved position) and send ONLY that, plus a version, the run and a fresh mark id, to the owner page that opened this window, at the one configured origin (never a wildcard).
   What it cannot do: it holds no token, no note text and no write or pause capability; it only receives a pairing request and a "saved" answer from the owner page.
   Without pairing (the owner page did not open this window, or the browser cut the link) the button shows a copyable position code instead, to paste into the owner page. */
(function () {
  'use strict';
  var ID_RE = /^[A-Za-z0-9_-]{8,64}$/;
  function node(tag, text, cls) { var n = document.createElement(tag); if (text != null) n.textContent = text; if (cls) n.className = cls; return n; }
  function newId() {
    var a = new Uint8Array(12), s = '', i;
    crypto.getRandomValues(a);
    for (i = 0; i < a.length; i++) s += ('0' + a[i].toString(16)).slice(-2);
    return s;
  }
  function b64url(text) { return btoa(unescape(encodeURIComponent(text))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); }

  function create(o) {
    var origin = o.origin, paired = null, pending = {}, timer = 0;
    var box = node('div', null, 'bc-mark'), btn = node('button', 'Mark this moment', 'pb-btn'), status = node('span', '', 'muted');
    var codeRow = node('p', null, 'bc-mark-code'), codeIn = node('input'), copyBtn = node('button', 'Copy position code', 'pb-btn');
    btn.type = copyBtn.type = 'button'; status.setAttribute('role', 'status');
    codeIn.type = 'text'; codeIn.readOnly = true; codeIn.setAttribute('aria-label', 'Position code to paste into the owner page'); codeRow.hidden = true;
    codeRow.append(codeIn, copyBtn); box.append(btn, status, codeRow);

    function say(t) { status.textContent = t; }
    function post(msg) { paired.win.postMessage(msg, origin); }          // the exact configured origin: never '*'
    function showCode(mark) {
      var code = 'dflmark1.' + b64url(JSON.stringify(mark));
      codeIn.value = code; codeRow.hidden = false;
      return code;
    }
    function fail(mark, why) { showCode(mark); say(why + ' Paste the position code into the owner page instead.'); }

    btn.onclick = function () {
      var shown = o.capture();                                         // synchronous: the last displayed frame, taken at the press
      if (!shown) { say('Nothing is on screen yet.'); return; }
      var mark = {v: 1, run: shown.run, gid: shown.gid, play: shown.play, pos: shown.pos, mode: shown.mode, surface: shown.surface, id: newId()};
      codeRow.hidden = true;
      if (!paired) { fail(mark, 'This window is not paired with the owner page.'); return; }
      pending[mark.id] = mark;
      try { post({dfl: 'viewer', v: 1, type: 'mark', nonce: paired.nonce, mark: mark}); } catch (e) { delete pending[mark.id]; fail(mark, 'Could not reach the owner page.'); return; }
      say('Sent. Waiting for the owner page to save it…');
      clearTimeout(timer);
      timer = setTimeout(function () { if (pending[mark.id]) { fail(mark, 'Not confirmed as saved.'); } }, 15000);
    };
    copyBtn.onclick = function () {
      codeIn.select();
      try { navigator.clipboard.writeText(codeIn.value).then(function () { say('Position code copied.'); }, function () { say('Select the code and copy it.'); }); } catch (e) { say('Select the code and copy it.'); }
    };

    function onMessage(e) {
      if (e.origin !== origin || !window.opener || e.source !== window.opener) return;     // only the configured owner origin, and only the window that opened this one
      var d = e.data;
      if (!d || typeof d !== 'object' || d.dfl !== 'owner' || d.v !== 1 || typeof d.nonce !== 'string' || !ID_RE.test(d.nonce)) return;
      if (d.type === 'pair') {
        paired = {win: e.source, nonce: d.nonce};
        post({dfl: 'viewer', v: 1, type: 'paired', nonce: d.nonce});
        say('Paired with the owner page.');
      } else if (paired && d.nonce === paired.nonce && typeof d.id === 'string' && pending[d.id]) {
        if (d.type === 'saved') { delete pending[d.id]; clearTimeout(timer); codeRow.hidden = true; say('Saved.'); }
        else if (d.type === 'refused') { var m = pending[d.id]; delete pending[d.id]; clearTimeout(timer); fail(m, 'The owner page could not save it.'); }
      }
    }
    window.addEventListener('message', onMessage);
    return {node: box, destroy: function () { window.removeEventListener('message', onMessage); clearTimeout(timer); }, paired: function () { return !!paired; }};
  }

  window.DFLOwnerBridge = {create: create};
}());
