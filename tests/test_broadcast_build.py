"""The private builder (tools/broadcast_build.py) on a fresh isolated league: what it makes, where, and what it refuses. Uses the real engine for 13 events
(the offseason, week 1 and Tour round 1), about a minute and a half."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
from dflsite import broadcast as B, season as S

BUILD = os.path.join(ROOT, 'tools', 'broadcast_build.py')


def sh(*a, check=True, env=None):
    p = subprocess.run([sys.executable, BUILD] + list(a), capture_output=True, text=True, env=dict(os.environ, **env) if env else None)
    if check and p.returncode:
        raise AssertionError(p.stderr[-800:] or p.stdout[-800:])
    return p


class HonorsAuthority(unittest.TestCase):
    """Only honors documents named by a COMMITTED builds record, and matching the digest recorded with them, are historical authority (tools/broadcast_build.committed_honors)."""
    def setUp(self):
        sys.path.insert(0, os.path.join(ROOT, 'tools'))
        import broadcast_build as BB
        self.BB = BB
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        st = os.path.join(self.tmp.name, 'store')
        self.P = {'store': st, 'honors': os.path.join(st, 'honors'), 'season_n': 1}
        self.docs = {'rings': {'kind': 'rings', 'recipients': [{'name': 'A', 'club': 'XXX'}]}, 'tiara': {'kind': 'tiara', 'recipients': []}}
        self.builds = {'honors': {}, 'honors_digest': {}}
        for part, doc in self.docs.items():
            rel = 's001/%s.json' % part
            B.put(os.path.join(self.P['honors'], rel), doc)
            with open(os.path.join(self.P['honors'], rel), 'rb') as f:
                self.builds['honors_digest'][part] = hashlib.sha256(f.read()).hexdigest()
            self.builds['honors'][part] = rel

    def test_committed_documents_are_returned_and_an_orphan_file_is_never_read(self):
        B.put(os.path.join(self.P['honors'], 's001/halls.json'), {'kind': 'halls', 'orphan': True})          # written by a crashed event, in no committed record
        B.put(os.path.join(self.P['honors'], 's009/rings.json'), {'kind': 'rings', 'orphan': True})
        got = self.BB.committed_honors(self.P, self.builds)
        self.assertEqual(sorted(got), [(1, 'rings'), (1, 'tiara')])
        self.assertEqual(got[(1, 'rings')], self.docs['rings'])

    def test_an_altered_committed_file_stops_the_builder(self):
        B.put(os.path.join(self.P['honors'], 's001/rings.json'), {'kind': 'rings', 'recipients': [{'name': 'A', 'club': 'YYY'}]})
        with self.assertRaises(SystemExit) as c:
            self.BB.committed_honors(self.P, self.builds)
        self.assertIn('digest', str(c.exception))

    def test_a_missing_committed_file_or_digest_stops_the_builder(self):
        os.unlink(os.path.join(self.P['honors'], 's001/tiara.json'))
        with self.assertRaises(SystemExit):
            self.BB.committed_honors(self.P, self.builds)
        os.makedirs(os.path.join(self.P['honors'], 's001'), exist_ok=True)
        B.put(os.path.join(self.P['honors'], 's001/tiara.json'), self.docs['tiara'])
        del self.builds['honors_digest']['tiara']
        with self.assertRaises(SystemExit):
            self.BB.committed_honors(self.P, self.builds)

    def test_earlier_seasons_come_from_their_own_committed_builds_and_a_missing_one_stops_the_builder(self):
        self.P['season_n'] = 2
        with self.assertRaises(SystemExit):
            self.BB.committed_honors(self.P, {'honors': {}, 'honors_digest': {}})
        B.put(os.path.join(self.P['store'], S.BUILDS), self.builds)                                     # season 1's committed record
        got = self.BB.committed_honors(self.P, {'honors': {}, 'honors_digest': {}})
        self.assertEqual(sorted(got), [(1, 'rings'), (1, 'tiara')])
        B.put(os.path.join(self.P['honors'], 's001/rings.json'), {'tampered': True})                      # a later change to an earlier season's file is caught too
        with self.assertRaises(SystemExit):
            self.BB.committed_honors(self.P, {'honors': {}, 'honors_digest': {}})


class LedgerGate(unittest.TestCase):
    """The identity ledger is trusted only when sound and when its years are exactly the committed year closes (tools/broadcast_build.load_ledger)."""
    def setUp(self):
        sys.path.insert(0, os.path.join(ROOT, 'tools'))
        import broadcast_build as BB
        import identity_ledger as IL
        from unittest import mock
        self.BB, self.IL = BB, IL
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        st = os.path.join(self.tmp.name, 'store')
        self.P = {'store': st, 'identity': os.path.join(st, 'identity'), 'season_n': 1}
        os.makedirs(self.P['identity'])
        self.path = os.path.join(self.P['identity'], 'ledger.sqlite')
        players = [(i, 'Player %d' % i, 'QB') for i in range(1, 30)]
        staff = [('Club', 'head_coach', 900, 'Coach A')]
        for year in (2000, 2001):
            with mock.patch.object(IL, 'read_league', lambda _l, _s=None, y=year: (y, players, staff, True, [], [(1, 'Club')])):
                IL.snapshot('x', self.path)

    def builds(self, years):
        return {'events': {str(i): {'key': 'year_close', 'identity': {'year': y}} for i, y in enumerate(years, 1)}}

    def test_exactly_the_committed_years_are_accepted_and_the_current_one_counts(self):
        self.assertEqual(self.BB.load_ledger(self.P, self.builds([2000, 2001]))['years'], [2000, 2001])
        self.assertEqual(self.BB.load_ledger(self.P, self.builds([2000]), {'year': 2001})['years'], [2000, 2001])

    def test_a_year_the_broadcast_has_not_reached_or_a_missing_year_stops_the_builder(self):
        with self.assertRaises(SystemExit) as c:
            self.BB.load_ledger(self.P, self.builds([2000]))                       # 2001 is in the ledger but its year close is not committed
        self.assertIn('2001', str(c.exception))
        with self.assertRaises(SystemExit):
            self.BB.load_ledger(self.P, self.builds([2000, 2001, 2002]))           # a committed year close the ledger lacks

    def test_a_truncated_or_altered_ledger_stops_the_builder_and_a_missing_one_does_too(self):
        import sqlite3
        db = sqlite3.connect(self.path)
        db.execute('DELETE FROM roster WHERE year = 2000')
        db.commit()
        db.close()
        with self.assertRaises(SystemExit) as c:
            self.BB.load_ledger(self.P, self.builds([2000, 2001]))
        self.assertIn('not sound', str(c.exception))
        os.unlink(self.path)
        with self.assertRaises(SystemExit):
            self.BB.load_ledger(self.P, self.builds([2000, 2001]))
        self.assertIsNone(self.BB.load_ledger(self.P, self.builds([])))


class JournalAcrossEvents(unittest.TestCase):
    """The journal is built after every event. Its row order is by STEP (chronology), but the broadcast's event order is not the step order: the first Tour round is broadcast after
    the first week yet sits on that week's Saturday night, before the week's Sunday games. So a later event can add rows in front of rows that are already public: the journal after
    event N is a prefix of the later one only up to the first step a later event adds. Publication must use that stable step, never the last step seen."""
    @classmethod
    def setUpClass(cls):
        import shutil
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = os.path.join(cls.tmp.name, 'season')
        sh('init', '--root', cls.root, '--seed', '4242')
        cls.copies = []
        for i in range(13):
            sh('step', '--root', cls.root, '--events', '1')
            dst = os.path.join(cls.tmp.name, 'j%02d.sqlite' % (i + 1))
            shutil.copyfile(os.path.join(cls.root, 'store/journal/journal.sqlite'), dst)
            cls.copies.append(dst)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @staticmethod
    def rows(path):
        import sqlite3
        db = sqlite3.connect(path)
        try:
            return db.execute('SELECT n, step, kind, season, body FROM journal ORDER BY n').fetchall()
        finally:
            db.close()

    def test_rows_below_the_first_step_a_later_event_adds_never_change_and_one_event_adds_earlier_steps(self):
        allrows = [self.rows(p) for p in self.copies]
        final = allrows[-1]
        added_before = 0
        for i, cur in enumerate(allrows[:-1]):
            later = set((r[1], r[2], r[4]) for r in final) - set((r[1], r[2], r[4]) for r in cur)      # content the later journals have and this one lacks
            stable = min((st for st, _, _ in later), default='~')                                       # the first step any later event adds
            keep = [r for r in cur if r[1] < stable]
            self.assertEqual(keep, final[:len(keep)], 'event %d: a row below the stable step %s changed or moved' % (i + 1, stable))
            if any(r[1] > stable for r in cur):
                added_before += 1                                                                        # rows of this journal sit after a step that a later event still adds
        self.assertGreater(added_before, 0, 'expected the Tour round to add rows before the Sunday games already in the journal')

    def test_every_event_records_a_closed_slice_that_the_final_journal_still_holds_exactly(self):
        from dflsite import closure as CL
        import json
        b = B.get(os.path.join(self.root, 'store', S.BUILDS))
        final = [{'n': n, 'step': st, 'kind': k, 'season': se, 'data': json.loads(body)} for n, st, k, se, body in self.rows(self.copies[-1])]
        prev = None
        for seq in sorted(int(k) for k in b['events']):
            j = b['events'][str(seq)]['journal']
            n, d = CL.closed_slice_digest(final, j['closed_below'])
            self.assertEqual((n, d), (j['closed_rows'], j['closed_digest']), 'event %d: the closed slice it recorded is not what the final journal holds' % seq)
            self.assertEqual([r['n'] for r in final[:n]], list(range(1, n + 1)))                          # inside the closed slice the row numbers are stable
            self.assertLessEqual(j['closed_rows'], j['rows'])
            if prev:
                self.assertGreaterEqual(j['closed_below'], prev['closed_below'])
                self.assertGreaterEqual(j['closed_rows'], prev['closed_rows'])
            prev = j
        # the Tour game is dated before week 1's Sunday games, yet week 1 stays open until the Tour round is committed
        e12, e13 = b['events']['12']['journal'], b['events']['13']['journal']
        self.assertEqual(e12['closed_below'], 'S001-W01-0pre')
        self.assertEqual(e13['closed_below'], 'S001-W02-0pre')
        self.assertGreater(e13['closed_rows'], e12['closed_rows'])

    def test_a_changed_closed_row_stops_the_build_before_anything_is_replaced(self):
        import json
        import shutil
        import sqlite3
        from dflsite import closure as CL
        b = B.get(os.path.join(self.root, 'store', S.BUILDS))
        j = b['events']['13']['journal']
        work = os.path.join(self.tmp.name, 'neg.sqlite')
        shutil.copyfile(self.copies[-1], work)
        db = sqlite3.connect(work)
        n, st, body = db.execute("SELECT n, step, body FROM journal WHERE kind = 'identity' ORDER BY n LIMIT 1").fetchone()
        doc = json.loads(body)
        doc['name'] = 'Somebody Else'                                                                      # a corrected early identity
        db.execute('UPDATE journal SET body = ? WHERE n = ?', (json.dumps(doc, sort_keys=True, separators=(',', ':')), n))
        db.commit()
        rows = [{'n': a, 'step': s_, 'kind': k, 'season': se, 'data': json.loads(x)} for a, s_, k, se, x in db.execute('SELECT n, step, kind, season, body FROM journal ORDER BY n')]
        db.close()
        self.assertNotEqual(CL.closed_slice_digest(rows, j['closed_below']), (j['closed_rows'], j['closed_digest']))

    def test_transactions_are_published_from_the_closed_slice_only_and_only_ever_grow(self):
        b = B.get(os.path.join(self.root, 'store', S.BUILDS))
        final = [{'n': n, 'step': st, 'kind': k, 'season': se, 'data': json.loads(body)} for n, st, k, se, body in self.rows(self.copies[-1])]
        prev_items = None
        published = 0
        for seq in sorted(int(k) for k in b['events']):
            ev = b['events'][str(seq)]
            tx = ev['transactions']
            if tx is None:                                                                  # nothing closed yet (the offseason is still open): HOLD, publish nothing
                self.assertLessEqual(ev['journal']['closed_below'], 'S001-W00-0pre')
                continue
            published += 1
            rdir = os.path.join(self.root, 'store/transactions/releases', tx['release'])
            idx = B.get(os.path.join(rdir, 'transactions/index.json'))
            self.assertEqual(idx['horizon'], tx['horizon'])
            self.assertLess(tx['horizon'], ev['journal']['closed_below'])                   # never B itself
            s1 = B.get(os.path.join(rdir, 'transactions/S001.json'))
            self.assertTrue(all(i['step'] <= tx['horizon'] for i in s1['items']))
            want = [r for r in final if r['kind'] == 'transaction' and r['step'] <= tx['horizon']]
            self.assertEqual([i['n'] for i in s1['items']], [r['n'] for r in want])         # exactly the closed transactions, with their final row numbers
            if prev_items is not None:
                self.assertEqual(s1['items'][:len(prev_items)], prev_items)                 # what was published is only added to, never changed or renumbered
            prev_items = s1['items']
        self.assertGreater(published, 0)

    def test_a_changed_game_or_transaction_above_the_closure_does_not_change_the_published_bytes(self):
        import shutil
        import sqlite3
        sys.path.insert(0, os.path.join(ROOT, 'tools'))
        import broadcast_build as BB
        b = B.get(os.path.join(self.root, 'store', S.BUILDS))
        for seq in (12, 13):                                                                # 12: week 1 committed, the Tour round (which sits inside week 1) not yet
            root = os.path.join(self.tmp.name, 'mut%d' % seq)
            os.makedirs(os.path.join(root, 'store/journal'))
            shutil.copyfile(self.copies[seq - 1], os.path.join(root, 'store/journal/journal.sqlite'))
            ev = b['events'][str(seq)]
            below = ev['journal']['closed_below']
            db = sqlite3.connect(os.path.join(root, 'store/journal/journal.sqlite'))
            changed = db.execute("UPDATE journal SET body = replace(body, '\"home\"', '\"away\"') WHERE kind = 'game' AND step >= ?", (below,)).rowcount   # every game at or above the closure altered
            if seq == 12:
                self.assertGreater(changed, 0, 'event 12 has games above the closure; the mutation must change them')   # (event 13's journal ends at its closure: only the added row is above it)
            for n, st, body in db.execute("SELECT n, step, body FROM journal WHERE kind = 'transaction' AND step >= ?", (below,)).fetchall():
                db.execute('UPDATE journal SET body = ? WHERE n = ?', (body.replace('"sign"', '"release"'), n))                # later transactions altered
            db.execute("INSERT INTO journal VALUES (?,?,?,?,?)", (10 ** 7, 'S001-W50-0pre', 'transaction', 1, json.dumps({'year': 2000, 'week': 50, 'type': 'sign', 'club': 'ZZZ', 'players': [1], 'slot': 'roster', 'event': 1}))) # a later transaction added
            db.commit()
            db.close()
            P = BB.paths(root)
            pending = {'events': {str(seq): {'journal': ev['journal']}}}
            got = BB.build_transactions(P, pending, seq)
            self.assertEqual(got['release'], ev['transactions']['release'], 'event %d: a row above the closure changed the published bytes' % seq)

    def test_stories_are_made_from_the_closed_slice_only_are_never_rewritten_and_match_a_reference_run(self):
        import shutil
        import sqlite3
        sys.path.insert(0, os.path.join(ROOT, 'tools'))
        import broadcast_build as BB
        from dflnews import archive as A, pipeline as PL, profiles as PR, source as SRC
        from dflsite import stories as ST
        b = B.get(os.path.join(self.root, 'store', S.BUILDS))
        seen, last_below = {}, None
        for seq in sorted(int(k) for k in b['events']):
            ev = b['events'][str(seq)]
            st = ev['stories']
            if st is None:
                continue
            for e in st['new']:
                self.assertNotIn(e['id'], seen, 'a story is announced by exactly one event')
                self.assertLess(e['step'], ev['journal']['closed_below'], 'a story at or above the closure was published')
                path = os.path.join(self.root, 'store/stories/items', e['id'] + '.json')
                with open(path, 'rb') as f:
                    doc = json.loads(f.read())
                self.assertEqual(sorted(doc), sorted(ST.FIELDS))
                self.assertEqual((doc['outlet'], doc['kind'], doc['headline'], doc['season'], doc['week']), (e['outlet'], e['kind'], e['headline'], e['season'], e['week']))
                seen[e['id']] = e['step']
            last_below = ev['journal']['closed_below']
        self.assertGreater(len(seen), 50, 'week 1 and the first Tour round have stories')
        # the reference: one narrative run over the final journal cut at the final closure
        d = os.path.join(self.tmp.name, 'ref')
        os.makedirs(d)
        shutil.copyfile(self.copies[-1], os.path.join(d, 'j.sqlite'))
        db = sqlite3.connect(os.path.join(d, 'j.sqlite'))
        db.execute('DELETE FROM journal WHERE step >= ?', (last_below,))
        db.commit()
        db.close()
        clubs = PR.load_clubs(os.path.join(ROOT, 'data', 'season1'))
        PL.run(SRC.FileSource(os.path.join(d, 'j.sqlite')), os.path.join(d, 'n.db'), os.path.join(d, 'w'), clubs, PR.outlets(clubs), close_seasons=())
        arc = A.Archive(os.path.join(d, 'n.db'))
        ref = {i['id']: i['step'] for i in arc.items() if i['step'] < last_below}
        arc.close()
        self.assertEqual(seen, ref, 'the stories published event by event are exactly the reference run over the closed slice')
        # a future-result mutation above the closure of event 12 cannot change event 12's stories
        ev = b['events']['12']
        root = os.path.join(self.tmp.name, 'smut')
        os.makedirs(os.path.join(root, 'store/journal'))
        shutil.copyfile(self.copies[11], os.path.join(root, 'store/journal/journal.sqlite'))
        shutil.copytree(os.path.join(self.root, 'store/stories'), os.path.join(root, 'store/stories'))
        db = sqlite3.connect(os.path.join(root, 'store/journal/journal.sqlite'))
        changed = db.execute("UPDATE journal SET body = replace(replace(body, '\"home\"', '\"TMPX\"'), '\"away\"', '\"home\"') WHERE kind = 'game' AND step >= ?", (ev['journal']['closed_below'],)).rowcount
        self.assertGreater(changed, 0)
        db.execute("UPDATE journal SET body = replace(body, '\"TMPX\"', '\"away\"') WHERE kind = 'game' AND step >= ?", (ev['journal']['closed_below'],))
        db.commit()
        db.close()
        P = BB.paths(root)
        P['season_n'] = 1
        pending = {'events': {k: v for k, v in b['events'].items() if int(k) <= 12}, 'games': b['games']}
        got = BB.build_stories(P, pending, 12)
        self.assertEqual(got['new'], [], 'nothing new: the mutated future changed no story that event 12 had made')
        self.assertEqual(got['count'], sum(len(b['events'][k]['stories']['new']) for k in b['events'] if int(k) <= 12 and b['events'][k]['stories']))

    def test_a_crash_after_the_journal_was_replaced_grants_nothing_and_catches_up_exactly_once(self):
        import shutil
        import sqlite3
        root = os.path.join(self.tmp.name, 'crash')
        shutil.copytree(self.root, root)                                                  # a private copy at event 13, so the other tests stay untouched
        store = os.path.join(root, 'store')
        b13 = B.get(os.path.join(store, S.BUILDS))
        j13 = b13['events']['13']['journal']
        crash = sh('step', '--root', root, '--events', '1', check=False, env={'DFL_BUILDER_FAULT': 'after_journal'})
        self.assertNotEqual(crash.returncode, 0)
        self.assertIn('injected fault', crash.stderr + crash.stdout)
        b = B.get(os.path.join(store, S.BUILDS))
        self.assertNotIn('14', b['events'])                                               # nothing was committed
        jp = os.path.join(store, 'journal/journal.sqlite')
        dbn = sqlite3.connect(jp)
        n_new = dbn.execute('SELECT COUNT(*) FROM journal').fetchone()[0]
        dbn.close()
        self.assertGreater(n_new, j13['rows'])                                            # the file on disk is newer than the committed record
        sys.path.insert(0, os.path.join(ROOT, 'tools'))
        import broadcast_build as BB
        P = BB.paths(root)
        got = BB.committed_closed_rows(P, b)
        self.assertIsNotNone(got)                                                          # the committed closed slice is still there, byte for byte
        self.assertEqual((len(got[0]), got[1]['closed_digest']), (j13['closed_rows'], j13['closed_digest']))
        self.assertTrue(all(r['step'] < j13['closed_below'] for r in got[0]))              # and nothing at or above the closure leaks through
        db = sqlite3.connect(jp)                                                           # a damaged closed row: the reader must HOLD
        n = db.execute('SELECT MIN(n) FROM journal').fetchone()[0]
        old = db.execute('SELECT body FROM journal WHERE n = ?', (n,)).fetchone()[0]
        db.execute('UPDATE journal SET body = ? WHERE n = ?', (old.replace('1', '2', 1) if '1' in old else old + ' ', n))
        db.commit()
        db.close()
        self.assertIsNone(BB.committed_closed_rows(P, b))
        shutil.copyfile(self.copies[-1], jp)                                               # put an intact snapshot back (as the rebuild will)
        sh('step', '--root', root, '--events', '1')                                        # restart: the league already fired event 14; the builder catches up
        b = B.get(os.path.join(store, S.BUILDS))
        self.assertEqual(sorted(int(k) for k in b['events']), list(range(1, 15)))
        built = sorted(g for g, v in b['games'].items() if v['seq'] <= 14)
        self.assertTrue(any(v['seq'] == 14 for v in b['games'].values()))                  # week 2 was recorded, once (a game id can only be a key once)
        idx = B.get(os.path.join(store, 'stats/releases', b['events']['14']['stats'], 'index.json'))
        self.assertEqual(sorted(r['gid'] for r in idx['games']), built)                    # the statistics release of the caught-up event holds exactly the games built, no duplicates
        self.assertGreaterEqual(b['events']['14']['journal']['closed_below'], j13['closed_below'])       # the closure only grew across the crash
        self.assertEqual(B.get(os.path.join(store, S.BUILDS))['events']['13']['journal'], j13)       # the committed record of event 13 is untouched

    def test_a_season_whose_previous_record_is_missing_is_refused(self):
        import shutil
        root = os.path.join(self.tmp.name, 'nomig')
        shutil.copytree(self.root, root)
        path = os.path.join(root, 'store', S.BUILDS)
        b = B.get(path)
        del b['events']['13']['journal']                                                   # an older builds file without the journal record
        B.put(path, b)
        p = sh('step', '--root', root, '--events', '1', check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('cannot be verified', p.stderr + p.stdout)

    def test_the_journal_after_the_last_event_digest_is_the_recorded_one(self):
        import hashlib
        import json
        b = B.get(os.path.join(self.root, 'store', S.BUILDS))
        last = b['events'][str(max(int(k) for k in b['events']))]['journal']
        text = '[' + ','.join(json.dumps({'n': n, 'step': st, 'kind': k, 'season': se, 'data': json.loads(body)}, sort_keys=True, separators=(',', ':'))
                              for n, st, k, se, body in self.rows(self.copies[-1])) + ']'
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(), last['digest'])
        self.assertEqual(len(self.rows(self.copies[-1])), last['rows'])


class Builder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.parent = cls.tmp.name
        cls.root = os.path.join(cls.parent, 'season')
        sh('init', '--root', cls.root, '--seed', '4242')
        sh('step', '--root', cls.root, '--events', '13')
        cls.store = os.path.join(cls.root, 'store')
        cls.builds = B.get(os.path.join(cls.store, S.BUILDS))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_everything_is_inside_the_private_root(self):
        self.assertEqual(os.listdir(self.parent), ['season'])
        self.assertEqual(sorted(os.listdir(self.root)), ['.builder.lock', 'build.log.jsonl', 'league', 'store'])      # (the lock file: tools/rootlock.py)

    def test_each_event_has_a_private_release_and_its_own_pointer(self):
        self.assertEqual(sorted(int(k) for k in self.builds['events']), list(range(1, 14)))
        for seq, ev in self.builds['events'].items():
            self.assertTrue(os.path.isdir(os.path.join(self.store, 'feed/releases', ev['release'])))
            ptr = B.get(os.path.join(self.store, ev['pointer']))
            self.assertEqual(ptr['release'], ev['release'])
            self.assertTrue(ev['release'].startswith('e%05d-' % int(seq)))
        self.assertEqual(self.builds['genesis']['events'], 0)

    def test_each_event_has_a_statistics_release_that_holds_exactly_the_games_built_so_far(self):
        counts = []
        for seq, ev in sorted(self.builds['events'].items(), key=lambda kv: int(kv[0])):
            rel = os.path.join(self.store, 'stats/releases', ev['stats'])
            self.assertTrue(os.path.isdir(rel))
            self.assertTrue(ev['stats'].startswith('e%05d-' % int(seq)))
            idx = B.get(os.path.join(rel, 'index.json'))
            self.assertEqual(idx['feed_events'], int(seq))
            built = sorted(g for g, v in self.builds['games'].items() if v['seq'] <= int(seq))
            self.assertEqual(sorted(r['gid'] for r in idx['games']), built)      # nothing from a later event, nothing missing
            counts.append(len(built))
        self.assertEqual(counts, sorted(counts))
        self.assertGreater(counts[-1], 0)

    def test_each_event_records_the_rows_and_digest_of_the_journal_it_left(self):
        evs = sorted(self.builds['events'].items(), key=lambda kv: int(kv[0]))
        rows = [ev['journal']['rows'] for _, ev in evs]
        self.assertEqual(rows, sorted(rows))
        self.assertTrue(all(len(ev['journal']['digest']) == 64 for _, ev in evs))
        self.assertTrue(os.path.isfile(os.path.join(self.store, 'journal/journal.sqlite')))

    def test_week_one_games_are_recorded_with_the_published_replay_bytes(self):
        games = self.builds['games']
        self.assertEqual(len(games), 24)
        self.assertEqual({g['key'] for g in games.values()}, {'week_1', 'tour_round_1'})
        for gid, g in list(games.items())[:3]:
            d = os.path.join(self.store, 'games', B.safe(gid))
            raw = open(os.path.join(d, 'replay.json'), 'rb').read()
            pub = open(os.path.join(self.store, 'playback', g['entry']['file']), 'rb').read()
            self.assertEqual(raw, pub)
            self.assertEqual(hashlib.sha256(raw).hexdigest(), g['entry']['sha256'])
            end = B.get(os.path.join(d, 'end.json'))
            self.assertEqual(end['replay'], g['replay'])
            self.assertGreater(g['length_s'], 300)
            self.assertEqual(g['delay_s'], B.DELAY_S)

    def test_the_plan_places_every_built_game_in_a_window(self):
        plan = B.get(os.path.join(self.store, S.PLAN))
        view = S.materialize(plan, self.builds)
        self.assertEqual(len(view.windows), 6)                      # week 1: the Ambassador slot and the five kickoff slots
        self.assertEqual(sum(len(w['games']) for w in view.windows), 24)
        self.assertIsNotNone(view.horizon, 'the rest of the year is not built yet')
        self.assertTrue(all(w['overrun_s'] == 0 for w in view.windows))

    def test_the_league_is_fired_by_the_builder_alone(self):
        sh('init', '--root', os.path.join(self.parent, 'other'), '--seed', '1')
        other = os.path.join(self.parent, 'other')
        sh('step', '--root', other, '--events', '9')
        runner = os.path.join(ROOT, 'tools', 'league_runner.py')
        subprocess.run([sys.executable, runner, os.path.join(other, 'league/league.db'), '--until-events', '11', '--control-dir', os.path.join(other, 'league/ctl')], check=True,
                       capture_output=True)
        p = sh('step', '--root', other, '--events', '1', check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('one event at a time', p.stderr)

    def test_next_season_is_refused_until_the_season_is_completely_built(self):
        p = sh('next-season', '--root', self.root, check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('not completely built', p.stderr + p.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.store, S.SEASONS)))
        self.assertEqual(json.loads(sh('status', '--root', self.root).stdout)['season'], 1)

    def test_the_continuous_marker_is_set_and_cleared_without_touching_anything_else(self):
        marker = os.path.join(self.store, S.CONTINUOUS)
        self.assertFalse(os.path.exists(marker))
        self.assertTrue(json.loads(sh('continuous', '--root', self.root).stdout)['continuous'])
        self.assertTrue(os.path.exists(marker))
        sh('continuous', '--root', self.root)                                   # idempotent
        self.assertFalse(json.loads(sh('continuous', '--root', self.root, '--off').stdout)['continuous'])
        self.assertFalse(os.path.exists(marker))

    def test_a_second_init_on_the_same_folder_is_refused(self):
        p = sh('init', '--root', self.root, '--seed', '4242', check=False)
        self.assertNotEqual(p.returncode, 0)


if __name__ == '__main__':
    unittest.main()
