"""Pictures and movies of the deck -> SRC_DIR/assets/, and assets.json.   usage: assets.py DECK.key SRC_DIR   (run in the work folder)
PDFs become SVG (their originals are kept in assets/originals/); formats a browser cannot show become PNG or MP4."""
import model, os, re, subprocess, sys, json, zipfile, hashlib, collections

KEY, SRC = sys.argv[1:3]
OUT = os.path.join(SRC, 'assets'); os.makedirs(OUT + '/originals', exist_ok=True)
z = zipfile.ZipFile(KEY)
by_name = collections.defaultdict(list); by_hash = {}
for n in z.namelist():
    if n.startswith('Data/') and not n.endswith('/'):
        by_name[re.sub(r'-\d+(\.[A-Za-z0-9]+)$', r'\1', n[5:])].append(n)
        by_hash[hashlib.sha1(z.read(n)).hexdigest()] = n
S, LAYOUTS, _ = model.load()
used = collections.OrderedDict()
def note(r, where):
    if r and r.get('filename'): used.setdefault(r.get('identifier') or r['filename'], dict(r=r, where=[]))['where'].append(where)
def fill_res(f):
    return (((f or {}).get('image') or {}).get('resource') or {}).get('indirect') if (f or {}).get('kind') == 'image' else None
for s in S:
    note(fill_res(s.get('bg')), s['n'])                                         # a picture as the slide's background
    for o in model.walk(s['objs']):
        note((o['b'].get('resource') or {}).get('indirect'), s['n'])
        note(fill_res(o['b'].get('fill')), s['n'])                              # a shape filled with a picture
for name, objs in LAYOUTS.items():
    for o in model.walk(objs):
        note((o['b'].get('resource') or {}).get('indirect'), 'layout ' + name)
        note(fill_res(o['b'].get('fill')), 'layout ' + name)
index = {}; taken = set(); warn = []


def run(*a):
    return subprocess.run(a, capture_output=True, text=True)


for key, u in used.items():
    fn = u['r']['filename']
    src = by_hash.get(u['r'].get('identifier') or '')
    if not src:
        c = by_name.get(fn, [])
        if len(c) != 1:
            warn.append(f'picture {fn}: {len(c)} files of that name in the deck' + ('' if c else '; left out'))
            if not c: continue
        src = c[-1]
    stem, ext = os.path.splitext(fn); ext = ext.lower()
    name = re.sub(r'[^A-Za-z0-9]+', '-', stem.lstrip('_')).strip('-').lower() or 'picture'
    if name.startswith('fig-'): name = name[4:]
    k = 2; base = name
    while name in taken: name = f'{base}-{k}'; k += 1
    taken.add(name)
    raw = z.read(src); e = dict(slides=u['where'], deck=fn)
    if ext == '.pdf':
        pdf = f'{OUT}/originals/{name}.pdf'; open(pdf, 'wb').write(raw)
        out = f'{OUT}/{name}.svg'
        r = run('pdftocairo', '-svg', pdf, out)
        if r.returncode or not os.path.exists(out):
            run('pdftocairo', '-png', '-singlefile', '-r', '288', pdf, f'{OUT}/{name}')
            e['file'] = f'assets/{name}.png'; warn.append(f'picture {fn}: could not be made an SVG; converted to PNG')
        else:
            svg = open(out, encoding='utf-8').read()
            m = re.search(r'width="([\d.]+)(pt)?" height="([\d.]+)(pt)?"', svg)
            if m: e['w'], e['h'] = float(m.group(1)), float(m.group(3))
            open(out, 'w', encoding='utf-8').write(svg.replace('<svg ', '<svg preserveAspectRatio="none" ', 1))    # let it stretch to the box Keynote gave it
            e['file'] = f'assets/{name}.svg'
    elif ext in ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg'):
        open(f'{OUT}/{name}{ext}', 'wb').write(raw); e['file'] = f'assets/{name}{ext}'
    elif ext in ('.mp4', '.m4v', '.mov'):
        tmp = f'{OUT}/originals/{name}{ext}'; open(tmp, 'wb').write(raw)
        codec = run('ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=codec_name', '-of', 'csv=p=0', tmp).stdout.strip()
        if ext == '.mp4' and codec == 'h264':
            os.replace(tmp, f'{OUT}/{name}.mp4')
        else:
            run('ffmpeg', '-y', '-v', 'error', '-i', tmp, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18', '-c:a', 'aac', '-movflags', '+faststart', f'{OUT}/{name}.mp4')
            os.remove(tmp)
        e['file'] = f'assets/{name}.mp4'
        run('ffmpeg', '-y', '-v', 'error', '-i', f'{OUT}/{name}.mp4', '-frames:v', '1', '-q:v', '3', f'{OUT}/{name}-poster.jpg')
        if os.path.exists(f'{OUT}/{name}-poster.jpg'): e['poster'] = f'assets/{name}-poster.jpg'
    elif ext in ('.mp3', '.m4a', '.wav', '.aiff', '.aif'):
        warn.append(f'sound {fn} is not converted'); continue
    else:
        tmp = f'{OUT}/originals/{name}{ext}'; open(tmp, 'wb').write(raw)
        r = run('sips', '-s', 'format', 'png', tmp, '--out', f'{OUT}/{name}.png')
        os.remove(tmp)
        if not os.path.exists(f'{OUT}/{name}.png'):
            warn.append(f'picture {fn}: format not understood; left out'); continue
        e['file'] = f'assets/{name}.png'
    e['bytes'] = os.path.getsize(os.path.join(SRC, e['file']))
    index[key] = e
lists = json.load(open('kx-lists.json')) if os.path.exists('kx-lists.json') else {}
k = 0
for ls in lists.values():
    for fn in (ls or {}).get('images') or []:
        if not fn or fn in index: continue
        if fn.startswith('app:'):
            # one of Keynote's built-in bullet pictures: it lives in the application, not in the deck
            hits = []
            for app in ('/Applications/Keynote Creator Studio.app', '/Applications/Keynote.app'):
                stem, e2 = os.path.splitext(fn[4:])
                for nm in (stem + '@2x' + e2, fn[4:]):
                    r = run('find', app + '/Contents', '-name', nm)
                    hits += [h for h in r.stdout.splitlines() if h.strip()]
                if hits: break
            if not hits: warn.append(f'bullet picture {fn[4:]} was not found in Keynote'); continue
            raw = open(hits[0], 'rb').read()
        elif ('Data/' + fn) in z.namelist(): raw = z.read('Data/' + fn)
        else: continue
        k += 1; ext = os.path.splitext(fn)[1].lower()
        if ext == '.pdf':
            open(f'{OUT}/originals/bullet-{k}.pdf', 'wb').write(raw)
            if run('pdftocairo', '-svg', f'{OUT}/originals/bullet-{k}.pdf', f'{OUT}/bullet-{k}.svg').returncode == 0: index[fn] = dict(file=f'assets/bullet-{k}.svg', slides=['list style'])
        elif ext in ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg'):
            open(f'{OUT}/bullet-{k}{ext}', 'wb').write(raw); index[fn] = dict(file=f'assets/bullet-{k}{ext}', slides=['list style'])
        else:
            tmp = f'{OUT}/originals/bullet-{k}{ext}'; open(tmp, 'wb').write(raw)
            run('sips', '-s', 'format', 'png', tmp, '--out', f'{OUT}/bullet-{k}.png'); os.remove(tmp)
            if os.path.exists(f'{OUT}/bullet-{k}.png'): index[fn] = dict(file=f'assets/bullet-{k}.png', slides=['list style'])
        if fn in index: index[fn]['bytes'] = os.path.getsize(os.path.join(SRC, index[fn]['file']))
if not os.listdir(OUT + '/originals'): os.rmdir(OUT + '/originals')
json.dump(index, open('assets.json', 'w'), indent=1)
json.dump(warn, open('assets-warnings.json', 'w'))
print(len(index), 'pictures and movies,', sum(v['bytes'] for v in index.values()), 'bytes;', len(warn), 'warnings')
