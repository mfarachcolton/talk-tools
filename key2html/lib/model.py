"""Merge what Keynote reports live (dump.json, from dump.js) with what the saved file holds (kx.json, from kx.mjs)."""
import json, collections


def _conv(o, by_text, by_id, reffed, used):
    raw = o['raw']; t = raw['canvasObjectType']; b = raw.get(t, {})
    m = {'kind': raw['kind'], 'type': t, 'ph': o.get('ph'), 'b': b, 'uuid': raw['id']['objectUUID'], 'root': raw['id'].get('rootUUID'), 'ad': o.get('_ad')}
    g = b.get('geometry')
    if g:
        m['x'] = g['position']['x']; m['y'] = g['position']['y']; m['w'] = g['size']['width']; m['h'] = g['size']['height']
        m['angle'] = g['angle']; m['flip'] = g['flipHorizontally']
    if 't' in o and o['t'].get('text') is not None:
        tt = o['t']; m['text'] = tt['text']; m['layout'] = tt.get('layout'); m['indent'] = tt.get('indent')
        st = None; ad = o.get('_ad')
        if ad and ad.get('ref4') is not None: st = by_id.get(str(ad['ref4']))
        if st is None:
            cands = [x for x in by_text.get(tt['text'], []) if x['id'] not in used and str(x['id']) not in reffed
                     and not (x['text'] == '￼' and not x.get('eqs'))]
            st = cands[0] if cands else None
        if st is not None: used.add(st['id'])
        m['st'] = st
    if 'children' in o:
        kids = (o.get('_ad') or {}).get('children') or []
        if len(kids) == len(o['children']):
            for c, x in zip(o['children'], kids): c['_ad'] = x
        m['children'] = [_conv(c, by_text, by_id, reffed, used) for c in o['children']]
    return m


def load(dump='dump.json', kx='kx.json'):
    d = json.load(open(dump)); k = json.load(open(kx))
    ds = d['slides']
    if len(ds) != len(k): k = [a for a in k if not a.get('skipped')]          # Keynote's interface may leave skipped slides out
    if len(ds) != len(k): raise SystemExit('the saved file has %d slides but Keynote reports %d' % (len(k), len(ds)))
    pairs = [(s, a) for s, a in zip(ds, k) if not (s.get('skipped') or a.get('skipped'))]
    for i, (s, a) in enumerate(pairs): s['number'] = i + 1                       # the numbers Keynote shows: skipped slides have none
    slides = []
    for s, a in pairs:
        by_text = collections.defaultdict(list)
        for st in a['storages']: by_text[st['text']].append(st)
        by_id = {str(st['id']): st for st in a['storages']}
        ad_list = [x for x in a['drawables'] if 'placeholder' not in x]
        def allrefs(lst):
            for x in lst:
                if x.get('ref4') is not None: yield str(x['ref4'])
                yield from allrefs(x.get('children') or [])
        reffed = set(allrefs(ad_list))
        if len(ad_list) == len(s['objs']):
            for o, x in zip(s['objs'], ad_list): o['_ad'] = x
        used = set()
        objs = [_conv(o, by_text, by_id, reffed, used) for o in s['objs']]
        slides.append({'n': s['number'], 'id': (s.get('id') or {}).get('objectUUID'), 'layout': s['layout'], 'notes': s.get('notes', ''), 'objs': objs, 'matched': len(ad_list) == len(s['objs']),
                       'transition': a['transition'], 'builds': a['builds'], 'order': a['order'], 'skipped': s['skipped'], 'bg': s.get('bg')})
    layouts = {}
    for name, objs in (d.get('layouts') or {}).items():
        if isinstance(objs, list):
            layouts[name] = [_conv(o, {}, {}, set(), set()) for o in objs]
    return slides, layouts, d.get('doc')


def equations(kx='kx.json'):
    out = []
    for a in json.load(open(kx)):
        for st in a['storages']:
            for q in st.get('eqs') or []:
                run = next((r for r in st.get('runs') or [] if r['start'] <= q.get('index', -1) < r['end']), None)
                if run: q = dict(q, runFont=run['f'].get('fontName'), runBold=run['f'].get('bold'))      # the words around it: \text{...} is set in their font
                out.append(q)
        def walk_d(lst):
            for d in lst:
                if d.get('tex'): out.append(dict(tex=d['tex'], size=d.get('eqsize') or 12, depth=d.get('depth'), fileName=d.get('fileName'), w=(d.get('g') or {}).get('width'), h=(d.get('g') or {}).get('height')))
                walk_d(d.get('children') or [])
        walk_d(a['drawables'])
    return out


def walk(objs):
    for o in objs:
        yield o
        if 'children' in o: yield from walk(o['children'])
