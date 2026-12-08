"""Fonts: find the faces a deck uses, measure text with them, and make the web fonts that go into the talk.

Helvetica Neue cannot be embedded, so its faces become "Deck Sans": TeX Gyre Heros outlines (GUST Font License) given that
Helvetica Neue face's vertical metrics, advance widths and kerning pairs, so text is as long and sits as high as in Keynote.
Families listed in embed-fonts.txt (fonts whose licence allows it, e.g. Lemma Hand, SIL OFL) are embedded as they are, subset.
Any other font is not embedded: the talk names it, and it shows only where that font is installed.
Every face the talk uses is first asked of the computer showing it by its own name (CSS local()): on a Mac that is the very font
Keynote used, in every weight (Helvetica Neue Medium, Light, ...). The embedded stand-in is what other computers show.
"""
import os, json, hashlib, subprocess, glob
from fontTools.ttLib import TTFont, TTCollection
from PIL import Image, ImageDraw, ImageFont

HOME = os.path.expanduser('~')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, 'cache')
INDEX_VERSION = 2
DIRS = ['/System/Library/Fonts', '/System/Library/Fonts/Supplemental', '/Library/Fonts', HOME + '/Library/Fonts']
DECK = dict(asc=.975, desc=.217, lh=1.192)
STANDIN = {'Helvetica Neue': 'Deck Sans', 'Helvetica': 'Deck Helvetica', 'Arial': 'Deck Arial'}      # families shown with TeX Gyre Heros outlines


def embed_ok():
    p = os.path.join(ROOT, 'embed-fonts.txt')
    if not os.path.exists(p): return {'Lemma Hand'}
    return {l.strip() for l in open(p, encoding='utf-8') if l.strip() and not l.startswith('#')}


def index():
    """PostScript name -> {path, idx, family, weight, italic} for every installed font."""
    files = sorted(f for d in DIRS for f in glob.glob(d + '/*') if f.lower().endswith(('.ttf', '.otf', '.ttc', '.otc')))
    sig = hashlib.sha1(json.dumps([INDEX_VERSION] + [(f, os.path.getmtime(f)) for f in files]).encode()).hexdigest()
    os.makedirs(CACHE, exist_ok=True)
    cp = os.path.join(CACHE, 'fontindex.json')
    if os.path.exists(cp):
        c = json.load(open(cp))
        if c.get('sig') == sig: return c['fonts']
    out = {}
    for f in files:
        try:
            fonts = TTCollection(f, lazy=True).fonts if f.lower().endswith(('.ttc', '.otc')) else [TTFont(f, lazy=True)]
        except Exception:
            continue
        for i, t in enumerate(fonts):
            try:
                n = t['name']; ps = n.getDebugName(6)
                fam = n.getDebugName(16) or n.getDebugName(1)
                o = t['OS/2']
                if ps and ps not in out:
                    out[ps] = dict(path=f, idx=i, family=fam, full=n.getDebugName(4) or ps, weight=int(o.usWeightClass), italic=bool(t['head'].macStyle & 2) or bool(o.fsSelection & 1) or 'Italic' in ps or 'Oblique' in ps)
            except Exception:
                pass
    json.dump(dict(sig=sig, fonts=out), open(cp, 'w'))
    return out


class Fonts:
    def __init__(self):
        self.ix = index(); self.faces = {}; self.pil = {}; self.ok = embed_ok(); self.warn = []

    def face(self, name, bold=False, italic=False):
        """The face Keynote draws for a run (font name plus its bold and italic flags)."""
        k = (name, bool(bold), bool(italic))
        if k in self.faces: return self.faces[k]
        f = self.ix.get(name or '')
        if f is None:
            fc = dict(ps=name, family=name or 'sans-serif', weight=700 if bold else 400, italic=bool(italic), path=None, idx=0, css=name or 'sans-serif',
                      embed=None, **DECK)
            self.warn.append(f'font {name!r} is not installed on this Mac: text in it is placed by estimate')
            self.faces[k] = fc; return fc
        # a bold face with bold turned off is drawn by Keynote in the family's regular weight
        wb = bool(bold) or (f['weight'] >= 600 and bold is None); wi = bool(italic) or f['italic']
        if wb != (f['weight'] >= 600) or wi != f['italic']:
            want = f['weight'] if wb == (f['weight'] >= 600) else (700 if wb else 400)     # italic of a Medium is Medium Italic
            cands = [(abs(v['weight'] - want), ps) for ps, v in self.ix.items() if v['family'] == f['family'] and v['italic'] == wi and (v['weight'] >= 600) == wb]
            if cands:
                name = min(cands)[1]; f = self.ix[name]
        fc = dict(ps=name, family=f['family'], weight=f['weight'], italic=f['italic'], path=f['path'], idx=f['idx'], local=[name, f.get('full') or name])
        if f['family'] in STANDIN:
            t = TTFont(f['path'], fontNumber=f['idx'], lazy=True); upm = t['head'].unitsPerEm; h = t['hhea']
            met = DECK if f['family'] == 'Helvetica Neue' else dict(asc=h.ascent / upm, desc=-h.descent / upm, lh=(h.ascent - h.descent + h.lineGap) / upm)
            fc.update(css=STANDIN[f['family']], cssweight=f['weight'], embed='deck', **met)
            if f['weight'] not in (400, 700): self.warn.append(f"{name}: exact on a Mac; elsewhere shown in {STANDIN[f['family']]} {'Bold' if f['weight'] >= 600 else 'Regular'} (the stand-in has two weights)")
        else:
            t = TTFont(f['path'], fontNumber=f['idx'], lazy=True); upm = t['head'].unitsPerEm; h = t['hhea']
            fc.update(css=f['family'], cssweight=f['weight'], asc=h.ascent / upm, desc=-h.descent / upm, lh=(h.ascent - h.descent + h.lineGap) / upm,
                      embed='subset' if f['family'] in self.ok else None)
            if fc['embed'] is None and not f['path'].startswith('/System/'):
                self.warn.append(f"font {f['family']} is not embedded (not listed in embed-fonts.txt): it shows only where it is installed")
        self.faces[k] = fc; return fc

    def width(self, fc, text, size):
        p = self._pil(fc)
        return None if p is None else p.getlength(text) * size / 1000.0

    def ink(self, fc, text, size):
        """(top, bottom) of the ink below the baseline, in px: top is negative."""
        p = self._pil(fc)
        if p is None: return None
        b = p.getbbox(text, anchor='ls')
        return b[1] * size / 1000.0, b[3] * size / 1000.0

    def _pil(self, fc):
        if not fc.get('path'): return None
        k = (fc['path'], fc['idx'])
        if k not in self.pil:
            try: self.pil[k] = ImageFont.truetype(fc['path'], 1000, index=fc['idx'])
            except Exception: self.pil[k] = None
        return self.pil[k]

    # ------------------------------------------------------------------ web fonts
    def _face_for(self, fc, variant):
        """The real face whose widths and metrics the stand-in variant takes: Regular from the 400 face, Bold from the 700 one."""
        ps = _nearest(self.ix, fc['family'], 700 if 'Bold' in variant else 400, 'Italic' in variant) or fc['ps']
        f = self.ix[ps]
        return dict(fc, ps=ps, path=f['path'], idx=f['idx'])

    def _stand_source(self, fc, variant):
        return self._face_for(fc, variant)['ps']

    def build(self, outdir, chars):
        """Write the web fonts for every face used so far, and fonts/index.json."""
        os.makedirs(outdir, exist_ok=True)
        idx = []; done = set()
        # when two faces share a stand-in (Regular and Medium, say), the one nearer the stand-in's weight gives it its widths
        seen = set()
        for fc in sorted(self.faces.values(), key=lambda f: (f.get('css') or '', f.get('cssweight', 400), f.get('italic'))):
            key = (fc.get('css'), fc.get('cssweight', 400), bool(fc.get('italic')))
            if key in seen: continue
            seen.add(key)
            e = dict(family=fc['css'], weight=str(fc.get('cssweight', 400)))
            if fc['italic']: e['style'] = 'italic'
            if fc.get('local'): e['local'] = fc['local']          # the font itself, where installed (any Mac): exact
            if fc['embed'] == 'deck':
                variant = ('Bold' if fc.get('cssweight', 400) >= 600 else '') + ('Italic' if fc['italic'] else '') or 'Regular'
                fn = f"{fc['css'].replace(' ', '')}-{variant}.woff2"
                if fn not in done:
                    cached = os.path.join(CACHE, fn[:-6] + '-from-' + self._stand_source(fc, variant) + '.woff2')
                    if not os.path.exists(cached):
                        if not deck_sans(variant, self._face_for(fc, variant), cached):
                            self.warn.append('TeX Gyre Heros was not found (TeX Live): Helvetica Neue text is not embedded'); idx.append(e); continue
                    open(os.path.join(outdir, fn), 'wb').write(open(cached, 'rb').read()); done.add(fn)
                e['file'] = 'fonts/' + fn
            elif fc['embed'] == 'subset':
                fn = fc['ps'] + '.woff2'
                if fn not in done:
                    from fontTools import subset
                    o = subset.Options(); o.flavor = 'woff2'; o.layout_features = ['*']; o.name_IDs = ['*']; o.notdef_outline = True
                    t = TTFont(fc['path'], fontNumber=fc['idx'])
                    ss = subset.Subsetter(o)
                    rng = [(0x20, 0x7E), (0xA0, 0x17F), (0x2B0, 0x2FF), (0x370, 0x3FF), (0x1D00, 0x1DBF), (0x2000, 0x206F), (0x2070, 0x209F), (0x2100, 0x214F), (0x2190, 0x21FF), (0x2200, 0x22FF), (0x25A0, 0x25FF)]
                    ss.populate(unicodes=sorted({u for a, b in rng for u in range(a, b + 1)} | {ord(c) for c in chars}))
                    ss.subset(t); t.flavor = 'woff2'; t.save(os.path.join(outdir, fn)); done.add(fn)
                e['file'] = 'fonts/' + fn
            elif not fc.get('local'):
                continue
            idx.append(e)
        json.dump(idx, open(os.path.join(outdir, 'index.json'), 'w'), indent=1)
        return idx


def _nearest(ix, family, weight, italic):
    c = [(abs(v['weight'] - weight), ps) for ps, v in ix.items() if v['family'] == family and v['italic'] == italic]
    return min(c)[1] if c else None


def heros(variant):
    name = {'Regular': 'texgyreheros-regular.otf', 'Bold': 'texgyreheros-bold.otf', 'Italic': 'texgyreheros-italic.otf', 'BoldItalic': 'texgyreheros-bolditalic.otf'}[variant]
    for kp in ('kpsewhich', '/Library/TeX/texbin/kpsewhich'):
        try:
            r = subprocess.run([kp, name], capture_output=True, text=True).stdout.strip()
            if r and os.path.exists(r): return r
        except FileNotFoundError:
            pass
    return None


def deck_sans(variant, fc, out):
    """TeX Gyre Heros outlines with the given Helvetica Neue face's vertical metrics, advance widths and kerning pairs."""
    from fontTools.pens.t2CharStringPen import T2CharStringPen
    from fontTools.pens.transformPen import TransformPen
    src = heros(variant)
    if not src: return False
    hn = TTFont(fc['path'], fontNumber=fc['idx'])
    hcm = hn.getBestCmap(); hmtx = hn['hmtx']; hupm = hn['head'].unitsPerEm
    f = TTFont(src); upm = f['head'].unitsPerEm
    cmap = f.getBestCmap(); gs = f.getGlyphSet()
    cs = f['CFF '].cff.topDictIndex[0].CharStrings
    done = set()
    for cp, g in sorted(cmap.items()):
        if g in done or cp not in hcm: continue
        done.add(g)
        new = round(hmtx[hcm[cp]][0] * upm / hupm); old, lsb = f['hmtx'][g]
        if new == old: continue
        dx = round((new - old) / 2)
        pen = T2CharStringPen(new, gs)
        gs[g].draw(TransformPen(pen, (1, 0, 0, 1, dx, 0)))
        c0 = cs[g]; c1 = pen.getCharString(private=c0.private, globalSubrs=c0.globalSubrs)
        if cs.charStringsAreIndexed: cs.charStringsIndex[cs.charStrings[g]] = c1
        else: cs.charStrings[g] = c1
        f['hmtx'][g] = (new, lsb + dx)
    if 'GPOS' in f: del f['GPOS']
    if 'kern' in f: del f['kern']
    rev = {}
    for cp, g in hcm.items(): rev.setdefault(g, cp)
    pairs = []
    for t in (hn['kern'].kernTables if 'kern' in hn else []):
        for (a, b), v in (getattr(t, 'kernTable', None) or {}).items():
            if a in rev and b in rev and rev[a] in cmap and rev[b] in cmap and v:
                pairs.append((cmap[rev[a]], cmap[rev[b]], round(v * upm / hupm)))
    if pairs:
        from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
        fea = 'languagesystem DFLT dflt;\nlanguagesystem latn dflt;\nfeature kern {\n' + ''.join('  pos %s %s %d;\n' % p for p in sorted(set(pairs))) + '} kern;\n'
        addOpenTypeFeaturesFromString(f, fea)
    gap = round((fc['lh'] - fc['asc'] - fc['desc']) * upm)
    asc, desc = round(fc['asc'] * upm), round(fc['desc'] * upm)
    f['hhea'].ascent, f['hhea'].descent, f['hhea'].lineGap = asc, -desc, gap
    o = f['OS/2']
    o.sTypoAscender, o.sTypoDescender, o.sTypoLineGap = asc, -desc, gap
    o.usWinAscent, o.usWinDescent = asc, desc
    o.version = max(o.version, 4); o.fsSelection |= 1 << 7
    for rec in f['name'].names:
        if rec.nameID in (1, 16): rec.string = fc['css']
        elif rec.nameID == 4: rec.string = fc['css'] + ' ' + variant
        elif rec.nameID == 6: rec.string = fc['css'].replace(' ', '') + '-' + variant
    f.flavor = 'woff2'; f.save(out)
    return True


def emoji_png(ch, path):
    font = ImageFont.truetype('/System/Library/Fonts/Apple Color Emoji.ttc', 160)
    im = Image.new('RGBA', (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 0), ch, font=font, embedded_color=True)
    im.save(path)
