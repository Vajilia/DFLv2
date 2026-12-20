/* Presentation helpers for the replay viewer and the broadcast page. Pure functions: no DOM, no network, no randomness, no clock.
   RULES (tests/test_site_stagecraft.py): nothing here changes a recorded position or the time a play takes; every function reads only the plays at or before the one on screen
   (or what the broadcast clock has already released), so nothing shown can reveal a later play; nothing here is used by, or can influence, the simulation. The cosmetic pose is clearly
   not a record: the viewer labels it. */
(function (root) {
  'use strict';
  var LEN = 100, EZ = 10, WID = 160 / 3;
  var JOG = 8;                                   // yards per second at most: a jog, never faster than a running player
  var MAX_DRIVE_PLAYS = 40;

  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
  function ease(u) { return u * u * (3 - 2 * u); }

  // ---- cosmetic huddle and line-up --------------------------------------------------------------------------------------------------------------------------------------------
  // endPos: the 44 recorded values (x, y per slot; slots 0-10 offence, 11-21 defence) at the END of the play just shown; ball: [x, y] where the recorded ball ended; t: seconds since
  // the recorded movement ended (>= 0). Returns 44 drawn values. At t = 0 it is exactly the recorded end pose. Only these inputs are read, so no other play can leak into it.
  function cosmeticPose(endPos, ball, t) {
    var out = new Float32Array(44), k, i;
    for (i = 0; i < 44; i++) out[i] = endPos[i];
    if (!(t > 0)) return out;
    var bx = clamp(ball[0], 2, LEN - 2), by = clamp(ball[1], 6, WID - 6);
    var hx = clamp(bx - 6, 1, LEN - 4), hy = by;               // the offence's huddle forms behind the ball, in its own frame
    var phase = clamp(t / 1.2, 0, 1);
    for (k = 0; k < 22; k++) {
      var tx, ty;
      if (k < 11) {
        if (phase < 0.6) { var a = (2 * Math.PI * k) / 11; tx = hx + 1.7 * Math.cos(a); ty = hy + 1.7 * Math.sin(a); }       // huddle ring
        else { tx = k < 7 ? bx - 1.2 : bx - 5; ty = hy + (k < 7 ? (k - 3) * 2.2 : (k - 9) * 4); }                           // then a plain, generic line-up
      } else {
        var d = k - 11;
        tx = bx + 1.2 + (d < 4 ? 0 : d < 7 ? 3.5 : 8); ty = hy + (d < 4 ? (d - 1.5) * 3 : d < 7 ? (d - 5) * 6 : (d - 9.5) * 8);
      }
      tx = clamp(tx, -EZ + 1, LEN + EZ - 1); ty = clamp(ty, 1, WID - 1);
      var x0 = endPos[k * 2], y0 = endPos[k * 2 + 1], dx = tx - x0, dy = ty - y0, dist = Math.sqrt(dx * dx + dy * dy), step = Math.min(dist, JOG * t * ease(Math.min(1, t / 0.6)));
      if (dist > 1e-9) { out[k * 2] = x0 + dx / dist * step; out[k * 2 + 1] = y0 + dy / dist * step; }
    }
    return out;
  }

  // ---- contextual graphics (facts from plays at or before the one on screen) ----------------------------------------------------------------------------------------------------
  var ENDS = { touchdown: 'Touchdown', 'field goal': 'Field goal', punt: 'Punt', interception: 'Interception', safety: 'Safety' };
  function isScrimmage(p) { return p.down != null || /^(run|complete|incomplete|sack|kneel|spike|scramble)$/.test(p.kind); }
  function mmss(s) { s = Math.max(0, Math.round(s)); return Math.floor(s / 60) + ':' + ('0' + (s % 60)).slice(-2); }
  // Summary of the drive that the play at `idx` ENDS, or null. Reads plays[0..idx] only.
  function driveSummary(plays, idx) {
    var p = plays[idx];
    if (!p || !ENDS[p.kind] || !p.off) return null;
    var n = 0, first = null, i;
    for (i = idx; i >= 0 && idx - i < MAX_DRIVE_PLAYS; i--) {
      var q = plays[i];
      if (i < idx && (q.off !== p.off || q.kind === 'kickoff' || (ENDS[q.kind] && q.kind !== 'safety'))) break;
      if (isScrimmage(q)) { n++; first = q; }
    }
    if (!n) return null;
    var secs = first && first.period === p.period ? first.clock - p.clock : null;
    return { team: p.off, plays: n, seconds: secs, result: ENDS[p.kind] };
  }
  // The start of a period, when the play on screen is the first of it. Reads plays[idx-1] and plays[idx].
  function periodStart(plays, idx, periods) {
    var p = plays[idx], prev = plays[idx - 1];
    if (!p || !prev || p.period === prev.period) return null;
    var label = p.period > periods ? 'Overtime' : p.period === periods / 2 + 1 && periods % 2 === 0 ? 'Start of the second half' : 'Start of quarter ' + p.period;
    return { label: label, score: prev.score };
  }
  // {kicker, text} for the lower third while play idx is shown, or null. Never reads past idx.
  function lowerThird(plays, idx, periods, teams, ageS, finished) {
    var d = driveSummary(plays, idx), ps = periodStart(plays, idx, periods);
    if (d && finished) {
      var tn = teams[d.team] ? teams[d.team].abbr : d.team;
      return { kicker: 'Drive summary', text: tn + ': ' + d.plays + (d.plays === 1 ? ' play' : ' plays') + (d.seconds != null ? ', ' + mmss(d.seconds) : '') + ' · ' + d.result };
    }
    if (ps && ageS < 2.6 && !(d && finished)) return { kicker: ps.label, text: teams.away.abbr + ' ' + ps.score.away + ', ' + teams.home.abbr + ' ' + ps.score.home };
    return null;
  }

  // ---- tickers -----------------------------------------------------------------------------------------------------------------------------------------------------------------
  // Score of a live game at broadcast time `tau` (seconds into the game's own timeline): only plays that have FINISHED by tau count, so the play in progress is never given away.
  function liveScore(plays, tau) {
    var s = { away: 0, home: 0 }, i, last = null;
    for (i = 0; i < plays.length; i++) { var p = plays[i]; if (p.t0 + (p.dur || 0) <= tau) { s = p.score; last = p; } else break; }
    return { away: s.away, home: s.home, period: last ? last.period : 1, clock: last ? last.clock : null };
  }
  // Rows for the clickable live-score ticker: every game on the air at broadcast position `pos` other than the one being watched. Each score is that game's score at ITS OWN broadcast time
  // (position minus its window start minus its delay), from finished plays only; a game with nothing released yet shows no score. `done`: {gid: true} for finished broadcasts.
  function liveTicker(schedule, games, done, pos, selected) {
    var rows = [];
    ((schedule && schedule.windows) || []).forEach(function (w) {
      if (pos < w.start_s) return;
      (w.games || []).forEach(function (g) {
        if (g.gid === selected || (done && done[g.gid])) return;
        var d = games && games[g.gid], row = { gid: g.gid, away: g.away, home: g.home, away_score: '–', home_score: '–', status: '', selected: false };
        if (d && d.man && d.plays && d.plays.length) {
          var tau = pos - w.start_s - d.man.delay_s;
          if (tau > 0) { var sc = liveScore(d.plays, tau); row.away_score = sc.away; row.home_score = sc.home; row.status = sc.clock != null ? 'Q' + sc.period + ' ' + mmss(sc.clock) : ''; }
        }
        rows.push(row);
      });
    });
    return rows;
  }
  // Facts about COMMITTED PAST seasons for two clubs. `before` is the season of the game being watched: only seasons numbered below it count, because a season enters the published history the moment it
  // closes, and a viewer who is still behind live inside that season must not meet its champion. With no provable `before`, nothing qualifies (the page then shows no facts row at all).
  function historyFacts(history, a, b, max, before) {
    if (!(isFinite(before) && before > 0)) return [];
    var seasons = ((history && history.seasons) || []).filter(function (s) { return isFinite(s.season) && +s.season < before; }), out = [];
    [a, b].forEach(function (club) {
      var titles = seasons.filter(function (s) { return s.champion === club; });
      if (titles.length) out.push(club + ' has won the Diamond Coronation ' + titles.length + (titles.length === 1 ? ' time' : ' times') + ' in ' + seasons.length + (seasons.length === 1 ? ' season' : ' seasons') + '.');
    });
    if (seasons.length) { var last = seasons[seasons.length - 1]; if (last.champion) out.push('The most recent champion: ' + last.champion + '.'); }
    return out.slice(0, max || 4);
  }

  var api = { cosmeticPose: cosmeticPose, driveSummary: driveSummary, periodStart: periodStart, lowerThird: lowerThird, liveScore: liveScore, liveTicker: liveTicker, historyFacts: historyFacts, JOG: JOG };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.DFLStage = api;
})(typeof window !== 'undefined' ? window : globalThis);
