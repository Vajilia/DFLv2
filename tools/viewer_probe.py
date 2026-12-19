import json, sys, time, os
from playwright.sync_api import sync_playwright
OUT = os.environ.get('VIEWER_OUT', '.')
URL = os.environ.get('VIEWER_URL', 'http://127.0.0.1:8088/index.html')
def run(kind, tag, hold=8):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path='/usr/bin/google-chrome', headless=True, args=['--no-sandbox'])
        ctx = b.new_context(viewport={'width': 1280, 'height': 800}) if kind == 'desktop' else b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True, user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1')
        pg = ctx.new_page(); errs = []; fails = []; reqs = {}
        pg.on('console', lambda m: errs.append(m.text[:200]) if m.type in ('error', 'warning') else None)
        pg.on('pageerror', lambda e: errs.append('pageerror ' + str(e)[:200]))
        pg.on('requestfailed', lambda r: fails.append(r.url[-80:]))
        pg.on('response', lambda r: (reqs.__setitem__(r.status, reqs.get(r.status, 0) + 1), fails.append('HTTP%d %s' % (r.status, r.url[-70:])) if r.status >= 400 else None))
        t0 = time.time(); pg.goto(URL, wait_until='networkidle'); load = time.time() - t0
        time.sleep(hold)
        txt = pg.inner_text('body')[:1500]
        pg.screenshot(path='%s/%s_%s.png' % (OUT, kind, tag))
        rec = {'kind': kind, 'tag': tag, 'load_s': round(load, 2), 'csp_violations': len([e for e in errs if 'Content Security' in e]), 'console_errors': [e for e in errs if 'Content Security' not in e][:10], 'failed': fails[:10], 'statuses': reqs, 'text': txt[:700]}
        b.close(); return rec
if __name__ == '__main__':
    tag = sys.argv[1]
    for k in ('desktop', 'mobile'):
        r = run(k, tag); print(json.dumps(r)[:1800])
        open(OUT + '/viewer.jsonl', 'a').write(json.dumps(dict(r, utc=time.strftime('%H:%M:%SZ', time.gmtime()))) + '\n')
