// Read a talk's slides the way html2key compares them: every object on every slide with its place, paint, builds and
// text, the text as lines of characters each with the style the browser computes for it.
// Runs in a page that holds engine.css, theme.css and slides.html (no player needed).
() => {
  const px = v => { const f = parseFloat(v); return isFinite(f) ? Math.round(f * 100) / 100 : null; };
  const SKIP = new Set(['bul', 'lbl', 'bulimg', 'tbg']);
  const styleOf = el => {
    const c = getComputedStyle(el), a = el.closest('a[href]');
    return [c.fontFamily.replace(/["']/g, ''), c.fontWeight, c.fontStyle, px(c.fontSize), c.color,
            /underline/.test(c.textDecorationLine) ? 'u' : '', a ? a.getAttribute('href') : ''].join('|');
  };
  function lines(top) {
    const out = [[]]; let started = false;
    const newline = () => { if (out[out.length - 1].length || started) out.push([]); };
    const walk = (n) => {
      if (n.nodeType === 3) {
        const st = styleOf(n.parentElement);
        for (const ch of n.data.replace(/[\t\n\r ]+/g, ' ')) if (ch !== '​') out[out.length - 1].push([ch, st]);
        return;
      }
      if (n.nodeType !== 1) return;
      const cl = n.classList;
      if ([...cl].some(c => SKIP.has(c))) return;
      if (n.tagName === 'BR') { out.push([]); return; }
      if (cl.contains('tex')) { out[out.length - 1].push(['￼', styleOf(n), n.dataset.tex || n.textContent.trim()]); return; }
      if (cl.contains('tri')) { out[out.length - 1].push(['▼', styleOf(n)]); return; }
      if (n.tagName === 'IMG' && cl.contains('emoji')) { out[out.length - 1].push([n.alt, styleOf(n)]); return; }
      if (n.tagName === 'svg' || n.tagName === 'IMG' || n.tagName === 'VIDEO') return;
      if (n.tagName === 'P') { newline(); started = true; }
      for (const c of n.childNodes) walk(c);
    };
    for (const c of top.childNodes) walk(c);
    const L = out.map(l => {                                  // what the browser shows: spaces at either end of a line do not count
      while (l.length && l[0][0] === ' ') l.shift();
      while (l.length && l[l.length - 1][0] === ' ') l.pop();
      return l;
    });
    while (L.length && !L[L.length - 1].length) L.pop();
    return L;
  }
  // ---- gradients, in one form whatever way the talk writes them: {t: 'linear', x1, y1, x2, y2} or {t: 'radial', cx, cy, r, sx, sy}
  // in the box's own pixels, stops [[offset, '#RRGGBB', alpha]], op (opacity)
  const probe = document.createElement('span');
  const hexa = (col) => {
    probe.style.color = ''; probe.style.color = col || 'transparent'; document.body.appendChild(probe);
    const m = getComputedStyle(probe).color.match(/[\d.]+/g) || [0, 0, 0, 0]; probe.remove();
    const h = '#' + m.slice(0, 3).map(v => Math.round(+v).toString(16).padStart(2, '0')).join('').toUpperCase();
    return [h, m.length > 3 ? Math.round(+m[3] * 1000) / 1000 : 1];
  };
  const r3 = v => Math.round(v * 1000) / 1000;
  function svgGrad(g, op) {
    const n = (a, d) => { const v = g.getAttribute(a); return v === null ? d : (/%$/.test(v) ? parseFloat(v) / 100 : +v); };
    const stops = [...g.querySelectorAll('stop')].map(s => { const [h, a] = hexa(s.getAttribute('stop-color') || '#000');
      const o = s.getAttribute('offset') || '0';
      return [r3(o.endsWith('%') ? parseFloat(o) / 100 : +o), h, r3(a * +(s.getAttribute('stop-opacity') ?? 1))]; });
    if (g.tagName === 'radialGradient') {
      const sc = (g.getAttribute('gradientTransform') || '').match(/scale\(\s*([-\d.e]+)[\s,]+([-\d.e]+)\s*\)/);
      return { t: 'radial', cx: r3(n('cx', 0.5)), cy: r3(n('cy', 0.5)), r: r3(n('r', 0.5)), sx: sc ? r3(+sc[1]) : 1, sy: sc ? r3(+sc[2]) : 1, stops, op: r3(op) };
    }
    return { t: 'linear', x1: r3(n('x1', 0)), y1: r3(n('y1', 0)), x2: r3(n('x2', 1)), y2: r3(n('y2', 0)), stops, op: r3(op) };
  }
  function cssGrad(v, w, h) {                 // a CSS gradient as the browser computes it, or an SVG picture holding one
    if (!v || v === 'none') return null;
    const u = v.match(/url\("?data:image\/svg\+xml,([^")]*)"?\)/);
    if (u) {
      const doc = new DOMParser().parseFromString(decodeURIComponent(u[1]), 'image/svg+xml');
      const g = doc.querySelector('linearGradient, radialGradient'); if (!g) return null;
      const rect = doc.querySelector('rect'); return svgGrad(g, +(rect?.getAttribute('fill-opacity') ?? 1));
    }
    const m = v.match(/^(repeating-)?(linear|radial)-gradient\((.*)\)$/); if (!m || m[1]) return null;
    const parts = m[3].split(/,(?![^(]*\))/).map(s => s.trim());
    let ang = 180, shape = null;
    if (m[2] === 'linear') {
      const a = parts[0].match(/^(-?[\d.]+)(deg|turn|rad)$/), to = parts[0].match(/^to (.*)$/);
      if (a) { ang = +a[1] * (a[2] === 'turn' ? 360 : a[2] === 'rad' ? 180 / Math.PI : 1); parts.shift(); }
      else if (to) { const k = to[1]; ang = { top: 0, right: 90, bottom: 180, left: 270, 'top right': 45, 'right top': 45, 'bottom right': 135, 'right bottom': 135, 'bottom left': 225, 'left bottom': 225, 'top left': 315, 'left top': 315 }[k] ?? 180; parts.shift(); }
    } else if (!/^(rgb|#|[a-z]+$)/.test(parts[0]) || /circle|ellipse|at /.test(parts[0])) shape = parts.shift();
    const stops = parts.map((p, i) => { const q = p.match(/^(.*?\))\s*(-?[\d.]+%)?$/) || p.match(/^(\S+)\s*(-?[\d.]+%)?$/); const [hx, al] = hexa(q[1]);
      return [q[2] ? r3(parseFloat(q[2]) / 100) : (parts.length > 1 ? r3(i / (parts.length - 1)) : 0), hx, al]; });
    if (m[2] === 'linear') {
      const t = ang * Math.PI / 180, dx = Math.sin(t), dy = -Math.cos(t), L = Math.abs(w * dx) + Math.abs(h * dy);
      return { t: 'linear', x1: r3(w / 2 - dx * L / 2), y1: r3(h / 2 - dy * L / 2), x2: r3(w / 2 + dx * L / 2), y2: r3(h / 2 + dy * L / 2), stops, op: 1 };
    }
    const at = (shape || '').match(/at (-?[\d.]+)(px|%) (-?[\d.]+)(px|%)/);
    const cx = at ? (at[2] === '%' ? w * at[1] / 100 : +at[1]) : w / 2, cy = at ? (at[4] === '%' ? h * at[3] / 100 : +at[3]) : h / 2;
    const rr = (shape || '').match(/(-?[\d.]+)px(?:\s+(-?[\d.]+)px)?/);
    let rx = Math.hypot(Math.max(cx, w - cx), Math.max(cy, h - cy)), ry = rx;              // farthest-corner
    if (rr) { rx = +rr[1]; ry = rr[2] ? +rr[2] : rx; }
    return { t: 'radial', cx: r3(cx), cy: r3(cy * rx / ry), r: r3(rx), sx: 1, sy: r3(ry / rx), stops, op: 1 };    // (in the space scaled by sx, sy)
  }
  function paint(el) {
    const c = getComputedStyle(el), r = {};
    if (el.tagName === 'svg') {
      const g = el.querySelector('path, line, rect, ellipse, polyline, polygon');
      if (g) { r.fill = g.getAttribute('fill'); r.stroke = g.getAttribute('stroke'); r.sw = g.getAttribute('stroke-width'); r.dash = g.getAttribute('stroke-dasharray');
               r.d = g.getAttribute('d'); if (g.tagName === 'line') r.line = ['x1', 'y1', 'x2', 'y2'].map(a => +g.getAttribute(a));
               const u = (r.fill || '').match(/^url\(#(.+)\)$/), gd = u && el.querySelector('#' + CSS.escape(u[1]));
               if (gd && /Gradient$/.test(gd.tagName)) { r.grad = svgGrad(gd, +(g.getAttribute('fill-opacity') ?? 1)); r.fill = 'gradient'; } }
    } else {
      const tb = el.querySelector(':scope > .tbg');                 // a text box's own fill and border
      if (tb) { const r2 = paint(tb); r2.tbg = true; return r2; }
      r.bg = c.backgroundColor; r.bgimg = c.backgroundImage !== 'none' ? c.backgroundImage : '';
      r.grad = cssGrad(c.backgroundImage, el.offsetWidth, el.offsetHeight);
      if (r.grad || /data:image\/svg/.test(r.bgimg)) r.bgimg = r.grad ? 'gradient' : r.bgimg.slice(0, 300);
      else if (r.bgimg) r.bgimg = r.bgimg.slice(0, 300) + ' / ' + c.backgroundSize + ' ' + c.backgroundRepeat;   // how it fills the box: html2key makes that Keynote's fill technique
      r.outline = c.outlineStyle !== 'none' ? [c.outlineColor, px(c.outlineWidth)] : null; r.radius = px(c.borderTopLeftRadius);
    }
    return r;
  }
  function bgOf(sec) {                       // a slide's own background: its colour or gradient
    if (!sec.dataset.bg) return null;
    const d = document.createElement('div'); d.style.cssText = 'position:absolute;left:0;top:0;width:1920px;height:1080px';
    d.style.background = sec.dataset.bg; sec.appendChild(d);
    const c = getComputedStyle(d), out = { color: c.backgroundColor, grad: cssGrad(c.backgroundImage, 1920, 1080), img: c.backgroundImage !== 'none' && !/gradient|svg\+xml/.test(c.backgroundImage) };
    d.remove(); return out;
  }
  function under(sec) {                       // the plain colour behind a slide's objects, or null when it is a picture or gradient
    for (const el of [sec.querySelector(':scope > .bg'), sec]) {
      if (!el) continue;
      const c = getComputedStyle(el);
      if (c.backgroundImage !== 'none') return null;
      if (!/rgba\(.*,\s*0\)$|transparent/.test(c.backgroundColor)) return c.backgroundColor;
    }
    return 'rgb(255, 255, 255)';
  }
  function paraBoxes(el, sec) {               // where each paragraph that builds is on the slide (its lines, its bullet)
    const sr = sec.getBoundingClientRect(), k = sr.width / 1920;
    return [...el.querySelectorAll('[data-build]')].map((p) => {
      const pr = p.getBoundingClientRect(), rg = document.createRange(); rg.selectNodeContents(p);
      const rs = [...rg.getClientRects()].filter((r) => r.width > 0 && r.height > 0);
      const right = rs.length ? Math.min(pr.right, Math.max(...rs.map((r) => r.right)) + 4 * k) : pr.right;
      const top = Math.min(pr.top, ...rs.map((r) => r.top)), bottom = Math.max(pr.bottom, ...rs.map((r) => r.bottom));
      return [(pr.left - sr.left) / k - 2, (top - sr.top) / k - 2, (right - pr.left) / k + 4, (bottom - top) / k + 4].map((v) => Math.round(v * 10) / 10);
    });
  }
  const res = [];
  for (const sec of document.querySelectorAll('main section.slide')) {
    const objs = [];
    for (const el of sec.children) {
      if (el.classList.contains('bg') || el.tagName === 'ASIDE') continue;
      const c = getComputedStyle(el), tr = (el.getAttribute('style') || '').match(/rotate\((-?[\d.]+)deg\)/);
      const img = el.tagName === 'IMG' || el.tagName === 'VIDEO' ? el : el.querySelector(':scope > img, :scope > video');
      const data = {};
      for (const a of el.attributes) if (a.name.startsWith('data-') && a.name !== 'data-k' && a.name !== 'data-src' && a.name !== 'data-poster') data[a.name] = a.value;
      const L = lines(el);
      const texOnly = L.length === 1 && L[0].length === 1 && L[0][0][0] === '￼';
      objs.push({ k: el.dataset.k || null, tag: el.tagName.toLowerCase(), cls: el.getAttribute('class') || '',
                  x: px(c.left), y: px(c.top), w: px(c.width), h: px(c.height), angle: tr ? -parseFloat(tr[1]) : 0,
                  flip: /scaleX\(-1\)/.test(el.getAttribute('style') || ''), opacity: px(c.opacity), align: (el.querySelector('p') ? getComputedStyle(el.querySelector('p')) : c).textAlign,
                  paint: paint(el), src: img ? img.dataset.src || img.getAttribute('src') : null, data,
                  sub: [...el.querySelectorAll('[data-build]')].map(p => [p.dataset.build, p.dataset.delay || '', p.dataset.effect || '', p.dataset.dur || '']),
                  paras: el.querySelector('[data-build]') ? paraBoxes(el, sec) : [],
                  tex: texOnly ? L[0][0][2] : null, lines: L, html: el.outerHTML });
    }
    const notes = sec.querySelector(':scope > aside.notes');
    res.push({ k: sec.dataset.k || null, layout: sec.dataset.layout || '', bg: sec.dataset.bg || '', bgx: bgOf(sec), under: under(sec), enter: [sec.dataset.enter, sec.dataset.duration, sec.dataset.auto].join('|'),
               notes: notes ? notes.textContent.trim() : '', objs });
  }
  return res;
}
