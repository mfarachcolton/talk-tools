#!/usr/bin/env python3
"""deck.py: build, take apart and export a single-file HTML talk.

  deck.py unpack TALK.html DIR      write the sources (slides.html, theme.css, engine, assets, tools) to DIR
  deck.py pack   DIR TALK.html      render new equations and build the single file from DIR
  deck.py shots  TALK.html OUTDIR [SLIDE ...]   one PNG per click, of every slide or just those named
  deck.py frames TALK.html OUTDIR SLIDE[.BUILD]  the animation that leads to that step, as a strip of frames
  deck.py pptx   TALK.html OUT.pptx a PowerPoint that plays the talk: one slide per click,
                                    animated steps as movies that start by themselves
  deck.py serve [stop]              keep a browser running so shots and frames answer at once
  deck.py selection                 which talk is open, which slide it shows, and (in edit mode, key e) what is selected
                                    there, as JSON: talks in the editor on any system, talks opened as files in Safari or Chrome on a Mac
  deck.py reload [TALK.html]        reload the talk in the browser, staying on the same slide (after pack)
  deck.py edit TALK.html [--browser B]  edit the talk in the browser (any current browser): move, resize, retype, add,
                                    delete; every change is saved into TALK.html at once. deck.py edit stop | list
  deck.py picture DIR NEW.pdf NAME  put a regenerated figure (or .png, .mp4) into assets/NAME, converted as key2html does
                                    (sources/ has the programs; tools/keynote/pictures.json says which deck file each asset was)

The single file is the talk: text parts (slides, theme, engine) are inline and readable,
everything else travels in a zip stored as base64 at the end of the file. `unpack` followed
by `pack` gives back the same file, byte for byte.

When an equation is new or changed, pack draws it. In a talk whose equations Keynote drew (converted from a Keynote deck with
Keynote's math) it uses Keynote's own equation engine (tools/eqk.m, built once on first use; needs Keynote Creator Studio and
pdftocairo, but Keynote is not opened and it takes a moment), so new equations match those exactly. Every other talk uses LaTeX
(latex + dvisvgm). Where Keynote's engine is missing, or with DECK_EQUATIONS=latex, every equation Keynote drew is set again by
LaTeX, so all the math matches. DECK_EQUATIONS=latex or =keynote overrides the choice.
shots, frames and pptx need Python packages playwright, pillow and python-pptx, Google Chrome, and ffmpeg.
"""
import base64, hashlib, html, io, json, os, re, shutil, subprocess, sys, tempfile, zipfile

INLINE = ['slides.html', 'theme.css', 'engine.css', 'engine.js']   # text parts kept readable in the file
STORED = {'.mp4', '.m4v', '.webm', '.woff2', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.zip'}
ZIP_DATE = (2026, 1, 1, 0, 0, 0)                                    # fixed, so the same sources give the same file

SHELL = '''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<!--
  This file is a whole talk: open it in any browser and press ? for the keys.
  It also carries its own sources and tools. To edit it:
    python3 -c "import base64,io,sys,zipfile;h=open(sys.argv[1],encoding='utf-8').read();b=h.split('deck-zip')[-1].split('>',1)[1].split('<',1)[0];zipfile.ZipFile(io.BytesIO(base64.b64decode(b))).extract('tools/deck.py','.')" TALK.html
    python3 tools/deck.py unpack TALK.html src      # slides.html, theme.css, assets/, ...
    python3 tools/deck.py pack src TALK.html        # after editing
    python3 tools/deck.py pptx TALK.html TALK.pptx  # when a venue insists on PowerPoint
-->
<style id="deck-engine-css">
{engine_css}</style>
<style id="deck-theme-css">
{theme_css}</style>
</head>
<body>
<main id="deck">
{slides}</main>
<script id="deck-engine-js">
{engine_js}</script>
<script id="deck-zip" type="application/zip">
{zip}
</script>
</body>
</html>
'''
PARTS = {
    'engine.css': r'<style id="deck-engine-css">\n(.*?)</style>',
    'theme.css': r'<style id="deck-theme-css">\n(.*?)</style>',
    'slides.html': r'<main id="deck">\n(.*?)</main>',
    'engine.js': r'<script id="deck-engine-js">\n(.*?)</script>',
}
ZIP_RE = r'<script id="deck-zip" type="application/zip">\n(.*?)\n</script>'


# ----------------------------------------------------------------- equations

def tex_sources(slides):
    """Every distinct LaTeX string in <span class="tex">...</span>, in order. Handwritten math, <span class="tex hand">, in an
    informal aside, comes as 'hand:' + its LaTeX (the key the player looks it up by)."""
    seen = []
    for m in re.finditer(r'<span class="tex( hand)?"[^>]*>(.*?)</span>', slides, re.S):
        t = ('hand:' if m.group(1) else '') + html.unescape(m.group(2)).strip()
        if t not in seen:
            seen.append(t)
    return seen


def latex_svg(svg, out_svg, key, em=10 * 72 / 72.27 * 1.23 / 1.2, made='latex'):
    """dvisvgm's SVG of one equation -> the talk's SVG file; returns width, height, depth in em."""
    m = re.search(r"viewBox='([-\d.]+) ([-\d.]+) ([-\d.]+) ([-\d.]+)'", svg)
    x, y, w, h = map(float, m.groups())
    # The document font is 10 pt; the viewBox is in bp. The slides set math at 1.23 em (theme.css), the factor for Keynote's own
    # drawings; LaTeX's output matches Keynote's at 1.2, hence the default correction. Handwritten math is at 1 em.
    svg = re.sub(r"<\?xml.*?\?>\s*|<!--.*?-->\s*", '', svg, flags=re.S)
    svg = re.sub(r"(<svg[^>]*?)\s+width='[^']*'\s+height='[^']*'", r'\1', svg)
    svg = svg.replace("id='g", "id='" + key + "-g").replace("xlink:href='#g", "xlink:href='#" + key + "-g")
    svg = svg.replace("='#000'", "='currentColor'")      # drawn strokes (TikZ) take the text's colour, as the glyphs do
    open(out_svg, 'w').write(svg.strip() + '\n')
    return {'w': round(w / em, 4), 'h': round(-y / em, 4), 'd': round((h + y) / em, 4), 'from': made}


def render_equations(todo, preamble, src):
    """LaTeX math -> SVG outlines, all of {tex: key} in one LaTeX run (a page each). Returns {tex: metrics}."""
    if not todo: return {}
    missing = [t for t in ('latex', 'dvisvgm') if not shutil.which(t)]
    if missing:
        sys.exit('a new equation ($%s$) needs LaTeX, and %s %s not installed here. On a Mac, Keynote Creator Studio draws it instead;'
                 ' elsewhere install TeX Live (Debian/Ubuntu: apt install texlive-latex-extra dvisvgm).' % (next(iter(todo)), ' and '.join(missing), 'is' if len(missing) == 1 else 'are'))
    texs = list(todo)
    with tempfile.TemporaryDirectory() as tmp:
        body = ''.join('\\begin{preview}$\\displaystyle %s$\\end{preview}\n' % t for t in texs)
        open(os.path.join(tmp, 'eq.tex'), 'w').write(preamble + '\n\\begin{document}\n' + body + '\\end{document}\n')
        subprocess.run(['latex', '-interaction=batchmode', '-halt-on-error', 'eq.tex'], cwd=tmp, capture_output=True, text=True)
        if not os.path.exists(os.path.join(tmp, 'eq.dvi')):
            if len(texs) > 1:       # find the one LaTeX refuses
                out = {}
                for t in texs: out.update(render_equations({t: todo[t]}, preamble, src))
                return out
            log = open(os.path.join(tmp, 'eq.log'), errors='replace').read()
            err = '\n'.join(l for l in log.splitlines() if l.startswith('!') or l.startswith('l.'))
            sys.exit('LaTeX failed on: %s\n%s' % (texs[0], err))
        subprocess.run(['dvisvgm', '--no-fonts', '--bbox=preview', '--precision=4', '--page=1-', '-o', 'eq-%p.svg', 'eq.dvi'],
                       cwd=tmp, capture_output=True, text=True, check=True)
        pages = sorted((int(re.search(r'(\d+)\.svg$', f).group(1)), f) for f in os.listdir(tmp) if re.match(r'eq-\d+\.svg$', f))
        if len(pages) != len(texs): sys.exit('LaTeX made %d pages for %d equations' % (len(pages), len(texs)))
        return {t: latex_svg(open(os.path.join(tmp, f)).read(), os.path.join(src, 'eq', todo[t] + '.svg'), todo[t])
                for t, (_, f) in zip(texs, pages)}


KN_APP = os.environ.get('DECK_KEYNOTE_APP', '/Applications/Keynote Creator Studio.app')
MATH = 1.23          # Keynote shows math 1.23 times the size of the words around it (theme.css .tex has the same factor),
TEXT_MATH = 1.21     # but 1.21 times in an equation holding \text{...}, whose text is at the size of the words (measured)
TEXTY = re.compile(r'\\(text|mbox|textbf|textit|textrm|textsf|texttt)\b')


def eqk_tool(src):
    """The eqk program: Keynote's own equation engine run on its own (tools/eqk.m). Built once into a cache folder
    from the source the talk carries, if Keynote Creator Studio and Apple's compiler are on this Mac. None otherwise."""
    if not (os.path.isdir(KN_APP) and shutil.which('pdftocairo')): return None
    for p in (os.environ.get('EQK'), os.path.expanduser('~/.claude/key2html/bin/eqk')):
        if p and os.access(p, os.X_OK): return p
    m = os.path.join(src, 'tools', 'eqk.m')
    if not (os.path.exists(m) and shutil.which('clang')): return None
    out = os.path.expanduser('~/Library/Caches/deck-eqk/eqk-' + hashlib.sha1(open(m, 'rb').read()).hexdigest()[:10])
    if not os.access(out, os.X_OK):
        os.makedirs(os.path.dirname(out), exist_ok=True)
        r = subprocess.run(['clang', '-fobjc-arc', '-framework', 'Foundation', '-framework', 'CoreGraphics',
                            '-Wl,-rpath,' + KN_APP + '/Contents/Frameworks', m, '-o', out], capture_output=True, text=True)
        if r.returncode: return None
    return out


def keynote_svg(pdf, key, page=1):
    """A PDF of an equation (Keynote's, or a page of LuaLaTeX's) -> SVG text and page size (pt)."""
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, 'e.svg')
        subprocess.run(['pdftocairo', '-svg', '-f', str(page), '-l', str(page), pdf, out], check=True, capture_output=True)
        svg = open(out, encoding='utf-8').read()
    m = re.search(r'<svg[^>]*?width="([\d.]+)(?:pt)?"\s+height="([\d.]+)(?:pt)?"', svg)
    pw, ph = float(m.group(1)), float(m.group(2))
    svg = re.sub(r'<\?xml.*?\?>\s*', '', svg, flags=re.S)
    svg = re.sub(r'(<svg[^>]*?)\s+width="[^"]*"\s+height="[^"]*"', r'\1', svg)
    svg = svg.replace('id="', 'id="%s-' % key).replace('href="#', 'href="#%s-' % key).replace('url(#', 'url(#%s-' % key)
    svg = re.sub(r'<clipPath.*?</clipPath>\s*', '', svg, flags=re.S)
    svg = re.sub(r'\s+clip-path="[^"]*"', '', svg)
    for a in ('fill', 'stroke'):
        svg = re.sub(a + r':rgb\([^)]*\)', a + ':currentColor', svg)
        svg = re.sub(a + r'="rgb\([^)]*\)"', a + '="currentColor"', svg)
    return svg.strip() + '\n', pw, ph


def keynote_equations(src, todo, font):
    """Draw these equations with Keynote's own equation engine, as Keynote shows them: math 1.23 times the text size,
    (1.21 with \\text{...} in it), \\text{...} at the text size and in the font of the words around it. Returns {tex: (svg, metrics)}; {} without eqk."""
    tool = eqk_tool(src)
    if not tool or not todo: return {}
    S = 100.0
    texs = list(todo)
    with tempfile.TemporaryDirectory() as tmp:
        lines = ''.join('%s\t%s\t%.1f\t%.1f\t#000000\t%s\n' % (os.path.join(tmp, '%d.pdf' % i), font, S * (TEXT_MATH if TEXTY.search(t) else MATH), S, t.replace('\n', ' '))
                        for i, t in enumerate(texs))
        r = subprocess.run([tool, '--batch'], input=lines, capture_output=True, text=True, timeout=600)
        out = {}
        for i, l in enumerate(r.stdout.splitlines()):
            try: j = json.loads(l)
            except ValueError: continue
            if 'error' in j:
                print('  Keynote does not accept $%s$: %s' % (texs[i], j['error'])); continue
            svg, pw, ph = keynote_svg(os.path.join(tmp, '%d.pdf' % i), todo[texs[i]])
            em = S * MATH; d = j['depth']
            out[texs[i]] = (svg, {'w': round(pw / em, 4), 'h': round((ph - d) / em, 4), 'd': round(d / em, 4), 'from': 'keynote', 'font': font})
        return out

# ----------------------------------------------------------------- handwritten math (informal asides)

# Math inside an informal aside (class "aside", in Lemma Hand) is set by LuaLaTeX in that font, so it looks handwritten:
# letters, digits, Greek and operators come from the hand font; TeX does the layout (fractions, limits, scripts). The hand font has
# no math table, so what TeX would grow is drawn instead: brackets around tall content are the font's own glyph stretched
# vertically (\left ... \right, rewritten below), and a root is one pen stroke. tex/hand.tex in the talk is the preamble.
HAND_FONT = 'LemmaHand-Bold.ttf'
HAND_PREAMBLE = r"""% Preamble for handwritten math in informal asides (LuaLaTeX). HANDFONT is the hand font's file, beside this file.
\documentclass{article}
\usepackage{graphicx,tikz,amsmath}
\usepackage{unicode-math}
\setmainfont{HANDFONT}[Path=./]
\newfontfamily\hand{HANDFONT}[Path=./]
\setmathfont{latinmodern-math.otf}
\setmathfont{HANDFONT}[Path=./,
  range={up/{Latin,latin,Greek,greek,num}, it/{Latin,latin,Greek,greek}, "2211,"222B,"2264,"2265,"2260,"2248,"221E,"2192,"2190,
         "00D7,"00B1,"2208,"2308,"2309,"230A,"230B,"002B,"003D,"003C,"003E,"0028,"0029,"005B,"005D,"002F,"002C,"002E,"21,"7C}]
\usepackage[active,tightpage]{preview}
\setlength\PreviewBorder{0pt}
% the minus: the hand font's own
\newcommand\hminus{\mathbin{\mathchoice{\mbox{\hand −}}{\mbox{\hand −}}{\scalebox{0.7}{\hand −}}{\scalebox{0.5}{\hand −}}}}
\begingroup\lccode`~=`- \lowercase{\endgroup\def~{\hminus}}
\AtBeginDocument{\mathcode`\-="8000 \renewcommand\frac[2]{\genfrac{}{}{0.07em}{}{#1}{#2}}}
% \hdelim{left}{right}{content}: the hand font's brackets, stretched vertically to the content when it is taller than they are
\def\hpick#1{\ifx#1.\else\ifx#1\lceil ⌈\else\ifx#1\rceil ⌉\else\ifx#1\lfloor ⌊\else\ifx#1\rfloor ⌋\else
  \ifx#1\{\{\else\ifx#1\}\}\else\ifx#1\vert|\else\ifx#1\langle ⟨\else\ifx#1\rangle ⟩\else\string#1\fi\fi\fi\fi\fi\fi\fi\fi\fi\fi}
\newlength\hH \newlength\hD
\newcommand\hbracket[1]{\sbox2{\hand\hpick#1}%
  \ifdim\wd2=0pt\else\ifdim\dimexpr\hH+\hD\relax>1.25\dimexpr\ht2+\dp2\relax
    \raisebox{-\hD}{\resizebox{\wd2}{\dimexpr\hH+\hD\relax}{\raisebox{\dp2}{\usebox2}}}\else\usebox2\fi\fi}
\newcommand\hdelim[3]{\mathinner{\sbox0{$\textstyle #3$}\setlength\hH{\ht0}\setlength\hD{\dp0}%
  \addtolength\hH{0.12em}\addtolength\hD{0.12em}\hbracket{#1}\usebox0\hbracket{#2}}}
% \hsqrt[index]{content}: a root drawn as one pen stroke (tick, down, up, across), as thick as the font's strokes
\newcommand\hsqrt[2][]{\mathord{\ifx\relax#1\relax\else{}^{#1}\mkern-6mu\fi
  \sbox0{$\textstyle #2$}%
  \tikz[baseline=0pt, line width=0.085em, line cap=round, line join=round]{
    \node[inner sep=0pt, anchor=base west] (b) at (0.62em,0) {\usebox0};
    \draw ([xshift=-0.62em, yshift=0.25\ht0]b.base west) -- ++(0.14em,0.06em)
          -- ([xshift=-0.3em, yshift=-\dp0-0.05em]b.base west)
          .. controls ([xshift=-0.18em]b.north west) .. ([xshift=-0.08em, yshift=0.14em]b.north west)
          -- ([xshift=0.05em, yshift=0.16em]b.north east);}}}
"""
DELIM = r'(\\[a-zA-Z]+|\\[{}|]|[^\s\\])'


def hand_tex(tex):
    r"""LaTeX as typed -> what the hand preamble sets: \left X ... \right Y -> \hdelim{X}{Y}{...} (innermost first), \sqrt -> \hsqrt."""
    inner = re.compile(r'\\left\s*' + DELIM + r'((?:(?!\\left\b|\\right\b).)*?)\\right\s*' + DELIM, re.S)
    while True:
        t = inner.sub(lambda m: '\\hdelim{%s}{%s}{%s}' % (m.group(1), m.group(3), m.group(2)), tex)
        if t == tex: break
        tex = t
    return re.sub(r'\\sqrt\b', r'\\hsqrt', tex)


def hand_font(src):
    """The hand font as a TrueType file in SRC/tex (copied there once, so the talk carries it): from the talk, from this
    computer's fonts, or unpacked from the talk's web font (needs the fonttools and brotli Python packages)."""
    dest = os.path.join(src, 'tex', HAND_FONT)
    if os.path.exists(dest): return dest
    home = os.path.expanduser('~')
    for d in (home + '/Library/Fonts', '/Library/Fonts', home + '/.local/share/fonts', home + '/.fonts', '/usr/share/fonts', '/usr/local/share/fonts'):
        for root, _, fs in os.walk(d):
            if HAND_FONT in fs:
                shutil.copy(os.path.join(root, HAND_FONT), dest); return dest
    web = os.path.join(src, 'fonts', HAND_FONT.replace('.ttf', '.woff2'))
    if os.path.exists(web):
        try:
            from fontTools.ttLib import TTFont
            f = TTFont(web); f.flavor = None; f.save(dest); return dest
        except Exception: pass
    sys.exit('handwritten math needs the hand font %s: install it, or `pip install fonttools brotli` so it can be taken from the talk' % HAND_FONT)


ASIDE_CSS = '.aside { font-family: "Lemma Hand"; line-height: 1.245; color: #0076BA; }   /* informal, handwritten */\n'


def aside_support(src):
    """A talk with an informal aside (class "aside") gets what it needs to show it on any computer: the .aside style in
    theme.css and the Lemma Hand font embedded, from this computer's fonts (once; a talk made by key2html already has both)."""
    if not re.search(r'class="[^"]*\baside\b', open(os.path.join(src, 'slides.html'), encoding='utf-8').read()): return
    tp = os.path.join(src, 'theme.css'); theme = open(tp, encoding='utf-8').read()
    if not re.search(r'(^|[\s,}])\.aside\b', theme):
        open(tp, 'w', encoding='utf-8').write(theme + ('' if theme.endswith('\n') else '\n') + ASIDE_CSS)
    ip = os.path.join(src, 'fonts', 'index.json')
    index = json.load(open(ip, encoding='utf-8')) if os.path.exists(ip) else []
    if any(f.get('family') == 'Lemma Hand' for f in index): return
    home = os.path.expanduser('~')
    for d in (home + '/Library/Fonts', '/Library/Fonts', home + '/.local/share/fonts', home + '/.fonts', '/usr/share/fonts', '/usr/local/share/fonts'):
        for root, _, fs in os.walk(d):
            if HAND_FONT in fs:
                os.makedirs(os.path.dirname(ip), exist_ok=True)
                shutil.copy(os.path.join(root, HAND_FONT), os.path.join(src, 'fonts', HAND_FONT))
                index.append({'family': 'Lemma Hand', 'weight': '700', 'local': ['LemmaHand-Bold', 'Lemma Hand Bold'], 'file': 'fonts/' + HAND_FONT})
                json.dump(index, open(ip, 'w', encoding='utf-8'), indent=1); return
    print('note: the Lemma Hand font is not installed here, so asides show in it only where it is installed', file=sys.stderr)


def render_hand(todo, src):
    """Handwritten math -> SVG, all of {'hand:' + tex: key} in one LuaLaTeX run (a PDF page each, converted by pdftocairo).
    Returns {that key: metrics}."""
    if not todo: return {}
    missing = [t for t in ('lualatex', 'pdftocairo') if not shutil.which(t)]
    if missing:
        sys.exit('handwritten math needs LuaLaTeX and pdftocairo, and %s %s not installed here (Debian/Ubuntu: apt install '
                 'texlive-luatex texlive-pictures texlive-latex-extra poppler-utils; macOS: MacTeX and poppler).'
                 % (' and '.join(missing), 'is' if len(missing) == 1 else 'are'))
    pre = hand_preamble(src)
    font = hand_font(src)
    keys = list(todo)
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(font, tmp)
        # inline (text style), as in a line of words; the size of each box goes to the log for the baseline
        body = ''.join('\\sbox0{$%s$}\\typeout{HANDEQ \\the\\wd0/\\the\\ht0/\\the\\dp0}'
                       '\\begin{preview}\\usebox0\\end{preview}\n' % hand_tex(k[5:]) for k in keys)
        open(os.path.join(tmp, 'eq.tex'), 'w', encoding='utf-8').write(pre + '\n\\begin{document}\n' + body + '\\end{document}\n')
        subprocess.run(['lualatex', '-interaction=batchmode', '-halt-on-error', 'eq.tex'], cwd=tmp, capture_output=True, text=True)
        log = open(os.path.join(tmp, 'eq.log'), errors='replace').read() if os.path.exists(os.path.join(tmp, 'eq.log')) else ''
        sizes = [tuple(float(x) for x in m) for m in re.findall(r'HANDEQ (-?[\d.]+)pt/(-?[\d.]+)pt/(-?[\d.]+)pt', log)]
        if not os.path.exists(os.path.join(tmp, 'eq.pdf')) or len(sizes) != len(keys):
            if len(keys) > 1:
                out = {}
                for k in keys: out.update(render_hand({k: todo[k]}, src))
                return out
            err = '\n'.join(l for l in log.splitlines() if l.startswith('!') or l.startswith('l.'))
            sys.exit('LuaLaTeX failed on the handwritten math: %s\n%s' % (keys[0][5:], err))
        out = {}
        for i, (k, (w, h, d)) in enumerate(zip(keys, sizes)):
            svg, _, _ = keynote_svg(os.path.join(tmp, 'eq.pdf'), todo[k], page=i + 1)
            open(os.path.join(src, 'eq', todo[k] + '.svg'), 'w', encoding='utf-8').write(svg)
            out[k] = {'w': round(w / 10, 4), 'h': round(h / 10, 4), 'd': round(d / 10, 4), 'from': 'lualatex-hand'}      # 10 pt = 1 em
        return out


def hand_preamble(src):
    p = os.path.join(src, 'tex', 'hand.tex')
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'w', encoding='utf-8').write(HAND_PREAMBLE.replace('HANDFONT', HAND_FONT))
    return open(p, encoding='utf-8').read()


def player_hand_support(src):
    """Talks made before handwritten math: teach their player to look it up (key 'hand:' + LaTeX) and size it as text."""
    js = os.path.join(src, 'engine.js'); css = os.path.join(src, 'engine.css')
    s = open(js, encoding='utf-8').read()
    old = "const tex = el.textContent.trim(), eq = eqIndex[tex];"
    if old in s:
        open(js, 'w', encoding='utf-8').write(s.replace(old, "const tex = el.textContent.trim(), eq = eqIndex[(el.classList.contains('hand') ? 'hand:' : '') + tex];"))
    c = open(css, encoding='utf-8').read()
    if '.tex.hand' not in c:
        open(css, 'w', encoding='utf-8').write(c.rstrip('\n') + '\n.tex.hand { font-size: 1em; }                  /* handwritten math (asides) is set at the size of its words */\n')



def update_equations(src):
    slides = open(os.path.join(src, 'slides.html'), encoding='utf-8').read()
    preamble = open(os.path.join(src, 'tex', 'preamble.tex'), encoding='utf-8').read()
    stamp = hashlib.sha1(preamble.encode()).hexdigest()[:8]
    eqdir = os.path.join(src, 'eq')
    os.makedirs(eqdir, exist_ok=True)
    index_path = os.path.join(eqdir, 'index.json')
    old = json.load(open(index_path)) if os.path.exists(index_path) else {}
    index = {}
    todo = {}
    texs = tex_sources(slides)
    if any(t.startswith('hand:') for t in texs):
        hstamp = hashlib.sha1(hand_preamble(src).encode()).hexdigest()[:8]
        player_hand_support(src)
    for tex in texs:
        key = 'e' + hashlib.sha1(((hstamp if tex.startswith('hand:') else stamp) + tex).encode()).hexdigest()[:10]
        name = 'eq/%s.svg' % key
        if tex in old and old[tex]['file'] == name and os.path.exists(os.path.join(src, name)):
            index[tex] = old[tex]
        else:
            todo[tex] = key
    # Which engine draws new or changed equations. A talk whose equations Keynote drew (converted from a Keynote deck with
    # Keynote's math) keeps using Keynote's own equation engine (eqk, a moment each, Keynote is not opened), in the font of those
    # equations, so new ones match them exactly. Any other talk uses LaTeX, which typesets at least as well and has nothing to match.
    # All of a talk's math stays in one engine: where LaTeX is chosen (DECK_EQUATIONS=latex) or Keynote's engine is not on this
    # computer, every equation Keynote drew is set again by LaTeX.
    hand = {t: todo.pop(t) for t in [t for t in todo if t.startswith('hand:')]}
    for tex, m in render_hand(hand, src).items():
        index[tex] = dict(file='eq/%s.svg' % hand[tex], **m)
        print('  set by LuaLaTeX in the hand font  $%s$' % tex[5:])
    fonts = [v.get('font') for v in old.values() if v.get('font')]
    font = os.environ.get('DECK_EQ_FONT') or (max(set(fonts), key=fonts.count) if fonts else 'HelveticaNeue-Bold')
    by_keynote = [t for t in index if index[t].get('from') == 'keynote']
    forced = os.environ.get('DECK_EQUATIONS')
    if forced: engine = forced
    elif by_keynote: engine = 'keynote'
    else: engine = 'latex'
    have_latex = bool(shutil.which('latex') and shutil.which('dvisvgm'))
    if engine == 'keynote' and not forced and (todo or by_keynote) and not eqk_tool(src) and have_latex:
        engine = 'latex'
        if by_keynote: print('  Keynote\'s equation engine is not on this computer')
    if engine == 'latex' and not forced and todo and not have_latex:
        engine = 'keynote'      # no LaTeX here: Keynote's engine, where it is, beats refusing the equation
    if engine == 'latex' and by_keynote and have_latex:
        print('  setting all %d equations Keynote drew with LaTeX, so all the math matches' % len(by_keynote))
        for tex in by_keynote:
            todo[tex] = index.pop(tex)['file'][3:-4]
    quiet = set(by_keynote) if len(by_keynote) > 3 else set()
    kn = keynote_equations(src, todo, font) if engine != 'latex' else {}
    lx = render_equations({t: k for t, k in todo.items() if t not in kn}, preamble, src)
    for tex, key in todo.items():
        name = 'eq/%s.svg' % key
        if tex in kn:
            open(os.path.join(src, name), 'w', encoding='utf-8').write(kn[tex][0])
            index[tex] = dict(file=name, **kn[tex][1])
            print('  drawn by Keynote\'s equation engine  $%s$' % tex)
        else:
            index[tex] = dict(file=name, **lx[tex])
            if tex not in quiet: print('  set by LaTeX  $%s$' % tex)
    keep = {v['file'] for v in index.values()}
    for f in os.listdir(eqdir):
        if f.endswith('.svg') and 'eq/' + f not in keep:
            os.remove(os.path.join(eqdir, f))
    json.dump(index, open(index_path, 'w'), indent=1, ensure_ascii=False, sort_keys=True)


# ----------------------------------------------------------------- pack / unpack

def pack(src, out):
    aside_support(src)
    update_equations(src)
    parts = {n: open(os.path.join(src, n), encoding='utf-8').read() for n in INLINE}
    for n, t in parts.items():
        closing = {'slides.html': '</main>', 'engine.js': '</script>'}.get(n, '</style>')
        if closing in t:
            sys.exit('%s must not contain %s' % (n, closing))
        if not t.endswith('\n'):
            parts[n] = t + '\n'
    title = open(os.path.join(src, 'title.txt'), encoding='utf-8').read().strip()
    names = []
    for root, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d != '__pycache__')
        for f in sorted(files):
            rel = os.path.relpath(os.path.join(root, f), src).replace(os.sep, '/')
            if rel not in INLINE and not f.startswith('.'):
                names.append(rel)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for rel in sorted(names):
            info = zipfile.ZipInfo(rel, ZIP_DATE)
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_STORED if os.path.splitext(rel)[1].lower() in STORED else zipfile.ZIP_DEFLATED
            z.writestr(info, open(os.path.join(src, rel), 'rb').read(), compresslevel=9)
    b64 = base64.b64encode(buf.getvalue()).decode()
    b64 = '\n'.join(b64[i:i + 120] for i in range(0, len(b64), 120))
    page = SHELL.format(title=html.escape(title), engine_css=parts['engine.css'], theme_css=parts['theme.css'],
                        slides=parts['slides.html'], engine_js=parts['engine.js'], zip=b64)
    open(out, 'w', encoding='utf-8').write(page)
    print('%s: %.1f MB, %d files inside' % (out, os.path.getsize(out) / 1e6, len(names)))


def unpack(page_path, dst):
    page = open(page_path, encoding='utf-8').read()
    os.makedirs(dst, exist_ok=True)
    for name, pat in PARTS.items():
        open(os.path.join(dst, name), 'w', encoding='utf-8').write(re.search(pat, page, re.S).group(1))
    data = base64.b64decode(re.search(ZIP_RE, page, re.S).group(1))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for n in z.namelist():
            target = os.path.normpath(os.path.join(dst, n))
            if not target.startswith(os.path.abspath(dst) + os.sep) and not target.startswith(os.path.normpath(dst) + os.sep):
                sys.exit('refusing path ' + n)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            open(target, 'wb').write(z.read(n))
    print('unpacked to', dst)


# ----------------------------------------------------------------- browser capture

SOCK = os.path.join(tempfile.gettempdir(), 'deck-render-%d.sock' % os.getuid())


def launch(p):
    args = ['--autoplay-policy=no-user-gesture-required']
    try: return p.chromium.launch(channel='chrome', headless=True, args=args)          # Google Chrome where it is installed
    except Exception: return p.chromium.launch(headless=True, args=args)             # else Playwright's own Chromium


def load(browser, page_path, scale=1):
    page = browser.new_page(viewport={'width': 1920, 'height': 1080}, device_scale_factor=scale)
    page.goto('file://' + os.path.abspath(page_path).replace(' ', '%20') + '?export')
    page.wait_for_function('window.deckReady === true', timeout=60000)
    return page


def open_deck(p, page_path, scale):
    browser = launch(p)
    return browser, load(browser, page_path, scale)


def render(kind, *args):
    """Run shots or frames in the render service if one is running (deck.py serve), else in a browser of our own."""
    from multiprocessing.connection import Client
    args = [os.path.abspath(a) if i < 2 else a for i, a in enumerate(args)]
    try:
        c = Client(SOCK, family='AF_UNIX')
    except (FileNotFoundError, ConnectionRefusedError):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = launch(p)
            print({'shots': shots, 'frames': frames}[kind](browser, *args))
            browser.close()
        return
    with c:
        c.send((kind, args))
        ok, val = c.recv()
    if not ok:
        sys.exit(val)
    print(val)


def serve(cmd='start'):
    """Keep one headless Chrome running so that shots and frames answer in a fraction of a second.
    deck.py serve        start it (stays in the foreground; run it in the background)
    deck.py serve stop   stop it"""
    from multiprocessing.connection import Client, Listener
    if cmd == 'stop':
        try:
            with Client(SOCK, family='AF_UNIX') as c:
                c.send(('stop', []))
                print(c.recv()[1])
        except (FileNotFoundError, ConnectionRefusedError):
            print('no render service running')
        return
    from playwright.sync_api import sync_playwright
    if os.path.exists(SOCK):
        os.remove(SOCK)
    with sync_playwright() as p:
        browser = launch(p)
        with Listener(SOCK, family='AF_UNIX') as listener:
            os.chmod(SOCK, 0o600)
            print('render service ready', flush=True)
            while True:
                with listener.accept() as c:
                    kind, args = c.recv()
                    if kind == 'stop':
                        c.send((True, 'render service stopped'))
                        break
                    try:
                        c.send((True, {'shots': shots, 'frames': frames}[kind](browser, *args)))
                    except Exception as e:
                        c.send((False, '%s failed: %s' % (kind, e)))
        browser.close()
    if os.path.exists(SOCK):
        os.remove(SOCK)


def shots(browser, page_path, outdir, only=(), scale=1):
    os.makedirs(outdir, exist_ok=True)
    page = load(browser, page_path, scale)
    info = page.evaluate('deck.info()')
    n = 0
    for i, st in enumerate(info):
        if only and st['slide'] not in only:
            continue
        page.evaluate('i => deck.show(i)', i)
        page.screenshot(path=os.path.join(outdir, 'step-%03d-slide%d-build%d.png' % (i, st['slide'], st['build'])))
        n += 1
    page.close()
    return '%d steps -> %s' % (n, outdir)


def frames(browser, page_path, outdir, where, count=6):
    """The transition or build that leads to slide[.build], as `count` evenly spaced frames and one strip."""
    from PIL import Image
    slide, _, build = str(where).partition('.')
    os.makedirs(outdir, exist_ok=True)
    page = load(browser, page_path)
    info = page.evaluate('deck.info()')
    i = next(k for k, st in enumerate(info) if st['slide'] == int(slide) and st['build'] == int(build or 0))
    dur = page.evaluate('i => deck.begin(i)', i)
    files = []
    for k in range(count):
        page.evaluate('t => deck.seek(t)', dur * k / (count - 1))
        files.append(os.path.join(outdir, 'frame-%02d.png' % k))
        page.screenshot(path=files[-1])
    page.close()
    strip = Image.new('RGB', (640 * count, 360), 'white')
    for k, f in enumerate(files):
        strip.paste(Image.open(f).convert('RGB').resize((640, 360)), (640 * k, 0))
    strip.save(os.path.join(outdir, 'strip.png'))
    return '%d frames over %.2f s (%s) -> %s' % (count, dur / 1000, info[i]['kind'], outdir)


FPS = 30
# Movies are converted and labelled as BT.709, so a player shows the same colours as the still slides.
BT709 = 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p'
TAGS = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv',
        '-x264-params', 'colorprim=bt709:transfer=bt709:colormatrix=bt709']
AUTOPLAY = '''<p:timing xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>
<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>
<p:par><p:cTn id="3" fill="hold"><p:stCondLst><p:cond delay="indefinite"/><p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond></p:stCondLst><p:childTnLst>
<p:par><p:cTn id="4" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>
<p:par><p:cTn id="5" presetID="1" presetClass="mediacall" presetSubtype="0" fill="hold" nodeType="afterEffect"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>
<p:cmd type="call" cmd="playFrom(0.0)"><p:cBhvr><p:cTn id="6" dur="{ms}" fill="hold"/><p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cBhvr></p:cmd>
</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn>
<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>
<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst></p:seq>
<p:video><p:cMediaNode vol="80000"><p:cTn id="7" fill="hold" display="0"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst></p:cTn><p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cMediaNode></p:video>
</p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>'''


def ffmpeg(*args):
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', *args], check=True)


def pptx(page_path, out, keep=None):
    from playwright.sync_api import sync_playwright
    from pptx import Presentation
    from pptx.util import Emu
    from lxml import etree

    work = keep or tempfile.mkdtemp(prefix='deck-pptx-')
    os.makedirs(work, exist_ok=True)
    src = os.path.join(work, 'src')
    unpack(page_path, src)
    steps = []
    with sync_playwright() as p:
        browser, still = open_deck(p, page_path, 2)          # stills at 3840 x 2160
        film = browser.new_page(viewport={'width': 1920, 'height': 1080}, device_scale_factor=1)
        film.goto(still.url)
        film.wait_for_function('window.deckReady === true', timeout=60000)
        info = still.evaluate('deck.info()')
        for i, st in enumerate(info):
            png = os.path.join(work, 'step-%03d.png' % i)
            step = dict(st, png=png, movie_file=None)
            if st['kind'] == 'anim':
                frames = os.path.join(work, 'frames-%03d' % i)
                os.makedirs(frames, exist_ok=True)
                dur = film.evaluate('i => deck.begin(i)', i)
                n = int(round(dur / 1000 * FPS))
                for k in range(n + 1):
                    film.evaluate('t => deck.seek(t)', min(dur, k * 1000 / FPS))
                    film.screenshot(path=os.path.join(frames, 'f%04d.png' % k))
                film.evaluate('i => deck.show(i)', i)
                film.screenshot(path=os.path.join(frames, 'f%04d.png' % (n + 1)))       # the settled end state
                step['movie_file'] = os.path.join(work, 'step-%03d.mp4' % i)
                step['poster'] = os.path.join(frames, 'f0000.png')
                step['ms'] = int((n + 2) * 1000 / FPS)
                ffmpeg('-framerate', str(FPS), '-i', os.path.join(frames, 'f%04d.png'), '-vf', BT709, '-c:v', 'libx264', '-preset', 'slow',
                       '-crf', '14', *TAGS, '-movflags', '+faststart', step['movie_file'])
            elif st['kind'] == 'movie':
                m = st['movie']
                film.evaluate('i => deck.show(i)', i - 1)
                bg = os.path.join(work, 'step-%03d-bg.png' % i)
                film.screenshot(path=bg)
                step['movie_file'] = os.path.join(work, 'step-%03d.mp4' % i)
                step['poster'] = bg
                step['ms'] = int(m['duration'] * 1000)
                flt = '[0:v]format=gbrp[bg];[1:v]scale=%d:%d,setsar=1,format=gbrp[v];[bg][v]overlay=%d:%d:shortest=1:format=gbrp,%s[o]' % (
                    round(m['w']), round(m['h']), round(m['x']), round(m['y']), BT709)
                has_audio = 'audio' in subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'csv=p=0',
                                                      os.path.join(src, m['src'])], capture_output=True, text=True).stdout
                ffmpeg('-loop', '1', '-framerate', str(FPS), '-i', bg, '-i', os.path.join(src, m['src']), '-filter_complex', flt,
                       '-map', '[o]', *(['-map', '1:a', '-c:a', 'aac'] if has_audio else []),
                       '-c:v', 'libx264', '-preset', 'slow', '-crf', '16', *TAGS, '-movflags', '+faststart', step['movie_file'])
            still.evaluate('i => deck.show(i)', i)
            still.screenshot(path=png)
            steps.append(step)
            print('  step %d/%d: slide %d build %d (%s)' % (i + 1, len(info), st['slide'], st['build'], st['kind']))
        browser.close()

    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    blank = prs.slide_layouts[6]
    P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
    for k, step in enumerate(steps):
        s = prs.slides.add_slide(blank)
        if step['movie_file']:
            pic = s.shapes.add_movie(step['movie_file'], 0, 0, prs.slide_width, prs.slide_height,
                                     poster_frame_image=step['poster'], mime_type='video/mp4')
            for old in s._element.findall('{http://schemas.openxmlformats.org/presentationml/2006/main}timing'):
                s._element.remove(old)
            s._element.append(etree.fromstring(AUTOPLAY.format(ms=step['ms'], spid=pic.shape_id)))
        else:
            s.shapes.add_picture(step['png'], 0, 0, prs.slide_width, prs.slide_height)
        nxt = steps[k + 1] if k + 1 < len(steps) else None
        if nxt and nxt.get('auto') is not None:               # the next step arrives by itself: PowerPoint moves on after that long
            tr = etree.fromstring('<p:transition xmlns:p="%s" advClick="1" advTm="%d"/>' % (P[1:-1], round(nxt['auto'] * 1000) + (step.get('ms') or 0)))
            timing = s._element.find(P + 'timing')
            if timing is not None: timing.addprevious(tr)
            else: s._element.append(tr)
        if step['notes']:
            s.notes_slide.notes_text_frame.text = step['notes']
    prs.core_properties.title = open(os.path.join(src, 'title.txt'), encoding='utf-8').read().strip()
    prs.save(out)
    if not keep:
        shutil.rmtree(work)
    print('%s: %d slides (one per click), %.1f MB' % (out, len(steps), os.path.getsize(out) / 1e6))


def _tabs():
    """Every tab of Safari and Chrome showing a file: (app, window, tab, url, title, front). Uses AppleScript; opens nothing."""
    out = []
    script = {
        'Safari': 'tell application "Safari"\nset o to ""\nrepeat with w from 1 to count of windows\ntry\nrepeat with t from 1 to count of tabs of window w\n'
                  'set o to o & w & (character id 9) & t & (character id 9) & (URL of tab t of window w) & (character id 9) & (name of tab t of window w) & (character id 9) & ((index of current tab of window w) = t) & linefeed\n'
                  'end repeat\nend try\nend repeat\nreturn o\nend tell',
        'Google Chrome': 'tell application "Google Chrome"\nset o to ""\nrepeat with w from 1 to count of windows\nrepeat with t from 1 to count of tabs of window w\n'
                         'set o to o & w & (character id 9) & t & (character id 9) & (URL of tab t of window w) & (character id 9) & (title of tab t of window w) & (character id 9) & ((active tab index of window w) = t) & linefeed\n'
                         'end repeat\nend repeat\nreturn o\nend tell',
    }
    for app, src in script.items():
        if subprocess.run(['pgrep', '-x', app], capture_output=True).returncode: continue
        r = subprocess.run(['osascript', '-e', src], capture_output=True, text=True, timeout=30)
        for line in r.stdout.splitlines():
            f = line.split('\t')
            if len(f) >= 5 and (f[2].startswith('file:') or f[2].startswith('http://127.0.0.1:')) and '.htm' in f[2].lower():
                out.append(dict(app=app, window=int(f[0]), tab=int(f[1]), url=f[2], title=f[3], front=(f[4].strip() == 'true') and f[0] == '1'))
    return out


def _editor_views():
    """What every running editor (deck.py edit) shows: [{file, url, editor, slide, step, object, ...}]. Works on any system."""
    from urllib.request import urlopen
    out = []
    for r in editors():
        try: j = json.load(urlopen('http://127.0.0.1:%d/%s/state' % (r['port'], r['token']), timeout=3))
        except Exception: continue
        info = dict(file=r['file'], url=r['url'], editor=True)
        info.update(j.get('view') or {})
        out.append(info)
    return out


def selection():
    """The talk open in the browser: its file, the slide and step it shows, and what is selected in edit mode.
    A talk open in the editor (deck.py edit) reports this itself, on any system; on a Mac, a talk opened as a file in
    Safari or Chrome is read from the browser."""
    from urllib.parse import unquote, urlparse
    found = _editor_views()
    for t in (_tabs() if sys.platform == 'darwin' else []):
        u = urlparse(t['url'])
        if u.scheme != 'file': continue                      # editor tabs are already in the list
        info = dict(file=unquote(u.path), app=t['app'], front=t['front'])
        m = re.match(r'^(\d+)(?:\.(\d+))?$', u.fragment or '')
        if m: info.update(slide=int(m.group(1)), step=int(m.group(2) or 0))
        m = re.search('\u27e6(.*)\u27e7', t['title'])
        if m:
            try: info.update(json.loads(m.group(1)), editing=True)
            except ValueError: pass
        found.append(info)
    found.sort(key=lambda i: (not i.get('editor', False), not i.get('editing', False), not i.get('front', False), -i.get('at', 0)))
    print(json.dumps(found, indent=1, ensure_ascii=False) if found else 'no talk is open (deck.py edit TALK.html opens one in the editor)')


def reload(page_path=None):
    """Reload the talk in every browser tab showing it as a file (a Mac: Safari, Chrome), keeping the slide. A talk open in
    the editor needs nothing: it reloads by itself within two seconds of the file changing."""
    import time
    from urllib.parse import unquote, urlparse
    n = 0
    for t in (_tabs() if sys.platform == 'darwin' else []):
        u = urlparse(t['url'])
        if u.scheme != 'file': continue
        if page_path and os.path.realpath(unquote(u.path)) != os.path.realpath(page_path): continue
        new = 'file://' + u.path + '?r=%d' % int(time.time()) + ('#' + u.fragment if u.fragment else '')
        prop = 'URL of tab %d of window %d' % (t['tab'], t['window'])
        subprocess.run(['osascript', '-e', 'tell application "%s" to set %s to "%s"' % (t['app'], prop, new)], capture_output=True, timeout=30)
        n += 1
    e = sum(1 for r in editors() if not page_path or os.path.realpath(r['file']) == os.path.realpath(page_path))
    print('reloaded in %d tab(s)' % n + ('; %d editor(s) reload by themselves' % e if e else ''))


def picture(src, new, target):
    """Put a regenerated figure or movie into the talk in place of TARGET (a file in assets/), converted as key2html does:
    PDF -> SVG that stretches to the box the slide gives it; other pictures copied; movies made H.264 with a poster frame."""
    t = target if target.startswith('assets/') else 'assets/' + target
    dst = os.path.join(src, t); stem, ext = os.path.splitext(dst)
    if not os.path.exists(dst): sys.exit('no %s in %s' % (t, src))
    kind = os.path.splitext(new)[1].lower()
    if ext == '.svg' and kind == '.pdf':
        subprocess.run(['pdftocairo', '-svg', new, dst], check=True, capture_output=True)
        svg = open(dst, encoding='utf-8').read()
        open(dst, 'w', encoding='utf-8').write(svg.replace('<svg ', '<svg preserveAspectRatio="none" ', 1))
        os.makedirs(os.path.join(src, 'assets', 'originals'), exist_ok=True)
        shutil.copy(new, os.path.join(src, 'assets', 'originals', os.path.basename(stem) + '.pdf'))
    elif ext == '.mp4':
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', new, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18', '-c:a', 'aac',
                        '-movflags', '+faststart', dst], check=True)
        if os.path.exists(stem + '-poster.jpg'):
            subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', dst, '-frames:v', '1', '-q:v', '3', stem + '-poster.jpg'], check=True)
    elif ext == kind or (ext in ('.png', '.jpg', '.jpeg') and kind in ('.png', '.jpg', '.jpeg') and ext == kind):
        shutil.copy(new, dst)
    else:
        sys.exit('%s cannot replace %s (convert it to %s first)' % (new, t, ext))
    print('replaced', t, 'with', new, '(its box on the slide is unchanged; pack to rebuild)')


# ----------------------------------------------------------------- editing in the browser

EDIT_REG = os.path.join(tempfile.gettempdir(), 'deck-edit-%d' % os.getuid())     # one small file per running editor
IDLE_STOP = 1800          # seconds without a sign of life from the page before the editor stops by itself
FIRST_STOP = 600          # seconds to wait for the page to open at all


def _sha(path):
    with open(path, 'rb') as f:
        return hashlib.sha1(f.read()).hexdigest()


def editors():
    """The editors running now: [{port, token, file, pid, url}]."""
    out = []
    if not os.path.isdir(EDIT_REG): return out
    for f in os.listdir(EDIT_REG):
        if not f.endswith('.json'): continue
        p = os.path.join(EDIT_REG, f)
        try:
            r = json.load(open(p))
            os.kill(r['pid'], 0)
        except (OSError, ValueError, KeyError):
            try: os.remove(p)
            except OSError: pass
            continue
        out.append(r)
    return out


def _open_url(url, browser=None):
    if sys.platform == 'darwin':
        subprocess.run(['open'] + (['-a', browser] if browser else []) + [url], capture_output=True); return
    import webbrowser
    try: (webbrowser.get(browser) if browser else webbrowser).open(url)
    except webbrowser.Error: print('open this address in a browser: ' + url)


def edit(page_path, browser=None, foreground=False, open_it=True, port=0):
    """Edit the talk in a browser: a small server on this Mac (127.0.0.1 only) shows it with the editor and writes every
    change straight back into the .html file. Works in any current browser (tested in Safari and Chrome). It runs in the background and
    stops by itself half an hour after the page was closed (or: deck.py edit stop)."""
    import time
    page = os.path.realpath(page_path)
    if not os.path.exists(page): sys.exit('no such file: ' + page_path)
    for r in editors():
        if os.path.realpath(r['file']) == page:
            if open_it: _open_url(r['url'], browser)
            print('already being edited: ' + r['url']); return
    if not foreground:
        os.makedirs(EDIT_REG, exist_ok=True)
        log = open(os.path.join(EDIT_REG, 'last.log'), 'w')
        args = [sys.executable, os.path.abspath(__file__), 'edit', page, '--foreground'] + (['--port', str(port)] if port else [])
        subprocess.Popen(args, stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
        for _ in range(300):
            time.sleep(0.1)
            r = next((r for r in editors() if os.path.realpath(r['file']) == page), None)
            if r: break
        else:
            sys.exit('the editor did not start:\n' + open(os.path.join(EDIT_REG, 'last.log')).read()[-2000:])
        if open_it: _open_url(r['url'], browser)
        print('editing in the browser: ' + r['url'])
        print('every change is saved into %s; the editor stops by itself once the page has been closed for a while' % page)
        return
    serve_edit(page, port)


def serve_edit(page, port=0):
    import contextlib, http.server, secrets, signal, threading, time
    from urllib.parse import unquote, urlparse
    here = os.path.dirname(os.path.abspath(__file__))
    work = tempfile.mkdtemp(prefix='deck-edit-')
    src = os.path.join(work, 'src')
    slides_file = os.path.join(src, 'slides.html')
    token = secrets.token_hex(8)
    st = dict(version=None, undo=[], redo=[], last=time.time(), pinged=False, stat=None, disk=None, view={})

    def disk_version():                       # the file's version now (hashed again only when its size or time changed)
        s_ = os.stat(page); k = (s_.st_mtime_ns, s_.st_size)
        if k != st['stat']: st['stat'] = k; st['disk'] = _sha(page)
        return st['disk']
    lock = threading.Lock()

    def load():
        shutil.rmtree(src, ignore_errors=True)
        with contextlib.redirect_stdout(io.StringIO()):
            unpack(page, src)
        st['version'] = disk_version()
        st['undo'].clear(); st['redo'].clear()

    def eq_keys():
        p = os.path.join(src, 'eq', 'index.json')
        return set(json.load(open(p, encoding='utf-8'))) if os.path.exists(p) else set()

    def write(text):
        """slides.html -> the talk, at once (pack takes under a second). Returns (status, answer)."""
        old = open(slides_file, encoding='utf-8').read()
        open(slides_file, 'w', encoding='utf-8').write(text)
        for f in ('editor.js', 'deck.py'):                                   # the talk carries the newest editor
            a, b = os.path.join(here, f), os.path.join(src, 'tools', f)
            if os.path.exists(a) and os.path.realpath(a) != os.path.realpath(b): shutil.copy(a, b)
        before = eq_keys()
        tmp = os.path.join(os.path.dirname(page), '.' + os.path.basename(page) + '.saving')
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                pack(src, tmp)
        except (SystemExit, Exception) as e:
            open(slides_file, 'w', encoding='utf-8').write(old)
            with contextlib.redirect_stdout(io.StringIO()):
                try: update_equations(src)
                except (SystemExit, Exception): pass
            if os.path.exists(tmp): os.remove(tmp)
            msg = (out.getvalue() + '\n' + str(e)).strip()
            return 422, {'error': msg[-1500:] or 'pack failed'}
        os.replace(tmp, page)
        st['version'] = disk_version()
        return 200, {'version': st['version'], 'newEq': sorted(eq_keys() - before), 'log': out.getvalue()[-1500:]}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def reply(self, code, body, ctype='application/json; charset=utf-8'):
            if not isinstance(body, (bytes, str)): body = json.dumps(body, ensure_ascii=False)
            if isinstance(body, str): body = body.encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers(); self.wfile.write(body)

        def ours(self):
            host = self.headers.get('Host', '')
            if host not in ('127.0.0.1:%d' % srv.server_port, 'localhost:%d' % srv.server_port): return None
            origin = self.headers.get('Origin')
            if self.command == 'POST' and origin and origin not in ('http://127.0.0.1:%d' % srv.server_port, 'http://localhost:%d' % srv.server_port): return None
            parts = urlparse(self.path).path.split('/', 2)
            if len(parts) < 3 or parts[1] != token: return None
            return unquote(parts[2])

        def do_GET(self):
            if self.path == '/favicon.ico': return self.reply(204, b'')
            what = self.ours()
            if what is None: return self.reply(404, {'error': 'not here'})
            with lock:
                if not os.path.exists(page): return self.reply(410, {'error': 'the talk is gone: ' + page})
                if what == 'state': return self.reply(200, {'file': page, 'url': url, 'view': st['view']})
                if disk_version() != st['version']: load()                # changed on disk (html2key, Claude, another program)
                if what == 'poll':
                    st['last'] = time.time(); st['pinged'] = True
                    return self.reply(200, {'version': st['version']})
                if what == 'editor.js':
                    f = os.path.join(here, 'editor.js')
                    if not os.path.exists(f): f = os.path.join(src, 'tools', 'editor.js')
                    return self.reply(200, open(f, encoding='utf-8').read(), 'text/javascript; charset=utf-8')
                if what == 'source':
                    return self.reply(200, {'slides': open(slides_file, encoding='utf-8').read(), 'version': st['version'],
                                            'eqs': sorted(eq_keys()), 'undo': len(st['undo']), 'redo': len(st['redo']), 'file': page})
                if what.endswith('.html') or what == '':
                    html_ = open(page, encoding='utf-8').read()
                    inj = ('<script>window.DECK_EDIT=%s</script>\n<script src="/%s/editor.js"></script>\n'
                           % (json.dumps({'token': token, 'version': st['version'], 'file': page}), token))
                    i = html_.rfind('</body>')
                    return self.reply(200, html_[:i] + inj + html_[i:], 'text/html; charset=utf-8')
            self.reply(404, {'error': 'no ' + what})

        def do_POST(self):
            what = self.ours()
            if what is None: return self.reply(404, {'error': 'not here'})
            n = int(self.headers.get('Content-Length') or 0)
            try: req = json.loads(self.rfile.read(n) or b'{}')
            except ValueError: return self.reply(400, {'error': 'bad request'})
            st['last'] = time.time(); st['pinged'] = True
            with lock:
                if what == 'ping': return self.reply(200, {'ok': True})
                if what == 'state':                                          # what the page shows and has selected (deck.py selection)
                    st['view'] = req if isinstance(req, dict) else {}
                    return self.reply(200, {'ok': True})
                if not os.path.exists(page) or disk_version() != st['version']:
                    return self.reply(409, {'error': 'the talk was changed outside the editor'})
                if what == 'save':
                    text = req.get('slides')
                    if not isinstance(text, str) or req.get('version') != st['version']:
                        return self.reply(409, {'error': 'the page is out of date'})
                    cur = open(slides_file, encoding='utf-8').read()
                    if text == cur: return self.reply(200, {'version': st['version'], 'newEq': []})
                    code, ans = write(text)
                    if code == 200:
                        st['undo'].append(cur); del st['undo'][:-300]; st['redo'].clear()
                    ans.update(undo=len(st['undo']), redo=len(st['redo']))
                    return self.reply(code, ans)
                if what in ('undo', 'redo'):
                    a, b = (st['undo'], st['redo']) if what == 'undo' else (st['redo'], st['undo'])
                    if not a: return self.reply(200, {'version': st['version'], 'nothing': True})
                    cur = open(slides_file, encoding='utf-8').read()
                    code, ans = write(a[-1])
                    if code == 200: a.pop(); b.append(cur)
                    ans.update(undo=len(st['undo']), redo=len(st['redo']))
                    return self.reply(code, ans)
            self.reply(404, {'error': 'no ' + what})

    load()
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', port), H)
    url = 'http://127.0.0.1:%d/%s/%s' % (srv.server_port, token, quote_path(os.path.basename(page)))
    os.makedirs(EDIT_REG, exist_ok=True)
    reg = os.path.join(EDIT_REG, '%d.json' % srv.server_port)
    with open(reg + '.tmp', 'w') as f:
        json.dump({'port': srv.server_port, 'token': token, 'file': page, 'pid': os.getpid(), 'url': url}, f)
    os.chmod(reg + '.tmp', 0o600); os.replace(reg + '.tmp', reg)

    def stop(*_):
        threading.Thread(target=srv.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    def watch():
        while True:
            time.sleep(10)
            idle = time.time() - st['last']
            if idle > (IDLE_STOP if st['pinged'] else FIRST_STOP): stop(); return
    threading.Thread(target=watch, daemon=True).start()
    print('editing %s at %s' % (page, url), flush=True)
    try:
        srv.serve_forever()
    finally:
        srv.server_close()
        for p in (reg,):
            try: os.remove(p)
            except OSError: pass
        shutil.rmtree(work, ignore_errors=True)
        print('editor stopped', flush=True)


def quote_path(s):
    from urllib.parse import quote
    return quote(s)


def edit_stop(page_path=None):
    import signal
    n = 0
    for r in editors():
        if page_path and os.path.realpath(r['file']) != os.path.realpath(page_path): continue
        os.kill(r['pid'], signal.SIGTERM); n += 1
    import time
    for _ in range(100):                     # wait until they have gone (and taken their registry files with them)
        if not any(not page_path or os.path.realpath(r['file']) == os.path.realpath(page_path) for r in editors()): break
        time.sleep(0.1)
    print('stopped %d editor(s)' % n)


def edit_main(a):
    if a and a[0] == 'stop': return edit_stop(*a[1:2])
    if a and a[0] == 'list':
        for r in editors(): print(r['url'], ' ', r['file'])
        return
    import argparse
    ap = argparse.ArgumentParser(prog=os.environ.get('DECK_PROG', 'deck.py edit'))
    ap.add_argument('talk'); ap.add_argument('--browser', help='Safari, "Google Chrome", Firefox, ... (default: the default browser)')
    ap.add_argument('--foreground', action='store_true'); ap.add_argument('--no-open', action='store_true'); ap.add_argument('--port', type=int, default=0)
    o = ap.parse_args(a)
    edit(o.talk, o.browser, o.foreground, not o.no_open, o.port)


def main():
    a = sys.argv[1:]
    if a and a[0] == 'edit': return edit_main(a[1:])
    if a == ['selection']: return selection()
    if a and a[0] == 'reload' and len(a) <= 2: return reload(*a[1:])
    if len(a) == 3 and a[0] == 'pack': pack(a[1], a[2])
    elif len(a) == 3 and a[0] == 'unpack': unpack(a[1], a[2])
    elif len(a) >= 3 and a[0] == 'shots': render('shots', a[1], a[2], [int(x) for x in a[3:]])
    elif len(a) == 4 and a[0] == 'frames': render('frames', a[1], a[2], a[3])
    elif a and a[0] == 'serve' and len(a) <= 2: serve(*a[1:])
    elif len(a) == 4 and a[0] == 'picture': picture(a[1], a[2], a[3])
    elif len(a) in (3, 4) and a[0] == 'pptx': pptx(a[1], a[2], a[3] if len(a) == 4 else None)
    else: sys.exit(__doc__)


if __name__ == '__main__':
    main()
