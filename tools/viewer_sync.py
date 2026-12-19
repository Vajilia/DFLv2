import sys, time, json, os, urllib.request
from playwright.sync_api import sync_playwright
base = sys.argv[1]; kind = sys.argv[2]; N = int(sys.argv[3]) if len(sys.argv) > 3 else 8
def clock():
    c = json.load(urllib.request.urlopen('http://127.0.0.1:8088/feed/broadcast/clock.json'))
    return c['anchor_pos'] + (time.time() - c['anchor_wall']) if c['state'] == 'running' else c['anchor_pos']
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', headless=True, args=['--no-sandbox'])
    ctx = b.new_context(viewport={'width': 1280, 'height': 800}) if kind == 'desktop' else b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    pg = ctx.new_page(); errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)[:120]))
    pg.goto(base + '/index.html#/watch', wait_until='networkidle'); time.sleep(4)
    rows = []
    for i in range(N):
        v = pg.evaluate("(function(){var r=document.querySelector('[data-position]');return r?{pos:parseFloat(r.dataset.position),gid:r.dataset.gid,play:r.dataset.play}:null})()")
        c = clock()
        rows.append({'viewer': v and v['pos'], 'clock': round(c, 2), 'delta': v and round(c - v['pos'], 2), 'gid': v and v['gid'], 'play': v and v['play']}); time.sleep(2)
    d = [r['delta'] for r in rows if r['delta'] is not None]
    pg.screenshot(path='viewer/%s_sync_%s.png' % (kind, base.split(':')[-1]), full_page=True)
    print(json.dumps({'base': base, 'kind': kind, 'errors': errs[:3], 'deltas': d, 'max_abs': max(map(abs, d)) if d else None, 'sample': rows[-1]}))
    b.close()
