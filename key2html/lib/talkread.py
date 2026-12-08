"""Read a talk's slides in a browser (lib/extract.js), for html2key."""
import os, json, tempfile, pathlib

HERE = os.path.dirname(os.path.abspath(__file__))


def page(src, slides_file):
    css = ''.join(open(os.path.join(src, f), encoding='utf-8').read() for f in ('engine.css', 'theme.css') if os.path.exists(os.path.join(src, f)))
    body = open(slides_file, encoding='utf-8').read()
    return '<!doctype html><meta charset="utf-8"><style>%s</style><main id="deck">%s</main>' % (css, body)


def extract(src, slides_files):
    """[slides of each file]: see extract.js for what each slide holds."""
    from playwright.sync_api import sync_playwright
    js = open(os.path.join(HERE, 'extract.js'), encoding='utf-8').read()
    out = []
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        b = p.chromium.launch(channel='chrome', headless=True)
        pg = b.new_page(viewport={'width': 1920, 'height': 1080})
        for i, f in enumerate(slides_files):
            fp = os.path.join(tmp, 'p%d.html' % i)
            open(fp, 'w', encoding='utf-8').write(page(src, f))
            pg.goto(pathlib.Path(fp).as_uri())
            out.append(pg.evaluate(js))
        b.close()
    return out


if __name__ == '__main__':
    import sys
    r = extract(sys.argv[1], sys.argv[2:])
    json.dump(r, sys.stdout)
