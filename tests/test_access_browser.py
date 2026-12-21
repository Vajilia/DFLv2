"""The owner page behind the local sign-in stand-in, in real browsers: signing in from the page, an expired sign-in in the middle of a review, and a mark that is kept and saved exactly once.

Three origins (access.localhost, viewer.localhost-style gates are in test_access_standin); here the owner page is reached ONLY through its gate, and the viewer window pairs with it as in the real flow."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tests'))
import access_standin as AS
import test_owner_mark_browser as TM
import test_site_broadcast as TB
from test_access_standin import Clock, EMAIL

TOKEN = TM.TOKEN


class GatedOwner(TM.MarkBrowser):
    def start_owner(self, configure=True, viewer_url=True):
        super().start_owner(configure=False, viewer_url=viewer_url)
        self.direct = self.ourl
        self.clock = Clock()
        self.mailbox = os.path.join(self.tmp.name, 'mailbox.jsonl')
        self.auth, self.o, self.stop_gate = AS.build(EMAIL, self.url.split('#')[0].rstrip('/'), self.direct, self.mailbox, ttl=900, idp_ttl=86400, clock=self.clock)
        self.ourl = self.o['owner']
        Path(self.tmp.name, 'config.js').write_text('window.DFL_CONFIG={broadcastOnly:true,broadcast:"/broadcast/",ownerOrigin:"%s"};' % self.ourl)

    def tearDown(self):
        if getattr(self, 'stop_gate', None):
            self.stop_gate()
        super().tearDown()

    def last_pin(self):
        return json.loads(Path(self.mailbox).read_text().splitlines()[-1])['pin']

    def code_form(self, page):
        """The sign-in service's two forms, as a person sees them: an email, then the code that arrived."""
        page.fill('input[name=email]', EMAIL)
        page.click('button')
        page.wait_for_selector('input[name=pin]')
        page.fill('input[name=pin]', self.last_pin())
        page.click('button')

    def owner_page(self):
        p = self.browser.new_page(viewport={'width': 1000, 'height': 900})
        self.pages.append(p)
        p.on('pageerror', lambda e: self.errors.append('owner: ' + str(e)))
        p.goto(self.ourl + '/')
        p.wait_for_selector('input[name=email]')                          # nobody sees the owner page before signing in
        self.assertEqual(p.locator('#token').count(), 0)
        self.code_form(p)
        p.wait_for_selector('#token', timeout=10000)
        p.fill('#token', TOKEN)
        p.click('#auth button')
        p.wait_for_selector('#panel', state='visible', timeout=10000)
        return p

    def expire(self):
        self.clock.t += 901                                                # the 15-minute session is over; the sign-in service's own session is not

    # ----------------------------------------------------------------------------------------------------------------------------------------------------------------
    def test_the_owner_signs_in_from_the_page_then_unlocks_with_the_separate_token(self):
        self.show(); self.start_owner()
        o = self.owner_page()
        self.assertTrue(o.locator('#panel').is_visible())
        o.fill('#code', '')                                                 # the page works exactly as before once both are given
        self.assertEqual(self.errors, [])

    def test_a_mark_made_while_the_sign_in_has_expired_is_kept_then_saved_once_after_a_silent_renewal(self):
        self.show(); self.start_owner()
        o, v = self.paired()
        self.expire()
        o.wait_for_selector('#signinrow:not([hidden])', timeout=10000)
        self.assertIn('sign-in has expired', o.inner_text('#msg'))
        self.assertTrue(o.locator('#panel').is_visible(), 'the page and its token are still here')
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        o.wait_for_selector('#markinfo:has-text("Kept here")', timeout=10000)
        self.assertEqual(self.notes(), [], 'nothing is saved while signed out')
        with o.expect_popup() as pop:
            o.click('#signin')
        pop.value.wait_for_event('close', timeout=15000)                   # renewed from the sign-in service's own session: no new code, and the tab closes itself
        self.assertTrue(self.until(lambda: len(self.notes()) == 1, 15))
        v.wait_for_selector('.bc-mark span:text-is("Saved.")', timeout=10000)
        o.wait_for_selector('#signinrow', state='hidden', timeout=10000)
        o.wait_for_timeout(2500)
        self.assertEqual(len(self.notes()), 1, 'saved exactly once')
        self.assertEqual(len(Path(self.mailbox).read_text().splitlines()), 1, 'only the first sign-in needed a code')
        self.assertEqual(self.errors, [])

    def test_with_the_sign_in_service_expired_too_a_new_code_is_needed_and_the_late_mark_is_still_saved_once(self):
        self.show(); self.start_owner()
        o, v = self.paired()
        self.clock.t += 86400 + 1000
        o.wait_for_selector('#signinrow:not([hidden])', timeout=10000)
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        o.wait_for_selector('#markinfo:has-text("Kept here")', timeout=10000)
        v.wait_for_selector('.bc-mark-code input', state='visible', timeout=20000)            # the viewer's own 15-second fallback: the position code, for pasting
        with o.expect_popup() as pop:
            o.click('#signin')
        pp = pop.value
        pp.wait_for_selector('input[name=email]')
        self.code_form(pp)
        pp.wait_for_event('close', timeout=15000)
        self.assertTrue(self.until(lambda: len(self.notes()) == 1, 15))
        v.wait_for_selector('.bc-mark span:text-is("Saved.")', timeout=10000)                # a late "saved" still reaches the viewer
        self.assertFalse(v.locator('.bc-mark-code input').is_visible(), 'the fallback code box goes away: ' + v.locator('.bc-mark').first.evaluate('e => e.outerHTML')[:600])
        o.wait_for_timeout(2500)
        self.assertEqual(len(self.notes()), 1)
        self.assertEqual(self.errors, [])

    def test_a_lost_reply_is_retried_with_the_same_mark_and_the_note_is_saved_once(self):
        self.show(); self.start_owner()
        o, v = self.paired()
        o.evaluate("""() => { const real = window.fetch.bind(window); window.__posts = 0;
            window.fetch = (u, init) => { const post = init && init.method === 'POST' && String(u).indexOf('/api/notes') >= 0;
              if (!post) return real(u, init);
              window.__posts++;
              if (window.__posts > 1) return real(u, init);
              return real(u, init).then(() => { throw new TypeError('Failed to fetch'); }); }; }""")   # the first save reaches the server; its reply never reaches the page
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        o.wait_for_selector('#markinfo:has-text("Not confirmed yet")', timeout=10000)
        self.assertEqual(len(self.notes()), 1, 'the server already has it')
        o.wait_for_selector('#markinfo:has-text("Saved as note")', timeout=15000)      # the repeat is answered with the first note's number
        v.wait_for_selector('.bc-mark span:text-is("Saved.")', timeout=10000)
        o.wait_for_timeout(2500)
        self.assertEqual(len(self.notes()), 1, 'saved once, however many times the page asked')
        self.assertGreaterEqual(o.evaluate('window.__posts'), 2)
        self.assertEqual(self.errors, [])

    def test_a_reload_while_signed_out_loses_the_unsaved_mark_and_the_page_says_how_to_recover(self):
        self.show(); self.start_owner()
        o, v = self.paired()
        self.expire()
        o.wait_for_selector('#signinrow:not([hidden])', timeout=10000)
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        o.wait_for_selector('#markinfo:has-text("Kept here")', timeout=10000)
        v.wait_for_selector('.bc-mark-code input', state='visible', timeout=20000)
        code = v.input_value('.bc-mark-code input')
        self.assertTrue(code.startswith('dflmark1.'))
        o.reload()                                                          # the page's memory (token and queue) is gone; the code in the viewer window is the recovery
        o.wait_for_selector('#token', timeout=10000)                       # still signed in: the reload only needs the token again
        o.fill('#token', TOKEN)
        o.click('#auth button')
        o.wait_for_selector('#panel', state='visible', timeout=10000)
        self.assertEqual(self.notes(), [])
        o.fill('#code', code)
        o.click('#usecode')
        self.assertTrue(self.until(lambda: len(self.notes()) == 1, 10))


del_names = [n for n in dir(TB.BroadcastPage) if n.startswith('test_')] + [n for n in dir(TM.MarkBrowser) if n.startswith('test_') and n not in GatedOwner.__dict__]
for _n in del_names:
    setattr(GatedOwner, _n, None)

