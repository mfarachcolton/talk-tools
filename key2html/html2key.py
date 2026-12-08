#!/usr/bin/env python3
"""html2key: carry the changes made to an HTML talk back into the Keynote deck it was made from.

  html2key TALK.html                  into the deck the talk was made from (next to the talk)
  html2key TALK.html --deck D.key     into another copy of that deck
  html2key TALK.html --dry-run        only list what it would change
  html2key TALK.html --no-reconvert   leave the talk as it is afterwards

Only what changed in the talk since it was made from the deck goes back; everything else in the deck stays exactly
as it was (charts, brush strokes, Magic Move settings, ...). The deck is backed up first, and in Keynote each slide's
changes are one Undo. Afterwards the talk is made again from the deck (key2html), so the two agree.
"""
import sys, os, re, json, time, shutil, subprocess, tempfile, argparse, difflib, hashlib, collections

ROOT = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(ROOT, 'lib'); PLAYER = os.path.join(ROOT, 'player')
sys.path.insert(0, LIB)
KM = os.path.expanduser('~/.claude/skills/keynote-edit/mcp/km')
KEQ = os.path.expanduser('~/.claude/skills/keynote-edit/cupertino/kn-equations.sh')
BACKUPS = os.path.expanduser('~/.claude/key2html/backups')
PY = sys.executable
T0 = time.time()


def say(msg): print('[%4.0f s] %s' % (time.time() - T0, msg), flush=True)
def die(msg): print('\nhtml2key: ' + msg, file=sys.stderr); sys.exit(1)


# ---------------------------------------------------------------- small helpers
def rgba(c):
    """'rgb(1, 2, 3)' / 'rgba(1, 2, 3, 0.5)' / '#abc' -> ('#RRGGBB', alpha), or (None, 0) for none / transparent."""
    if not c or c in ('none', 'transparent'): return None, 0
    if c.startswith('#'):
        h = c[1:]
        if len(h) == 3: h = ''.join(x * 2 for x in h)
        return '#' + h[:6].upper(), 1
    m = re.match(r'rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)', c)
    if not m: return None, 0
    a = float(m.group(4)) if m.group(4) is not None else 1
    if a == 0: return None, 0
    return '#%02X%02X%02X' % tuple(round(float(m.group(i))) for i in (1, 2, 3)), a


def sty(s):
    f = (s or '|||||||').split('|')
    return dict(family=f[0].split(',')[0].strip(), weight=int(f[1] or 400), italic=f[2] == 'italic', size=float(f[3] or 0), color=f[4], u=f[5] == 'u', href=f[6])


def chart_data(j):
    """what of a chart's data-chart goes into Keynote: its type and data (not how Keynote drew it)"""
    try: d = json.loads(j or 'null')
    except ValueError: return j
    return d and {k: d.get(k) for k in ('type', 'rows', 'cols', 'data', 'dir')}


def kfill(g, w, h):
    """a gradient as extract.js reads it -> the fill Keynote takes (colours as [hex, alpha]: apply.js makes them Keynote colours)"""
    import math
    stops = [dict(fraction=min(1, max(0, o)), color=[c, a], inflection=0.5) for o, c, a in g['stops']]
    if g['t'] == 'radial':
        bw, bh = w / (g.get('sx') or 1), h / (g.get('sy') or 1)
        fl = dict(kind='radial', radial=dict(startPoint=dict(x=g['cx'], y=g['cy']), endPoint=dict(x=g['cx'] + g['r'], y=g['cy']), baseNaturalSize=dict(width=bw, height=bh)))
    else:
        ang = math.degrees(math.atan2(-(g['y2'] - g['y1']), g['x2'] - g['x1'])) % 360
        fl = dict(kind='linear', linear=dict(angle=round(ang, 3), startPoint=dict(x=g['x1'], y=g['y1']), endPoint=dict(x=g['x2'], y=g['y2']), baseNaturalSize=dict(width=w, height=h)))
    return dict(kind='gradient', gradient=dict(isAdvanced=len(stops) > 2, stops=stops, opacity=g.get('op', 1), flavor=fl))


def arc_to_cubics(x1, y1, rx, ry, phi, fa, fs, x2, y2):
    """an SVG elliptical arc as cubic curves: [[c1, c2, end], ...] (SVG 1.1, appendix F.6)"""
    import math
    if rx == 0 or ry == 0 or (x1 == x2 and y1 == y2): return [[[x1, y1], [x2, y2], [x2, y2]]]
    rx, ry = abs(rx), abs(ry); p = math.radians(phi); cp, sp = math.cos(p), math.sin(p)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2; x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = x1p ** 2 / rx ** 2 + y1p ** 2 / ry ** 2
    if lam > 1: rx *= math.sqrt(lam); ry *= math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p; den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    co = math.sqrt(max(0, num / den)) * (-1 if fa == fs else 1)
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx, cy = cp * cxp - sp * cyp + (x1 + x2) / 2, sp * cxp + cp * cyp + (y1 + y2) / 2
    ang = lambda ux, uy, vx, vy: math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry); dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not fs and dt > 0: dt -= 2 * math.pi
    elif fs and dt < 0: dt += 2 * math.pi
    n = max(1, int(math.ceil(abs(dt) / (math.pi / 2)))); d = dt / n; k = 4 / 3 * math.tan(d / 4); out = []
    pt = lambda t: (cx + rx * math.cos(t) * cp - ry * math.sin(t) * sp, cy + rx * math.cos(t) * sp + ry * math.sin(t) * cp)
    dv = lambda t: (-rx * math.sin(t) * cp - ry * math.cos(t) * sp, -rx * math.sin(t) * sp + ry * math.cos(t) * cp)
    for i in range(n):
        a, b = t1 + i * d, t1 + (i + 1) * d; p0, p3 = pt(a), pt(b); d0, d3 = dv(a), dv(b)
        out.append([[p0[0] + k * d0[0], p0[1] + k * d0[1]], [p3[0] - k * d3[0], p3[1] - k * d3[1]], [x2, y2] if i == n - 1 else list(p3)])
    return out


def parse_d(d):
    """an SVG path's d -> [[type, [x, y], ...]] with absolute points, types M L Q C Z; None if it has arcs or cannot be read"""
    toks = re.findall(r'[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?', d or '')
    out, i, cmd = [], 0, None; x = y = sx = sy = 0.0; last = None; lastq = None
    def nums(k):
        nonlocal i
        v = [float(t) for t in toks[i:i + k]]
        if len(v) < k or any(re.fullmatch(r'[A-Za-z]', t) for t in toks[i:i + k]): raise ValueError
        i += k; return v
    try:
        while i < len(toks):
            if re.fullmatch(r'[A-Za-z]', toks[i]): cmd = toks[i]; i += 1
            elif cmd is None: return None
            c, rel = cmd.upper(), cmd.islower()
            ox, oy = (x, y) if rel else (0.0, 0.0)
            if c == 'Z': out.append(['Z']); x, y = sx, sy; last = None; continue
            if c == 'M':
                a = nums(2); x, y = a[0] + ox, a[1] + oy; sx, sy = x, y; out.append(['M', [x, y]]); cmd = 'l' if rel else 'L'; continue
            if c == 'L': a = nums(2); x, y = a[0] + ox, a[1] + oy; out.append(['L', [x, y]]); continue
            if c == 'H': a = nums(1); x = a[0] + ox; out.append(['L', [x, y]]); continue
            if c == 'V': a = nums(1); y = a[0] + oy; out.append(['L', [x, y]]); continue
            if c == 'C':
                a = nums(6); p = [[a[0] + ox, a[1] + oy], [a[2] + ox, a[3] + oy], [a[4] + ox, a[5] + oy]]; out.append(['C'] + p); x, y = p[2]; last = p[1]; continue
            if c == 'S':
                a = nums(4); c1 = [2 * x - last[0], 2 * y - last[1]] if last else [x, y]
                p = [c1, [a[0] + ox, a[1] + oy], [a[2] + ox, a[3] + oy]]; out.append(['C'] + p); x, y = p[2]; last = p[1]; continue
            if c == 'Q':
                a = nums(4); p = [[a[0] + ox, a[1] + oy], [a[2] + ox, a[3] + oy]]; out.append(['Q'] + p); x, y = p[1]; lastq = p[0]; continue
            if c == 'A':
                a = nums(7); ex, ey = a[5] + ox, a[6] + oy
                for c1, c2, e in arc_to_cubics(x, y, a[0], a[1], a[2], int(a[3]), int(a[4]), ex, ey): out.append(['C', c1, c2, e])
                x, y = ex, ey; last = None; continue
            if c == 'T':
                a = nums(2); q1 = [2 * x - lastq[0], 2 * y - lastq[1]] if lastq else [x, y]
                out.append(['Q', q1, [a[0] + ox, a[1] + oy]]); x, y = a[0] + ox, a[1] + oy; lastq = q1; continue
            return None
    except (ValueError, IndexError): return None
    return out if out and out[0][0] == 'M' else None


def asset_of(css, src):
    """the picture file a CSS background or fill points at, made PNG if it is SVG (Keynote's picture fills take no SVG); technique"""
    m = re.search(r'@ASSET:([^@]+)@', css or '') or re.search(r'(assets/[^)\'"\s]+)', css or '') or re.search(r'data-src="([^"]+)"', css or '')
    if not m: return None, None
    f = os.path.join(src, m.group(1) if '/' in m.group(1) else os.path.join('assets', m.group(1)))
    if not os.path.exists(f): f = os.path.join(src, m.group(1))
    if not os.path.exists(f): return None, None
    if f.lower().endswith('.svg'):
        png = f[:-4] + '.fill.png'
        if not os.path.exists(png):
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                b = p.chromium.launch(channel='chrome'); pg = b.new_page(device_scale_factor=2)
                pg.goto('file://' + f); box = pg.evaluate('(() => { const s = document.documentElement; return [s.width.baseVal.value || s.getBoundingClientRect().width, s.height.baseVal.value || s.getBoundingClientRect().height]; })()')
                pg.set_viewport_size(dict(width=max(1, int(box[0])), height=max(1, int(box[1])))); pg.screenshot(path=png, omit_background=True); b.close()
        f = png
    t = 1 if '100% 100%' in css else 3 if 'cover' in css or 'slice' in css else 4 if 'contain' in css or 'meet' in css else 2 if re.search(r'(^|\s)repeat', css) else 0
    return f, t


def nonempty(lines): return [l for l in lines if l]
def tok(c): return c[0] if c[0] != '￼' else '￼' + (c[2] if len(c) > 2 else '')


def fmt_at(m, k):
    for s, e, name, size, b, i in m.get('fmt') or []:
        if s <= k < e: return dict(name=name, size=size, bold=b, italic=i)
    f = (m.get('fmt') or [[0, 0, None, None, False, False]])[-1]
    return dict(name=f[2], size=f[3], bold=f[4], italic=f[5])


# ---------------------------------------------------------------- the talk
def unpack(talk, dst):
    r = subprocess.run([PY, os.path.join(PLAYER, 'deck.py'), 'unpack', talk, dst], capture_output=True, text=True)
    if r.returncode: die('could not open the talk: ' + (r.stderr or r.stdout)[-600:])


def base_tokens(o, m):
    """The converted text of element o as tokens, each tied to where it is in Keynote's text; None if they cannot be paired."""
    KT = m.get('text'); R = m.get('lines') or []; L = nonempty(o['lines'])
    if KT is None or len(L) != len(R): return None
    out = []
    for li, (line, (a, n)) in enumerate(zip(L, R)):
        h = [c[0] for c in line]; kt = list(KT[a:a + n])
        mp = {}
        for b in difflib.SequenceMatcher(None, h, kt, autojunk=False).get_matching_blocks():
            for q in range(b.size): mp[b.a + q] = a + b.b + q
        if len(mp) < 0.8 * len(h): return None
        prev = a - 1
        for j, c in enumerate(line):
            k = mp.get(j, prev + 1); prev = k
            out.append(dict(t=tok(c), st=c[1], k=k, e=k + 1))
        if li + 1 < len(L): out.append(dict(t='\n', st=None, k=a + n, e=R[li + 1][0]))
    return out


def links_of(o):
    """(the talk's text of o as one string, [[start, end, url]]): an equation is one character, as in Keynote"""
    txt, out, cur = '', [], None
    for t in cur_tokens(o):
        h = sty(t['st'])['href'] if t['st'] else ''
        if h and cur and cur[2] == h and cur[1] == len(txt): cur[1] += 1
        elif h: cur = [len(txt), len(txt) + 1, h]; out.append(cur)
        txt += t['t'][0]
    return txt, out


def cur_tokens(o):
    out = []
    for li, line in enumerate(nonempty(o['lines'])):
        if li: out.append(dict(t='\n', st=None))
        for c in line: out.append(dict(t=tok(c), st=c[1]))
    return out


class Plan:
    def __init__(s, kmap, base, cur):
        s.kmap = kmap['objects']; s.kslides = {x['id']: x for x in kmap['slides']}
        s.base, s.cur = base, cur
        s.ops = []                       # (slide key, op)
        s.notes = []                     # what is not carried over, and why
        s.lines = []                     # what will change, for the person
        s.eq_slides = set(); s.n = 0
        s.pics = []                      # pictures to put in with AppleScript
        s.orders = []                    # slides whose builds play in a new order or at new times (file round trip)
        s.links = []                     # texts whose links changed (file round trip)
        s.acts = []                      # actions (moves along a path, blinks) that changed (file round trip)
        s.pfills = []                    # picture fills (file round trip)
        s.paths = []                     # redrawn outlines of shapes (file round trip)
        s.charts = []                    # charts whose data changed (file round trip)
        s.images = []                    # pictures in groups that show another file (file round trip)
        s.fontmap = s.learn_fonts()
        s.layouts = {}
        for x in kmap['slides']: s.layouts[re.sub(r'[^a-z0-9]+', '-', x['layout'].lower()).strip('-')] = x['layout']

    def tag(s): s.n += 1; return 'new:%d' % s.n
    def add(s, where, op): s.ops.append((where, op))

    def learn_fonts(s):
        """CSS face (family, weight, italic) -> the Keynote font name it came from, from the talk as converted."""
        seen = collections.defaultdict(collections.Counter)
        s.phst = collections.defaultdict(collections.Counter); s.phk = collections.defaultdict(list); s.phtype = collections.defaultdict(collections.Counter)
        for sec in s.base:
            for o in sec['objs']:
                m = s.kmap.get(o['k'])
                if not m or not m.get('text'): continue
                bt = base_tokens(o, m)
                ph = 'title' if o['tag'] == 'h1' else 'body' if o['cls'].split()[:1] == ['body'] else None
                for t in bt or []:
                    if t['st'] and t['k'] < len(m['text']):
                        f = sty(t['st']); fm = fmt_at(m, t['k']); n = fm['name']
                        if n: seen[(f['family'], f['weight'], f['italic'])][n] += 1
                        if ph and not t['t'].startswith('￼'):
                            s.phst[ph][t['st']] += 1; s.phtype[ph][m.get('ph') or ''] += 1
                            if fm['size'] and f['size']: s.phk[ph].append(fm['size'] / f['size'])
        return {k: v.most_common(1)[0][0] for k, v in seen.items()}

    def props(s, st, ref_st=None, scale=1.0, full=False):
        """Keynote text properties that make text set in ref_st look like st (all of them when full)."""
        a = sty(st); b = sty(ref_st) if ref_st else None; p = {}
        if full or (a['family'], a['weight'], a['italic']) != (b['family'], b['weight'], b['italic']):
            name = s.fontmap.get((a['family'], a['weight'], a['italic']))
            if name: p['fontName'] = name
            elif b and a['family'] == b['family']: p['bold'] = a['weight'] >= 600; p['italic'] = a['italic']
            elif not full: s.notes.append('font %s is not one the deck uses: its text keeps its old font' % a['family'])
        if full or abs(a['size'] - b['size']) > 0.05: p['fontSize'] = round(a['size'] * scale, 2)
        if full or a['color'] != b['color']:
            h, _ = rgba(a['color'])
            if h: p['color'] = h
        if full or a['u'] != b['u']: p['underline'] = 'single' if a['u'] else 'none'
        return p

    @staticmethod
    def runs(items):
        """[(index, length, props)] -> fewer [{loc, len, props}] by joining neighbours with the same props."""
        out = []
        for k, n, p in sorted(items, key=lambda x: x[0]):
            if not p: continue
            if out and out[-1]['props'] == p and out[-1]['loc'] + out[-1]['len'] == k: out[-1]['len'] += n
            else: out.append(dict(loc=k, len=n, props=p))
        return out

    # ---- text of an object that was converted
    def text_change(s, where, k, slide, bo, co, label, oid=None):
        m = s.kmap[k]; KT = m['text']; oid = oid or k
        bt = base_tokens(bo, m)
        ct = cur_tokens(co)
        if bt is None:
            if [t['t'] for t in cur_tokens(bo)] != [t['t'] for t in ct] or [t['st'] for t in cur_tokens(bo)] != [t['st'] for t in ct]:
                s.notes.append('%s: its text changed, but the converted text could not be paired with Keynote\'s; not carried over' % label)
            return
        # how Keynote's sizes relate to the talk's (shrunk text, placeholders)
        ratios = [fmt_at(m, t['k'])['size'] / sty(t['st'])['size'] for t in bt if t['st'] and fmt_at(m, t['k'])['size'] and sty(t['st'])['size']]
        scale = sorted(ratios)[len(ratios) // 2] if ratios else 1.0
        B = [t['t'] for t in bt]; C = [t['t'] for t in ct]
        edits = []; style = []; shift = 0; changed = False
        for tagn, i1, i2, j1, j2 in opcodes(B, C):
            if tagn == 'equal':
                for q in range(i2 - i1):
                    b, c = bt[i1 + q], ct[j1 + q]
                    if c['st'] and b['st'] and c['st'] != b['st']:
                        p = s.props(c['st'], b['st'], scale)
                        if p: style.append((b['k'] + shift, b['e'] - b['k'], p)); changed = True
                continue
            changed = True
            ks = bt[i1]['k'] if i1 < len(bt) else (bt[-1]['e'] if bt else 0)
            ke = bt[i2 - 1]['e'] if i2 > i1 else ks
            gaps = [KT[t['k']:t['e']] for t in bt[i1:i2] if t['t'] == '\n']
            rep = ''; pos = []
            for c in ct[j1:j2]:
                if c['t'] == '\n': piece = gaps.pop(0) if gaps else '\n'
                elif c['t'].startswith('￼'): piece = '$%s$' % c['t'][1:]; s.eq_slides.add(slide)
                else: piece = c['t']
                pos.append((len(rep), len(piece), c)); rep += piece
            for q, (off, n, c) in enumerate(pos):
                st = text_style(ct, j1 + q)                       # an equation is sized from the text around it
                if st: style.append((ks + shift + off, n, s.props(st, None, scale, full=True)))
            loc, ln, exp, r = ks, ke - ks, KT[ks:ke], rep
            if loc > 0: loc -= 1; ln += 1; exp = KT[loc] + exp; r = KT[loc] + r            # quote a character before it: Keynote wants context
            elif loc + ln < len(KT): exp = exp + KT[loc + ln]; r = r + KT[loc + ln]; ln += 1
            edits.append(dict(loc=loc, len=ln, exp=exp, rep=r))
            shift += len(rep) - (ke - ks)
        if not changed: return
        old = ''.join(t['t'][0] if not t['t'].startswith('￼') else '•' for t in bt).replace('\n', ' / ')
        new = ''.join(t['t'][0] if not t['t'].startswith('￼') else '•' for t in ct).replace('\n', ' / ')
        s.lines.append('  %s: text %s' % (label, ('"%s" -> "%s"' % (old[:60], new[:60])) if old != new else 'style'))
        s.add(where, dict(op='text', id=oid, slide=slide, expect=KT, edits=edits, runs=s.runs(style)))

    # ---- one object that was converted, as it is now
    def object_change(s, where, slide, k, bels, cels, label, idmap=lambda x: x):
        m = s.kmap.get(k)
        if not m: return
        oid = idmap(k)
        b, c = bels[0], cels[0]
        if all(x['html'] == y['html'] for x, y in zip(bels, cels)) and len(bels) == len(cels): return
        what = []
        if b['x'] is not None and c['x'] is not None and (abs(c['x'] - b['x']) > 0.05 or abs(c['y'] - b['y']) > 0.05):
            s.add(where, dict(op='move', id=oid, dx=round(c['x'] - b['x'], 2), dy=round(c['y'] - b['y'], 2))); what.append('moved')
        textish = b['tag'] in ('h1',) or b['cls'].split()[:1] in (['t'], ['body'], ['eqt'])
        if b['w'] is not None and c['w'] is not None and abs(c['w'] - b['w']) > 0.05 or (not textish and b['h'] is not None and c['h'] is not None and abs(c['h'] - b['h']) > 0.05):
            dw = round((c['w'] or 0) - (b['w'] or 0), 2); dh = None if textish else round((c['h'] or 0) - (b['h'] or 0), 2)
            s.add(where, dict(op='size', id=oid, dw=dw, dh=dh)); what.append('resized')
        if abs((c['angle'] or 0) - (b['angle'] or 0)) > 0.05:
            s.add(where, dict(op='rotate', id=oid, angle=round(c['angle'] % 360, 2))); what.append('turned')
        if abs((c['opacity'] or 1) - (b['opacity'] or 1)) > 0.004:
            s.add(where, dict(op='opacity', id=oid, v=c['opacity'])); what.append('opacity')
        pb, pc = b['paint'], c['paint']
        if b['tag'] == 'div' and (pb.get('bg') != pc.get('bg') or pb.get('bgimg') != pc.get('bgimg') or pb.get('grad') != pc.get('grad')):
            h, a = rgba(pc.get('bg'))
            if pc.get('grad'): s.add(where, dict(op='fill', id=oid, fill=kfill(pc['grad'], c['w'], c['h']))); what.append('gradient')
            elif pc.get('bgimg'): s.pfills.append(dict(slide=slide, id=oid, css=pc['bgimg'], label=label)); what.append('picture fill')
            else: s.add(where, dict(op='fill', id=oid, hex=h, alpha=a)); what.append('fill')
        if b['tag'] == 'div' and pb.get('outline') != pc.get('outline'):
            o = pc.get('outline'); h, _ = rgba(o[0]) if o else (None, 0)
            s.add(where, dict(op='stroke', id=oid, hex=h, width=o[1] if o else 0)); what.append('border')
        if b['tag'] == 'svg':
            if pb.get('fill') != pc.get('fill') or pb.get('grad') != pc.get('grad'):
                h, a = rgba(pc.get('fill'))
                if pc.get('grad'): s.add(where, dict(op='fill', id=oid, fill=kfill(pc['grad'], c['w'], c['h']))); what.append('gradient')
                elif (pc.get('fill') or '').startswith('url('): s.pfills.append(dict(slide=slide, id=oid, css=pc['fill'], html=c['html'], label=label)); what.append('picture fill')
                else: s.add(where, dict(op='fill', id=oid, hex=h, alpha=a)); what.append('fill')
            if (pb.get('stroke'), pb.get('sw'), pb.get('dash')) != (pc.get('stroke'), pc.get('sw'), pc.get('dash')):
                h, _ = rgba(pc.get('stroke'))
                s.add(where, dict(op='stroke', id=oid, hex=h, width=float(pc.get('sw') or 1), pattern='mediumDash' if pc.get('dash') else 'solid')); what.append('line')
            if pb.get('d') != pc.get('d') and 'ln' not in b['cls']:
                els = parse_d(pc.get('d'))
                if els is None: s.notes.append('%s: its new outline could not be read; not carried over' % label)
                else:
                    P = [p for e in els for p in e[1:]]
                    x0, y0 = min(p[0] for p in P), min(p[1] for p in P); x1, y1 = max(p[0] for p in P), max(p[1] for p in P)
                    W_, H_ = c['w'] or 1, c['h'] or 1
                    if x0 >= -0.5 and y0 >= -0.5 and x1 <= W_ + 0.5 and y1 <= H_ + 0.5: job = dict(nw=W_, nh=H_, geo=None)
                    else:                                       # the outline left its box: the box goes where the outline is now
                        els = [[e[0]] + [[p[0] - x0, p[1] - y0] for p in e[1:]] for e in els]
                        job = dict(nw=max(1, x1 - x0), nh=max(1, y1 - y0), geo=dict(x=c['x'] + x0, y=c['y'] + y0, width=max(1, x1 - x0), height=max(1, y1 - y0)))
                    s.paths.append(dict(slide=slide, did=str(m['did']) if oid == k and m.get('did') is not None else None, oid=oid, els=els, label=label, **job)); what.append('outline')
            if pb.get('line') != pc.get('line') and pb.get('line') and pc.get('line'):
                l = pc['line']; h, _ = rgba(pc.get('stroke'))
                s.add(where, dict(op='del', id=oid))
                s.add(where, dict(op='newline', slide=slide, tag=s.tag(), x1=c['x'] + l[0], y1=c['y'] + l[1], x2=c['x'] + l[2], y2=c['y'] + l[3], hex=h, width=float(pc.get('sw') or 1)))
                what.append('line redrawn')
        if b['src'] != c['src'] and c['src']:
            if m.get('group'):                                                            # in a group: Keynote's interface cannot reach it
                s.images.append(dict(slide=slide, did=str(m['did']) if oid == k and m.get('did') is not None else None, oid=oid, file=c['src'], label=label))
            else: s.pics.append(dict(kind='replace', slide=slide, id=oid, file=c['src'], label=label))
            what.append('picture replaced')
        nb = {k: v for k, v in b['data'].items() if not k.startswith('data-chart')}; nc = {k: v for k, v in c['data'].items() if not k.startswith('data-chart')}
        if nb != nc: s.build_change(where, slide, oid, b, c, label); what.append('build')
        if chart_data(b['data'].get('data-chart')) != chart_data(c['data'].get('data-chart')) and c['data'].get('data-chart') and b['data'].get('data-chart'):
            try: ch = json.loads(c['data']['data-chart'])
            except ValueError: s.notes.append('%s: its chart data is not valid JSON; not carried over' % label); ch = None
            if ch:
                s.charts.append(dict(slide=slide, did=str(m['did']) if oid == k and m.get('did') is not None else None, oid=oid, type=ch.get('type'), rows=[str(x) for x in ch.get('rows') or []], cols=[str(x) for x in ch.get('cols') or []], data=ch.get('data') or [], label=label))
                what.append('chart data')
        if what: s.lines.append('  %s: %s' % (label, ', '.join(what)))
        # its text: the element that holds it
        ti = next((i for i, e in enumerate(bels) if nonempty(e['lines'])), None)
        if ti is not None and m.get('text') is not None:
            ce = cels[ti] if ti < len(cels) else None
            if ce is None: s.add(where, dict(op='text', id=oid, slide=slide, expect=m['text'], edits=[dict(loc=0, len=len(m['text']), exp=m['text'], rep='')], runs=[]))
            else:
                s.text_change(where, k, slide, bels[ti], ce, label, oid)
                (_, lb), (tc, lc) = links_of(bels[ti]), links_of(ce)
                if lb != lc:
                    s.links.append(dict(slide=slide, did=m.get('did') if oid == k else None, oid=oid, text=tc, links=lc))
                    s.lines.append('  %s: links %s' % (label, ' '.join(l[2] for l in lc) or 'removed'))

    def build_change(s, where, slide, oid, b, c, label):
        bd, cd = b['data'], c['data']
        if (bd.get('data-build') is None, bd.get('data-effect'), bd.get('data-dur')) != (cd.get('data-build') is None, cd.get('data-effect'), cd.get('data-dur')):
            # (a build that only moved to another click keeps its effect: the new order goes in with the file round trip)
            if cd.get('data-build') is None: s.add(where, dict(op='build', id=oid, type='in', remove=True))
            else:
                fx = cd.get('data-effect') or 'dissolve'
                s.add(where, dict(op='build', id=oid, type='in', name={'appear': 'Appear', 'drop': 'Drop', 'linedraw': 'Line Draw', 'move-in': 'Move In'}.get(fx, 'Dissolve'),
                                  duration=float(cd.get('data-dur') or 0.5)))
        if (bd.get('data-out') is None, bd.get('data-out-dur')) != (cd.get('data-out') is None, cd.get('data-out-dur')):
            if cd.get('data-out') is None: s.add(where, dict(op='build', id=oid, type='out', remove=True))
            else: s.add(where, dict(op='build', id=oid, type='out', name='Dissolve', duration=float(cd.get('data-out-dur') or 0.5)))
        if bd.get('data-acts') != cd.get('data-acts'):
            m = s.kmap.get(oid) or {}
            acts = [dict(k=a['k'], segs=a.get('segs'), n=a.get('n'), dur=a.get('dur')) for a in json.loads(cd.get('data-acts') or '[]')]
            s.acts.append(dict(slide=slide, did=str(m['did']) if m.get('did') is not None else None, oid=oid, acts=acts))

    def stages(s, sec):
        """a slide's build stages in the order they play: {k, did, type, c (click), t (start), dur, para}"""
        out = []
        def num(v):
            try: return int(v)
            except (TypeError, ValueError): return None
        last = 0                                                 # an action written without a click gets a click of its own at the end
        for o in sec['objs']:
            d = o['data']
            for a in ('data-build', 'data-out'):
                if num(d.get(a)) is not None: last = max(last, num(d.get(a)))
            for sb in o.get('sub') or []:
                if num(sb[0]) is not None: last = max(last, num(sb[0]))
            for a in json.loads(d.get('data-acts') or '[]'):
                if num(a.get('c')) is not None: last = max(last, num(a.get('c')))
        for pos, o in enumerate(sec['objs']):
            k, d = o['k'], o['data']
            if d.get('data-acts'):
                A = json.loads(d['data-acts'])
                for a in A:
                    if num(a.get('c')) is None: last += 1; a['c'] = last
                d = dict(d, **{'data-acts': json.dumps(A)})
            if not k: continue
            did = (s.kmap.get(k) or {}).get('did')
            dur = lambda fx, du: 0.0 if fx in ('appear', 'play') else float(du or 0.5)
            if d.get('data-build') is not None:
                out.append(dict(k=k, did=did, type='In', c=int(d['data-build']), t=float(d.get('data-delay') or 0), dur=dur(d.get('data-effect'), d.get('data-dur')), pos=pos, para=False))
            for q, sb in enumerate(o.get('sub') or []):
                out.append(dict(k=k, did=did, type='In', c=int(sb[0]), t=float(sb[1] or 0), dur=dur(sb[2], sb[3]), pos=pos + q / 100, para=True))
            if d.get('data-out') is not None:
                out.append(dict(k=k, did=did, type='Out', c=int(d['data-out']), t=0.0, dur=float(d.get('data-out-dur') or 0.5), pos=pos, para=False))
            for a in json.loads(d.get('data-acts') or '[]'):
                out.append(dict(k=k, did=did, type='Action', c=int(a['c']), t=float(a.get('delay') or 0), dur=float(a.get('dur') or 0.5), pos=pos, para=False))
        out.sort(key=lambda x: (x['c'], x['t'], x['pos']))
        return out

    def build_order(s, sid, base, sec, label0, own, idmap=lambda x: x):
        B = [(x['k'], x['type'], x['c'], round(x['t'], 2)) for x in s.stages(base)]
        st = s.stages(sec)
        # Keynote builds the paragraphs of a text from top to bottom. Paragraphs in another order: the text is there from
        # the start, each paragraph under a box in the background's colour, and each box leaves at its paragraph's click.
        covers = {}
        for o in sec['objs']:
            cl = [int(sb[0]) for sb in o.get('sub') or [] if str(sb[0]).lstrip('-').isdigit()]
            if not any(b < a for a, b in zip(cl, cl[1:])): continue
            what = '%s, %s' % (label0, describe([o]))
            if not o['k']:
                s.notes.append('%s: Keynote builds paragraphs top to bottom, and this text is new: put its paragraphs in separate text boxes' % what); continue
            oid = idmap(o['k']); tags = []
            h, a = rgba(sec.get('under')) if sec.get('under') else (None, 0)
            plain = h and (a or 0) >= 1 and not o.get('angle') and len(o.get('paras') or []) == len(o['sub']) \
                and all((sb[2] or 'dissolve') in ('dissolve', 'appear') for sb in o['sub'])
            if plain:                                            # covers: the text stays one text
                s.add(sid, dict(op='build', id=oid, type='in', remove=True))
                for (x, y, w, hh), sb in zip(o['paras'], o['sub']):
                    t = s.tag(); tags.append(t)
                    s.add(sid, dict(op='newshape', slide=sid, tag=t, x=x, y=y, w=w, h=hh, fill=h, fillAlpha=1, stroke=None, strokeWidth=1, angle=0, text=None, runs=[]))
                    s.add(sid, dict(op='build', id=t, type='out', name='Disappear' if sb[2] == 'appear' else 'Dissolve', duration=float(sb[3] or 0.5)))
                covers[o['k']] = (tags, 'Out')
                s.lines.append('  %s: paragraphs in a new order (each under a box in the background colour that leaves at its click)' % what)
            else:                                                # a picture or gradient behind it, or another effect: one text per paragraph
                if o['data'].get('data-out') is not None or o['data'].get('data-acts'):
                    s.notes.append('%s: paragraphs in a new order need one text box each here, and the text also leaves or moves: '
                                   'not carried over (give the paragraphs their own text boxes in the talk)' % what); continue
                tags = [s.tag() for _ in o['sub']]
                s.add(sid, dict(op='splitparas', id=oid, slide=sid, tags=tags))
                for t, sb in zip(tags, o['sub']):
                    s.add(sid, dict(op='build', id=t, type='in', name={'appear': 'Appear', 'drop': 'Drop', 'linedraw': 'Line Draw', 'move-in': 'Move In'}.get(sb[2] or 'dissolve', 'Dissolve'),
                                    duration=float(sb[3] or 0.5)))
                covers[o['k']] = (tags, 'In')
                s.lines.append('  %s: paragraphs in a new order (one text box per paragraph, each built in at its click)' % what)
        if covers:
            st2 = []
            for x in st:
                if x['para'] and x['k'] in covers:
                    q = int(round((x['pos'] - int(x['pos'])) * 100))
                    x = dict(x, type=covers[x['k']][1], cover=covers[x['k']][0][q], para=False, did=None)
                st2.append(x)
            st = st2
        C = [(x.get('cover') or x['k'], x['type'], x['c'], round(x['t'], 2)) for x in st]
        if B == C: return
        plan = []; prev = None; seen = set()
        for x in st:
            key = (x.get('cover') or x['k'], x['type'])
            if key in seen: prev = x; continue                   # later stages of a build delivered by paragraph go with it
            seen.add(key)
            auto = x['c'] == 0 if prev is None else x['c'] == prev['c']
            delay = max(0.0, x['t'] - (prev['t'] + prev['dur'])) if auto and prev is not None else x['t']
            if x.get('cover'):
                plan.append(dict(did='', oid=x['cover'], type=x['type'], automatic=auto, delay=round(delay, 3), single=True)); prev = x; continue
            if x['did'] is None: prev = x; continue
            plan.append(dict(did=str(x['did']), type=x['type'], automatic=auto, delay=round(delay, 3), single=not x['para'], **({} if own else dict(oid=sid + ':' + x['k']))))
            prev = x
        s.orders.append(dict(slide=sid, stages=plan, **({} if own else dict(src=sec['k'])))); s.lines.append('%s: order or timing of its builds' % label0)

    # ---- something new on a slide
    def new_object(s, where, slide, c, label):
        n0 = len(s.ops)
        s.new_object1(where, slide, c, label)
        made = [op for _, op in s.ops[n0:] if op.get('tag')]
        if made and c['data'].get('data-build') is not None:
            fx = c['data'].get('data-effect') or 'dissolve'
            s.add(where, dict(op='build', id=made[-1]['tag'], type='in', name={'appear': 'Appear', 'drop': 'Drop', 'linedraw': 'Line Draw', 'move-in': 'Move In'}.get(fx, 'Dissolve'),
                              duration=float(c['data'].get('data-dur') or 0.5)))
        if made and any(l for l in links_of(c)[1]):
            t, l = links_of(c); s.links.append(dict(slide=slide, did=None, oid=made[-1]['tag'], text=t, links=l))
        if made and c['data'].get('data-acts'):
            acts = [dict(k=a['k'], segs=a.get('segs'), n=a.get('n'), dur=a.get('dur')) for a in json.loads(c['data']['data-acts'])]
            s.acts.append(dict(slide=slide, did=None, oid=made[-1]['tag'], acts=acts))
        if made and c['data'].get('data-out') is not None:
            s.add(where, dict(op='build', id=made[-1]['tag'], type='out', name='Dissolve', duration=float(c['data'].get('data-out-dur') or 0.5)))

    def new_object1(s, where, slide, c, label):
        lines = nonempty(c['lines'])
        if c['tex'] is not None:
            st = lines[0][0][1]
            s.add(where, dict(op='newtext', slide=slide, tag=s.tag(), text='$%s$' % c['tex'], x=c['x'] - 4, y=c['y'] - 4, w=None,
                              runs=[dict(loc=0, len=len(c['tex']) + 2, props=s.props(st, None, 1, full=True))]))
            s.eq_slides.add(slide); s.lines.append('  %s: new equation %s' % (label, c['tex'][:50])); return
        txt, runs = '', []; ts = cur_tokens(c); q = 0
        for li, l in enumerate(lines):
            if li: txt += '\n'; q += 1
            for ch in l:
                piece = ('$%s$' % ch[2]) if ch[0] == '￼' else ch[0]
                if ch[0] == '￼': s.eq_slides.add(slide)
                runs.append((len(txt), len(piece), s.props(text_style(ts, q), None, 1, full=True))); txt += piece; q += 1
        al = {'center': 'center', 'right': 'right', 'end': 'right', 'justify': 'justified'}.get(c.get('align'), 'left')
        if c['tag'] == 'div' and 'r' in c['cls'].split() or c['tag'] == 'svg' and 'sh' in c['cls'].split():
            h, a = rgba(c['paint'].get('bg') or c['paint'].get('fill')); o = c['paint'].get('outline')
            sk = rgba(o[0])[0] if o else rgba(c['paint'].get('stroke'))[0]
            tag = s.tag(); pc = c['paint']; extra = []
            s.add(where, dict(op='newshape', slide=slide, tag=tag, x=c['x'], y=c['y'], w=c['w'], h=c['h'], fill=h, fillAlpha=a, stroke=sk,
                              strokeWidth=(o[1] if o else float(c['paint'].get('sw') or 1)), angle=c['angle'] or 0, text=txt or None, runs=s.runs(runs)))
            if pc.get('grad'): s.add(where, dict(op='fill', id=tag, fill=kfill(pc['grad'], c['w'], c['h']))); extra.append('gradient')
            elif c['tag'] == 'div' and pc.get('bgimg') and pc['bgimg'] != 'gradient': s.pfills.append(dict(slide=slide, id=tag, css=pc['bgimg'], label=label)); extra.append('picture fill')
            elif c['tag'] == 'svg' and (pc.get('fill') or '').startswith('url('): s.pfills.append(dict(slide=slide, id=tag, css=pc['fill'], html=c['html'], label=label)); extra.append('picture fill')
            if c['tag'] == 'svg' and not re.fullmatch(r'M[\d. ]+L[\d. ]+L[\d. ]+L[\d. ]+Z', (pc.get('d') or '').replace(',', ' ')):
                els = parse_d(pc.get('d'))                       # any other outline: drawn into the new shape through the file
                if els is None: s.notes.append('%s: its outline could not be read; made as a rectangle' % label)
                else:
                    P = [q for e in els for q in e[1:]]
                    x0, y0 = min(q[0] for q in P), min(q[1] for q in P); x1, y1 = max(q[0] for q in P), max(q[1] for q in P)
                    els = [[e[0]] + [[q[0] - x0, q[1] - y0] for q in e[1:]] for e in els]
                    s.paths.append(dict(slide=slide, did=None, oid=tag, els=els, label=label, nw=max(1, x1 - x0), nh=max(1, y1 - y0),
                                        geo=dict(x=c['x'] + x0, y=c['y'] + y0, width=max(1, x1 - x0), height=max(1, y1 - y0)))); extra.append('outline')
            s.lines.append('  %s: new shape%s' % (label, (' (' + ', '.join(extra) + ')') if extra else '')); return
        if c['tag'] == 'svg' and c['paint'].get('line'):
            l = c['paint']['line']; h, _ = rgba(c['paint'].get('stroke'))
            mk = 'marker' in c['html']
            s.add(where, dict(op='newline', slide=slide, tag=s.tag(), x1=c['x'] + l[0], y1=c['y'] + l[1], x2=c['x'] + l[2], y2=c['y'] + l[3], hex=h,
                              width=float(c['paint'].get('sw') or 1), pattern='mediumDash' if c['paint'].get('dash') else 'solid', head='filledArrow' if mk else None))
            s.lines.append('  %s: new line' % label); return
        if c['tag'] in ('img', 'video') or c['src']:
            s.pics.append(dict(kind='new', slide=slide, file=c['src'], x=c['x'], y=c['y'], w=c['w'], h=c['h'], label=label, build=c['data'].get('data-build')))
            s.lines.append('  %s: new picture %s' % (label, c['src'])); return
        if txt:
            s.add(where, dict(op='newtext', slide=slide, tag=s.tag(), text=txt, x=c['x'] - 4, y=c['y'] - 4, w=(c['w'] + 8) if c['w'] else None, align=al,
                              angle=(c['angle'] or 0) % 360, opacity=c['opacity'], runs=s.runs(runs)))
            s.lines.append('  %s: new text "%s"' % (label, txt[:60].replace('\n', ' / '))); return
        s.notes.append('%s: a new <%s class="%s"> is not something html2key knows how to make in Keynote' % (label, c['tag'], c['cls']))

    # ---- the whole talk
    def make(s):
        bsec = {x['k']: x for x in s.base if x['k']}
        cur_keys = [x['k'] for x in s.cur]
        order = []; seen = set(); prev = None
        for si, sec in enumerate(s.cur):
            k = sec['k']; label0 = 'slide %d' % (si + 1)
            if k in bsec and k not in seen:
                seen.add(k); sid = k; base = bsec[k]; idmap = lambda x: x
            elif k in bsec:                                          # a copy of a slide
                sid = s.tag(); base = bsec[k]; t = sid; idmap = lambda x, t=t: t + ':' + x
                s.add(sid, dict(op='dupslide', slide=k, after=prev, tag=sid)); s.lines.append('%s: a copy of an existing slide' % label0)
            else:                                                    # a new slide
                sid = s.tag(); base = None
                s.add(sid, dict(op='addslide', layout=s.layouts.get(sec['layout']), after=prev, tag=sid))
                s.lines.append('%s: new slide (layout %s)' % (label0, s.layouts.get(sec['layout']) or 'Blank'))
            order.append(sid); prev = sid
            if base is not None:
                if base['layout'] != sec['layout'] and s.layouts.get(sec['layout']):
                    s.add(sid, dict(op='layout', slide=sid, layout=s.layouts[sec['layout']])); s.lines.append('%s: layout %s' % (label0, s.layouts[sec['layout']]))
                if base['notes'] != sec['notes']: s.add(sid, dict(op='notes', slide=sid, text=sec['notes'])); s.lines.append('%s: presenter notes' % label0)
                if base['bg'] != sec['bg']:
                    bx = sec.get('bgx') or {}
                    h, a = rgba(bx.get('color'))
                    if bx.get('grad'): s.add(sid, dict(op='bg', slide=sid, fill=kfill(bx['grad'], 1920, 1080))); s.lines.append('%s: background gradient' % label0)
                    elif bx.get('img'): s.pfills.append(dict(slide=sid, id=None, css=sec['bg'], label=label0)); s.lines.append('%s: background picture' % label0)
                    elif h: s.add(sid, dict(op='bg', slide=sid, hex=h, alpha=a)); s.lines.append('%s: background %s' % (label0, h))
                    else: s.add(sid, dict(op='bg', slide=sid, layout=True)); s.lines.append('%s: background back to the layout\'s' % label0)
                bo = collections.OrderedDict(); co = collections.OrderedDict(); new = []
                for o in base['objs']:
                    if o['k']: bo.setdefault(o['k'], []).append(o)
                for o in sec['objs']:
                    if o['k'] in bo: co.setdefault(o['k'], []).append(o)
                    else: new.append(o)
                for k, els in bo.items():
                    lab = '%s, %s' % (label0, describe(els))
                    if k not in co: s.add(sid, dict(op='del', id=idmap(k))); s.lines.append('  %s: deleted' % lab); continue
                    s.object_change(sid, sid, k, els, co[k], lab, idmap)
                s.build_order(sid, base, sec, label0, sid == sec['k'], idmap)
            else:
                new = list(sec['objs'])
                if sec['notes']: s.add(sid, dict(op='notes', slide=sid, text=sec['notes']))
            for o in new:
                lab = '%s, %s' % (label0, describe([o]))
                ph = 'title' if o['tag'] == 'h1' else 'body' if o['cls'].split()[:1] == ['body'] else None
                if ph:                                               # a title or body goes in the slide's own title or body
                    txt, runs, full = '', [], []
                    ref = s.phst[ph].most_common(1)[0][0] if s.phst[ph] else None
                    ks_ = sorted(s.phk[ph]); scale = ks_[len(ks_) // 2] if ks_ else 1.0
                    ts = cur_tokens(o); q = 0
                    for li, l in enumerate(nonempty(o['lines'])):
                        if li: txt += '\n'; q += 1
                        for ch in l:
                            piece = ('$%s$' % ch[2]) if ch[0] == '￼' else ch[0]
                            if ch[0] == '￼': s.eq_slides.add(sid)
                            st = text_style(ts, q); q += 1
                            runs.append((len(txt), len(piece), s.props(st, ref, scale) if ref else s.props(st, None, scale, full=True))); full.append((len(txt), len(piece), s.props(st, None, 1, full=True))); txt += piece
                    pht = (s.phtype[ph].most_common(1)[0][0] if s.phtype[ph] else '') or ph          # which of Keynote's placeholders holds it in this deck
                    s.add(sid, dict(op='settext', id=sid + ':' + pht, slide=sid, text=txt, runs=s.runs(runs), fullRuns=s.runs(full), x=o['x'], y=o['y'], w=o['w']))
                    s.lines.append('  %s: %s "%s"' % (label0, ph, txt[:60].replace('\n', ' / ')))
                    continue
                s.new_object(sid, sid, o, lab)
            if s.cur[si]['enter'] != (base or {}).get('enter', '||'):
                e = s.cur[si]['enter'].split('|')
                if si > 0:
                    s.add(order[si - 1], dict(op='transition', slide=order[si - 1], effect={'magic-move': 'magic-move', 'dissolve': 'dissolve'}.get(e[0]),
                                              duration=float(e[1] or 1), delay=float(e[2] or 0), automatic=bool(e[2])))
                    s.lines.append('slide %d: transition into it' % (si + 1))
        for k in bsec:
            if k not in cur_keys: s.add(k, dict(op='delslide', slide=k)); s.lines.append('slide "%s": deleted' % title_of(bsec[k]))
        old = [x['k'] for x in s.base if x['k'] in seen]
        if [o for o in order if o in seen] != old or any(not (o in seen) for o in order):
            s.add('order', dict(op='order', slides=order)); s.lines.append('slide order')
        return s


def opcodes(B, C):
    """difflib's opcodes, with changes that are only a character or two apart joined into one"""
    out = []
    for op in difflib.SequenceMatcher(None, B, C, autojunk=False).get_opcodes():
        if op[0] != 'equal' and out and out[-1][0] != 'equal':
            p = out.pop(); out.append(('replace', p[1], op[2], p[3], op[4]))
        elif op[0] != 'equal' and len(out) >= 2 and out[-1][0] == 'equal' and out[-1][2] - out[-1][1] < 3 and out[-2][0] != 'equal':
            out.pop(); p = out.pop(); out.append(('replace', p[1], op[2], p[3], op[4]))
        else: out.append(op)
    return out


def text_style(ts, j):
    """the style of token j, or for an equation (or a line break) the style of the nearest text"""
    t = ts[j]
    if t['st'] and not t['t'].startswith('￼'): return t['st']
    for d in range(1, len(ts)):
        for q in (j - d, j + d):
            if 0 <= q < len(ts) and ts[q]['st'] and not ts[q]['t'].startswith('￼') and ts[q]['t'] != '\n': return ts[q]['st']
    return t['st']


def describe(els):
    e = els[0]; L = nonempty(e['lines']) if e['lines'] else []
    for x in els:
        if nonempty(x['lines']): L = nonempty(x['lines']); break
    t = ''.join(c[0] for c in L[0])[:40] if L else ''
    kind = {'h1': 'title', 'img': 'picture', 'video': 'movie'}.get(e['tag'], 'line' if 'ln' in e['cls'] else 'shape' if e['tag'] == 'svg' or e['cls'].startswith('r') else 'text')
    return '%s "%s"' % (kind, t) if t else kind


def title_of(sec):
    for o in sec['objs']:
        if o['tag'] == 'h1' and o['lines']: return ''.join(c[0] for c in nonempty(o['lines'])[0])[:50] if nonempty(o['lines']) else ''
    return '(untitled)'


# ---------------------------------------------------------------- Keynote
def km_js(name, js, timeout=900):
    # a big deck can keep Keynote busy for minutes (laying it out again after it is reopened): wait as long as that takes
    env = dict(os.environ, KM_TIMEOUT=str(timeout))
    try: r = subprocess.run([KM, 'js', '--raw', '-d', name], input=js, capture_output=True, text=True, timeout=timeout + 60, env=env)
    except subprocess.TimeoutExpired: return None
    if r.returncode:
        if 'timed out' in (r.stdout + r.stderr): return None
        die('Keynote: ' + (r.stdout[-1500:] + r.stderr[-1500:]))
    return json.loads(r.stdout)


def osa(script, *args):
    return subprocess.run(['osascript', '-e', script] + list(args), capture_output=True, text=True, timeout=600)


def open_deck(deck):
    """The name Keynote shows for deck, opening it in the background if it is not open."""
    q = osa('on run argv\ntell application id "com.apple.Keynote"\nrepeat with d in documents\ntry\nif POSIX path of ((file of d) as alias) is item 1 of argv then return (name of d) & "|" & (modified of d)\nend try\nend repeat\nend tell\nreturn ""\nend run', deck).stdout.strip()
    if q:
        name, mod = q.rsplit('|', 1)
        if mod == 'true': die('"%s" is open in Keynote with unsaved changes: save it first' % name)
        return name, False
    subprocess.run(['open', '-g', '-a', 'Keynote Creator Studio', deck], check=True)
    base = os.path.basename(deck)
    for _ in range(60):
        if base in subprocess.run([KM, 'windows'], capture_output=True, text=True).stdout: return base, True
        time.sleep(2)
    die('Keynote did not open ' + deck)


def apply(name, plan):
    js = open(os.path.join(LIB, 'apply.js'), encoding='utf-8').read()
    km_js(name, 'await 0; globalThis.__made = {}; return 1;')
    groups = collections.OrderedDict()
    for where, op in plan.ops:
        g = 'z' if op['op'] in ('delslide', 'order') else where
        groups.setdefault(g, []).append(op)
    if 'z' in groups: groups.move_to_end('z')
    failed = []
    todo = [ops for ops in groups.values()]
    while todo:
        ops = todo.pop(0)
        for i in range(0, len(ops), 30):
            part = ops[i:i + 30]
            r = km_js(name, 'globalThis.__ops = %s;\n' % json.dumps(part) + js)
            if r is None:
                # Keynote may still have done some of it: wait until it answers, and leave out what it made already
                for _ in range(60):
                    done = km_js(name, 'await 0; return Object.keys(globalThis.__made || {});', 120)
                    if done is not None: break
                    time.sleep(10)
                part = [op for op in part if not (op.get('tag') and op['tag'] in (done or []))]
                if not part: continue
                if len(part) == 1:
                    r = km_js(name, 'globalThis.__ops = %s;\n' % json.dumps(part) + js)
                    if r is None: failed.append((part[0], 'Keynote took too long')); continue
                    for x in r:
                        if not x['ok']: failed.append((part[x['i']], x['err']))
                    continue
                todo.insert(0, part[len(part) // 2:]); todo.insert(0, part[:len(part) // 2]); continue
            for x in r:
                if not x['ok']: failed.append((part[x['i']], x['err']))
                elif part[x['i']]['op'] == 'splitparas' and x.get('ret'): failed.append((part[x['i']], 'split into one text per paragraph, but ' + x['ret']))
    return failed


def pictures(name, pics, src):
    """new pictures, and pictures that show another file now. Keynote's interface cannot insert pictures, so AppleScript
    does; a picture that shows another file is a new picture put in the old one's place (setting an image's file name
    through AppleScript hangs Keynote 16): same place, size, depth, turn, opacity and builds."""
    failed = []
    where = km_js(name, '''await 0; const m = globalThis.__made || {}; const P = %s; const all = await slides.getSlides(); const out = [];
      for (const p of P) { const s = all.find(x => x.id.objectUUID === (m[p.slide] || p.slide)); if (!s) { out.push(null); continue; }
        let g = null;
        if (p.id) { const os = await slides.getSlideObjects(s.id), o = os.find(o => o.id.objectUUID === (m[p.id] || p.id));
          if (o) { const b = o[o.canvasObjectType] || {}, q = b.geometry || {}; g = [q.position.x, q.position.y, q.size.width, q.size.height, q.angle || 0, b.opacity ?? 1]; } }
        out.push([s.number, s.id.objectUUID, g]); }
      return out;''' % json.dumps([dict(slide=p['slide'], id=p.get('id')) for p in pics])) or []
    for p, w in zip(pics, where):
        f = os.path.join(src, p['file'])
        if not w or not os.path.exists(f): failed.append((dict(op='picture', id=p['label']), 'could not find its slide or its file')); continue
        if p['kind'] == 'replace':
            if not w[2]: failed.append((dict(op='picture', id=p['label']), 'it is in a group: replace it in Keynote')); continue
            x, y, wd, ht = w[2][:4]
        else: x, y, wd, ht = p['x'], p['y'], p['w'], p['h']
        r = osa('on run argv\nwith timeout of 60 seconds\ntell application id "com.apple.Keynote" to tell slide (item 2 of argv as integer) of document (item 1 of argv) to make new image with properties {file:POSIX file (item 3 of argv), position:{item 4 of argv as real, item 5 of argv as real}, width:(item 6 of argv as real), height:(item 7 of argv as real)}\nend timeout\nend run',
                name, str(w[0]), f, str(x), str(y), str(wd), str(ht))
        if r.returncode: failed.append((dict(op='picture', id=p['label']), r.stderr.strip()[-300:])); continue
        if p['kind'] != 'replace' and not p.get('build'): continue
        res = km_js(name, '''await 0; const P = %s; const m = globalThis.__made || {}; if (P.old) P.old = m[P.old] || P.old; const s = (await slides.getSlides()).find(x => x.id.objectUUID === P.slide);
          const os = await slides.getSlideObjects(s.id), nw = os[os.length - 1];
          if (P.old) {
            const oi = os.findIndex(o => o.id.objectUUID === P.old), old = os[oi];
            for (let i = os.length - 1; i > oi + 1; i--) await objectZOrder.setObjectZOrder([nw.id], 'sendBackward');
            if (P.angle) await objectRotation.setObjectRotation([nw.id], P.angle);
            if (P.opacity < 1) await objectOpacity.setObjectOpacity([nw.id], P.opacity);
            for (const ty of ['in', 'out']) { try { const b = await animations.getObjectBuild(old.id, ty);
              if (b && b.effectIdentifier && b.effectIdentifier !== 'none') { await animations.setObjectBuild(nw.id, ty, b.effectIdentifier);
                if (b.duration != null) await animations.setObjectBuildAttributes(nw.id, ty, b.duration); } } catch (e) {} }
            await objectDeletion.deleteObjects([old.id]);
          } else if (P.build) {
            const list = await animations.getObjectBuildsList(nw.id, 'in'), e = list.find(b => b.displayName === 'Dissolve');
            if (e) await animations.setObjectBuild(nw.id, 'in', e.effectIdentifier);
          }
          return nw.id.objectUUID;''' % json.dumps(dict(slide=w[1], old=p.get('id') and w[2] and (p['id']), angle=(w[2] or [0] * 6)[4], opacity=(w[2] or [1] * 6)[5], build=p.get('build'))))
        if res is None: failed.append((dict(op='picture', id=p['label']), 'Keynote took too long to put it in place'))
    return failed


def file_stage(name, plan, work):
    """what only the saved file can take (links, actions, picture fills, outlines, chart data, build order): one round trip"""
    nums = km_js(name, 'await 0; const s = await slides.getSlides(); return [s.map(x => [x.id.objectUUID, x.number]), globalThis.__made || {}];')
    num, made = dict((nums or [[], {}])[0]), (nums or [[], {}])[1]
    n_of = lambda sid: num.get(made.get(sid, sid))
    jobs = {}; out = []
    for key, items in (('acts', plan.acts), ('links', plan.links), ('paths', plan.paths), ('pfills', plan.pfills), ('images', plan.images), ('charts', plan.charts), ('orders', plan.orders)):
        for x in items:
            n = n_of(x['slide'])
            if n is None: out.append((dict(op=key, id=x.get('label') or x['slide']), 'could not find its slide')); continue
            y = dict(x); y['n'] = n; y.pop('slide')
            if y.get('oid'): y['uuid'] = made.get(y.pop('oid'), None) or x['oid']            # Keynote's id of the object (new, or on a copied slide)
            for st in y.get('stages') or []:
                if st.get('oid'): st['uuid'] = made.get(st.pop('oid'), None) or st.get('uuid')
            if y.get('src'): y['srcn'] = n_of(y.pop('src'))                  # a copied slide: its objects are found through the original's
            jobs.setdefault(key, []).append(y)
    if not jobs: return out
    f = os.path.join(work, 'h2k-file.mjs')
    open(f, 'w').write('globalThis.__H2K = %s;\nexport { default } from %s;\n' % (json.dumps(jobs), json.dumps('file://' + os.path.join(LIB, 'filestage.mjs'))))
    r = subprocess.run([os.path.join(os.path.dirname(KEQ), 'kn-roundtrip.sh'), f, name], capture_output=True, text=True, timeout=1800)
    if r.returncode: out.append((dict(op='file round trip'), (r.stdout + r.stderr)[-600:]))
    out += [(dict(op='in the file'), l[7:]) for l in r.stdout.splitlines() if l.startswith('FAILED ')]
    return out


def main():
    ap = argparse.ArgumentParser(prog='html2key', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('talk'); ap.add_argument('--deck'); ap.add_argument('--dry-run', action='store_true'); ap.add_argument('--no-reconvert', action='store_true')
    a = ap.parse_args()
    talk = os.path.abspath(a.talk)
    work = tempfile.mkdtemp(prefix='html2key-'); src = os.path.join(work, 'src')
    unpack(talk, src)
    bdir = os.path.join(src, 'base')
    if not os.path.exists(os.path.join(bdir, 'keynote.json')):
        die('this talk was made before html2key existed, so it does not know which Keynote object is which. Make it again with key2html first (its hand edits would be lost: carry them over by hand, then edit).')
    meta = json.load(open(os.path.join(bdir, 'meta.json')))
    deck = os.path.abspath(a.deck) if a.deck else os.path.join(os.path.dirname(talk), meta['deck'])
    if not os.path.exists(deck): die('cannot find the deck %s (say which with --deck)' % deck)
    say('reading the talk as it was made and as it is now')
    base, cur = __import__('talkread').extract(src, [os.path.join(bdir, 'slides.html'), os.path.join(src, 'slides.html')])
    plan = Plan(json.load(open(os.path.join(bdir, 'keynote.json'))), base, cur).make()
    for p in list(plan.pfills):                               # picture fills: the file each points at
        f, t = asset_of(p.pop('css', '') + ' ' + p.pop('html', ''), src)
        m = plan.kmap.get(p.get('id')) or {}
        if not f: plan.notes.append('%s: its new picture fill could not be found in the talk' % p['label']); plan.pfills.remove(p); continue
        p.update(file=f, technique=t, did=str(m['did']) if p.get('id') in plan.kmap and m.get('did') is not None else None, oid=p.get('id'), bg=not p.get('id')); p.pop('id', None)
    for p in list(plan.images):                               # pictures in groups: a file Keynote can read, and its natural size
        f, _ = asset_of('data-src="%s"' % p['file'], src)
        if not f: plan.notes.append('%s: its new picture could not be found in the talk' % p['label']); plan.images.remove(p); continue
        from PIL import Image as PImage
        try: w_, h_ = PImage.open(f).size
        except Exception: plan.notes.append('%s: its new picture is not one Keynote can take in a group (use PNG or JPEG)' % p['label']); plan.images.remove(p); continue
        p.update(file=f, w=w_, h=h_)
    if not plan.ops and not plan.notes:
        print('The talk has not changed since it was made from the deck: nothing to carry over.'); return
    print('\nChanges to carry over:\n' + ('\n'.join(plan.lines) or '  (none)'))
    if plan.notes: print('\nNot carried over:\n' + '\n'.join('  ' + n for n in dict.fromkeys(plan.notes)))
    if a.dry_run: json.dump([op for _, op in plan.ops], open(os.path.join(work, 'ops.json'), 'w'), indent=1); print('\n(dry run; the changes are listed in %s)' % os.path.join(work, 'ops.json')); return
    if hashlib.sha256(open(deck, 'rb').read()).hexdigest() != meta.get('sha256'):
        say('note: the deck has changed since the talk was made from it; the talk\'s changes go on top (text changed in both places is left alone)')
    os.makedirs(BACKUPS, exist_ok=True)
    bk = os.path.join(BACKUPS, '%s %s.key' % (os.path.splitext(os.path.basename(deck))[0], time.strftime('%Y-%m-%d %H%M%S')))
    shutil.copyfile(deck, bk); say('backed up the deck to ' + bk)
    name, opened = open_deck(deck)
    say('changing the deck in Keynote (%d changes)' % len(plan.ops))
    failed = apply(name, plan)
    save = lambda: osa('on run argv\nwith timeout of 300 seconds\ntell application id "com.apple.Keynote" to save (first document whose name is item 1 of argv)\nend timeout\nend run', name)
    r = save()
    if r.returncode: die('Keynote did not save the deck: ' + r.stderr)
    if plan.orders or plan.links or plan.acts or plan.paths or plan.pfills or plan.charts or plan.images:
        say('links, actions, outlines, picture fills, charts and build order (file round trip)')
        failed += file_stage(name, plan, work)
    if plan.eq_slides:
        say('turning $...$ into equations')
        nums = km_js(name, 'const s = await slides.getSlides(); const want = %s; const m = globalThis.__made || {}; return s.filter(x => want.includes(x.id.objectUUID) || Object.entries(m).some(([k, v]) => v === x.id.objectUUID && want.includes(k))).map(x => x.number);' % json.dumps(sorted(plan.eq_slides)))
        for attempt in range(3):                              # Keynote is sometimes too slow to answer: try again while $...$ is left
            r = subprocess.run([KEQ, '--slides', ','.join(str(n) for n in nums or []), name], capture_output=True, text=True, timeout=1800)
            left = subprocess.run([KEQ, '--dry-run', '--slides', ','.join(str(n) for n in nums or []), name], capture_output=True, text=True, timeout=600).stdout
            if 'WOULD CONVERT' not in left: break
        else: failed.append((dict(op='equations'), 'Keynote did not turn every $...$ into an equation: ' + (r.stdout + r.stderr)[-300:]))
    if plan.pics:                                             # last: if Keynote balks at a picture, everything else is already saved
        say('pictures')
        failed += pictures(name, plan.pics, src)
        r = save()
        if r.returncode: failed.append((dict(op='save after pictures'), r.stderr.strip()[-200:]))
    if opened: osa('on run argv\ntell application id "com.apple.Keynote" to close (first document whose name is item 1 of argv) saving yes\nend run', name)
    print()
    if failed:
        print('These changes did not go through:')
        for op, err in failed: print('  %s %s: %s' % (op['op'], op.get('id') or op.get('slide') or '', err))
    print('deck:   %s (saved; backup in %s)' % (deck, bk))
    if a.no_reconvert or failed or plan.notes:
        print('talk:   left as it is' + ('' if a.no_reconvert else ' (some changes were not carried over: make it again with key2html once you have done those in Keynote)'))
        return
    say('making the talk again from the deck')
    r = subprocess.run([PY, os.path.join(ROOT, 'key2html.py'), deck, '-o', talk, '--force'], text=True)
    if r.returncode: die('key2html did not finish; the deck has the changes, the talk is as you left it')
    shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    main()
