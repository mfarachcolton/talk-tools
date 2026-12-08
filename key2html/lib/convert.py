#!/usr/bin/env python3
"""Keynote deck -> slides.html + theme.css for the single-file HTML talk.   usage: convert.py SRC_DIR   (run in the work folder)

Reads   dump.json (dump.js, through Keynote's own interface), kx.json (kx.mjs, from the saved file), assets.json (assets.py),
        corr.json (per-line corrections measured by compare.py), fallback.json (pictures of objects that could not be converted)
Writes  SRC_DIR/slides.html, SRC_DIR/theme.css, SRC_DIR/fonts/, emoji pictures; check.json, state.json (for compare.py);
        need.json (objects that need a picture from Keynote); warnings.json

Keynote says where every line of text sits (its line rectangle and the rectangle of its glyphs), so lines are placed where
Keynote placed them instead of re-deriving Keynote's layout rules. Anything not understood becomes a picture, and is reported.
"""
import model, fonts, json, html, math, collections, os, sys, statistics, re, glob

OUT = sys.argv[1]
LIB = os.path.dirname(os.path.abspath(__file__))
S, LAYOUTS, DOC = model.load()


def jload(p, d):
    return json.load(open(p)) if os.path.exists(p) else d


ASSETS = jload('assets.json', {}); CORR = jload('corr.json', {}); FALLBACK = jload('fallback.json', {})
LISTS = jload('kx-lists.json', {})                    # list styles: what marks a paragraph at each level
CHARTS = jload('kx-charts.json', {})          # chart type and data, read from the saved file
TABLES = jload('kx-tables.json', {}); BADTABLES = set(jload('tables-bad.json', []))      # tables read from the saved file; those that did not match Keynote's picture
TABLE_OUT = []; CELLCSS = {}
F = fonts.Fonts()
FACE = {}                 # face id -> face
warn = []; NEED = {}; EMOJI = {}; CHARS = set()


def W(msg):
    if msg not in warn: warn.append(msg)


# ---------------------------------------------------------------- small helpers
def lin(c): return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
def gam(c): return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def hexcol(r, g, b, space='srgb'):
    if space == 'p3':
        R, G, B = lin(r), lin(g), lin(b)
        r = gam(max(0, 1.2249401 * R - 0.2249404 * G)); g = gam(max(0, -0.0420569 * R + 1.0420571 * G)); b = gam(max(0, -0.0196376 * R - 0.0786361 * G + 1.0982735 * B))
    f = lambda v: max(0, min(255, round(v * 255)))
    return '#%02X%02X%02X' % (f(r), f(g), f(b))


def snap_col(c):
    if not c: return None, 1
    r = c.get('rgba') or (c.get('color') or {}).get('rgba')
    if not r: return None, 1
    return hexcol(r['red'], r['green'], r['blue'], r.get('colorSpace', 'srgb')), r.get('alpha', 1)


def css_col(col, alpha=1):
    return col if alpha >= 0.999 else 'rgba(%d,%d,%d,%s)' % (int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16), num(alpha))


def px(v):
    v = round(v, 1)
    return ('%d' % v if v == int(v) else '%.1f' % v) + 'px'


def num(v, nd=2):
    s = ('%.' + str(nd) + 'f') % v
    return s.rstrip('0').rstrip('.') if '.' in s else s


def esc(t): return html.escape(t, quote=False)


def style(**kw):
    # a style goes into a double-quoted attribute: quotes inside it are single
    return ';'.join(k.replace('_', '-') + ':' + (px(v) if isinstance(v, (int, float)) else str(v).replace('"', "'")) for k, v in kw.items() if v is not None)


def attr(cls=None, st=None, extra=''):
    return (f' class="{cls}"' if cls else '') + (f' style="{st}"' if st else '') + extra


# ---------------------------------------------------------------- text lines
def fmt_at(st, i):
    for r in st['runs']:
        if r['start'] <= i < r['end']: return r['f']
    return st['runs'][-1]['f'] if st['runs'] else {}


def stylekey(f, scale=1.0):
    fc = F.face(f.get('fontName'), f.get('bold'), f.get('italic'))
    fid = '%s|%s|%s' % (fc['css'], fc.get('cssweight', 400), 'i' if fc['italic'] else 'n')
    FACE[fid] = fc
    c = f.get('color') or {}
    return (fid, round((f.get('fontSize') or 12) * scale, 1), bool(fc['italic']),
            hexcol(c.get('r', 0), c.get('g', 0), c.get('b', 0), c.get('space', 'srgb')), round(f.get('baselineShift') or 0, 1))


def special(ch): return ord(ch) >= 0x1F000 or ch == '▼'


def build_lines(o, key, scale=1.0):
    st = o.get('st'); L = o.get('layout')
    if not st or not L or not st.get('runs'): return []
    txt = o['text']; eqs = {q['index']: q for q in (st.get('eqs') or [])}
    out = []
    U = [0]                                               # U[i]: where character i starts, in Keynote's UTF-16 units
    for ch in txt: U.append(U[-1] + (2 if ord(ch) > 0xFFFF else 1))
    CP = {u: i for i, u in enumerate(U)}
    cp = lambda u: CP.get(u, CP.get(u + 1, CP.get(u - 1, min(len(txt), u))))
    for li, l in enumerate(L['lines']):
        a, n = l['r']
        a0, e0 = cp(a), cp(a + n)                          # the same, in characters
        seg = txt[a0:e0].rstrip('\n \r')
        if not seg.strip(' '): continue
        pieces = []                                       # [style, kind, payload, link]
        for j in range(a0, a0 + len(seg)):
            ch = txt[j]; i = U[j]; f = fmt_at(st, i); sk = stylekey(f, scale)
            url = next((k['url'] for k in st.get('links') or [] if k['start'] <= i < k['end']), None)
            if ch == '￼':
                q = eqs.get(i)
                if q:
                    c = f.get('color') or {}
                    pieces.append([sk, 'eq', dict(q, textcol=(c.get('r', 0), c.get('g', 0), c.get('b', 0)), ratio=(q.get('size') or 0) / (f.get('fontSize') or 1)), url])
            elif special(ch): pieces.append([sk, 'emoji', ch, url])
            elif pieces and pieces[-1][1] == 'text' and pieces[-1][0] == sk and pieces[-1][3] == url: pieces[-1][2] += ch
            else: pieces.append([sk, 'text', ch, url])
        if not pieces: continue
        weight = collections.Counter()
        for sk, kind, pl, _ in pieces: weight[sk] += len(pl) if kind == 'text' else 1
        base = weight.most_common(1)[0][0]; fc = FACE[base[0]]
        pi = next((k for k, p in enumerate(st['paras']) if p['start'] <= a <= p['end']), None)
        para = st['paras'][pi] if pi is not None else None
        plain = ''.join(pl for sk, kind, pl, _ in pieces if kind == 'text')
        CHARS.update(plain)
        pure = all(kind == 'text' for sk, kind, pl, _ in pieces) and len(set((sk[0], sk[1]) for sk, k, p, _ in pieces)) == 1 \
            and fc.get('path') is not None and all(ord(c) < 0x2000 or c in '’“”–—' for c in plain) and plain.strip() != ''
        gl, gt, gw, gh = l['g']; lx, ly, lw, lhh = l['l']
        rec = dict(key=f'{key}:{li}', li=li, r=[a, U[a0 + len(seg)] - a], pieces=pieces, base=base, size=base[1], fid=base[0], color=base[3], shift=base[4], g=l['g'], l=l['l'], pure=pure,
                   first=bool(para and para['start'] == a), para=pi, level=((o.get('indent') or [None] * (pi + 1))[pi] or {}).get('minLevel', 1) if pi is not None and pi < len(o.get('indent') or []) else 1, list=para and para.get('listStyleId'), plain=plain, centre=(gl + gw / 2) - (lx + lw / 2), trail=len(txt[a0:e0].rstrip('\n\r\u2028\u2029')) - len(txt[a0:e0].rstrip('\n\r\u2028\u2029 \t')))
        if pure:
            w = F.width(fc, plain, base[1]); ink = F.ink(fc, plain, base[1])
            rec['tw0'] = F.width(fc, plain.rstrip(' \t'), base[1]) if plain != plain.rstrip(' \t') else w   # without the spaces it ends in
            # Keynote's glyph box takes in the spaces before a line break, not those where it wrapped the line
            soft = txt[a0:e0].endswith((' ', '\t'))
            rec['tw'] = w; rec['tx'] = gl + gw - (rec['tw0'] if soft else w) - lx                # where the text starts, from the left of the line
            rec['Bpure'] = gt + gh - ink[1] - 1.9                      # the glyph rectangle is the ink, 1.9 px larger at the bottom
        out.append(rec)
    return out


def face_css(fid, base_fid, block=False):
    """Class names and style properties that turn base_fid's type into fid's."""
    cls = []; st = {}
    if fid == base_fid: return cls, st
    a = FACE[fid]; b = FACE.get(base_fid) or DEFAULT
    if a['css'] == 'Lemma Hand' and a.get('cssweight') == 700: cls.append('aside')
    else:
        if a['css'] != b['css']: st['font_family'] = "'%s'" % a['css']
        if a.get('cssweight') != b.get('cssweight'): st['font_weight'] = str(a.get('cssweight', 400))
        if a['italic'] != b['italic']: st['font_style'] = 'italic' if a['italic'] else 'normal'
        if block and abs(a['lh'] - b['lh']) > 0.004: st['line_height'] = num(a['lh'], 3)
    return cls, {k: v for k, v in st.items() if v is not None}


def text_css(r, base_fid):
    """Classes and style for a whole line or box set in r's base type; the colour follows the class (asides are blue)."""
    cls, st = face_css(r['fid'], base_fid, block=True)
    dflt = '#008AC7' if 'aside' in cls else '#000000'
    if r['color'] != dflt: st['color'] = r['color']
    return cls, st


def line_html(rec):
    base = rec['base']; out = []; i = 0; P = [list(p) for p in rec['pieces']]
    EQC = (CORR.get(rec.get('key')) or {}).get('eq') or {}; qn = 0          # per equation: the room before and after it (measured against Keynote)
    while P and P[-1][1] == 'text' and P[-1][2].endswith(' '):         # a line's trailing spaces: Keynote ignores them when it centres or right-aligns
        P[-1][2] = P[-1][2].rstrip(' ')
        if not P[-1][2]: P.pop()
    while i < len(P):
        sk = P[i][0]; url = P[i][3]; j = i; inner = ''
        while j < len(P) and P[j][0] == sk and P[j][3] == url:
            kind, pl = P[j][1], P[j][2]
            if kind == 'text': inner += esc(pl)
            elif kind == 'emoji' and pl == '▼': inner += '<span class="tri"></span>'
            elif kind == 'emoji':
                EMOJI[pl] = 'assets/emoji-%x.png' % ord(pl)
                inner += f'<img class="emoji" data-src="{EMOJI[pl]}" alt="{pl}">'
            else:
                qc = pl.get('color')
                same = (not qc) or max(abs(a - b) for a, b in zip(qc, pl['textcol'])) < 0.02
                es = [] if same else [f'color:{hexcol(*qc)}']
                ml, mr, sc = (EQC.get(str(qn), [0, 0]) + [1])[:3]; qn += 1
                fr = (pl.get('ratio') or 1) * sc
                if abs(fr - 1) > 0.02: es.append(f'font-size:{num(1.23 * fr, 3)}em')
                if abs(ml) >= 0.25: es.append(f'margin-left:{num(round(ml * 2) / 2)}px')
                if abs(mr) >= 0.25: es.append(f'margin-right:{num(round(mr * 2) / 2)}px')
                inner += '<span class="tex"%s>%s</span>' % (f' style="{";".join(es)}"' if es else '', esc(pl['tex']))
            j += 1
        if sk != base:
            cls, st = face_css(sk[0], base[0])
            if (sk[3] != '#008AC7') if 'aside' in cls else (sk[3] != base[3]): st['color'] = sk[3]
            if sk[1] != base[1]: st['font_size'] = sk[1]
            if sk[4] != base[4]: st['position'] = 'relative'; st['top'] = base[4] - sk[4]
            inner = f'<span{attr(" ".join(cls), style(**st))}>{inner}</span>'
        if url: inner = f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{inner}</a>'      # a hyperlink: opens in a new tab
        out.append(inner); i = j
    if not rec['plain'].strip() and not any(p[1] == 'emoji' for p in P): out.insert(0, '&#8203;')    # or the browser gives the line no height
    return ''.join(out)


# ---------------------------------------------------------------- which objects become pictures
def flat(objs, gid=None, top=None):
    for i, o in enumerate(objs):
        own = (o.get('ad') or {}).get('id'); t = i if top is None else top
        if o['kind'] == 'group': yield from flat(o.get('children', []), gid or own, t)
        else:
            o['gid'] = gid; o['top'] = t; yield o


def path_of(o): return ((o['b'].get('path') or {}).get('bezier') or {}).get('path', '')
def cmds(p): return ''.join(c for c in p if c in 'MLCQZ')


def is_rect(o):
    p = path_of(o)
    return (not p) or cmds(p).rstrip('M') in ('MLLLZ', 'MLLLLZ', 'MLLL')


def radius_of(o):
    p = path_of(o)
    if cmds(p).count('C') in (4, 8) and cmds(p).count('L') in (4, 3):
        try: return float(p.split()[1])
        except Exception: return 0
    return 0


def conn_trace(o):
    """A connection line as Keynote draws it: (start, control, end) of a quadratic curve, or None.

    Keynote gives the ends at the middle of the objects it joins and, for a curved line, the point the curve passes through
    halfway; it draws only the part outside those objects, and its frame is the bounds of that part. The part is found as
    the stretch [t0, t1] of the whole curve whose bounds are that frame (to within 1 px)."""
    b = o['b']
    try:
        P0 = (b['tail']['endPoint']['x'], b['tail']['endPoint']['y']); P2 = (b['head']['endPoint']['x'], b['head']['endPoint']['y'])
    except (KeyError, TypeError): return None
    lt = b.get('lineType') or {}
    M = (lt['curved']['x'], lt['curved']['y']) if lt.get('kind') == 'curved' else ((P0[0] + P2[0]) / 2, (P0[1] + P2[1]) / 2)
    C = (2 * M[0] - (P0[0] + P2[0]) / 2, 2 * M[1] - (P0[1] + P2[1]) / 2)
    box = (o['x'], o['y'], o['x'] + o['w'], o['y'] + o['h'])
    Q = lambda t, i: (1 - t) ** 2 * P0[i] + 2 * t * (1 - t) * C[i] + t * t * P2[i]

    def err(t0, t1):
        e = 0
        for i in (0, 1):
            vs = [Q(t0, i), Q(t1, i)]
            den = P0[i] - 2 * C[i] + P2[i]
            if abs(den) > 1e-9:
                ts = (P0[i] - C[i]) / den
                if t0 < ts < t1: vs.append(Q(ts, i))
            e = max(e, abs(min(vs) - box[i]), abs(max(vs) - box[i + 2]))
        return e
    n = 40; best = min((err(i / n, j / n), i / n, j / n) for i in range(n) for j in range(i + 1, n + 1))
    step = 1 / n
    while step > 1e-5:
        e, a, c = best
        for da in (-step, 0, step):
            for dc in (-step, 0, step):
                a2, c2 = min(max(a + da, 0), 1), min(max(c + dc, 0), 1)
                if a2 < c2: best = min(best, (err(a2, c2), a2, c2))
        if best[1:] == (a, c): step /= 2
    e, t0, t1 = best
    if e > 1.0: return None
    d = lambda t, i: 2 * (1 - t) * (C[i] - P0[i]) + 2 * t * (P2[i] - C[i])
    A = (Q(t0, 0), Q(t0, 1)); B = (Q(t1, 0), Q(t1, 1)); h = (t1 - t0) / 2
    return A, (A[0] + h * d(t0, 0), A[1] + h * d(t0, 1)), B


def image_fill_css(fill):
    """CSS background for a picture fill, or None if its picture could not be read."""
    im = fill.get('image') or {}; r = ((im.get('resource') or {}).get('indirect') or {})
    a = ASSETS.get(r.get('identifier') or r.get('filename'))
    if not a: return None
    t = im.get('technique', 'stretch'); sc = (im.get('scalePercent') or 100) / 100
    size = {'stretch': '100% 100%', 'scaleToFill': 'cover', 'scaleToFit': 'contain'}.get(t)
    if not size and a.get('w'): size = f"{px(a['w'] * sc)} {px(a['h'] * sc)}"
    css = f"url(@ASSET:{a['file']}@) center / {size or 'auto'} {'repeat' if t == 'tile' else 'no-repeat'}"
    tint = im.get('tintColor')
    if tint:
        c, al = snap_col(tint); css = f'linear-gradient({css_col(c or "#000000", al)}, {css_col(c or "#000000", al)}), ' + css
    return css


def why_picture(o):
    """A reason this object cannot be converted and must be a picture from Keynote, or None."""
    b = o['b']; t = o['type']
    if 'x' not in o: return None
    if o['uuid'] in BADTABLES and o['kind'] != 'table': return f"{o['kind']} (converted, it did not look like Keynote's)"
    o['risky'] = False                                  # converted by a rule that is checked against Keynote's picture afterwards
    if t == 'connectionLine':
        if (b.get('lineType') or {}).get('kind') not in ('straight', 'curved'): return 'cornered connection line'
        if (b.get('stroke') or {}).get('kind') != 'line': return 'connection line without a plain stroke'
        o['conn'] = conn_trace(o)
        if not o['conn']: return 'connection line that could not be traced'
        o['risky'] = True; return None
    if o['kind'] == 'table':
        return table_problem(o)
    if t == 'chart' or o['kind'] == 'chart': return o['kind']
    if t not in ('shape', 'textbox', 'image', 'movie', 'genericCanvasObject'): return f'{o["kind"]} object'
    if t == 'image' and o['kind'] == 'equation':
        if not (o.get('ad') or {}).get('tex'): return 'equation object whose LaTeX could not be read'
        if o.get('angle'): o['risky'] = True
        return None
    if t in ('image', 'movie') and o['kind'] not in ('image', 'movie'): return f'{o["kind"]} object'
    fill = b.get('fill')
    if fill and fill.get('kind') not in ('color', 'gradient', 'image'): return f'{fill.get("kind")} fill'
    if fill and fill.get('kind') == 'image' and not image_fill_css(fill): return 'picture fill whose picture could not be read'
    if fill and fill.get('kind') in ('gradient', 'image'): o['risky'] = True
    if t == 'image':
        m = b.get('mask')
        if m and m.get('geometry'):
            mg = m['geometry']
            mp = ((m.get('path') or {}).get('bezier') or {}).get('path', '')
            if mp and cmds(mp).rstrip('M') not in ('MLLLZ', 'MLLLLZ', 'MLLL'): return 'picture with a shaped mask'
            if max(abs(mg['position']['x'] - o['x']), abs(mg['position']['y'] - o['y']), abs(mg['size']['width'] - o['w']), abs(mg['size']['height'] - o['h'])) > 0.5:
                if o.get('angle') or mg.get('angle'): return 'cropped and turned picture'
                o['risky'] = True                           # a cropped picture: shown through a window the size of its mask
        if b.get('instantAlphaPath'): return 'picture with instant alpha'
        r = (b.get('resource') or {}).get('indirect', {})
        if (r.get('identifier') or r.get('filename')) not in ASSETS: return 'picture whose file could not be read'
        if o.get('flip'): o['risky'] = True
    if t in ('shape', 'textbox'):
        st = b.get('stroke') or {}
        if st.get('kind') not in (None, 'empty', 'line'): return f'{st.get("kind")} stroke'
        if st.get('kind') == 'line' and st['line'].get('pattern', 'solid') in ('calligraphy', 'chalk', 'dryBrush', 'featheredBrush', 'pen'): return 'brush stroke'
        line = st.get('kind') == 'line' and not fill and cmds(path_of(o)) == 'ML'
        ends = b.get('head', 'none') != 'none' or b.get('tail', 'none') != 'none'
        if ends and not line: return 'line ends on a curved line'
        if ends and not ({b.get('head'), b.get('tail')} <= {'none', 'filledArrow', 'simpleArrow'}): o['risky'] = True
        if not is_rect(o) and not radius_of(o) and not line:
            if o.get('flip'): o['risky'] = True
            if o.get('angle') and o.get('text', '').strip(): return 'turned shape with text'
            if o.get('angle') or o.get('text', '').strip(): o['risky'] = True
        lp = b.get('layoutProperties') or {}
        if (lp.get('columns') or {}).get('kind') not in (None, 'single') or lp.get('verticalText'): return 'text in columns'
        if o.get('angle') and o.get('layout') and len([l for l in o['layout']['lines'] if o['text'][l['r'][0]:l['r'][0] + l['r'][1]].strip()]) > 1: return 'turned text of several lines'
        if o.get('flip') and o.get('text', '').strip(): o['risky'] = True
    if b.get('reflection'): return 'reflection'
    return None


# ---------------------------------------------------------------- tables
def table_problem(o):
    """Why this table must stay a picture, or None when it can be a real table."""
    t = TABLES.get(str((o.get('ad') or {}).get('id')))
    if not t: return 'table (its cells could not be read)'
    if o['uuid'] in BADTABLES: return 'table (as a real table it did not look like Keynote\'s)'
    if o.get('angle') or o.get('flip'): return 'turned table'
    if t['hiddenRows'] or t['hiddenCols']: return 'table with hidden rows or columns'
    if t['nameVisible']: return 'table with a visible name'
    for row in t['cells']:
        for c in row:
            if c.get('rich'): return 'table with styled text or equations in a cell'
            if cell_text(c) is None: return 'table with a number format that is not handled'
            f = (c.get('fmt') or {}).get('fill') or t['bands'][c['band']]['cell'].get('fill')
            if f and f.get('kind') not in (None, 'color'): return 'table with a %s fill' % f.get('kind')
    if abs(sum(t['cols']) - o['w']) > 2 or abs(sum(t['rows']) - o['h']) > 2: return 'table whose size could not be worked out'
    return None


def cell_text(x):
    """What the cell shows: Keynote stores a number and how to write it. Returns None for a format this does not know."""
    v = x.get('value')
    if not v: return x.get('text') or ''
    f = x.get('format') or {}; kind = f.get('kind')
    if v.get('type') != 'number' or kind not in (None, 'number', 'percentage', 'automatic', 'decimal'): return None
    val = v.get('value')
    if not isinstance(val, (int, float)): return None
    if kind == 'percentage': val = val * 100
    d = f.get('decimals')
    s = ('%.*f' % (d, val)) if isinstance(d, int) else ('%.10g' % val)
    if f.get('thousandsSeparator'):
        a, _, b = s.partition('.'); s = '{:,}'.format(int(a)) + ('.' + b if b else '')
    return s + ('%' if kind == 'percentage' else '')


def fcol(c):
    return css_col(hexcol(c.get('r', 0), c.get('g', 0), c.get('b', 0), c.get('space', 'srgb')), c.get('a', 1))


def stroke_css(st):
    if not st or not st.get('width') or st.get('pattern') == 'none': return '0 none'
    pat = st.get('pattern', 'solid')
    return '%spx %s %s' % (num(st['width']), 'solid' if pat == 'solid' else 'dashed', fcol(st.get('color') or {}))


def emit_table(s, o, battr):
    t = TABLES[str(o['ad']['id'])]; R, C = len(t['rows']), len(t['cols']); st = t['style'] or {}
    hr, hc, fr = t['headerRows'], t['headerCols'], t['footerRows']
    cell = lambda r, c: t['cells'][r][c] if 0 <= r < R and 0 <= c < C else None
    on = lambda k, d=True: d if st.get(k) is None else st.get(k)

    def default_edge(r, c, side):
        """The table's own rule for the line on this side of cell (r, c)."""
        if side in ('top', 'bottom'):
            br = r if side == 'top' else r + 1                         # the line lies above row br
            if br == 0 or br == R: return st.get('bodyBorderStroke') if on('tableBorderVisible') else None
            if br == hr and hr: return st.get('headerRowSeparatorStroke') if on('headerRowSeparatorVisible') else None
            if br == R - fr and fr: return st.get('footerRowSeparatorStroke') if on('footerSeparatorVisible') else None
            if br < hr: return st.get('headerRowHorizontalStroke')
            if c < hc: return st.get('headerColumnHorizontalStroke')
            return st.get('bodyHorizontalStroke') if on('horizontalStrokesVisible') else None
        bc = c if side == 'left' else c + 1
        if bc == 0 or bc == C: return st.get('bodyBorderStroke') if on('tableBorderVisible') else None
        if bc == hc and hc: return st.get('headerColumnSeparatorStroke') if on('headerColumnSeparatorVisible') else None
        if c < hc: return st.get('headerColumnVerticalStroke')
        if r < hr: return st.get('headerRowVerticalStroke')
        return st.get('bodyVerticalStroke') if on('verticalStrokesVisible') else None

    def edge(r, c, side):
        own = (cell(r, c).get('borders') or {}).get(side)
        dr, dc, opp = {'top': (-1, 0, 'bottom'), 'bottom': (1, 0, 'top'), 'left': (0, -1, 'right'), 'right': (0, 1, 'left')}[side]
        nb = cell(r + dr, c + dc)
        other = (nb.get('borders') or {}).get(opp) if nb else None
        return stroke_css(own or other or default_edge(r, c, side))

    merges = {}
    for m in t['merges'] or []:
        r0 = m.get('row', m.get('startRow')); c0 = m.get('column', m.get('startColumn'))
        if r0 is not None and c0 is not None: merges[(r0, c0)] = (m.get('rowCount', m.get('rows', 1)), m.get('columnCount', m.get('columns', 1)))
    rows = []
    for r in range(R):
        tds = []
        for c in range(C):
            x = cell(r, c)
            if x.get('covered') and (r, c) not in merges: continue
            b = t['bands'][x['band']]; fmt = x.get('fmt') or {}
            css = {}
            fill = fmt.get('fill') or b['cell'].get('fill')
            if x['band'] == 'body' and not fmt.get('fill') and st.get('bandedRows') and st.get('bandedFill') and (r - hr) % 2 == 1: fill = st['bandedFill']
            if x.get('nofill'): fill = None
            if fill and fill.get('kind', 'color') == 'color' and fill.get('color'): css['background'] = fcol(fill['color'])
            rs, cs_ = merges.get((r, c), (1, 1))
            for side, rr, cc in (('top', r, c), ('right', r, c + cs_ - 1), ('bottom', r + rs - 1, c), ('left', r, c)):
                e = edge(rr, cc, side)
                if e != '0 none': css['border-' + side] = e
            ch = dict(b.get('char') or {}); ch.update({k: v for k, v in (x.get('char') or {}).items() if v is not None})
            pa = dict(b.get('para') or {}); pa.update({k: v for k, v in (x.get('para') or {}).items() if v is not None})
            text = cell_text(x) or ''
            if text:
                fc = F.face(ch.get('fontName'), ch.get('bold'), ch.get('italic')); CHARS.update(text)
                if fc['css'] != DEFAULT['css']: css['font-family'] = '"%s"' % fc['css']
                if fc.get('cssweight', 400) != DEFAULT.get('cssweight'): css['font-weight'] = str(fc.get('cssweight', 400))
                if fc['italic']: css['font-style'] = 'italic'
                css['font-size'] = px(ch.get('fontSize') or 12)
                col = fcol(ch.get('fontColor') or {})
                if col != '#000000': css['color'] = col
                al = fmt.get('horizontalAlignment'); al = pa.get('alignment') if al is None else al
                isnum = text.replace(',', '').replace('.', '', 1).replace('-', '', 1).strip().isdigit()
                css['text-align'] = {0: 'left', 1: 'right', 2: 'center', 3: 'justify', 'left': 'left', 'right': 'right', 'center': 'center', 'justified': 'justify'}.get(al, 'right' if isnum else 'left')
                va = fmt.get('verticalAlignment'); va = b['cell'].get('verticalAlignment') if va is None else va
                if va in (0, 2): css['vertical-align'] = 'top' if va == 0 else 'bottom'
                pad = fmt.get('padding') or b['cell'].get('padding')
                if pad and any(abs(pad.get(k, 4) - 4) > 0.1 for k in ('top', 'right', 'bottom', 'left')): css['padding'] = ' '.join(px(pad.get(k, 4)) for k in ('top', 'right', 'bottom', 'left'))
                if not (fmt.get('textWrap') if fmt.get('textWrap') is not None else b['cell'].get('textWrap', True)): css['white-space'] = 'nowrap'
            key = ';'.join('%s:%s' % kv for kv in css.items())
            cls = ''
            if key:
                if key not in CELLCSS: CELLCSS[key] = 'k%d' % (len(CELLCSS) + 1)
                cls = f' class="{CELLCSS[key]}"'
            span = (f' rowspan="{rs}"' if rs > 1 else '') + (f' colspan="{cs_}"' if cs_ > 1 else '')
            tds.append(f'<td{cls}{span}>{esc(text).replace(chr(10), "<br>").replace("/", "/<wbr>")}</td>')       # Keynote breaks a line after a slash
        rows.append(f'    <tr style="height:{px(t["rows"][r])}">' + ''.join(tds) + '</tr>')
    cols = ''.join(f'<col style="width:{px(w)}">' for w in t['cols'])
    # with collapsed borders the browser keeps half of the outer lines inside the table's box: move the box out by that half
    wof = lambda e: float(e.split('px')[0]) if e != '0 none' else 0.0
    off_x = max(wof(edge(r, 0, 'left')) for r in range(R)) / 2; off_y = max(wof(edge(0, c, 'top')) for c in range(C)) / 2
    stl = style(left=o['x'] - off_x, top=o['y'] - off_y, width=sum(t['cols']), height=sum(t['rows']), **common(o))
    TABLE_OUT.append(dict(uuid=o['uuid'], slide=s['n'], x=o['x'], y=o['y'], w=o['w'], h=o['h'], cols=t['cols'], rows=t['rows']))
    return f'<table{attr("tb", stl, battr)}><colgroup>{cols}</colgroup>\n' + '\n'.join(rows) + '\n  </table>'


def mark_room(r):
    """Room (px at the text's own size) between the start of a paragraph's list mark and its text; 0 for no mark; None if the list style is unknown."""
    ls = LISTS.get(str(r['list']))
    if not ls: return None
    Lv = max(0, (r.get('level') or 1) - 1); ty = ls.get('types') or []
    if Lv >= len(ty) or ty[Lv] == 0: return 0.0
    ti = ls.get('textIndents') or []
    return (ti[Lv] if Lv < len(ti) else 1.0) * r['size']


# ---------------------------------------------------------------- pass 1: gather text
TEXT = {}
offs = collections.defaultdict(list)


def kindof(o):
    if o['ph'] == 'body': return 'body'
    if o['ph'] == 'title' or (o['ph'] == 'userDefined' and o['type'] == 'shape' and not o['b'].get('fill')): return 'title'
    if o['type'] == 'shape' and o['b'].get('fill'): return 'shape'
    return 'text'


for s in S:
    s['flat'] = list(flat(s['objs']))
    if not s['matched']: W(f"slide {s['n']}: objects could not be matched with the saved file one to one; some text styles may be off")
    for oi, o in enumerate(s['flat']):
        o['pic'] = why_picture(o)
        if not o['pic'] and o.get('text', '').strip() and not o.get('st'):
            if o.get('layout') and o['layout']['lines'] and 'x' in o: o['pic'] = 'text whose styles could not be read'
            elif o['ph'] != 'slideNumber': W(f"slide {s['n']}: some text could not be read and is missing: {o['text'].strip()[:40]!r}")
        if o['pic'] or 'text' not in o or not o.get('layout') or not o['layout']['lines'] or not o.get('st'): continue
        k = kindof(o); key = f"{s['n']}:{oi}"
        lines = build_lines(o, key)
        if not lines: continue
        scale = 1.0
        if o['layout']['shrink']:
            # Keynote shrinks text that does not fit its box
            if len(lines) == 1 and k == 'title':
                scale = min(1.0, (lines[0]['l'][3] / 1.18) / lines[0]['size'])                                       # a shrunk title's line is 1.18 times its type size
                if lines[0]['pure'] and lines[0]['tw'] > 300: scale = min(1.0, (scale + (lines[0]['g'][2] - 3) / lines[0]['tw']) / 2)   # and its width says so too
            else:
                rs = []
                for r in lines:
                    if not r['pure'] or r['tw0'] <= 200: continue
                    room = mark_room(r)                        # what the list mark takes in front of the text, at full size
                    if room is None:
                        if r['g'][0] - r['l'][0] < 6: rs.append((r['g'][2] - 3) / r['tw0'])
                        elif 14 < r['g'][0] - r['l'][0] < 26 and abs(r['centre']) > 20: rs.append((r['g'][2] - 3) / (r['tw0'] + 49))
                    elif r['first']: rs.append((r['g'][2] - 3) / (r['tw0'] + room))
                    elif r['g'][0] - r['l'][0] < 6: rs.append((r['g'][2] - 3) / r['tw0'])
                if rs and abs(statistics.median(rs) - 1) > 0.015: scale = min(1.0, round(statistics.median(rs), 3))
            if scale != 1.0: lines = build_lines(o, key, scale)
        TEXT[(s['n'], oi)] = dict(kind=k, lines=lines, o=o, scale=scale)
        if not o.get('angle'):
            for r in lines:
                if r.get('Bpure') is not None:
                    offs[(k, r['size'], round(r['l'][3]))].append(r['Bpure'] - r['l'][1] - FACE[r['fid']]['asc'] * r['size'] + r['shift'])
OFF = {k: statistics.median(v) for k, v in offs.items()}
EQDEPTH = {}
for e in model.equations():
    if e.get('depth') is not None and e.get('size'): EQDEPTH[e['tex'].strip()] = e['depth'] / e['size'] * 1.23       # Keynote draws equations 1.23 times the size it stores

fc_count = collections.Counter()
for T in TEXT.values():
    for r in T['lines']: fc_count[r['fid']] += len(r['plain'])
DEFAULT_FID = fc_count.most_common(1)[0][0] if fc_count else None
DEFAULT = FACE[DEFAULT_FID] if DEFAULT_FID else dict(css='Deck Sans', cssweight=700, italic=False, **fonts.DECK)


def base_offset(k, size, lh):
    best = None
    for (kk, ss, ll), v in OFF.items():
        if kk == k and ss == size and abs(ll - lh) <= 3 and (best is None or abs(ll - lh) < best[0]): best = (abs(ll - lh), v)
    return best[1] if best else 0.0


for (n, oi), T in TEXT.items():
    k = T['kind']
    for r in T['lines']:
        f = FACE[r['fid']]
        eqd = [EQDEPTH[p[2]['tex'].strip()] * r['size'] * (p[2].get('ratio') or 1) for p in r['pieces'] if p[1] == 'eq' and p[2]['tex'].strip() in EQDEPTH]
        if r.get('Bpure') is not None: B = r['Bpure']
        elif eqd and not T['o'].get('angle'):
            td = 0.0
            if r['plain'].strip() and f.get('path'): td = max(0.0, F.ink(f, r['plain'], r['size'])[1])
            B = r['g'][1] + r['g'][3] - 1.9 - max(td, max(eqd))        # the glyph rectangle ends at the lowest ink: the deepest equation or a descender
        else:
            B = r['l'][1] + f['asc'] * r['size'] + base_offset(k, r['size'], r['l'][3]) - r['shift']
            if k in ('text', 'shape'): B += max(0.0, r['l'][3] - f['lh'] * r['size'] - 0.5)
        c = CORR.get(r['key'])
        if c: B += c.get('dy', 0)
        # a text box with a border of its own: Keynote sets its text in by the border's width (measured: 5 px across, 6 down for 5 px)
        stk = T['o']['b'].get('stroke') or {}
        bw = (stk.get('line') or {}).get('width', 0) if T['o']['type'] == 'textbox' and stk.get('kind') == 'line' else 0
        B += 1.2 * bw
        r['dxc'] = round(((c or {}).get('dx', 0) + bw) * 2) / 2
        r['B'] = round(B * 2) / 2
        r['top'] = r['B'] - f['asc'] * r['size'] - (f['lh'] - f['asc'] - f['desc']) * r['size'] / 2
        r['bottom'] = r['top'] + f['lh'] * r['size']

# bullets: a list style whose plain first lines start well to the right of where their glyph rectangle starts
cnt = collections.Counter(); bul_ind = collections.defaultdict(list)
for T in TEXT.values():
    for r in T['lines']:
        if r['pure'] and r['first'] and r['list'] and r['tx'] - (r['g'][0] - r['l'][0]) > 0.4 * r['size'] and abs(r['centre']) > 8:
            cnt[r['list']] += 1; bul_ind[(r['list'], round(r['size'] / T['scale']))].append(r['tx'] / T['scale'])
BULLET_LISTS = set(k for k, v in cnt.items() if v >= 2)
BUL_IND = {k: statistics.median(v) for k, v in bul_ind.items()}


def roman(n):
    out = ''
    for v, s in ((1000, 'M'), (900, 'CM'), (500, 'D'), (400, 'CD'), (100, 'C'), (90, 'XC'), (50, 'L'), (40, 'XL'), (10, 'X'), (9, 'IX'), (5, 'V'), (4, 'IV'), (1, 'I')):
        while n >= v: out += s; n -= v
    return out


def alpha(n):
    out = ''
    while n > 0: n, r_ = divmod(n - 1, 26); out = chr(65 + r_) + out
    return out


def number_label(n, t):
    """Keynote's number kinds 0..14: decimal, Roman, roman, Alpha, alpha, each as "1.", "(1)" or "1)"."""
    base, suf = divmod(t, 3) if 0 <= t <= 14 else (0, t % 3)
    s = [str(n), roman(n), roman(n).lower(), alpha(n), alpha(n).lower()][base]
    return (s + '.', '(' + s + ')', s + ')')[suf]


TRI = {'\u2023', '\u25b8', '\u25b6', '\u25ba', '\u27a2', '\u2794', '\u279c', '\u25b9'}      # arrow-like bullets: drawn as a small triangle
for (n_, oi_), T in TEXT.items():
    counts = [0] * 12
    for r in T['lines']:
        r['label'] = None
        if not r['first']: continue
        ls = LISTS.get(str(r['list'])); Lv = max(0, min(11, (r.get('level') or 1) - 1))
        if not ls: continue
        t = ls['types'][Lv] if Lv < len(ls.get('types') or []) else 0
        if t == 3:
            counts[Lv] += 1
            for k in range(Lv + 1, 12): counts[k] = 0
            nt = ls['numberTypes'][Lv] if Lv < len(ls.get('numberTypes') or []) else 0
            if nt > 14: W(f"slide {n_}: a numbering style that is not Latin is shown with ordinary numbers")
            txt = number_label(counts[Lv], nt)
            if Lv < len(ls.get('tiered') or []) and ls['tiered'][Lv] and Lv > 0 and counts[Lv - 1]:
                txt = '.'.join(str(c) for c in counts[:Lv + 1] if c) + '.'
            r['label'] = dict(text=txt)
        else:
            for k in range(Lv, 12): counts[k] = 0
            if t == 2:
                s_ = ls['strings'][Lv] if Lv < len(ls.get('strings') or []) else '\u2022'
                if s_.strip(): r['label'] = dict(text=s_)
            elif t == 1:
                im = (ls.get('images') or [None] * (Lv + 1))[Lv] if Lv < len(ls.get('images') or []) else None
                if im and ASSETS.get(im): r['label'] = dict(text='', image=ASSETS[im]['file'])
                else:
                    r['label'] = dict(text='\u2022'); W(f"slide {n_}: a picture bullet whose picture could not be read is drawn as a dot")
        if r['label']:
            g_ = ls.get('geo') or []
            r['label']['scale'] = g_[Lv]['scale'] if Lv < len(g_) else 1
            r['label']['color'] = fcol(ls['color']) if ls.get('color') else None
            CHARS.update(r['label']['text'])


def has_bullet(r):
    if str(r['list']) in LISTS and LISTS[str(r['list'])]: return r.get('label') is not None
    return r['first'] and r['list'] in BULLET_LISTS and not (r['pure'] and r['tx'] - (r['g'][0] - r['l'][0]) <= 0.4 * r['size'])


def body_class(r, k=1.0):
    centred = abs(r['centre']) < 5 and (r['g'][0] - r['l'][0]) > 30
    size = round(r['size'] / k)
    if r['fid'] != 'Deck Sans|700|n': return None
    if size == 52 and r['color'] == '#000000' and r['list'] not in BULLET_LISTS and not centred and not (r['first'] and r.get('label')): return 'l1'
    if size == 48 and r['color'] == '#57068C' and r['list'] in BULLET_LISTS:
        if r['first'] and (r.get('label') or {}).get('text', '\u2022') != '\u2022': return None        # not the theme's dot: drawn as what it is
        return 'l2' if r['first'] else 'l2 cont'
    if size == 72 and r['color'] == '#000000' and centred: return 'big'
    return None


rhythm = collections.defaultdict(list); indent = collections.defaultdict(list); body_geo = collections.Counter()
for T in TEXT.values():
    if T['kind'] != 'body': continue
    prev = None
    for r in T['lines']:
        r['cls'] = body_class(r, T['scale'])
        if prev is not None:
            r['m'] = r['top'] - prev['bottom']
            if T['scale'] == 1: rhythm[(prev['cls'], r['cls'])].append(round(r['m'], 1))
        if T['scale'] == 1 and r['pure'] and r['cls'] in ('l1', 'l2', 'l2 cont'): indent[r['cls'].split()[0]].append(round(r['tx'], 1))
        prev = r
    l0 = T['lines'][0]
    body_geo[(round(l0['l'][0], 1), round(l0['l'][2], 1))] += 1
RH = {k: collections.Counter(v).most_common(1)[0][0] for k, v in rhythm.items() if k[0] and k[1] and len(v) >= 3}
IND = {k: round(statistics.median(v)) for k, v in indent.items()}
BODY_X, BODY_W = body_geo.most_common(1)[0][0] if body_geo else (46.2, 1775.4)


def align_of(lines):
    # a line that ends in a space Keynote wrapped at is measured with the space: judge by the other lines when there are any
    lines = [r for r in lines if not r.get('trail')] or lines
    # side bearings make large text measure a few px off centre: allow for them by size
    if all(abs(r['centre']) < max(4, 0.06 * r['size']) for r in lines) and (len(lines) == 1 or any(r['g'][0] - r['l'][0] > 30 for r in lines)): return 'center'
    if all(abs((r['g'][0] + r['g'][2]) - (r['l'][0] + r['l'][2])) < 4 for r in lines): return 'right'
    return 'left'


tstat = collections.Counter()
for T in TEXT.values():
    if T['kind'] == 'title' and len(T['lines']) == 1 and not T['o'].get('angle'):
        r = T['lines'][0]
        tstat[(round(r['l'][0], 1), round(r['l'][2], 1), align_of([r]), round(r['size'], 1), round(r['top'], 1), r['color'], r['fid'])] += 1
TITLE = tstat.most_common(1)[0][0] if tstat else None
pads = collections.Counter()
for T in TEXT.values():
    o = T['o']
    if T['kind'] == 'shape' and o['b'].get('shadow', {}).get('kind') == 'dropShadow': pads[round(T['lines'][0]['top'] - o['y'], 1)] += 1
BOX_PAD = pads.most_common(1)[0][0] if pads else 21


# ---------------------------------------------------------------- builds and transitions
def build_attrs(s):
    """drawable id -> list of attribute strings, one per stage of its build, in the order they play"""
    chunk_of = {}
    for b in s['builds']:
        for c in b['chunks']: chunk_of[c['id']] = (b, c)
    out = collections.defaultdict(list); click = 0; t_end = 0.0
    global ACTS; ACTS = collections.defaultdict(list)                  # drawable id -> its actions (moves along a path, blinks)
    for step in s['order']:
        bc = chunk_of.get(step.get('chunkId'))
        if not bc: continue
        b, c = bc
        eff = b.get('effect') or ''; typ = b.get('animationType') or 'In'
        if typ == 'Out':
            if not c.get('automatic'): click += 1
            dur = c.get('duration') if c.get('duration') is not None else (b.get('duration') or 0.5)
            out[str(b['drawableId']) + ':out'].append(f' data-out="{click}"' + ('' if abs(dur - 0.5) < 1e-6 else f' data-out-dur="{num(dur)}"'))
            t_end = dur; continue
        if typ == 'Action':
            act = None
            dur = c.get('duration') if c.get('duration') is not None else (b.get('duration') or 0.5)
            if 'motion-path' in eff and b.get('path') and len(b['path']) > 1:
                P = b['path']; r2 = lambda v: [round(v[0], 2), round(v[1], 2)]
                act = dict(k='move', segs=[r2(P[i]['p']) + r2(P[i]['out']) + r2(P[i + 1]['in']) + r2(P[i + 1]['p']) for i in range(len(P) - 1)])
            elif 'blink' in eff: act = dict(k='blink', n=b.get('blinks') if 1 <= (b.get('blinks') or 0) <= 20 else 3)
            if not act:
                W(f"slide {s['n']}: action '{eff.replace('apple:', '')}' is not converted: the object simply stays"); continue
            if not c.get('automatic'): click += 1; start = c.get('delay') or 0
            else: start = t_end + (c.get('delay') or 0)
            t_end = start + dur
            act.update(c=click, dur=round(dur, 3), delay=round(start, 3))
            ACTS[str(b['drawableId'])].append(act); continue
        if typ != 'In':
            W(f"slide {s['n']}: a build of kind '{typ}' ({eff.replace('apple:', '')}) is not converted: the object simply stays"); continue
        dur = c.get('duration') if c.get('duration') is not None else (b.get('duration') or 0.5)
        dly = c.get('delay') or 0
        if c.get('automatic'): start = t_end + dly
        else: click += 1; start = dly
        t_end = start + dur
        a = [f'data-build="{click}"']
        if 'movie-start' in eff: a.append('data-effect="play"'); t_end = start
        else:
            fx = ('appear' if 'appear' in eff else 'drop' if 'drop' in eff else 'linedraw' if 'LineDraw' in eff
                  else 'move-in' if 'move in' in eff or 'move-in' in eff else 'dissolve')
            if fx == 'dissolve' and 'dissolve' not in eff: W(f"build effect '{eff.replace('apple:', '')}' plays as a dissolve (slide {s['n']})")
            if fx != 'dissolve': a.append(f'data-effect="{fx}"')
            if fx != 'appear' and abs(dur - 0.5) > 1e-6: a.append(f'data-dur="{num(dur)}"')
        if start > 1e-6: a.append(f'data-delay="{num(start)}"')
        out[str(b['drawableId'])].append(' ' + ' '.join(a))
    for k, v in ACTS.items(): out[k + ':act'] = [" data-acts='%s'" % html.escape(json.dumps(v, separators=(',', ':')), quote=True)]
    return out


# ---------------------------------------------------------------- pass 2: emit
check = {}


def shadow_css(sh):
    if not sh or sh.get('kind') != 'dropShadow': return None
    d = sh['dropShadow']; col, _ = snap_col(d.get('color')); col = col or '#000000'
    ang = math.radians(d.get('angle', 315)); off = d.get('offset', 0)
    return f'{num(off * math.cos(ang), 1)}px {num(-off * math.sin(ang), 1)}px {num(d.get("radius", 0), 1)}px {css_col(col, d.get("opacity", 1))}'


def rot_frame(o):
    """Unrotated frame of a turned object: Keynote reports the top-left of its turned bounds."""
    a = math.radians(o['angle']); w, h = o['w'], o['h']
    bw = abs(w * math.cos(a)) + abs(h * math.sin(a)); bh = abs(w * math.sin(a)) + abs(h * math.cos(a))
    cx, cy = o['x'] + bw / 2, o['y'] + bh / 2
    return cx - w / 2, cy - h / 2, cx, cy


def place(o, st):
    """Turn and mirror st (the object's style) the way Keynote does: mirrored first, then turned."""
    tr = []
    if o.get('angle'):
        fx, fy, cx, cy = rot_frame(o); st['left'], st['top'] = fx, fy; tr.append(f'rotate({num(-o["angle"], 1)}deg)')
    if o.get('flip'): tr.append('scaleX(-1)')
    if tr: st['transform'] = ' '.join(tr)
    return st


def common(o):
    extra = {}
    op = o['b'].get('opacity', 1)
    if op is not None and op < 0.999: extra['opacity'] = num(op)
    return extra


def bullet(r, kk=1.0):
    """(dot markup, text indent) for a bulleted line that has no class of its own"""
    f = FACE[r['fid']]
    room = mark_room(r)
    if r['pure']: ind = r['tx']
    elif room is not None: ind = r['g'][0] - r['l'][0] + room          # the mark starts where Keynote's rectangle starts; the text a fixed room after it
    else: ind = BUL_IND.get((r['list'], round(r['size'] / kk)), 1.45 * r['size'] / kk) * kk
    lab = r.get('label') or dict(text='\u2022', scale=1, color=None)
    left = r['g'][0] - r['l'][0] + 1.5                      # where Keynote's mark starts
    if lab['text'] == '\u2022':
        top = f['asc'] + (f['lh'] - f['asc'] - f['desc']) / 2 - 0.354 - 0.1145
        return f'<span class="bul" style="left:{px(left)};top:{num(top, 3)}em"></span>', ind
    # any other mark: the character itself (or the number), in a box that ends where the text starts
    w = max(1.0, ind - left)
    st = f'margin-left:{px(-w)};width:{px(w)}'
    if lab.get('color'): st += f';color:{lab["color"]}'
    if lab.get('image'): inner = f'<img class="bulimg" data-src="{lab["image"]}" style="height:{num((lab.get("scale") or 1) * 1.15, 2)}em">'
    elif lab['text'] in TRI: inner = '<span class="tri r"></span>'
    else:
        inner = esc(lab['text'])
        if abs((lab.get('scale') or 1) - 1) > 0.02: inner = f'<span style="font-size:{num(lab["scale"], 2)}em">{inner}</span>'
    return f'<span class="lbl" style="{st}">{inner}</span>', ind


def emit_text(s, oi, o, T, battrs):
    k = T['kind']; lines = T['lines']; b = o['b']
    lx, lw = lines[0]['l'][0], lines[0]['l'][2]
    extra = common(o); sh = shadow_css(b.get('shadow'))
    whole = battrs[-1] if battrs else ''
    per_line = {}
    if len(battrs) > 1:
        # a build delivered in stages: one stage per paragraph, or per top-level paragraph with what is nested under it
        paras = sorted({r['para'] for r in lines if r['para'] is not None})
        lv = o.get('indent') or []
        level = lambda p: (lv[p] or {}).get('minLevel', 1) if p < len(lv) and lv[p] else 1
        tops = [p for p in paras if level(p) == min(level(q) for q in paras)]
        allp = (o.get('text') or '').count('\n') + 1
        if len(battrs) == len(paras): per_line = {p: battrs[i] for i, p in enumerate(paras)}
        elif len(battrs) == allp: per_line = {p: battrs[p] for p in paras if p < allp}       # empty paragraphs are stages too
        elif len(battrs) == len(tops):
            cur = None
            for p in paras:
                if p in tops: cur = battrs[tops.index(p)]
                per_line[p] = cur
        else: W(f"slide {s['n']}: a build in {len(battrs)} stages over {len(paras)} paragraphs arrives all at once with its last stage")
        if per_line: whole = ''
    la = lambda r: per_line.get(r['para'], '') if per_line else ''
    for r in lines:
        check.setdefault(s['n'], []).append(dict(key=r['key'], g=r['g'], l=r['l'], B=r['B'], size=r['size'], pure=r['pure'], kind=k, text=r['plain'][:40], rot=bool(o.get('angle'))))
    f0 = lines[0]
    # ---- turned: one line centred in its box
    if o.get('angle'):
        fx, fy, cx, cy = rot_frame(o)
        cls, st = text_css(f0, DEFAULT_FID)
        st = dict(left=fx, top=fy, width=o['w'], height=o['h'], font_size=f0['size'], **st, transform=f'rotate({num(-o["angle"], 1)}deg)', **extra)
        return f'<div{attr(" ".join(["t", "c"] + cls), style(**st), whole)}>{"<br>".join(line_html(x) for x in lines)}</div>'
    # ---- title
    if k == 'title' and len(lines) == 1 and TITLE and not per_line:
        r = f0; al = align_of([r]); st = {}
        if abs(r['l'][0] + r['dxc'] - TITLE[0]) > 0.3: st['left'] = r['l'][0] + r['dxc']
        if abs(r['l'][2] - TITLE[1]) > 0.6: st['width'] = r['l'][2]
        if al != TITLE[2]: st['text_align'] = al
        if abs(r['size'] - TITLE[3]) >= 0.05: st['font_size'] = r['size']
        if abs(r['top'] - TITLE[4]) >= 0.05: st['top'] = r['top']
        if r['color'] != TITLE[5]: st['color'] = r['color']
        if r['fid'] != TITLE[6]: st.update(face_css(r['fid'], TITLE[6], True)[1])
        st.update(extra)
        return f'<h1{attr("title", style(**st), whole)}>{line_html(r)}</h1>'
    # ---- body
    if k == 'body':
        kk = T['scale']
        st = style(left=None if abs(lx - BODY_X) < 0.3 else lx, top=f0['top'], width=None if abs(lw - BODY_W) < 0.6 else lw, **extra)
        if kk != 1: st += f';--k:{num(kk, 3)}'
        out = [f'<div{attr("body", st, whole)}>']
        prev = None
        for r in lines:
            cls = r['cls']; ps = {}; pre = ''; pc = [cls] if cls else []
            if cls is None:
                c2, ps = text_css(r, DEFAULT_FID); pc += c2
                ps['font_size'] = r['size']
                centred = abs(r['centre']) < 5 and (r['g'][0] - r['l'][0]) > 30
                right = not centred and abs((r['g'][0] + r['g'][2]) - (r['l'][0] + r['l'][2])) < 4 and (r['g'][0] - r['l'][0]) > 30
                if has_bullet(r):
                    pre, ind = bullet(r, kk); ps['padding_left'] = round(ind)
                elif centred: ps['text_align'] = 'center'
                elif right: ps['text_align'] = 'right'
                elif r['pure'] and r['tx'] > 3: ps['padding_left'] = round(r['tx'])
                elif not r['pure'] and r['g'][0] - r['l'][0] > 12: ps['padding_left'] = round(r['g'][0] - r['l'][0] - 2)
            else:
                dflt = {'l1': 0, 'l2': IND.get('l2', 70) * kk, 'l2 cont': IND.get('l2', 70) * kk}.get(cls)
                want = None
                if r['pure'] and cls != 'big': want = r['tx']
                elif cls in ('l1', 'l2 cont'): want = r['g'][0] - r['l'][0] - 2
                if dflt is not None and want is not None and abs(want - dflt) > 3: ps['padding_left'] = max(0, round(want))
            if prev is not None:
                d = RH.get((prev['cls'], cls))
                if d is None or abs(r['m'] - d * kk) > 0.3: ps['margin_top'] = r['m']
            if r['dxc']: ps['left'] = r['dxc']
            out.append(f'  <p{attr(" ".join(pc), style(**ps), la(r))}>{pre}{line_html(r)}</p>')
            prev = r
        out.append('</div>')
        return '\n  '.join(out)
    # ---- a text box, or a filled rectangle holding text
    same = all(r['base'][:4] == f0['base'][:4] for r in lines)
    for i, r in enumerate(lines): r['m'] = 0 if i == 0 else r['top'] - lines[i - 1]['bottom']
    bullets = any(has_bullet(r) for r in lines)
    dxs = [r['dxc'] for r in lines]; box_dx = statistics.median(dxs) if max(dxs) - min(dxs) <= 1 else 0
    flow = same and all(abs(r['m']) < 0.4 for r in lines) and not per_line and not bullets and max(dxs) - min(dxs) <= 1 and not (k == 'shape' and box_dx)
    al = align_of(lines)
    cls = ['t'] + ({'left': ['l'], 'right': ['rt']}.get(al, []))
    pad_left = 0
    if al == 'left' and not bullets:
        txs = [r['tx'] for r in lines if r['pure']]
        pad_left = round(statistics.median(txs)) if txs and statistics.median(txs) > 3 else 0
    c2, fst = text_css(f0, DEFAULT_FID); tbg = ''
    if k == 'shape':
        col, alpha = snap_col(b['fill'].get('color')) if b['fill'].get('kind') == 'color' else (None, 1); radius = radius_of(o)
        if col == '#57068C' and radius >= 20 and b.get('shadow', {}).get('kind') == 'dropShadow' and f0['color'] == '#FFFFFF' and flow and f0['fid'] == 'Deck Sans|700|n':
            cls = ['box']; st = dict(left=o['x'], top=o['y'], width=o['w'])
            if abs(o['h'] - 104) > 0.2: st['height'] = o['h']
            if abs(f0['size'] - 52) > 0.05: st['font_size'] = f0['size']
            if abs(f0['top'] - o['y'] - BOX_PAD) > 0.3: st['padding_top'] = f0['top'] - o['y']
            fst = {}; c2 = []
        else:
            cls = ['r'] + cls[1:]
            st = dict(left=o['x'], top=o['y'], width=o['w'], height=o['h'], background=fill_bg(b['fill'], o['w'], o['h'], 'g' + o['uuid'][:8]) or 'none')
            if radius: st['border_radius'] = radius
            stroke = b.get('stroke') or {}
            if stroke.get('kind') == 'line':
                c3, _ = snap_col(stroke['line'].get('color')); wd = stroke['line'].get('width', 1)
                st['outline'] = f"{num(wd)}px solid {c3}"; st['outline_offset'] = -wd / 2
            st['padding_top'] = f0['top'] - o['y']
            if al == 'left': st['padding_left'] = lx - o['x'] + pad_left
            elif al == 'right': st['padding_right'] = (o['x'] + o['w']) - (lx + lw)
            if sh: st['box_shadow'] = sh
    else:
        st = dict(left=lx + box_dx, top=f0['top'], width=lw)
        if pad_left: st['padding_left'] = pad_left
        if sh: st['filter'] = f'drop-shadow({sh})'
        bg = fill_bg(b.get('fill'), o['w'], o['h'], 'g' + o['uuid'][:8]) if (b.get('fill') or {}).get('kind') not in (None, 'none') else None
        stroke = b.get('stroke') or {}
        if o['type'] == 'textbox' and (bg or stroke.get('kind') == 'line'):
            # a text box with a fill or border of its own: drawn behind its text, over the box Keynote gives the text box
            q = dict(left=o['x'] - st['left'], top=o['y'] - st['top'], width=o['w'], height=o['h'])
            if bg: q['background'] = bg
            if stroke.get('kind') == 'line':
                c3, _ = snap_col(stroke['line'].get('color')); wd = stroke['line'].get('width', 1)
                q['outline'] = f"{num(wd)}px solid {c3}"; q['outline_offset'] = -wd / 2
            if radius_of(o): q['border_radius'] = radius_of(o)
            tbg = f'<i class="tbg" style="{style(**q)}"></i>'
        else: tbg = ''
    if flow and cls[0] != 'box':
        st['font_size'] = f0['size']; st.update(fst); cls += c2
    st.update(extra)
    if flow: inner = '<br>'.join(line_html(r) for r in lines)
    else:
        ps = []
        for r in lines:
            c3, q = text_css(r, DEFAULT_FID); q = dict(font_size=r['size'], **q); pre = ''
            if has_bullet(r):
                pre, ind = bullet(r); q['padding_left'] = round(ind); q['position'] = 'relative'
            elif al == 'left' and not bullets:
                # each line starts where Keynote starts it (a first line can hang out of an indented block)
                start = r['tx'] if r['pure'] else r['g'][0] - r['l'][0] - 1
                if abs(start - pad_left) > 3: q['margin_left'] = round(start - pad_left, 1)
            if abs(r['m']) >= 0.4: q['margin_top'] = r['m']
            if r['dxc'] - (0 if k == 'shape' else box_dx): q['left'] = r['dxc'] - (0 if k == 'shape' else box_dx)
            ps.append(f'<p{attr(" ".join(c3), style(**q), la(r))}>{pre}{line_html(r)}</p>')
        inner = ''.join(ps)
    if k != 'shape' and tbg: inner = tbg + inner
    return f'<div{attr(" ".join(cls), style(**st), whole)}>{inner}</div>'


def marker(kind, mid, col):
    """An SVG marker for one of Keynote's line ends, drawn pointing along +x with the line's end at (0, 0); sizes are in line widths."""
    f = f'fill="{col}"'; n = f'fill="none" stroke="{col}" stroke-width="1" stroke-linejoin="miter"'
    shape = {'filledArrow': f'<path d="M-5 -2.6L0 0L-5 2.6z" {f}/>', 'simpleArrow': f'<path d="M-4.2 -3L0 0L-4.2 3" {n}/>',
             'openArrow': f'<path d="M-5 -2.6L0 0L-5 2.6z" {n}/>', 'invertedArrow': f'<path d="M0 -2.6L-5 0L0 2.6z" {f}/>',
             'filledCircle': f'<circle cx="-2" cy="0" r="2" {f}/>', 'openCircle': f'<circle cx="-2" cy="0" r="1.6" {n}/>',
             'filledSquare': f'<path d="M-4 -2h4v4h-4z" {f}/>', 'openSquare': f'<path d="M-3.5 -1.5h3v3h-3z" {n}/>',
             'filledDiamond': f'<path d="M-5 0L-2.5 -2.5L0 0L-2.5 2.5z" {f}/>', 'line': f'<path d="M0 -2.5V2.5" {n}/>'}.get(kind)
    if not shape: return ''
    return f'<marker id="{mid}" markerUnits="strokeWidth" viewBox="-6 -4 8 8" refX="0" refY="0" markerWidth="8" markerHeight="8" orient="auto-start-reverse" overflow="visible">{shape}</marker>'


def _stops(g):
    """SVG stops of a Keynote gradient; an inflection other than one half adds the halfway colour where Keynote puts it."""
    st = g.get('stops') or []; out = []
    for i, p in enumerate(st):
        col, a = snap_col(p.get('color')); out.append((p.get('fraction', 0), col or '#000000', a))
        if i + 1 < len(st) and abs(p.get('inflection', 0.5) - 0.5) > 0.01:
            c2, a2 = snap_col(st[i + 1].get('color')); c2 = c2 or '#000000'
            mix = '#%02X%02X%02X' % tuple((int((col or '#000000')[k:k + 2], 16) + int(c2[k:k + 2], 16)) // 2 for k in (1, 3, 5))
            f = p.get('fraction', 0) + p.get('inflection', 0.5) * (st[i + 1].get('fraction', 1) - p.get('fraction', 0))
            out.append((f, mix, (a + a2) / 2))
    return ''.join(f'<stop offset="{num(f, 4)}" stop-color="{c}"' + (f' stop-opacity="{num(a)}"' if a < 0.999 else '') + '/>' for f, c, a in out)


def grad_def(fill, w, h, gid):
    """<linearGradient>/<radialGradient> for a Keynote gradient fill over a w x h box (user space of that box)."""
    g = fill.get('gradient') or {}; fl = g.get('flavor') or {}; stops = _stops(g)
    op = g.get('opacity', 1)
    if fl.get('kind') == 'radial':
        r = fl['radial']; bw, bh = r['baseNaturalSize']['width'] or w, r['baseNaturalSize']['height'] or h
        sx, sy = r['startPoint']['x'], r['startPoint']['y']; ex, ey = r['endPoint']['x'], r['endPoint']['y']
        rad = math.hypot(ex - sx, ey - sy)
        return (f'<radialGradient id="{gid}" gradientUnits="userSpaceOnUse" cx="{num(sx)}" cy="{num(sy)}" r="{num(rad)}" '
                f'gradientTransform="scale({num(w / bw, 5)} {num(h / bh, 5)})">{stops}</radialGradient>'), op
    li = fl.get('linear') or {}
    if li.get('startPoint') and li.get('endPoint') and li.get('baseNaturalSize'):
        bw, bh = li['baseNaturalSize']['width'] or w, li['baseNaturalSize']['height'] or h
        x1, y1 = li['startPoint']['x'] * w / bw, li['startPoint']['y'] * h / bh
        x2, y2 = li['endPoint']['x'] * w / bw, li['endPoint']['y'] * h / bh
    else:                                                     # an angle, counterclockwise from left-to-right, across the whole box
        a = math.radians(li.get('angle', 0)); dx, dy = math.cos(a), -math.sin(a)
        L = abs(w * dx) + abs(h * dy); cx, cy = w / 2, h / 2
        x1, y1, x2, y2 = cx - dx * L / 2, cy - dy * L / 2, cx + dx * L / 2, cy + dy * L / 2
    return f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{num(x1)}" y1="{num(y1)}" x2="{num(x2)}" y2="{num(y2)}">{stops}</linearGradient>', op


def fill_bg(fill, w, h, gid):
    """CSS background for any fill of a box: colour, gradient (as an SVG picture) or picture."""
    if not fill: return None
    k = fill.get('kind')
    if k == 'color':
        c, a = snap_col(fill.get('color')); return css_col(c, a) if c else None
    if k == 'gradient':
        d, op = grad_def(fill, w, h, gid)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{num(w)}" height="{num(h)}" viewBox="0 0 {num(w)} {num(h)}" preserveAspectRatio="none">'
               f'<defs>{d}</defs><rect width="100%" height="100%" fill="url(#{gid})"' + (f' fill-opacity="{num(op)}"' if op < 0.999 else '') + '/></svg>')
        return "url('data:image/svg+xml," + svg.replace('%', '%25').replace('#', '%23').replace('"', '%22').replace("'", '%27').replace('<', '%3C').replace('>', '%3E') + "') 0 0 / 100% 100% no-repeat"
    if k == 'image': return image_fill_css(fill)
    return None


def fill_paint(fill, w, h, gid):
    """(defs, fill attributes) to paint an SVG path with any fill; None when it cannot be."""
    k = (fill or {}).get('kind')
    if k == 'color':
        c, a = snap_col(fill.get('color')); return '', f'fill="{c}"' + (f' fill-opacity="{num(a)}"' if a < 0.999 else '')
    if k == 'gradient':
        d, op = grad_def(fill, w, h, gid); return d, f'fill="url(#{gid})"' + (f' fill-opacity="{num(op)}"' if op < 0.999 else '')
    if k == 'image':
        css = image_fill_css(fill)
        if not css: return None
        im = fill.get('image') or {}; r = ((im.get('resource') or {}).get('indirect') or {}); a = ASSETS.get(r.get('identifier') or r.get('filename'))
        t = im.get('technique', 'stretch')
        par = {'stretch': 'none', 'scaleToFill': 'xMidYMid slice', 'scaleToFit': 'xMidYMid meet'}.get(t, 'xMidYMid slice')
        d = (f'<pattern id="{gid}" patternUnits="userSpaceOnUse" width="{num(w)}" height="{num(h)}">'
             f'<image data-src="{a["file"]}" width="{num(w)}" height="{num(h)}" preserveAspectRatio="{par}"/></pattern>')
        return d, f'fill="url(#{gid})"'
    return None


def emit_shape(s, o, battr):
    b = o['b']; fill = b.get('fill'); stroke = b.get('stroke') or {}; path = path_of(o); extra = common(o)
    sk = stroke.get('kind') == 'line'
    if sk:
        ln = stroke['line']; scol, _ = snap_col(ln.get('color')); scol = scol or '#000000'; wd = ln.get('width', 1)
        dash = {'shortDash': f' stroke-dasharray="{num(wd * 2)} {num(wd * 2)}"', 'mediumDash': f' stroke-dasharray="{num(wd * 4)} {num(wd * 3)}"',
                'longDash': f' stroke-dasharray="{num(wd * 8)} {num(wd * 4)}"', 'roundDash': f' stroke-dasharray="0 {num(wd * 2)}" stroke-linecap="round"'}.get(ln.get('pattern', 'solid'), '')
    conn = o['type'] == 'connectionLine'
    if conn or (sk and not fill and cmds(path) == 'ML'):
        if conn:
            A, Cq, B = o.get('conn') or conn_trace(o)                   # the part Keynote draws, outside the objects it joins
            P = [A, B]
            b = dict(b, head=b['head'].get('lineEnd', 'none'), tail=b['tail'].get('lineEnd', 'none'))
        else:
            t = path.replace(',', ' ').split(); pts = [(float(t[1]), float(t[2])), (float(t[4]), float(t[5]))]
            w, h = o['w'], o['h']
            local = all(-1 <= p[0] <= w + 1 and -1 <= p[1] <= h + 1 for p in pts)
            P = pts if (o.get('angle') or not local) else [(o['x'] + p[0], o['y'] + p[1]) for p in pts]      # a turned line's end points are given on the slide itself
        x0 = min(P[0][0], P[1][0]); y0 = min(P[0][1], P[1][1])
        bw = max(1, abs(P[0][0] - P[1][0])); bh = max(1, abs(P[0][1] - P[1][1]))
        if conn: x0, y0, bw, bh = o['x'], o['y'], max(1, o['w']), max(1, o['h'])       # a curve's frame: its bounds
        mk = ''; defs = ''
        for end, key in (('start', 'tail'), ('end', 'head')):
            if b.get(key, 'none') != 'none':
                mid = 'a' + o['uuid'][:8] + end[0]
                mdef = marker(b.get(key), mid, scol)
                if mdef: defs += mdef; mk += f' marker-{end}="url(#{mid})"'
        return (f'<svg{attr("ln", style(left=x0, top=y0, width=bw, height=bh, **extra), battr)}>{"<defs>" + defs + "</defs>" if defs else ""}'
                + (f'<path d="M{num(P[0][0]-x0)} {num(P[0][1]-y0)}Q{num(Cq[0]-x0)} {num(Cq[1]-y0)} {num(P[1][0]-x0)} {num(P[1][1]-y0)}" fill="none"'
                   if conn and (b.get('lineType') or {}).get('kind') == 'curved' else
                   f'<line x1="{num(P[0][0]-x0)}" y1="{num(P[0][1]-y0)}" x2="{num(P[1][0]-x0)}" y2="{num(P[1][1]-y0)}"')
                + f' stroke="{scol}" stroke-width="{num(wd)}"{dash}{mk}/></svg>')
    if not fill and not sk: return ''
    col, alpha = snap_col(fill.get('color')) if fill and fill.get('kind') == 'color' else (None, 1)
    gid = 'g' + o['uuid'][:8]
    sh = shadow_css(b.get('shadow'))
    if is_rect(o) or radius_of(o):
        st = dict(left=o['x'], top=o['y'], width=o['w'], height=o['h'])
        place(o, st)
        bgv = fill_bg(fill, o['w'], o['h'], gid)
        if bgv: st['background'] = bgv
        if radius_of(o): st['border_radius'] = radius_of(o)
        if sk: st['outline'] = f"{num(wd)}px {'dashed' if dash else 'solid'} {scol}"; st['outline_offset'] = -wd / 2
        if sh: st['box_shadow'] = sh
        st.update(extra)
        return f'<div{attr("r", style(**st), battr)}></div>'
    # any other outline: drawn as it is
    st = dict(left=o['x'], top=o['y'], width=max(1, o['w']), height=max(1, o['h']), **extra)
    place(o, st)
    if sh: st['filter'] = f'drop-shadow({sh})'
    pt = fill_paint(fill, o['w'], o['h'], gid) if fill else ('', 'fill="none"')
    defs, fa = pt if pt else ('', 'fill="none"')
    sa = f' stroke="{scol}" stroke-width="{num(wd)}"{dash}' if sk else ''
    return f'<svg{attr("sh", style(**st), battr)}>{"<defs>" + defs + "</defs>" if defs else ""}<path d="{esc(path)}" {fa}{sa}/></svg>'


def emit_image(s, o, battr):
    b = o['b']; r = (b.get('resource') or {}).get('indirect', {}); a = ASSETS.get(r.get('identifier') or r.get('filename'))
    if not a:
        W(f"slide {s['n']}: picture {r.get('filename')} not found"); return ''
    st = dict(left=o['x'], top=o['y'], width=o['w'], height=o['h'])
    place(o, st)
    st.update(common(o))
    sh = shadow_css(b.get('shadow'))
    if sh: st['filter'] = f'drop-shadow({sh})'
    stroke = b.get('stroke') or {}
    if stroke.get('kind') == 'line':
        c3, _ = snap_col(stroke['line'].get('color')); st['outline'] = f"{num(stroke['line'].get('width', 1))}px solid {c3}"
    elif stroke.get('kind') not in (None, 'empty'): W(f"slide {s['n']}: a picture frame is not converted")
    m = b.get('mask')
    if m and m.get('geometry') and o['kind'] != 'movie':
        mg = m['geometry']; mx, my, mw, mh = mg['position']['x'], mg['position']['y'], mg['size']['width'], mg['size']['height']
        if max(abs(mx - o['x']), abs(my - o['y']), abs(mw - o['w']), abs(mh - o['h'])) > 0.5:
            outer = dict(left=mx, top=my, width=mw, height=mh, **{k: v for k, v in st.items() if k in ('opacity', 'filter', 'outline')})
            inner = style(left=o['x'] - mx, top=o['y'] - my, width=o['w'], height=o['h'], transform='scaleX(-1)' if o.get('flip') else None)
            return f'<div{attr("crop", style(**outer), battr)}><img data-src="{a["file"]}" style="{inner}"></div>'
    if o['kind'] == 'movie' and a['file'].lower().endswith('.gif'):          # an animated GIF: a browser plays it as a picture
        return f'<img data-src="{a["file"]}"{attr(None, style(**st), battr)}>'
    if o['kind'] == 'movie':
        po = b.get('playbackOptions') or {}
        if po.get('loopOption', 'none') != 'none': battr += ' data-loop="1"'
        if not battr.strip().startswith('data-build'): W(f"slide {s['n']}: the movie has no Start Movie build: it shows its poster and does not play")
        return f'<video data-src="{a["file"]}"' + (f' data-poster="{a["poster"]}"' if a.get('poster') else '') + f'{attr(None, style(**st), battr)}></video>'
    return f'<img data-src="{a["file"]}"{attr(None, style(**st), battr)}>'


EQINDEX = jload(os.path.join(OUT, 'eq', 'index.json'), {})


def emit_equation(s, o, battr):
    """An equation standing on the slide by itself: its LaTeX, sized and placed so that it covers the frame Keynote gave it."""
    ad = o['ad']; tex = ad['tex'].strip(); e = EQINDEX.get(tex)
    fs = ad.get('eqsize') or 12; f = DEFAULT
    x0, y0 = (rot_frame(o)[:2] if o.get('angle') else (o['x'], o['y']))      # a turned one: its frame before turning
    top = y0
    if e and e.get('w'):
        fs = o['w'] / (1.23 * e['w'])                                  # so wide that it fills the frame
        top = y0 + e['h'] * 1.23 * fs - (f['asc'] + (f['lh'] - f['asc'] - f['desc']) / 2) * fs
    col = hexcol(*ad['eqcolor']) if ad.get('eqcolor') and hexcol(*ad['eqcolor']) != '#000000' else None
    if o.get('angle'):                                                 # turned about the middle of its frame, as Keynote does
        outer = dict(left=x0, top=y0, width=o['w'], height=o['h'], transform=f'rotate({num(-o["angle"], 1)}deg)', **common(o))
        inner = style(position='absolute', left=0, top=top - y0, font_size=round(fs, 2), color=col)
        return f'<div{attr("eqt", style(**outer), battr)}><div class="t l" style="{inner}">&#8203;<span class="tex">{esc(tex)}</span></div></div>'
    st = dict(left=x0, top=top, font_size=round(fs, 2), color=col, **common(o))
    return f'<div{attr("t l", style(**st), battr)}>&#8203;<span class="tex">{esc(tex)}</span></div>'


def chart_colors(n, box, horiz, k):
    """the colours of a chart's first k series, as Keynote drew them on slide n (its exported picture): the strongest colours in
    the plot area, in the order they first appear across it"""
    try:
        from PIL import Image
        f = sorted(glob.glob(os.path.join('kn_png', '*.%03d.png' % n)))
        if not f: return []
        im = Image.open(f[0]).convert('RGB'); x, y, w, h = [int(round(v)) for v in box]
        im = im.crop((max(0, x), max(0, y), min(1920, x + w), min(1080, y + h)))
        if horiz: im = im.transpose(Image.Transpose.ROTATE_90)
        W_, H_ = im.size; px_ = im.load(); seen = []; cnt = collections.Counter()
        for i in range(0, W_, 2):
            for j in range(0, H_, 3):
                r, g, b = px_[i, j]
                if max(r, g, b) - min(r, g, b) < 60 or min(r, g, b) > 140: continue   # greys, black, white, pastel plot fills: grid, labels, background
                q = (r // 24 * 24, g // 24 * 24, b // 24 * 24); cnt[q] += 1
                if q not in seen: seen.append(q)
        tot = sum(cnt.values()) or 1; allpx = len(range(0, W_, 2)) * len(range(0, H_, 3))
        bgq = [q for q in seen if cnt[q] > 0.15 * allpx]                     # the plot area's own fill, not a series
        common_ = [q for q in seen if cnt[q] >= 30 and q not in bgq and all(sum(abs(a - b) for a, b in zip(q, o)) > 40 for o in bgq)]
        out = []
        for q in common_:
            if all(sum(abs(a - b) for a, b in zip(q, o)) > 60 for o in out): out.append(q)
            if len(out) >= k: break
        return ['#%02X%02X%02X' % tuple(min(255, v + 12) for v in q) for q in out]
    except Exception: return []


def chart_attr(s, o, left, top):
    """data-chart: a chart's type and data, so the talk can redraw it once the data is edited (and html2key can carry it back)"""
    c = CHARTS.get(str((o.get('ad') or {}).get('id')))
    if not c: return ''
    nser = len(c['rows'] if c.get('dir') != 2 else c['cols'])
    d = dict(type=c['type'], rows=c['rows'], cols=c['cols'], data=c['data'], dir=c.get('dir'), box=[round(o['x'] - left, 1), round(o['y'] - top, 1), round(o['w'], 1), round(o['h'], 1)],
             colors=(c['colors'][:max(1, nser)] if c.get('colors') and all(c['colors'][:max(1, nser)]) and len(c['colors']) >= nser else
                     chart_colors(s['n'], (o['x'], o['y'], o['w'], o['h']), 'bar' in c['type'].lower() and 'column' not in c['type'].lower(), max(1, nser)) if isinstance(s['n'], int) else []))
    if isinstance(s['n'], int): d.update(chart_look(s['n'], (o['x'], o['y'], o['w'], o['h']), left, top, d['colors']))
    j = html.escape(json.dumps(d, separators=(',', ':')), quote=True)
    return f' data-chart="{j}" data-chart0="{j}"'


def chart_look(n, box, left, top, colors):
    """how Keynote drew a chart, measured on its picture of slide n (all in the talk object's own pixels): the plot area (its
    rectangle and fill), the room its axis labels take, where its legend is, whether values are written on the bars, and the
    colour and size of its labels"""
    try:
        from PIL import Image
        f = sorted(glob.glob(os.path.join('kn_png', '*.%03d.png' % n)))
        if not f: return {}
        im = Image.open(f[0]).convert('RGB'); px_ = im.load(); out = {}
        bx0, by0 = int(max(0, box[0])), int(max(0, box[1])); bx1, by1 = int(min(1920, box[0] + box[2])), int(min(1080, box[1] + box[3]))
        near = lambda a, b, t=18: abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2]) <= t
        hexc = lambda q: '#%02X%02X%02X' % q
        X0, Y0, X1, Y1 = max(0, bx0 - 40), max(0, by0 - 40), min(1920, bx1 + 40), min(1080, by1 + 40)
        ring = collections.Counter(px_[i, j] for i in range(X0, X1, 4) for j in (Y0, Y1 - 1)) + collections.Counter(px_[i, j] for j in range(Y0, Y1, 4) for i in (X0, X1 - 1))
        sbg = ring.most_common(1)[0][0]; out['slidebg'] = hexc(sbg)
        sc = [tuple(int(c[k:k + 2], 16) for k in (1, 3, 5)) for c in colors or [] if c]
        isser = lambda q: any(near(q, c, 90) for c in sc)
        ink = lambda q: not near(q, sbg, 60) and not isser(q) and sum(q) < 500
        cnt = collections.Counter(px_[i, j] for i in range(bx0, bx1, 3) for j in range(by0, by1, 3)); tot = sum(cnt.values()) or 1
        fill = sbg
        for q, k in cnt.most_common(3):                                   # the chart's own background: a big field of one colour
            if k / tot < 0.12 or near(q, sbg) or isser(q): continue
            fill = q; out['plotbg'] = hexc(q); break
        plot = [bx0, by0, bx1, by1]                                       # Keynote's chart frame is its plot area; labels, titles and legend lie around it
        if not plot: return out
        # the plot's bottom edge is the category axis; its labels hang below it, the value labels stand left of it
        p0, q0, p1, q1 = plot
        out['plot'] = [round(p0 - left, 1), round(q0 - top, 1), p1 - p0, q1 - q0]
        def run(seq, has, lead=50, gap_=12):                              # how far the labels reach: the first ink within lead, to a gap
            seen, gap, last = False, 0, None
            for k_, v in enumerate(seq):
                if has(v): seen, gap, last = True, 0, k_
                elif seen:
                    gap += 1
                    if gap > gap_: break
                elif k_ > lead: break
            return (last + 1) if last is not None else 0
        H_ = max(1, q1 - q0)
        def lab_col(i):                                                    # value labels: short items; an axis title is one long column of ink
            r = [j for j in range(q0, q1, 2) if ink(px_[i, j])]
            return bool(r) and len(r) * 2 < 0.35 * H_
        out['axw'] = 6 + run(range(p0 - 6, max(0, p0 - 260), -1), lab_col, gap_=10)
        out['cath'] = 6 + run(range(q1 + 6, min(1080, q1 + 200)), lambda j: any(ink(px_[i, j]) for i in range(p0, p1, 2)))
        if sc:                                                             # the legend: small squares of the series' colours
            sw = [(i, j, k_) for i in range(max(0, p0 - 150), min(1920, p1 + 150), 2) for j in range(max(0, q0 - 150), min(1080, q1 + 60), 2)
                  for k_, c in enumerate(sc) if near(px_[i, j], c, 90)]
            bands = collections.defaultdict(set)                           # the legend: the highest band of rows holding most series' colours
            for i, j, k_ in sw: bands[j // 20].add(k_)
            hit = sorted(b for b, ks in bands.items() if len(ks) >= 2) if len(sc) >= 2 else []
            if hit:
                b0 = hit[0]; pts = [(i, j) for i, j, _ in sw if b0 * 20 - 20 <= j < b0 * 20 + 40]
                ly0, ly1 = min(j for _, j in pts), max(j for _, j in pts)
                lx0, lx1 = min(i for i, _ in pts), max(i for i, _ in pts)
                bgl = lambda j: fill if (q0 <= j <= q1 and p0 <= lx0 <= p1) else sbg
                xe = lx1
                for i in range(lx1, min(1920, p1 + 150)):                  # through the last series' name: to a gap of 40 px
                    if any(not near(px_[i, j], bgl(j), 40) for j in range(ly0, ly1 + 1, 2)): xe = i
                    elif i - xe > 40: break
                if ly1 - ly0 < 70: out['legend'] = [round(lx0 - 8 - left, 1), round(ly0 - 10 - top, 1), xe - lx0 + 18, ly1 - ly0 + 22]
            best = None                                                    # numbers on the bars: ink just above the highest bar, or inside its top
            for i in range(p0, p1, 2):
                for j in range(q0, q1, 2):
                    if isser(px_[i, j]) and all(near(px_[i, jj], px_[i, j], 30) for jj in range(j, min(1079, j + 60), 6)):
                        if best is None or j < best[1]: best = (i, j, px_[i, j])
                        break
            if best:
                bi, bj, bc = best
                above = [(i, j) for i in range(bi - 30, bi + 30) for j in range(bj - 45, bj - 3) if 0 <= i < 1920 and 0 <= j < 1080 and ink(px_[i, j])]
                inside = [(i, j) for i in range(bi - 6, bi + 30) for j in range(bj + 4, bj + 45) if 0 <= i < 1920 and 0 <= j < 1080
                          and not near(px_[i, j], bc, 60) and sum(px_[i, j]) > 600]
                lab = above if len(above) > 25 else inside if len(inside) > 25 else None
                if lab:
                    out['labels'] = 'out' if lab is above else 'in'
                    if lab is above: out['ink'] = hexc(collections.Counter(px_[i, j] for i, j in above).most_common(1)[0][0])
                    hgt = max(j for _, j in lab) - min(j for _, j in lab) + 1
                    out['vsize'] = round(hgt / 0.72, 1)                    # digits stand a cap height tall
        if out.get('cath'):                                                # category labels: their ink's height (letters with ascenders)
            jj = [j for j in range(q1 + 6, q1 + out['cath']) if any(ink(px_[i, j]) for i in range(p0, p1, 2))]
            first = [j for j in jj if j - jj[0] < 60]
            if first:
                out['size'] = round(min(60, max(10, (max(first) - min(first) + 1) / 0.95)), 1)
                out.setdefault('ink', hexc(collections.Counter(px_[i, j] for i in range(p0, p1, 2) for j in first if ink(px_[i, j])).most_common(1)[0][0]))
        return out
    except Exception: return {}


def emit_picture(s, o, battr):
    """An object that could not be converted: Keynote's own picture of it, if we have one yet."""
    fb = FALLBACK.get(o['uuid'])
    if not fb:
        NEED[o['uuid']] = dict(slide=s['n'], why=o['pic'], root=o.get('root'), top=o.get('top')); return ''
    if o.get('angle'):
        a = math.radians(o['angle']); bw = abs(o['w'] * math.cos(a)) + abs(o['h'] * math.sin(a)); bh = abs(o['w'] * math.sin(a)) + abs(o['h'] * math.cos(a))
    else: bw, bh = o['w'], o['h']
    if fb.get('page'):
        # Keynote printed this slide with only its unconvertible objects on it: show the part of that page where this object is
        m = 8 + max(0, ((o['b'].get('shadow') or {}).get('dropShadow') or {}).get('radius', 0) * 2)
        if o['kind'] == 'chart': m = max(m, 220)          # a chart's axis labels, axis titles and legend reach well outside its frame
        x0, y0 = max(0, o['x'] - m), max(0, o['y'] - m); x1, y1 = min(1920, o['x'] + bw + m), min(1080, o['y'] + bh + m)
        st = dict(left=x0, top=y0, width=x1 - x0, height=y1 - y0, **common(o))
        ca = chart_attr(s, o, x0, y0) if o['kind'] == 'chart' else ''
        return f'<div{attr("pic", style(**st), battr + ca)}><img data-src="{fb["file"]}" style="left:{px(-x0)};top:{px(-y0)}"></div>'
    st = dict(left=o['x'] + bw / 2 - fb['w'] / 2, top=o['y'] + bh / 2 - fb['h'] / 2, width=fb['w'], height=fb['h'])
    ca = chart_attr(s, o, st['left'], st['top']) if o['kind'] == 'chart' else ''
    return f'<img data-src="{fb["file"]}"{attr(None, style(**st), battr + ca)}>'


def emit_obj(s, oi, o, battrs):
    whole = battrs[-1] if battrs else ''
    if o.get('pic'):
        W(f"slide {s['n']}: {o['pic']} shown as a picture")
        return emit_picture(s, o, whole)
    T = TEXT.get((s['n'], oi))
    if o.get('risky') and isinstance(s['n'], int) and 'x' in o:
        NEED[o['uuid']] = dict(slide=s['n'], why=o['kind'] + ' (in case it does not match)', root=o.get('root'), top=o.get('top'), candidate=True)
        if o['type'] == 'connectionLine':
            e0, e1 = o['b']['tail']['endPoint'], o['b']['head']['endPoint']
            bx = dict(x=min(e0['x'], e1['x']), y=min(e0['y'], e1['y']), w=abs(e0['x'] - e1['x']), h=abs(e0['y'] - e1['y']))
        elif o.get('angle'):
            a_ = math.radians(o['angle']); bx = dict(x=o['x'], y=o['y'], w=abs(o['w'] * math.cos(a_)) + abs(o['h'] * math.sin(a_)), h=abs(o['w'] * math.sin(a_)) + abs(o['h'] * math.cos(a_)))
        else: bx = dict(x=o['x'], y=o['y'], w=o['w'], h=o['h'])
        TABLE_OUT.append(dict(uuid=o['uuid'], slide=s['n'], **bx))
    if o['type'] == 'connectionLine': return emit_shape(s, o, whole)
    if o['kind'] == 'table':
        if isinstance(s['n'], int): NEED[o['uuid']] = dict(slide=s['n'], why='table (in case it does not match)', root=o.get('root'), top=o.get('top'), candidate=True)
        return emit_table(s, o, whole)
    if o['kind'] == 'equation' and o['type'] == 'image': return emit_equation(s, o, whole)
    if o['kind'] in ('image', 'movie') and o['type'] in ('image', 'movie'): return emit_image(s, o, whole)
    if o['type'] in ('shape', 'textbox'):
        if T and (kindof(o) != 'shape' or is_rect(o) or radius_of(o)): return emit_text(s, oi, o, T, battrs)
        h = emit_shape(s, o, whole)
        if T:                                              # an outline with text on it: the outline, then the text as a box of its own
            T2 = dict(T, kind='text'); h += '\n  ' + emit_text(s, oi, o, T2, battrs)
        return h
    if T: return emit_text(s, oi, o, T, battrs)
    if 'x' in o and o['type'] != 'genericCanvasObject' and not (o['type'] in ('shape', 'textbox')):
        W(f"slide {s['n']}: a {o['kind']} object was left out (not understood)")
    return ''


def slug(name): return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or 'layout'


KMAP = {}                                                 # Keynote object id -> what it was when converted (for html2key)
out = ['<!-- Layouts: what every slide of that kind starts with. -->']
bgs = collections.defaultdict(collections.Counter)
for s in S:
    col, a = snap_col((s.get('bg') or {}).get('color')) if (s.get('bg') or {}).get('kind') == 'color' else (None, 1)
    bgs[s['layout']][col or '#FFFFFF'] += 1
LAYOUT_BG = {k: v.most_common(1)[0][0] for k, v in bgs.items()}
for name in sorted(LAYOUT_BG):
    out.append(f'<template data-layout="{slug(name)}">')
    out.append(f'  <div class="bg"{"" if LAYOUT_BG[name] == "#FFFFFF" else " style=" + chr(34) + "background:" + LAYOUT_BG[name] + chr(34)}></div>')
    fake = dict(n='layout ' + name)
    for o in flat(LAYOUTS.get(name, [])):
        if o['type'] in ('genericCanvasObject', 'textbox') or 'x' not in o: continue           # placeholders
        if o['type'] == 'shape' and not o['b'].get('fill') and (o['b'].get('stroke') or {}).get('kind', 'empty') == 'empty': continue
        o['pic'] = why_picture(dict(o, text=''))
        h = emit_picture(fake, o, '') if o['pic'] else (emit_image(fake, o, '') if o['type'] == 'image' else emit_shape(fake, o, ''))
        if h: out.append('  ' + h)
    out.append('</template>')
out.append('')
prev_tr = None
for s in S:
    if s['skipped']:
        W(f"slide {s['n']} is skipped in Keynote: left out"); continue
    attrs = [f'data-layout="{slug(s["layout"])}"']
    t = prev_tr
    if t and t.get('effect') and t['effect'] != 'none':
        kind = 'magic-move' if 'magic-move' in t['effect'] else 'dissolve'
        if 'magic-move' not in t['effect'] and 'dissolve' not in t['effect']: W(f"transition '{t['effect'].replace('apple:', '')}' plays as a dissolve (into slide {s['n']})")
        attrs += [f'data-enter="{kind}"', f'data-duration="{num(t.get("duration") or 1)}"']
        if t.get('automatic'): attrs.append(f'data-auto="{num(t.get("delay") or 0)}"')
    prev_tr = s['transition']
    sb = s.get('bg') or {}
    bg, _ = snap_col(sb.get('color')) if sb.get('kind') == 'color' else (None, 1)
    if sb.get('kind') in ('gradient', 'image') or (bg and bg != LAYOUT_BG[s['layout']]):
        v = fill_bg(sb, 1920, 1080, 'bg%d' % s['n'])
        if v: attrs.append('data-bg="%s"' % html.escape(v, quote=True))                    # the slide's own background, under the layout's objects
        else: W(f"slide {s['n']}: its {sb.get('kind')} background could not be converted")
    battrs = build_attrs(s)
    out.append(f'<!-- {s["n"]} -->')
    if s.get('id'): attrs.append(f'data-k="{s["id"]}"')
    out.append(f'<section class="slide" {" ".join(attrs)}>')
    for oi, o in enumerate(s['flat']):
        did = str((o.get('ad') or {}).get('id'))
        if not any(did + x in battrs for x in ('', ':out', ':act')) and o.get('gid') is not None: did = str(o['gid'])      # a build on its group
        ba = list(battrs.get(did, []))
        for x in (':out', ':act'):                          # it also leaves, or moves: that goes on the whole object
            if battrs.get(did + x):
                if ba: ba[-1] += battrs[did + x][-1]
                else: ba = [battrs[did + x][-1]]
        h = emit_obj(s, oi, o, ba)
        if ba and not h and not o.get('pic'): W(f"slide {s['n']}: a build's object was not converted")
        if h and o.get('uuid'):                            # every element made from a Keynote object carries its id, for the way back
            h = re.sub(r'(^|\n  )<(\w+)', lambda m: '%s<%s data-k="%s"' % (m.group(1), m.group(2), o['uuid']), h)
            T = TEXT.get((s['n'], oi)); st_ = o.get('st') or {}
            KMAP[o['uuid']] = dict(slide=s.get('id'), n=s['n'], did=(o.get('ad') or {}).get('id'), kind=o['kind'], type=o['type'], ph=o.get('ph'), group=o.get('gid'),
                                   x=o.get('x'), y=o.get('y'), w=o.get('w'), h=o.get('h'), angle=o.get('angle') or 0, flip=bool(o.get('flip')),
                                   pic=bool(o.get('pic')), text=o.get('text') if T else None, lines=[r['r'] for r in T['lines']] if T else None,
                                   fmt=[[r['start'], r['end'], r['f'].get('fontName'), r['f'].get('fontSize'), bool(r['f'].get('bold')), bool(r['f'].get('italic'))]
                                        for r in st_.get('runs') or []] if T else None)
        if h: out.append('  ' + h)
    if s['notes'].strip(): out.append(f'  <aside class="notes">{esc(s["notes"].strip())}</aside>')
    out.append('</section>')
    out.append('')
os.makedirs(OUT, exist_ok=True)
open(os.path.join(OUT, 'slides.html'), 'w', encoding='utf-8').write('\n'.join(out))

# ---------------------------------------------------------------- theme, fonts, emoji
rh_css = ['.body > .%s + .%s { margin-top: calc(%s * var(--k)); }' % (a.replace(' ', '.'), b.replace(' ', '.'), px(v)) for (a, b), v in sorted(RH.items()) if abs(v) >= 0.05]
BUL = jload('bullet.json', [0.437, 0.506, 0.229])
theme = open(os.path.join(LIB, 'theme.tmpl.css'), encoding='utf-8').read()
T_ = TITLE or (396.6, 1475.9, 'right', 83.5, 24.4, '#FFFFFF', DEFAULT_FID)
tcss = style(**face_css(T_[6], DEFAULT_FID, True)[1]) if T_[6] != DEFAULT_FID else ''
rep = {'@FONT@': DEFAULT['css'], '@WEIGHT@': str(DEFAULT.get('cssweight', 400)), '@FSTYLE@': 'italic' if DEFAULT['italic'] else 'normal', '@LH@': num(DEFAULT['lh'], 3),
       '@TITLE_X@': px(T_[0]), '@TITLE_W@': px(T_[1]), '@TITLE_ALIGN@': T_[2], '@TITLE_SIZE@': px(T_[3]), '@TITLE_TOP@': px(T_[4]), '@TITLE_COLOR@': T_[5], '@TITLE_FACE@': (tcss + ';') if tcss else '',
       '@BODY_X@': px(BODY_X), '@BODY_W@': px(BODY_W), '@L2_INDENT@': px(IND.get('l2', 70)), '@BOX_PAD@': px(BOX_PAD),
       '@CELLS@': '\n'.join('.tb td.%s { %s; }' % (v, k.replace(';', '; ').replace(':', ': ')) for k, v in CELLCSS.items()),
       '@BUL_X@': num(BUL[0], 3), '@BUL_Y@': num(BUL[1], 3), '@BUL_D@': num(BUL[2], 3), '@RHYTHM@': '\n'.join(rh_css)}
for k, v in rep.items(): theme = theme.replace(k, v)
open(os.path.join(OUT, 'theme.css'), 'w', encoding='utf-8').write(theme)
F.build(os.path.join(OUT, 'fonts'), CHARS)
os.makedirs(os.path.join(OUT, 'assets'), exist_ok=True)
for ch, p in EMOJI.items():
    if not os.path.exists(os.path.join(OUT, p)): fonts.emoji_png(ch, os.path.join(OUT, p))
for w in F.warn: W(w)
json.dump(check, open('check.json', 'w'))
json.dump([dict(n=n, oi=oi, kind=T['kind'], scale=T['scale'], cls=r.get('cls'), l=r['l'], g=r['g'], B=r['B'], size=r['size'], plain=r['plain'],
                tex=[p[2]['tex'] for p in r['pieces'] if p[1] == 'eq'], rot=bool(T['o'].get('angle'))) for (n, oi), T in TEXT.items() for r in T['lines']], open('state.json', 'w'))
json.dump(NEED, open('need.json', 'w'))
json.dump(dict(objects=KMAP, slides=[dict(id=s.get('id'), n=s['n'], layout=s['layout'], skipped=s['skipped']) for s in S]), open('keynote-map.json', 'w'))
json.dump(TABLE_OUT, open('tables.json', 'w'))
json.dump(warn, open('warnings.json', 'w'), indent=0)
print('converted: %d slides, %d text objects, %d lines, %d warnings, %d objects need a picture' % (len(S), len(TEXT), sum(len(T['lines']) for T in TEXT.values()), len(warn), len(NEED)))
