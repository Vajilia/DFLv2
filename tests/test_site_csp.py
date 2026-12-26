"""The site must work under its own Content-Security-Policy (deploy/*/Caddyfile*.template: `style-src 'self'; script-src 'self'`):
no style attribute, no <style> or inline script in the HTML, and the page scripts never set a style ATTRIBUTE (setAttribute('style', ...), an HTML string with style=...);
style declarations go through the CSSOM (el.style.*), which the policy allows. Found in the T1g viewer run (headless Chrome: every team badge colour and the progress bar were refused)."""
import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


class SiteCSP(unittest.TestCase):
    def test_the_policy_in_every_template_is_the_strict_one(self):
        for t in ("deploy/website/Caddyfile.template", "deploy/rehearsal/Caddyfile.rehearsal.template", "deploy/public/Caddyfile.public.template"):
            self.assertIn("style-src 'self'", read(os.path.join(ROOT, t)))
            self.assertNotIn("unsafe-inline", read(os.path.join(ROOT, t)))

    def test_html_has_no_inline_style_or_script(self):
        for p in glob.glob(os.path.join(SITE, "**", "*.html"), recursive=True):
            html = read(p)
            self.assertIsNone(re.search(r"<style\b", html, re.I), p)
            self.assertIsNone(re.search(r"\sstyle\s*=", html, re.I), p)
            self.assertIsNone(re.search(r"<script\b(?![^>]*\bsrc=)", html, re.I), p)
            self.assertIsNone(re.search(r"\son[a-z]+\s*=", html, re.I), p)

    def test_scripts_never_set_a_style_attribute(self):
        for p in glob.glob(os.path.join(SITE, "assets", "*.js")):
            js = read(p)
            self.assertIsNone(re.search(r"setAttribute\(\s*['\"]style['\"]", js), p)
            self.assertIsNone(re.search(r"[\"'`][^\"'`\n]*<[a-z]+[^>\n]*\sstyle\s*=", js), p + ": an HTML string with a style attribute")
            self.assertIsNone(re.search(r"insertAdjacentHTML|\.innerHTML\s*=|\.outerHTML\s*=", js), p + ": markup strings bypass the checks above")


if __name__ == "__main__":
    unittest.main()
