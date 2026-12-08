#!/usr/bin/env python3
"""key2html: turn a Keynote deck into one self-contained HTML talk, and say how close the result is.

  key2html DECK.key                 -> DECK.html next to the deck, and "DECK conversion report.txt"
  key2html DECK.key -o OUT.html     choose the output
  key2html DECK.key --force         replace an existing output
  key2html DECK.key --pptx          also make DECK.pptx from the result (one PowerPoint slide per click)
  key2html DECK.key --keep DIR      keep the work folder (screenshots, comparisons, intermediate data)
  key2html DECK.key --math keynote  the math as Keynote drew it: identical to the deck; equations added later are drawn by
                                    Keynote's equation engine where it is installed, and on a computer without it every
                                    equation is set again by LaTeX
  key2html DECK.key --math latex    the math set by LaTeX (STIX Two, tex/preamble.tex in the talk), so the talk has nothing
                                    tied to Keynote; spacing around it is checked against the deck as usual
  Without --math, key2html asks (in a terminal) or stops and says to choose.

The deck itself is never touched: a scratch copy is opened in Keynote (in the background) and closed again.
Needs: Keynote Creator Studio with "Allow external assistants to connect" on, Google Chrome, node, and the keynote-edit tools.
"""
import hashlib, sys, os, re, json, time, shutil, subprocess, tempfile, argparse, zipfile, glob, io

ROOT = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(ROOT, 'lib'); PLAYER = os.path.join(ROOT, 'player')
KM = os.path.expanduser('~/.claude/skills/keynote-edit/mcp/km')
PY = sys.executable
T0 = time.time()


def say(msg): print('[%4.0f s] %s' % (time.time() - T0, msg), flush=True)


def die(msg):
    print('\nkey2html: ' + msg, file=sys.stderr); sys.exit(1)


def run(cmd, cwd=None, stdin=None, timeout=1800, ok=False, env=None):
    e = dict(os.environ, PYTHONPATH=LIB, K2H_PLAYER=PLAYER); e.update(env or {})
    r = subprocess.run(cmd, cwd=cwd, input=stdin, capture_output=True, text=True, timeout=timeout, env=e)
    if r.returncode and not ok:
        die('step failed: %s\n%s\n%s' % (' '.join(str(c) for c in cmd[:4]), r.stdout[-1500:], r.stderr[-3000:]))
    return r


def km_js(name, js, timeout=600):
    """Run a script in Keynote; None if Keynote stopped it for taking too long (it allows 30 s per script)."""
    for attempt in range(3):
        r = run([KM, 'js', '--raw', '-d', name], stdin=js, timeout=timeout, ok=True)
        if not r.returncode: break
        if 'timed out' in (r.stdout + r.stderr): return None
        if attempt < 2 and re.search(r'Invalid value|no longer available|503', r.stdout + r.stderr):     # now and then Keynote is briefly not ready: ask again
            time.sleep(3); continue
        die('Keynote: ' + (r.stdout[-1500:] + r.stderr[-1500:]))
    try: return json.loads(r.stdout)
    except Exception: die('Keynote returned something unexpected:\n' + r.stdout[:600] + r.stderr[:600])


def slow_slide(run, k):
    """One slide read a few objects per script."""
    first = run([k], objs=[0, 0])
    if first is None: return None
    sl = first['slides'][0]; n = sl['objCount']; i = 0; step = 8
    while i < n:
        part = run([k], objs=[i, min(n, i + step)])
        if part is None:
            if step == 1: return None
            step = max(1, step // 2); continue
        sl['objs'] += part['slides'][0]['objs']; i += step
    return first


def read_slides(name):
    """Everything Keynote's connection tells about the slides, a few slides per script (Keynote stops a script after 30 s)."""
    DUMP = open(os.path.join(LIB, 'dump.js')).read()
    def run(want=(), layouts=None, objs=None):     # (globals outlive a script: set them all every time)
        return km_js(name, 'globalThis.__want=%s; globalThis.__nolayouts=%s; globalThis.__layouts=%s; globalThis.__objs=%s;\n' % (json.dumps(list(want)), 'false' if layouts else 'true', json.dumps(layouts), json.dumps(objs)) + DUMP)
    head = run()
    if head is None: die('Keynote does not answer in time even for the list of slides')
    n = head['count']; out = dict(head, slides=[]); k = 1; step = 12
    while k <= n:
        want = list(range(k, min(n, k + step - 1) + 1))
        part = run(want)
        if part is None and step == 1:
            part = slow_slide(run, k)
            if part is None: die('Keynote takes more than 30 s to describe one object of slide %d' % k)
        if part is None:
            step = max(1, step // 2); continue
        out['slides'] += part['slides']; k += len(want); step = min(12, step * 2)
    names = sorted(set(s['layout'] for s in out['slides'] if s.get('layout')))
    out['layouts'] = {}
    for nm in names:
        part = run((), [nm])
        out['layouts'][nm] = (part or {}).get('layouts', {}).get(nm, {'error': 'Keynote took too long'})
    return out


def osa(script, timeout=1200):
    return subprocess.run(['osascript', '-e', script], capture_output=True, text=True, timeout=timeout)


def main():
    ap = argparse.ArgumentParser(prog='key2html', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('deck'); ap.add_argument('-o', '--output'); ap.add_argument('--force', action='store_true')
    ap.add_argument('--pptx', action='store_true'); ap.add_argument('--keep'); ap.add_argument('--rounds', type=int, default=3)
    ap.add_argument('--math', choices=('keynote', 'latex'), help="the math as Keynote drew it, or set by LaTeX")
    a = ap.parse_args()
    if not a.math:
        if not sys.stdin.isatty():
            die('choose how the math is drawn: --math keynote (as Keynote drew it, identical to the deck) or --math latex '
                '(set by LaTeX, nothing tied to Keynote)')
        while a.math not in ('keynote', 'latex'):
            ans = input('Math: as Keynote drew it (identical to the deck), or set by LaTeX (nothing tied to Keynote)? [k/l] ').strip().lower()
            a.math = {'k': 'keynote', 'keynote': 'keynote', 'l': 'latex', 'latex': 'latex'}.get(ans)
    if a.math == 'latex':
        if not (shutil.which('latex') and shutil.which('dvisvgm')): die('--math latex needs LaTeX (latex and dvisvgm, from MacTeX)')
        os.environ['DECK_EQUATIONS'] = 'latex'      # every pack (deck.py) sets all the math with LaTeX
    deck = os.path.abspath(a.deck)
    if not os.path.exists(deck): die('no such file: ' + deck)
    if os.path.isdir(deck) or not zipfile.is_zipfile(deck): die('this deck is a folder package or not a Keynote file; in Keynote use File > Advanced > Change File Type > Single File, then try again')
    out = os.path.abspath(a.output) if a.output else os.path.splitext(deck)[0] + '.html'
    report_path = os.path.splitext(out)[0] + ' conversion report.txt'
    if os.path.exists(out) and not a.force: die(f'{out} already exists (it may hold edits made since the last conversion). Use --force to replace it, or -o for another name.')
    for tool in ('node', 'pdftocairo', 'ffmpeg'):
        if not shutil.which(tool): die(f'{tool} is not installed (needed for the conversion)')
    if not os.path.exists(KM): die('the keynote-edit tools are not installed (' + KM + ')')
    work = os.path.abspath(a.keep) if a.keep else tempfile.mkdtemp(prefix='key2html-')
    conv = os.path.join(work, 'conv'); src = os.path.join(work, 'src')
    for d in (conv, src): os.makedirs(d, exist_ok=True)
    name = 'k2h-%d' % os.getpid(); copy = os.path.join(conv, name + '.key')
    shutil.copyfile(deck, copy)
    pristine = os.path.join(conv, 'deck-as-saved.key'); shutil.copyfile(deck, pristine)      # Keynote may save over the copy it has open: files are read from this one

    # ---- Keynote: open the scratch copy, read everything, export reference images
    st = run([KM, 'status'], ok=True, timeout=120)
    if st.returncode: die('Keynote is not answering. Open Keynote Creator Studio, turn on Settings > General > "Allow external assistants to connect to Keynote", and allow "Claude keynote-edit" if it asks.\n' + (st.stderr or st.stdout)[-400:])
    # one conversion at a time: two scratch decks open in Keynote at once disturb each other
    import fcntl
    os.makedirs(os.path.join(ROOT, 'cache'), exist_ok=True)
    lock = open(os.path.join(ROOT, 'cache', 'running.lock'), 'w')
    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        say('another key2html is running; waiting for it to finish'); fcntl.flock(lock, fcntl.LOCK_EX)
    say('opening a scratch copy in Keynote (in the background)')
    subprocess.run(['open', '-g', '-a', 'Keynote Creator Studio', copy], check=True)
    try:
        t_open = time.time()
        while time.time() - t_open < 900:                       # a big deck can keep Keynote busy for minutes while it opens
            try:
                if name in run([KM, 'windows'], ok=True, timeout=60).stdout: break
            except subprocess.TimeoutExpired: pass
            time.sleep(2)
        else: die('Keynote did not open the scratch copy within 15 minutes')
        say('reading the slides')
        dump = read_slides(name)
        open(os.path.join(conv, 'dump.json'), 'w').write(json.dumps(dump))
        doc = dump.get('doc') or {}
        if doc.get('width') and (round(doc['width']), round(doc['height'])) != (1920, 1080):
            die('this deck is %d x %d; only 1920 x 1080 decks are supported' % (doc['width'], doc['height']))
        run(['node', os.path.join(LIB, 'kx.mjs'), pristine, 'kx.json'], cwd=conv)
        say('%d slides; asking Keynote for its own picture of each (the reference)' % len(dump['slides']))
        kn = os.path.join(conv, 'kn_png'); os.makedirs(kn, exist_ok=True)
        r = osa('with timeout of 1800 seconds\ntell application id "com.apple.Keynote" to export (first document whose name starts with "%s") to POSIX file "%s" as slide images with properties {image format:PNG, skipped slides:false}\nend timeout' % (name, kn), timeout=1900)
        if not glob.glob(kn + '/*.png'): die('Keynote did not export its slide images:\n' + r.stderr[-600:])
        say('pictures, fonts, first conversion')
        run([PY, os.path.join(LIB, 'assets.py'), pristine, src], cwd=conv)
        run([PY, os.path.join(LIB, 'convert.py'), src], cwd=conv)
        need = json.load(open(os.path.join(conv, 'need.json')))
        if need:
            say('%d object(s) cannot be converted: fetching Keynote\'s picture of each' % len(need))
            fetch_pictures(need, name, conv, src)
    finally:
        osa('tell application id "com.apple.Keynote" to close (every document whose name starts with "%s") saving no' % name, timeout=120)

    # ---- the talk's source folder
    for f in ('engine.js', 'engine.css'): shutil.copy(os.path.join(PLAYER, f), src)
    os.makedirs(os.path.join(src, 'tools'), exist_ok=True); os.makedirs(os.path.join(src, 'tex'), exist_ok=True)
    for f in ('deck.py', 'editor.js'): shutil.copy(os.path.join(PLAYER, f), os.path.join(src, 'tools'))
    shutil.copy(os.path.join(PLAYER, 'preamble.tex'), os.path.join(src, 'tex'))
    shutil.copy(os.path.join(ROOT, 'tools', 'eqk.m'), os.path.join(src, 'tools'))      # Keynote's equation engine, for equations added later
    open(os.path.join(src, 'title.txt'), 'w', encoding='utf-8').write(os.path.splitext(os.path.basename(deck))[0] + '\n')
    # the programs that made the deck's figures and movies travel inside the talk: a folder "<deck name> sources" next to the deck
    srcdir = os.path.splitext(deck)[0] + ' sources'
    if os.path.isdir(srcdir):
        shutil.copytree(srcdir, os.path.join(src, 'sources'), dirs_exist_ok=True, ignore=shutil.ignore_patterns('.DS_Store', '__pycache__', '*.pyc', '.venv', 'venv'))
        say('took the figure and movie sources from "%s"' % os.path.basename(srcdir))
    run([PY, os.path.join(LIB, 'eqk.py'), pristine, src], cwd=conv)
    html = os.path.join(work, 'talk.html'); deckpy = os.path.join(src, 'tools', 'deck.py')

    def build(tag):
        run([PY, os.path.join(LIB, 'convert.py'), src], cwd=conv)
        write_readme(src, deck, None)
        r = run([PY, deckpy, 'pack', src, html], cwd=conv, timeout=3600)
        shots = os.path.join(work, 'shots-' + tag)
        r2 = run([PY, os.path.join(LIB, 'compare.py'), 'shots', html, shots], cwd=conv, timeout=3600)
        return shots, r2.stdout

    # ---- calibrate: compare with Keynote's pictures line by line, correct, repeat
    for k in range(a.rounds):
        say('checking against Keynote, round %d of %d' % (k + 1, a.rounds))
        shots, _ = build('r%d' % k)
        run([PY, os.path.join(LIB, 'compare.py'), 'tables', shots, 'kn_png'], cwd=conv)       # a table that does not look like Keynote's goes back to being a picture
        run([PY, os.path.join(LIB, 'compare.py'), 'measure', shots, 'kn_png', '--apply'], cwd=conv)
    say('final build')
    shots, shot_out = build('final')
    run([PY, os.path.join(LIB, 'compare.py'), 'measure', shots, 'kn_png'], cwd=conv)
    run([PY, os.path.join(LIB, 'compare.py'), 'diff', shots, 'kn_png', os.path.join(work, 'diff')], cwd=conv)
    # Keynote's printed pages that no slide uses any more (every table on them became a real table)
    used = open(os.path.join(src, 'slides.html'), encoding='utf-8').read()
    for f in glob.glob(os.path.join(src, 'assets', 'objects-slide-*.svg')) + glob.glob(os.path.join(src, 'assets', 'object-*.png')):
        if 'assets/' + os.path.basename(f) not in used: os.remove(f)
    report = make_report(deck, conv, work, shot_out)
    # the conversion's own record goes inside the talk
    kdir = os.path.join(src, 'tools', 'keynote'); os.makedirs(kdir, exist_ok=True)
    for f in ('corr.json', 'warnings.json', 'residual.json'):
        if os.path.exists(os.path.join(conv, f)): shutil.copy(os.path.join(conv, f), kdir)
    open(os.path.join(kdir, 'conversion report.txt'), 'w', encoding='utf-8').write(report)
    # which picture of the deck each asset is (the names the deck's sources/ README uses)
    try:
        A = json.load(open(os.path.join(conv, 'assets.json')))
        pics = {v['file']: dict(deck=v.get('deck') or (k if '.' in k else None), slides=v.get('slides')) for k, v in A.items() if v.get('file')}
        json.dump(pics, open(os.path.join(kdir, 'pictures.json'), 'w'), indent=1, sort_keys=True)
    except Exception: pass
    write_readme(src, deck, report)
    # the talk as converted, and what each object was in Keynote: html2key compares the edited talk with this
    bdir = os.path.join(src, 'base'); os.makedirs(bdir, exist_ok=True)
    shutil.copy(os.path.join(src, 'slides.html'), os.path.join(bdir, 'slides.html'))
    shutil.copy(os.path.join(conv, 'keynote-map.json'), os.path.join(bdir, 'keynote.json'))
    json.dump(dict(deck=os.path.basename(deck), converted=time.strftime('%Y-%m-%d %H:%M:%S'), sha256=hashlib.sha256(open(deck, 'rb').read()).hexdigest()),
              open(os.path.join(bdir, 'meta.json'), 'w'), indent=1)
    run([PY, deckpy, 'pack', src, html], cwd=conv, timeout=3600)
    shutil.copyfile(html, out)
    open(report_path, 'w', encoding='utf-8').write(report)
    say('done')
    print('\n' + report)
    print('talk:    ' + out + '\nreport:  ' + report_path)
    if a.pptx:
        say('making the PowerPoint')
        pp = os.path.splitext(out)[0] + '.pptx'
        run([PY, deckpy, 'pptx', out, pp], timeout=7200)
        print('pptx:    ' + pp)
    if a.keep: print('work folder kept: ' + work)
    else: shutil.rmtree(work, ignore_errors=True)


PIC_JS = """
// copy each listed slide (by id) right after itself, keeping only the listed objects on the copy
const want = %s, made = [];
for (const [id, idx] of want) {
  const copy = await slides.duplicateSlide(id, id);
  made.push([id, copy.id]);
  const os = await slides.getSlideObjects(copy.id);
  for (let i = 0; i < os.length; i++) {
    if (idx.includes(i)) continue;
    try { await objectDeletion.deleteObjects([os[i].id]); } catch (e) { try { await objectOpacity.setObjectOpacity([os[i].id], 0); } catch (e2) {} }
  }
}
return made;
"""
IDS_JS = "return (await slides.getSlides()).filter(s => !s.skipped).map(s => [s.number, s.id]);"
SKIP_JS = "await slides.skipSlides(%s, true); return true;"
ORDER_JS = "return (await slides.getSlides()).filter(s => !s.skipped).map(s => s.id);"


def strip_page_bg(svg):
    """the printed page's own background (a rectangle covering the whole page, sometimes with a margin around it) would hide
    what lies behind the object on the slide: drop the first such shape after the glyph definitions"""
    i = svg.find('</defs>'); i = i + 7 if i >= 0 else 0
    def covers(m):
        a = dict(re.findall(r'(\w[\w-]*)="([^"]*)"', m.group(0)))
        try:
            if m.group(0).startswith('<rect'):
                x, y, w, h = (float(a.get(k, 0)) for k in ('x', 'y', 'width', 'height'))
                return x <= 0.5 and y <= 0.5 and x + w >= 1919.5 and y + h >= 1079.5
            nums = [float(v) for v in re.findall(r'-?[\d.]+', a.get('d', ''))]
            xs, ys = nums[0::2], nums[1::2]
            return len(nums) <= 12 and min(xs) <= 0.5 and min(ys) <= 0.5 and max(xs) >= 1919.5 and max(ys) >= 1079.5
        except (ValueError, IndexError): return False
    for m in re.finditer(r'<(?:rect|path)\b[^>]*?/>\s*', svg[i:]):
        if 'clip' in m.group(0): continue
        if covers(m): return svg[:i + m.start()] + svg[i + m.end():]
        break                                                  # only the first shape drawn can be the page itself
    return svg


def fetch_pictures(need, name, conv, src):
    """Keynote's own drawing of every object that could not be converted.
    Vector: on the scratch copy, each slide is copied with only those objects left on it, and Keynote prints the copies to PDF.
    Whatever that does not cover is fetched as a pixel picture, one point per pixel."""
    import re
    from PIL import Image, ImageCms
    fb = {}
    os.makedirs(os.path.join(src, 'assets'), exist_ok=True)
    by_slide = {}
    for u, v in need.items():
        if isinstance(v.get('slide'), int) and v.get('top') is not None: by_slide.setdefault(v['slide'], set()).add(v['top'])
    if by_slide:
        ids = {n: i for n, i in (km_js(name, IDS_JS) or [])}       # Keynote's slide number -> the slide's id, before any copies
        made, todo, copy_of = [], [n for n in sorted(by_slide) if n in ids], {}
        idk = lambda i: i.get('objectUUID') if isinstance(i, dict) else str(i)       # a slide's id is {rootUUID, objectUUID}
        back = {idk(i): n for n, i in ids.items()}
        step = 8
        while todo:                                                    # a few slides per script: Keynote stops a script after 30 s
            part = todo[:step]
            got = km_js(name, PIC_JS % json.dumps([[ids[n], sorted(by_slide[n])] for n in part]))
            if got is None:
                if step == 1: say('Keynote takes too long to copy slide %d; its objects will be pixel pictures' % part[0]); todo = todo[1:]
                else: step = max(1, step // 2)
                continue
            for orig, cp in got if isinstance(got, list) else []: copy_of[idk(cp)] = back.get(idk(orig))
            made += part; todo = todo[len(part):]
        # a script that ran out of time may still have made its copies: those print too, so each page is matched by its slide's id
        if made and km_js(name, SKIP_JS % json.dumps([ids[n] for n in ids])) is None:
            say('Keynote took too long to set the slides aside for printing; the objects will be pixel pictures'); made = []
        order = (km_js(name, ORDER_JS) or []) if made else []
        if by_slide and not made: say('no slide copies for printing (%d slides wanted, %d slide ids read)' % (len(by_slide), len(ids)))
        pdf = os.path.join(conv, 'objects.pdf')
        if made:
            osa('with timeout of 1800 seconds\ntell application id "com.apple.Keynote" to export (first document whose name starts with "%s") to POSIX file "%s" as PDF with properties {skipped slides:false}\nend timeout' % (name, pdf), timeout=1900)
        pages = 0
        if made and os.path.exists(pdf):
            info = subprocess.run(['pdfinfo', pdf], capture_output=True, text=True).stdout
            m = re.search(r'Pages:\s+(\d+)', info); pages = int(m.group(1)) if m else 0
        if made and pages != len(order): say('Keynote printed %d page(s) for %d slide copies; the objects will be pixel pictures' % (pages, len(order)))
        if pages and pages == len(order):
            done = set()
            for i, cid in enumerate(order):
                n = copy_of.get(idk(cid))
                if n is None or n in done: continue
                done.add(n)
                fn = 'assets/objects-slide-%d.svg' % n; out = os.path.join(src, fn)
                rr = subprocess.run(['pdftocairo', '-svg', '-f', str(i + 1), '-l', str(i + 1), pdf, out], capture_output=True, text=True)
                if rr.returncode or not os.path.exists(out): continue
                svg = open(out, encoding='utf-8').read()
                # the page's own white background would hide what lies behind the object on the slide
                svg = strip_page_bg(svg)
                open(out, 'w', encoding='utf-8').write(svg)
                for u, v in need.items():
                    if v.get('slide') == n: fb[u] = dict(file=fn, page=True)
    ids = [(u, v) for u, v in need.items() if u not in fb]
    for k in range(0, len(ids), 4):
        part = ids[k:k + 4]
        js = 'const ims = [];\nfor (const id of %s) ims.push(await canvasImage.getObjectsImage([id]));\nreturn blob.view(...ims);' % json.dumps(
            [dict(objectUUID=u, rootUUID=v.get('root')) for u, v in part])
        r = run([KM, 'js', '--raw', '-d', name], stdin=js, ok=True, timeout=300)
        files = [l[7:].strip() for l in r.stdout.splitlines() if l.startswith('image: ')]
        if len(files) != len(part): continue                       # those objects stay missing; the report says so
        for (u, v), f in zip(part, files):
            im = Image.open(f); icc = im.info.get('icc_profile')
            if icc:
                try: im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile('sRGB'), outputMode=im.mode)
                except Exception: pass
            fn = 'assets/object-%s.png' % u[:8].lower()
            im.save(os.path.join(src, fn)); fb[u] = dict(file=fn, w=im.width, h=im.height)
            os.remove(f)
    json.dump(fb, open(os.path.join(conv, 'fallback.json'), 'w'))
    json.dump([v for u, v in need.items() if u not in fb], open(os.path.join(conv, 'missing.json'), 'w'))


def make_report(deck, conv, work, shot_out):
    J = lambda f, d: json.load(open(os.path.join(conv, f))) if os.path.exists(os.path.join(conv, f)) else d
    warn = J('warnings.json', []) + J('assets-warnings.json', [])
    res = J('residual.json', {}); rows = J('measured.json', []); missing = J('missing.json', [])
    scores = json.load(open(os.path.join(work, 'diff', 'scores.json'))) if os.path.exists(os.path.join(work, 'diff', 'scores.json')) else []
    L = ['Conversion of ' + os.path.basename(deck) + ', ' + time.strftime('%Y-%m-%d %H:%M'), '']
    nsl = len(scores)
    L.append('%d slides. Compared with Keynote\'s own pictures of them:' % nsl)
    if res.get('lines'):
        L.append('  %d lines of text measured' % res['lines'] + ('' if not res.get('hidden') else ' (%d more could not be checked: covered by another object in Keynote\'s picture)' % res['hidden']))
        L.append('  up/down:    median %.2f px off, 90%% within %.1f px, %d line(s) more than 2 px off' % (res['dy_median'], res['dy_90'], res['dy_over2']))
        L.append('  left/right: median %.2f px off, 90%% within %.1f px, %d line(s) more than 2 px off' % (res['dx_median'], res['dx_90'], res['dx_over2']))
    if 'equations missing 0' not in shot_out: L.append('  !! some equations did not render: ' + shot_out.strip()[-200:])
    if 'console []' not in shot_out: L.append('  !! the talk reported errors while playing: ' + shot_out.strip()[-300:])
    tabs = J('tables.json', []); badt = J('tables-bad.json', [])
    real = [t for t in tabs if t.get('rows')]
    if real: L.append('  %d table(s) converted as real tables' % len(real))
    if len(tabs) > len(real): L.append('  %d other object(s) converted by less certain rules (connection lines, line ends, turned shapes, text in shapes, cropped pictures) and checked' % (len(tabs) - len(real)))
    if badt: L.append('  %d of those kept as Keynote\'s picture because the converted one did not look the same' % len(badt))
    if scores:
        vals = sorted(p for p, m, n in scores); med = vals[len(vals) // 2]
        bad = [(p, n) for p, m, n in scores if p > max(5.0, 4 * med)]
        L.append('  share of each slide\'s pixels that differ clearly: median %.1f%%, worst %.1f%% (slide %d)' % (med, scores[0][0], scores[0][2]))
        if bad:
            L.append(''); L.append('LOOK AT THESE SLIDES (they differ from Keynote much more than the rest):')
            L += ['  slide %d: %.1f%% of its pixels differ' % (n, p) for p, n in bad]
    far = [r for r in rows if abs(r['dy']) > 2 or abs(r['dx']) > 6]
    if far:
        L.append(''); L.append('Lines more than 2 px off vertically or 6 px sideways:')
        L += ['  slide %d: %+.0f px down, %+.0f px right: %s' % (r['n'], -r['dy'], -r['dx'], (r['text'] or '(an equation)')[:50]) for r in sorted(far, key=lambda r: r['n'])[:40]]
    if missing:
        L.append(''); L.append('MISSING (Keynote gave no picture for them):')
        L += ['  slide %s: %s' % (m.get('slide'), m.get('why')) for m in missing]
    L.append('')
    if warn:
        L.append('Not converted as such, or to know about (%d):' % len(warn)); L += ['  ' + w for w in warn]
    else: L.append('Everything on the slides was converted as such.')
    return '\n'.join(L) + '\n'


def write_readme(src, deck, report):
    t = open(os.path.join(PLAYER, 'README.md'), encoding='utf-8').read()
    t = t.replace('@DECK@', os.path.basename(deck)).replace('@DATE@', time.strftime('%Y-%m-%d'))
    t = t.replace('@REPORT@', ('    ' + report.replace('\n', '\n    ')).rstrip() if report else '    (written at the end of the conversion)')
    open(os.path.join(src, 'README.md'), 'w', encoding='utf-8').write(t)


if __name__ == '__main__':
    main()
