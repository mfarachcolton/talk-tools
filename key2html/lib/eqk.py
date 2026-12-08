#!/usr/bin/env python3
"""Use Keynote's own drawing of each equation.

Keynote keeps a PDF of every equation it has drawn. This turns each into the SVG the talk shows, under the name deck.py
would give it, so pack keeps it: the slides show exactly the math Keynote showed.

Keynote shows math 1.23 times larger than the words around it. In an equation with \\text{...} it shows the math 1.21 times
larger and the text at the size of those words, while its stored PDF has both at one size; such equations are therefore drawn
again by Keynote's own equation engine (the eqk tool) with the math and the text each at the size Keynote shows them.

usage: eqk.py DECK.key SRC_DIR   (run in the work folder)
"""
import sys, json, os, re, hashlib, zipfile, subprocess, tempfile

import model
MATH = 1.23                                       # Keynote's math size / the text size (theme.css .tex has the same factor)
TEXT_MATH = 1.21                                  # ... but in an equation holding \text{...}, measured on Keynote's slides: math 1.21, text 1
TEXTY = re.compile(r'\\(text|mbox|textbf|textit|textrm|textsf|texttt|mathrm\{[^}]*\s)')


def eqk_tool():
    """The eqk program (Keynote's equation engine, see tools/eqk.m), or None."""
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.environ.get('EQK'), os.path.join(here, '..', 'bin', 'eqk'), os.path.join(here, '..', 'tools', 'eqk'),
              os.path.expanduser('~/.claude/key2html/bin/eqk')):
        if p and os.access(p, os.X_OK): return p
    return None


def font_of(e):
    """The font of the words around the equation: \\text{...} is set in it."""
    f = e.get('runFont') or e.get('font') or 'HelveticaNeue'
    if e.get('runBold') and 'Bold' not in f: f = (f.split('-')[0] + '-Bold')
    return f


def to_svg(pdf, k):
    """Keynote's PDF of an equation -> SVG text and page size (pt)."""
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, 'a.svg')
        subprocess.run(['pdftocairo', '-svg', pdf, out], check=True, capture_output=True)
        svg = open(out, encoding='utf-8').read()
    svg = re.sub(r'<\?xml.*?\?>\s*', '', svg, flags=re.S)
    mm = re.search(r'<svg[^>]*?width="([\d.]+)(?:pt)?"\s+height="([\d.]+)(?:pt)?"', svg)
    pw, ph = float(mm.group(1)), float(mm.group(2))
    svg = re.sub(r'(<svg[^>]*?)\s+width="[^"]*"\s+height="[^"]*"', r'\1', svg)
    svg = svg.replace('id="', 'id="%s-' % k).replace('href="#', 'href="#%s-' % k).replace('url(#', 'url(#%s-' % k)
    svg = re.sub(r'<clipPath.*?</clipPath>\s*', '', svg, flags=re.S)          # page clips: not needed, and they fail when the same equation sits on a hidden slide
    svg = re.sub(r'\s+clip-path="[^"]*"', '', svg)
    for a in ('fill', 'stroke'):
        svg = re.sub(a + r':rgb\([^)]*\)', a + ':currentColor', svg)
        svg = re.sub(a + r'="rgb\([^)]*\)"', a + '="currentColor"', svg)
    return svg.strip() + '\n', pw, ph


def draw(jobs, tmp):
    """jobs: [(tex, font, math size, text size)] -> {i: (pdf path, depth)} drawn by eqk in one run."""
    tool = eqk_tool()
    if not tool or not jobs: return {}
    lines = ''.join('%s\t%s\t%.4f\t%.4f\t#000000\t%s\n' % (os.path.join(tmp, 'k%d.pdf' % i), f, s, ts, t.replace('\n', ' '))
                    for i, (t, f, s, ts) in enumerate(jobs))
    r = subprocess.run([tool, '--batch'], input=lines, capture_output=True, text=True, timeout=600)
    out = {}
    for i, l in enumerate(r.stdout.splitlines()):
        try: j = json.loads(l)
        except Exception: continue
        if 'error' not in j: out[i] = (os.path.join(tmp, 'k%d.pdf' % i), j['depth'])
    return out


if __name__ == '__main__':
    key, src = sys.argv[1:3]
    E = model.equations()
    z = zipfile.ZipFile(key)
    preamble = open(os.path.join(src, 'tex', 'preamble.tex'), encoding='utf-8').read()
    stamp = hashlib.sha1(preamble.encode()).hexdigest()[:8]
    eqdir = os.path.join(src, 'eq'); os.makedirs(eqdir, exist_ok=True)
    best = {}
    for e in E:
        if not e.get('w') or not e.get('size'): continue
        t = e['tex'].strip()
        if t not in best or e['size'] > best[t]['size']: best[t] = e
    index = {}; tmp = tempfile.mkdtemp()
    texty = [t for t in sorted(best) if TEXTY.search(t)]
    ts = float(os.environ.get('K2H_TEXTSCALE', '1'))
    drawn = draw([(t, font_of(best[t]), best[t]['size'] * TEXT_MATH, best[t]['size'] * ts) for t in texty], tmp)
    for t, e in sorted(best.items()):
        k = 'e' + hashlib.sha1((stamp + t).encode()).hexdigest()[:10]
        if t in texty:
            i = texty.index(t)
            if i not in drawn: continue                                  # LaTeX will set it
            pdf, d = drawn[i]; em = e['size'] * MATH
        else:
            if not e.get('fileName'): continue
            pdf = os.path.join(tmp, 'a.pdf')
            try: open(pdf, 'wb').write(z.read('Data/' + e['fileName']))
            except Exception: continue
            em = e['size']; d = e.get('depth') or 0                      # stored at the text size; shown 1.23 times larger (theme.css .tex)
        try: svg, pw, ph = to_svg(pdf, k)
        except Exception: continue
        open(os.path.join(eqdir, k + '.svg'), 'w', encoding='utf-8').write(svg)
        index[t] = {'file': 'eq/%s.svg' % k, 'w': round(pw / em, 4), 'h': round((ph - d) / em, 4), 'd': round(d / em, 4),
                    'from': 'keynote', 'font': font_of(e)}
    keep = {v['file'] for v in index.values()}
    for f in os.listdir(eqdir):
        if f.endswith('.svg') and 'eq/' + f not in keep: os.remove(os.path.join(eqdir, f))
    json.dump(index, open(os.path.join(eqdir, 'index.json'), 'w'), indent=1, ensure_ascii=False, sort_keys=True)
    print(len(index), 'equations from Keynote (%d drawn again for their \\text);' % len([t for t in texty if t in index]),
          sum(os.path.getsize(os.path.join(eqdir, f)) for f in os.listdir(eqdir)), 'bytes')
