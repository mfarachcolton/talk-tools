#!/usr/bin/env python3
"""Compare the HTML talk with Keynote's own slide images.

compare.py shots TALK.html SHOTDIR          screenshot the finished state of every slide
compare.py measure SHOTDIR KNDIR [--apply]  per text line: how far the HTML is from Keynote (dx, dy); with --apply, add to corr.json
compare.py diff SHOTDIR KNDIR OUTDIR        per slide: difference score, and side-by-side pictures of the worst
"""
import sys, os, json, glob
import numpy as np
from PIL import Image, ImageChops, ImageFilter

HERE = os.getcwd()


def shots(page_path, outdir):
    sys.path.insert(0, os.environ.get('K2H_PLAYER', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'player')))
    import deck
    from playwright.sync_api import sync_playwright
    os.makedirs(outdir, exist_ok=True)
    with sync_playwright() as p:
        browser = deck.launch(p)
        page = deck.load(browser, page_path, 1)
        msgs = []
        page.on('console', lambda m: msgs.append(m.text) if m.type in ('error', 'warning') else None)
        info = page.evaluate('deck.info()')
        last = {}; eqb = {}
        for i, st in enumerate(info): last[st['slide']] = i
        for n, i in sorted(last.items()):
            page.evaluate('i => deck.show(i)', i)
            page.evaluate("document.querySelectorAll('.slide.current video').forEach(v => v.load())")      # movies at their poster, as in Keynote's picture
            page.evaluate("document.querySelectorAll('.slide.current .gone').forEach(e => e.classList.remove('gone'))")   # and objects that leave are still there
            page.evaluate("document.querySelectorAll('.slide.current [data-acts]').forEach(e => { e.getAnimations().forEach(a => a.cancel()); e.style.translate = ''; })")   # and objects that move are where they start
            page.wait_for_timeout(60)
            page.screenshot(path=os.path.join(outdir, 'slide-%03d.png' % n))
            eqb[n] = page.evaluate("""[...document.querySelectorAll('.slide.current .tex')].filter(e => !e.closest('.eqt') && e.parentElement.closest('p, h1, .t, .body'))
                .map(e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })""")
        missing = page.evaluate("[...document.querySelectorAll('.tex-missing')].map(e => e.textContent)")
        json.dump(eqb, open(os.path.join(outdir, 'eqboxes.json'), 'w'))
        page.close(); browser.close()
    print(len(last), 'slides ->', outdir, '| states', len(info), '| equations missing', len(missing), missing[:5], '| console', msgs[:5])


def kn_image(kndir, n):
    f = sorted(glob.glob(os.path.join(kndir, '*.%03d.png' % n)))
    im = Image.open(f[0])
    icc = im.info.get('icc_profile')
    im = im.convert('RGB')
    if icc:                                    # Keynote exports in Display P3; compare in sRGB
        import io
        from PIL import ImageCms
        im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile('sRGB'), outputMode='RGB')
    if im.size != (1920, 1080): im = im.resize((1920, 1080), Image.LANCZOS)
    return im


def ink(a):
    """Boolean ink mask of a small RGB crop: pixels unlike the crop's commonest colour."""
    g = a.astype(np.int32)
    flat = g.reshape(-1, 3)
    q = (flat // 8).astype(np.int64)
    codes = q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2]
    vals, counts = np.unique(codes, return_counts=True)
    c = vals[counts.argmax()]
    bg = np.array([c // 1024, (c // 32) % 32, c % 32]) * 8 + 4
    return (np.abs(g - bg).sum(axis=2) / 3.0).clip(0, 120) / 120.0


def best_shift(tpl, win, pad):
    """tpl: profile of length n; win: profile of length n + 2*pad. Shift d in [-pad, pad] where they correlate best, sub-pixel.
    Returns (shift, 1 - correlation)."""
    n = len(tpl); scores = []
    t = tpl - tpl.mean(); tn = np.sqrt((t * t).sum()) + 1e-9
    for d in range(-pad, pad + 1):
        seg = win[pad + d: pad + d + n]
        g = seg - seg.mean()
        scores.append(float((t * g).sum() / (tn * (np.sqrt((g * g).sum()) + 1e-9))))
    scores = np.array(scores); k = int(scores.argmax())
    frac = 0.0
    if 0 < k < len(scores) - 1:
        a, b, c = scores[k - 1], scores[k], scores[k + 1]
        den = a - 2 * b + c
        if den < -1e-9: frac = 0.5 * (a - c) / den
    return (k - pad) + frac, 1 - scores[k]


def measure(shotdir, kndir, apply=False):
    check = json.load(open(os.path.join(HERE, 'check.json')))
    corr_path = os.path.join(HERE, 'corr.json')
    corr = json.load(open(corr_path)) if os.path.exists(corr_path) else {}
    PADS = (12, 26); rows = []
    for n, lines in sorted(check.items(), key=lambda kv: int(kv[0])):
        n = int(n)
        K = np.asarray(kn_image(kndir, n)); Hh = np.asarray(Image.open(os.path.join(shotdir, 'slide-%03d.png' % n)).convert('RGB'))
        for r in lines:
            if r['rot']: continue
            rec = None
            for PAD in ((PADS[0],) if r['pure'] else (PADS[1], 70)):      # lines with equations can sit further from the first guess
                gx, gy, gw, gh = r['g']
                x0, y0, x1, y1 = int(gx) - 2, int(gy) - 2, int(gx + gw) + 3, int(gy + gh) + 3
                x0 = max(PAD, x0); y0 = max(PAD, y0); x1 = min(1920 - PAD, x1); y1 = min(1080 - PAD, y1)
                if x1 - x0 < 6 or y1 - y0 < 6: break
                k = ink(K[y0 - PAD:y1 + PAD, x0 - PAD:x1 + PAD]); h = ink(Hh[y0 - PAD:y1 + PAD, x0 - PAD:x1 + PAD])
                kt = k[PAD:-PAD, PAD:-PAD]
                if kt.sum() < 20: break
                dy, ey = best_shift(kt.sum(axis=1), h[:, PAD:-PAD].sum(axis=1), PAD)
                # horizontal: use the rows of the template, after moving by the vertical shift found
                sy = int(round(dy))
                hrow = h[PAD + sy: PAD + sy + kt.shape[0], :] if abs(sy) <= PAD else h[PAD:-PAD, :]
                dx, ex = best_shift(kt.sum(axis=0), hrow.sum(axis=0), PAD)
                rec = dict(key=r['key'], pad=PAD, n=n, dy=-dy, dx=-dx, ey=float(ey), ex=float(ex), kind=r['kind'], pure=r['pure'], text=r['text'], size=r['size'])
                if abs(dy) < PAD - 1.5 and ey < 0.3: break
            if rec: rows.append(rec)
    if not rows:
        json.dump(dict(lines=0, dy_median=0, dy_90=0, dy_over2=0, dx_median=0, dx_90=0, dx_over2=0), open('residual.json', 'w')); print('no text lines to measure'); return
    # dy here = how far the HTML must move (positive = down) to match Keynote
    hidden = [r for r in rows if r['ex'] >= 0.9 or r['ey'] >= 0.9]          # nothing like it in Keynote's picture: covered there by another object
    json.dump(rows, open(os.path.join(HERE, 'measured-all.json'), 'w'))
    rows = [r for r in rows if not (r['ex'] >= 0.9 or r['ey'] >= 0.9)]
    a = np.array([abs(r['dy']) for r in rows]); b = np.array([abs(r['dx']) for r in rows])
    print('lines measured', len(rows))
    for name, v in (('|dy|', a), ('|dx|', b)):
        print(' ', name, 'median %.2f  90%% %.2f  max %.2f   >1px: %d   >2px: %d' % (np.median(v), np.percentile(v, 90), v.max(), (v > 1).sum(), (v > 2).sum()))
    worst = sorted(rows, key=lambda r: -max(abs(r['dy']), abs(r['dx'])))[:25]
    for r in worst: print('   slide %2d %-6s dy %+5.1f dx %+5.1f  err %.2f/%.2f  %s %r' % (r['n'], r['kind'], r['dy'], r['dx'], r['ey'], r['ex'], r['size'], r['text'][:30]))
    json.dump(rows, open(os.path.join(HERE, 'measured.json'), 'w'))
    json.dump(dict(hidden=len(hidden), lines=len(rows), dy_median=float(np.median(a)) if len(rows) else 0, dy_90=float(np.percentile(a, 90)) if len(rows) else 0, dy_over2=int((a > 2).sum()),
                   dx_median=float(np.median(b)) if len(rows) else 0, dx_90=float(np.percentile(b, 90)) if len(rows) else 0, dx_over2=int((b > 2).sum())), open('residual.json', 'w'))
    eqm = measure_eqs(shotdir, kndir, check) if os.path.exists(os.path.join(shotdir, 'eqboxes.json')) else {}
    json.dump(eqm, open(os.path.join(HERE, 'measured-eq.json'), 'w'))
    if apply:
        nchg = 0
        for key, segs in eqm.items():                       # the room around each equation: so the text after it lands where Keynote's does
            c = corr.get(key, {}); E = c.get('eq', {}); prev = segs['pre']
            for q, (de, dt, sc) in enumerate(segs['eqs']):
                ml, mr, s0 = (E.get(str(q), [0, 0]) + [1])[:3]
                if sc: s0 = round(max(0.6, min(1.4, s0 * sc)), 3); de = dt = None      # a new size first; its place in the next round
                if de is not None and prev is not None and abs(de - prev) >= 0.6: ml = round(ml + (de - prev), 2)
                if dt is not None and de is not None and abs(dt - de) >= 0.6: mr = round(mr + (dt - de), 2)
                E[str(q)] = [max(-30, min(30, ml)), max(-30, min(30, mr)), s0]
                prev = dt if dt is not None else de
            c['eq'] = E; corr[key] = c; nchg += 1
            if segs['pre'] is not None and abs(segs['pre']) >= 0.8 and abs(segs['pre']) < 24:        # the line itself, by its text before the first equation
                c['dx'] = round(c.get('dx', 0) + segs['pre'], 2)
        for r in rows:
            c = corr.get(r['key'], {})
            if c.get('frozen'): continue
            lim = r['pad'] - 1.5; good = r['ey'] < (0.25 if r['pad'] < 60 else 0.12)
            if c.get('delta') is not None and abs(r['dy']) > c.get('last', 99) + 1.5:
                c['dy'] = round(c['dy'] - c['delta'], 2); c['frozen'] = True; corr[r['key']] = c; nchg += 1     # the last correction made it worse: undo it, leave the line alone
            elif abs(r['dy']) >= 0.4 and abs(r['dy']) < lim and good:
                c['dy'] = round(c.get('dy', 0) + r['dy'], 2); c['delta'] = r['dy']; c['last'] = abs(r['dy']); corr[r['key']] = c; nchg += 1
            # sideways: only where the two pictures of the line clearly agree, and never by much
            if abs(r['dy']) < 1.5 and r['ey'] < 0.25 and r['ex'] < 0.25 and 0.8 <= abs(r['dx']) < lim and r['key'] not in eqm:
                c = corr.get(r['key'], {}); nx = round(c.get('dx', 0) + r['dx'], 2)
                if abs(nx) <= 40: c['dx'] = nx; corr[r['key']] = c
        json.dump(corr, open(corr_path, 'w'), indent=0)
        print('corrections updated for', nchg, 'lines; total', len(corr))


def seg_shift(K, Hh, x0, x1, y0, y1, PAD=26):
    """(dx, err) of the stretch x0..x1 of a text line between Keynote's picture and the talk's (dx: how far the talk must move right)"""
    x0 = max(PAD, int(x0)); x1 = min(1920 - PAD, int(x1)); y0 = max(PAD, int(y0)); y1 = min(1080 - PAD, int(y1))
    if x1 - x0 < 6 or y1 - y0 < 6: return None, 1
    k = ink(K[y0 - PAD:y1 + PAD, x0 - PAD:x1 + PAD]); h = ink(Hh[y0 - PAD:y1 + PAD, x0 - PAD:x1 + PAD])
    kt = k[PAD:-PAD, PAD:-PAD]
    if kt.sum() < 15: return None, 1
    dy, ey = best_shift(kt.sum(axis=1), h[:, PAD:-PAD].sum(axis=1), PAD)
    sy = int(round(dy)); hrow = h[PAD + sy: PAD + sy + kt.shape[0], :] if abs(sy) <= PAD else h[PAD:-PAD, :]
    dx, ex = best_shift(kt.sum(axis=0), hrow.sum(axis=0), PAD)
    return (-dx, ex) if ex < 0.3 and abs(dx) < PAD - 1.5 else (None, ex)


def eq_scale(K, Hh, b, y0, y1, PAD=40):
    """how much bigger Keynote draws the equation in box b than the talk does (1 = the same), from the ink across the line's band;
    None when no scale clearly matches better than the talk's own"""
    x0, x1 = int(b[0]) - 1, int(b[2]) + 1; y0 = max(PAD, int(y0)); y1 = min(1080 - PAD, int(y1))
    if x1 - x0 < 60 or x0 < PAD or x1 > 1920 - PAD: return None       # a narrow equation (one letter, dots): too little to tell its size by
    hp = ink(Hh[y0:y1, x0:x1]).sum(axis=0)
    win = ink(K[y0:y1, x0 - PAD:x1 + PAD]).sum(axis=0)
    if hp.sum() < 15: return None
    best = (2.0, 1.0)
    for s in np.arange(0.70, 1.31, 0.01):
        n = max(4, int(round(len(hp) * s)))
        t = np.interp(np.linspace(0, len(hp) - 1, n), np.arange(len(hp)), hp)
        if n >= len(win): continue
        tt = t - t.mean(); tn = np.sqrt((tt * tt).sum()) + 1e-9
        for d in range(0, len(win) - n + 1):
            g = win[d:d + n] - win[d:d + n].mean()
            e = 1 - float((tt * g).sum() / (tn * (np.sqrt((g * g).sum()) + 1e-9)))
            if e < best[0]: best = (e, float(s))
    e1 = None
    for d in range(0, len(win) - len(hp) + 1):
        g = win[d:d + len(hp)] - win[d:d + len(hp)].mean(); tt = hp - hp.mean()
        v = 1 - float((tt * g).sum() / (np.sqrt((tt * tt).sum()) * np.sqrt((g * g).sum()) + 1e-9)); e1 = v if e1 is None else min(e1, v)
    if best[0] < 0.12 and abs(best[1] - 1) >= 0.03 and e1 is not None and best[0] < e1 - 0.05: return round(best[1], 3)
    return None


def measure_eqs(shotdir, kndir, check):
    """per line with equations: how far the talk must move the text before the first equation (pre), and for each equation,
    the equation itself and the text after it (up to the next equation or the line's end)"""
    boxes = json.load(open(os.path.join(shotdir, 'eqboxes.json'))); out = {}
    for n, lines in check.items():
        B = boxes.get(str(int(n))) or []
        if not B: continue
        K = np.asarray(kn_image(kndir, int(n))); Hh = np.asarray(Image.open(os.path.join(shotdir, 'slide-%03d.png' % int(n))).convert('RGB'))
        for r in lines:
            if r['pure'] or r['rot']: continue
            gx, gy, gw, gh = r['g']
            E = sorted([b for b in B if gy - 4 <= (b[1] + b[3]) / 2 <= gy + gh + 4 and gx - 40 <= b[0] <= gx + gw + 40], key=lambda b: b[0])
            if not E: continue
            y0, y1 = gy - 2, gy + gh + 3
            pre = seg_shift(K, Hh, gx - 2, E[0][0] - 3, y0, y1)[0] if E[0][0] - gx > 10 else None
            eqs = []
            for q, b in enumerate(E):
                de = seg_shift(K, Hh, b[0] - 1, b[2] + 1, y0, y1)[0]
                if de is None: de = seg_shift(K, Hh, b[0] - 1, b[2] + 1, y0, y1, PAD=50)[0]
                end = E[q + 1][0] - 3 if q + 1 < len(E) else gx + gw + 3
                dt = seg_shift(K, Hh, b[2] + 3, end, y0, y1)[0] if end - b[2] > 10 else None
                if dt is None and end - b[2] > 10: dt = seg_shift(K, Hh, b[2] + 3, end, y0, y1, PAD=50)[0]
                if de is None: de = dt                       # the equation could not be matched by itself: move it with what follows it
                eqs.append([de, dt, eq_scale(K, Hh, b, y0, y1)])
            out[r['key']] = dict(pre=pre if pre is not None else (0.0 if E[0][0] - gx <= 10 else None), eqs=eqs)
    return out


def diff(shotdir, kndir, outdir, top=12):
    os.makedirs(outdir, exist_ok=True)
    res = []
    for f in sorted(glob.glob(os.path.join(shotdir, 'slide-*.png'))):
        n = int(os.path.basename(f)[6:9])
        a = kn_image(kndir, n).convert('L').filter(ImageFilter.GaussianBlur(1.2)); b = Image.open(f).convert('L').filter(ImageFilter.GaussianBlur(1.2))
        d = np.asarray(ImageChops.difference(a, b)).astype(np.float32)
        res.append((float((d > 48).mean() * 100), float(d.mean()), n))
    res.sort(reverse=True)
    print('share of pixels that differ clearly (%), worst first:')
    print('  ' + '  '.join('%d:%.2f' % (n, p) for p, m, n in res))
    json.dump(res, open(os.path.join(outdir, 'scores.json'), 'w'))
    for p, m, n in res[:top]:
        a = kn_image(kndir, n); b = Image.open(os.path.join(shotdir, 'slide-%03d.png' % n)).convert('RGB')
        sheet = Image.new('RGB', (1920, 540 + 4), 'red')
        sheet.paste(a.resize((958, 539)), (0, 0)); sheet.paste(b.resize((958, 539)), (962, 0))
        sheet.save(os.path.join(outdir, 'pair-%03d.png' % n))


def tables(shotdir, kndir, limit=8.0):
    """Each real table against Keynote's picture of it. One that differs clearly, overall or in what its cells say, goes to
    tables-bad.json and becomes Keynote's picture again."""
    tabs = json.load(open('tables.json')) if os.path.exists('tables.json') else []
    bad = set(json.load(open('tables-bad.json'))) if os.path.exists('tables-bad.json') else set()
    res = []
    for t in tabs:
        a = kn_image(kndir, t['slide']).convert('L').filter(ImageFilter.GaussianBlur(1.2)); b = Image.open(os.path.join(shotdir, 'slide-%03d.png' % t['slide'])).convert('L').filter(ImageFilter.GaussianBlur(1.2))
        box = (max(0, int(t['x']) - 4), max(0, int(t['y']) - 4), min(1920, int(t['x'] + t['w']) + 5), min(1080, int(t['y'] + t['h']) + 5))
        if box[2] - box[0] < 4 or box[3] - box[1] < 4: continue                 # off the slide
        ka = np.asarray(a).astype(np.float32); ha = np.asarray(b).astype(np.float32)
        d = np.abs(ka - ha)[box[1]:box[3], box[0]:box[2]]
        p = float((d > 48).mean() * 100) if d.size else 0.0
        # the insides of the cells: what Keynote wrote there against what the table says
        ink = dif = area = 0; y = t['y']
        for rh in t.get('rows', []):
            x = t['x']
            for cw in t.get('cols', []):
                x0, y0, x1, y1 = int(x) + 6, int(y) + 6, int(x + cw) - 5, int(y + rh) - 5
                if x1 - x0 > 4 and y1 - y0 > 4 and x0 >= 0 and y0 >= 0 and x1 <= 1920 and y1 <= 1080:
                    kc = ka[y0:y1, x0:x1]; hc = ha[y0:y1, x0:x1]
                    ink += int((np.abs(kc - np.median(kc)) > 40).sum()); dif += int((np.abs(kc - hc) > 48).sum()); area += kc.size
                x += cw
            y += rh
        if not t.get('rows'):
            # not a table (a line, an arrowhead, a cropped picture ...): what Keynote drew in its box against what the talk draws there
            kc = ka[box[1]:box[3], box[0]:box[2]]; hc = ha[box[1]:box[3], box[0]:box[2]]
            ink = int((np.abs(kc - np.median(kc)) > 40).sum()); dif = int((np.abs(kc - hc) > 48).sum())
            res.append((p, t['slide'], t['uuid'], ink, dif))
            if dif > 0.5 * ink + 0.01 * kc.size + 40: bad.add(t['uuid'])
            continue
        text_bad = (ink > 60 and dif > 0.75 * ink) or (area and dif - ink > 0.03 * area)
        res.append((p, t['slide'], t['uuid'], ink, dif))
        if p > limit or text_bad: bad.add(t['uuid'])
    json.dump(sorted(bad), open('tables-bad.json', 'w'))
    json.dump(sorted(res, reverse=True), open('tables-check.json', 'w'))
    print('tables checked', len(res), '| kept as pictures:', len(bad), '| worst', ['%d:%.1f%% (%d/%d)' % (n, p, df, ik) for p, n, u, ik, df in sorted(res, reverse=True)[:8]])


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'shots': shots(sys.argv[2], sys.argv[3])
    elif cmd == 'measure': measure(sys.argv[2], sys.argv[3], '--apply' in sys.argv)
    elif cmd == 'diff': diff(sys.argv[2], sys.argv[3], sys.argv[4])
    elif cmd == 'tables': tables(sys.argv[2], sys.argv[3])
