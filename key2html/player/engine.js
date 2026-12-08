/* Deck engine. Plays the slides in <main id="deck">; everything binary (fonts, movies,
   pictures, rendered equations, tools) comes from the zip embedded at the end of this file.

   Markup the engine understands (all positions are px on a 1920 x 1080 stage):
     <section class="slide" data-layout="content" data-enter="magic-move" data-duration="0.8">
       data-enter      how this slide arrives: cut (default) | dissolve | magic-move
       data-duration   seconds for that transition
       data-auto       seconds: the slide arrives by itself that long after the slide before it is complete
       data-layout     name of a <template data-layout="..."> whose content is put under the slide
     data-build="N"    the object is hidden until click N on its slide (same N = same click);
                       N = 0: it builds by itself as soon as the slide has arrived
     data-out="N"      the object leaves (fades out) at click N on its slide; data-out-dur seconds
       data-effect     dissolve (default) | appear | play (a <video>: the click starts it)
       data-dur, data-delay   seconds
     data-mm="key"     pair objects for Magic Move by name; without it objects pair by content
     data-src, data-poster    a file inside the embedded zip
     <span class="tex">LaTeX</span>   replaced by the SVG rendered at pack time
     <aside class="notes">    presenter notes

   Edit mode (key e): the slide number is shown, a click selects an object instead of advancing, and text can be selected.
   What is current and selected is published in the page title, between \u27e6 and \u27e7, as JSON:
     {"slide": 12, "step": 0, "object": 5, "line": 2, "cell": [1, 3], "text": "selected words", "objectText": "..."}
   object = which element of that slide's <section> in slides.html, counting from 1 and not counting the notes;
   line = which <p> of a body; cell = [row, column] of a table. tools/deck.py selection reads it from the browser.
*/
(async () => {
  'use strict';
  if (document.readyState === 'loading') await new Promise(r => addEventListener('DOMContentLoaded', r, { once: true }));   // the zip sits below this script
  const W = 1920, H = 1080;
  const deck = document.getElementById('deck');
  const EXPORT = /[?&]export\b/.test(location.search);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

  /* ---------- the embedded zip ---------- */
  const zipBytes = (() => {
    const bin = atob(document.getElementById('deck-zip').textContent.replace(/\s+/g, ''));
    const u = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
    return u;
  })();
  const zip = (() => {
    const u = zipBytes, dv = new DataView(u.buffer), td = new TextDecoder(), out = new Map();
    let e = u.length - 22;
    while (e >= 0 && dv.getUint32(e, true) !== 0x06054b50) e--;
    const n = dv.getUint16(e + 10, true);
    let p = dv.getUint32(e + 16, true);
    for (let i = 0; i < n; i++) {
      const method = dv.getUint16(p + 10, true), size = dv.getUint32(p + 20, true);
      const nl = dv.getUint16(p + 28, true), xl = dv.getUint16(p + 30, true), cl = dv.getUint16(p + 32, true);
      const off = dv.getUint32(p + 42, true);
      const start = off + 30 + dv.getUint16(off + 26, true) + dv.getUint16(off + 28, true);
      out.set(td.decode(u.subarray(p + 46, p + 46 + nl)), { method, data: u.subarray(start, start + size) });
      p += 46 + nl + xl + cl;
    }
    return out;
  })();
  async function bytes(name) {
    const e = zip.get(name);
    if (!e) throw new Error('not in the deck: ' + name);
    if (e.method === 0) return e.data;
    const s = new Blob([e.data]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
    return new Uint8Array(await new Response(s).arrayBuffer());
  }
  const text = async name => new TextDecoder().decode(await bytes(name));
  const MIME = { svg: 'image/svg+xml', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif',
                 webp: 'image/webp', mp4: 'video/mp4', m4v: 'video/mp4', webm: 'video/webm', woff2: 'font/woff2', pdf: 'application/pdf' };
  const urls = new Map();
  async function url(name) {
    if (!urls.has(name)) {
      const type = MIME[name.split('.').pop().toLowerCase()] || 'application/octet-stream';
      urls.set(name, URL.createObjectURL(new Blob([await bytes(name)], { type })));
    }
    return urls.get(name);
  }

  /* ---------- fonts ---------- */
  const fonts = [];
  // Each face is asked of this computer first by its own name (on a Mac: the very font Keynote used, in every weight);
  // the embedded stand-in (f.file) is used where that font is not installed.
  const fontSrc = (f) => f.local.map(n => `local("${n}")`).join(', ');
  for (const f of JSON.parse(await text('fonts/index.json'))) {
    const opts = { weight: f.weight || '400', style: f.style || 'normal' };
    if (f.local && !/[?&]standin\b/.test(location.search)) {
      try { document.fonts.add(await new FontFace(f.family, fontSrc(f), opts).load()); fonts.push({ ...f, src: fontSrc(f) }); continue; }
      catch (e) { /* not installed here */ }
    }
    if (!f.file) continue;
    const buf = (await bytes(f.file)).slice().buffer;
    fonts.push({ ...f, buf });
    document.fonts.add(await new FontFace(f.family, buf.slice(0), opts).load());
  }

  /* ---------- layouts, pictures, movies, equations ---------- */
  const layouts = new Map($$('template[data-layout]', deck).map(t => [t.dataset.layout, t]));
  const slides = $$(':scope > section.slide', deck);

  /* ---------- charts: shown as Keynote drew them; once their data (data-chart) is edited, redrawn from it ---------- */
  const SVGNS = 'http://www.w3.org/2000/svg';
  const PALETTE = ['#2F7DE1', '#F0A030', '#5CB85C', '#D9534F', '#9B59B6', '#17A2B8', '#E83E8C', '#6C757D'];
  function drawChart(el) {
    let c; try { c = JSON.parse(el.dataset.chart); } catch (e) { return; }
    const host = el.tagName === 'IMG' ? el.parentNode : el, img = el.tagName === 'IMG' ? el : el.querySelector(':scope > img');
    const bw = el.offsetWidth || parseFloat(el.style.width), bh = el.offsetHeight || parseFloat(el.style.height);
    const [px, py, pw, ph] = c.plot || c.box || [0, 0, bw, bh];             // the plot area, as Keynote drew it
    let c0 = {}; try { c0 = JSON.parse(el.dataset.chart0 || '{}'); } catch (e) { /* none */ }
    const byRow0 = c.dir !== 2, names = cc => JSON.stringify([cc.dir !== 2 ? cc.rows : cc.cols, cc.colors, cc.type]);
    const sameKeys = names(c) === names(c0);                               // same series: Keynote's own legend still says the right thing
    const svg = document.createElementNS(SVGNS, 'svg');
    svg.setAttribute('class', 'chart-drawn'); svg.setAttribute('viewBox', `0 0 ${bw} ${bh}`);
    svg.style.cssText = el.tagName === 'IMG' ? `position:absolute;left:${el.style.left};top:${el.style.top};width:${bw}px;height:${bh}px;overflow:visible`
                                             : 'position:absolute;left:0;top:0;width:100%;height:100%;overflow:visible';
    const mk = (tag, a, parent = svg) => { const n = document.createElementNS(SVGNS, tag); for (const k in a) n.setAttribute(k, a[k]); parent.appendChild(n); return n; };
    const keep = !!c.slidebg && !/pie|donut/.test(c.type || '');           // keep Keynote's picture around the plot (axis title, chart titles)
    const FS = c.size || 24, VFS = Math.min(c.vsize || FS, FS * 1.3), AX = c.axw || FS * 3, CH = c.cath || FS * 1.6;
    const L = keep && sameKeys && c.legend;                                 // a hole where Keynote's legend shows through
    const hole = L ? ` M${L[0]} ${L[1]}h${L[2]}v${L[3]}h${-L[2]}Z` : '';
    if (keep) {
      const x0 = px - AX, y0 = py - FS * 0.8, x1 = px + pw + FS, y1 = py + ph + CH;
      mk('path', { d: `M${x0} ${y0}H${x1}V${y1}H${x0}Z` + hole, fill: c.slidebg, 'fill-rule': 'evenodd' });
      if (c.plotbg) mk('path', { d: `M${px} ${py}h${pw}v${ph}h${-pw}Z` + hole, fill: c.plotbg, 'fill-rule': 'evenodd' });
    }
    let root = svg;
    if (L) { const id = 'chclip' + Math.random().toString(36).slice(2), cp = mk('clipPath', { id }), big = 1e5;
             mk('path', { d: `M${-big} ${-big}H${big}V${big}H${-big}Z` + hole, 'clip-rule': 'evenodd' }, cp);
             root = mk('g', { 'clip-path': `url(#${id})` }); }
    const mk2 = (tag, a, parent = root) => mk(tag, a, parent);
    const txt = (x, y, s, a = {}) => { const n = mk2('text', { x, y, 'font-size': FS, fill: c.ink || '#333', ...(c.font ? { 'font-family': c.font } : {}), ...a }); n.textContent = s; return n; };
    const byRow = c.dir !== 2;                                   // series are rows (1) or columns (2)
    const R = c.rows || [], C = c.cols || [], D = c.data || [];
    const S = byRow ? R.map((name, i) => ({ name, v: D[i] || [] })) : C.map((name, j) => ({ name, v: D.map(r => r[j]) }));
    const cats = byRow ? C : R;
    const col = i => (c.colors && c.colors[i]) || PALETTE[i % PALETTE.length];
    const t = c.type || 'column2D', stacked = /stacked/.test(t), horiz = /bar/i.test(t) && !/column/i.test(t);
    if (/pie|donut/.test(t)) {
      const v = S[0] ? S[0].v.map(x => Math.max(0, +x || 0)) : [], tot = v.reduce((a, b) => a + b, 0) || 1;
      const cx = px + pw / 2, cy = py + ph / 2, r = Math.min(pw, ph) / 2, r0 = /donut/.test(t) ? r * 0.5 : 0;
      let a0 = -Math.PI / 2;
      v.forEach((x, i) => {
        const a1 = a0 + 2 * Math.PI * x / tot, big = a1 - a0 > Math.PI ? 1 : 0, P = (a, rr) => `${cx + rr * Math.cos(a)} ${cy + rr * Math.sin(a)}`;
        mk2('path', { d: `M${P(a0, r)}A${r} ${r} 0 ${big} 1 ${P(a1, r)}` + (r0 ? `L${P(a1, r0)}A${r0} ${r0} 0 ${big} 0 ${P(a0, r0)}Z` : `L${cx} ${cy}Z`), fill: col(i) });
        a0 = a1;
      });
    } else {
      const n = Math.max(...S.map(s => s.v.length), cats.length, 1);
      const vals = [];
      for (let k = 0; k < n; k++) {
        if (stacked) { let p = 0, q = 0; for (const s of S) { const x = +s.v[k] || 0; if (x >= 0) p += x; else q += x; } vals.push(p, q); }
        else for (const s of S) if (s.v[k] !== null && s.v[k] !== undefined && s.v[k] !== '') vals.push(+s.v[k]);
      }
      let lo = Math.min(0, ...vals), hi = Math.max(0, ...vals); if (hi === lo) hi = lo + 1;
      const raw = (hi - lo) / 5, mag = Math.pow(10, Math.floor(Math.log10(raw))), step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(m => m >= raw);
      lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
      const V = x => horiz ? px + (x - lo) / (hi - lo) * pw : py + ph - (x - lo) / (hi - lo) * ph;
      for (let g = lo; g <= hi + step / 2; g += step) {                     // grid and value labels
        const p = V(g), lab = String(+g.toFixed(6));
        if (horiz) { mk2('line', { x1: p, x2: p, y1: py, y2: py + ph, stroke: 'rgba(0,0,0,0.15)', 'stroke-width': 1 }); txt(p, py + ph + (c.size || 24) * 1.3, lab, { 'text-anchor': 'middle' }); }
        else { mk2('line', { x1: px, x2: px + pw, y1: p, y2: p, stroke: 'rgba(0,0,0,0.15)', 'stroke-width': 1 }); txt(px - 10, p + (c.size || 24) * 0.35, lab, { 'text-anchor': 'end' }); }
      }
      const band = (horiz ? ph : pw) / n, Z = V(0);
      cats.forEach((name, k) => { const m = (k + 0.5) * band;
        if (horiz) txt(px - 10, py + m + (c.size || 24) * 0.35, name, { 'text-anchor': 'end' });
        else txt(px + m, py + ph + (c.size || 24) * 1.3, name, { 'text-anchor': 'middle' }); });
      if (/line|area|scatter/.test(t)) {
        S.forEach((s, i) => {
          const pts = s.v.map((x, k) => x === null || x === undefined || x === '' ? null : [px + (k + 0.5) * band, V(+x)]).filter(Boolean);
          if (/area/.test(t) && pts.length) mk2('path', { d: `M${pts[0][0]} ${Z}` + pts.map(p => `L${p[0]} ${p[1]}`).join('') + `L${pts[pts.length - 1][0]} ${Z}Z`, fill: col(i), 'fill-opacity': 0.8 });
          else { if (!/scatter/.test(t)) mk2('polyline', { points: pts.map(p => p.join(',')).join(' '), fill: 'none', stroke: col(i), 'stroke-width': 4 });
                 pts.forEach(p => mk2('circle', { cx: p[0], cy: p[1], r: 6, fill: col(i) })); }
        });
      } else {
        for (let k = 0; k < n; k++) {
          let pos = 0, neg = 0;
          S.forEach((s, i) => {
            const x = +s.v[k] || 0, w = stacked ? band * 0.6 : band * 0.8 / S.length;
            const o = stacked ? k * band + band * 0.2 : k * band + band * 0.1 + i * w;
            let a, b; if (stacked) { if (x >= 0) { a = pos; pos += x; b = pos; } else { a = neg; neg += x; b = neg; } } else { a = 0; b = x; }
            const p0 = V(a), p1 = V(b);
            if (horiz) mk2('rect', { x: Math.min(p0, p1), y: py + o, width: Math.abs(p1 - p0), height: w, fill: col(i) });
            else mk2('rect', { x: px + o, y: Math.min(p0, p1), width: w, height: Math.abs(p1 - p0), fill: col(i) });
            if (c.labels && s.v[k] !== null && s.v[k] !== undefined && s.v[k] !== '') {          // the value written on the bar, as Keynote did
              const fs = VFS, inn = c.labels === 'in', lab = String(+(+s.v[k]).toFixed(6));
              if (horiz) txt(inn ? p1 - 8 : p1 + 8, py + o + w / 2 + fs * 0.35, lab, { 'font-size': fs, 'text-anchor': inn ? 'end' : 'start', fill: inn ? '#fff' : (c.ink || '#333') });
              else txt(px + o + w / 2, inn ? Math.min(p0, p1) + fs * 1.1 : Math.min(p0, p1) - 8, lab, { 'font-size': fs, 'text-anchor': 'middle', fill: inn ? '#fff' : (c.ink || '#333') });
            }
          });
        }
      }
      if (horiz) mk2('line', { x1: Z, x2: Z, y1: py, y2: py + ph, stroke: '#888', 'stroke-width': 2 });
      else mk2('line', { x1: px, x2: px + pw, y1: Z, y2: Z, stroke: '#888', 'stroke-width': 2 });
    }
    if ((S.length > 1 || /pie|donut/.test(t)) && !L) {                     // a legend of our own: where Keynote had its, or at the plot's top
      const items = /pie|donut/.test(t) ? cats : S.map(s => s.name); let x = c.legend ? c.legend[0] + 8 : keep ? px + 20 : px;
      const ly = c.legend ? c.legend[1] + c.legend[3] / 2 + FS * 0.8 : keep ? py + FS * 2.2 : py;
      items.forEach((name, i) => { mk2('rect', { x, y: ly - (c.size || 24) * 1.6, width: (c.size || 24) * 0.8, height: (c.size || 24) * 0.8, fill: col(i) });
        const tn = txt(x + (c.size || 24), ly - (c.size || 24) * 0.85, name); x += (c.size || 24) * 1.6 + (name || '').length * (c.size || 24) * 0.55; });
    }
    for (const old of host.querySelectorAll(':scope > svg.chart-drawn')) old.remove();
    if (img) img.style.visibility = keep ? '' : 'hidden';
    if (el.tagName === 'IMG') el.after(svg); else el.appendChild(svg);
  }
  for (const el of $$('[data-chart]', deck)) if (el.dataset.chart !== el.dataset.chart0) drawChart(el);
  new MutationObserver(ms => { for (const m of ms) { const el = m.target;                 // edited while the talk is open: redraw (or go back to Keynote's picture)
    if (el.dataset.chart !== el.dataset.chart0) drawChart(el);
    else { (el.tagName === 'IMG' ? el.parentNode : el).querySelectorAll(':scope > svg.chart-drawn').forEach(n => n.remove());
           const img = el.tagName === 'IMG' ? el : el.querySelector(':scope > img'); if (img) img.style.visibility = ''; } } })
    .observe(deck, { subtree: true, attributes: true, attributeFilter: ['data-chart'] });

  for (const sl of slides) {
    const t = layouts.get(sl.dataset.layout);
    if (t) {
      const frag = t.content.cloneNode(true);
      for (const n of frag.children) n.dataset.layoutItem = '1';      // the theme's objects, not the slide's own
      sl.prepend(frag);
    }
  }
  for (const el of $$('[data-src]', deck)) {
    const u = await url(el.dataset.src);
    if (el instanceof SVGElement) el.setAttribute('href', u); else el.src = u;     // a picture filling a shape is an SVG <image>
  }
  const assetCss = async s => {                  // url(@ASSET:file@) in a style -> the picture inside the zip
    for (const m of [...s.matchAll(/@ASSET:([^@]+)@/g)]) s = s.replace(m[0], '"' + await url(m[1]) + '"');
    return s;
  };
  for (const el of $$('[style*="@ASSET:"]', deck)) el.setAttribute('style', await assetCss(el.getAttribute('style')));
  for (const sl of slides) {                     // the slide's own background replaces its layout's, under the layout's objects
    if (!sl.dataset.bg) continue;
    let bg = sl.querySelector(':scope > .bg');
    if (!bg) { bg = document.createElement('div'); bg.className = 'bg'; bg.dataset.layoutItem = '1'; sl.prepend(bg); }
    bg.style.background = await assetCss(sl.dataset.bg);
  }
  for (const el of $$('[data-poster]', deck)) el.poster = await url(el.dataset.poster);
  for (const v of $$('video', deck)) { v.preload = 'auto'; v.playsInline = true; v.controls = false; }

  const eqIndex = zip.has('eq/index.json') ? JSON.parse(await text('eq/index.json')) : {};
  const eqText = new Map();
  for (const el of $$('.tex', deck)) {
    const tex = el.textContent.trim(), eq = eqIndex[(el.classList.contains('hand') ? 'hand:' : '') + tex];
    el.dataset.tex = tex;
    if (!eq) { el.classList.add('tex-missing'); continue; }
    if (!eqText.has(eq.file)) eqText.set(eq.file, (await text(eq.file)).trim());     // no stray space after the drawing
    el.innerHTML = eqText.get(eq.file);
    const svg = el.firstElementChild;
    svg.style.width = eq.w + 'em';
    svg.style.height = (eq.h + eq.d) + 'em';
    svg.style.marginTop = (-eq.h) + 'em';      // margins cancel its height: it sits on the baseline and never changes line spacing
    svg.style.marginBottom = (-eq.d) + 'em';
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', tex);
  }

  /* ---------- states: one per click ---------- */
  const states = [];                       // { s: slide index, b: builds done }
  slides.forEach((sl, s) => {
    const groups = new Map();
    sl._auto = $$('[data-build="0"]', sl);
    for (const el of $$('[data-build]', sl)) {
      const k = +el.dataset.build;
      if (k === 0) continue;
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(el);
    }
    const outs = new Map();
    for (const el of $$('[data-out]', sl)) {
      const k = +el.dataset.out;
      if (!outs.has(k)) outs.set(k, []);
      outs.get(k).push(el);
    }
    const acts = new Map();                  // actions: { el, a } per click (a move along a path, a blink)
    let lastClick = Math.max(0, ...groups.keys(), ...outs.keys());
    const hasC = a => a.c !== null && a.c !== undefined && a.c !== '' && Number.isFinite(+a.c);
    for (const el of $$('[data-acts]', sl)) {
      el._acts = JSON.parse(el.dataset.acts);
      for (const a of el._acts) if (hasC(a)) lastClick = Math.max(lastClick, +a.c);
    }
    for (const el of $$('[data-acts]', sl))
      for (const a of el._acts) {
        if (!hasC(a)) a.c = ++lastClick;          // written without a click: a click of its own at the end, as Keynote adds one
        a.c = +a.c; if (!acts.has(a.c)) acts.set(a.c, []); acts.get(a.c).push({ el, a });
      }
    const clicks = [...new Set([...groups.keys(), ...outs.keys(), ...acts.keys()])].sort((a, b) => a - b);
    sl._builds = clicks.map(k => groups.get(k) || []);
    sl._outs = clicks.map(k => outs.get(k) || []);
    sl._actsAt = clicks.map(k => acts.get(k) || []);
    for (const a of [...acts.values()].flat()) a.a.rank = clicks.indexOf(a.a.c);
    sl._builds.forEach((els, i) => els.forEach(el => { el.dataset.rank = i; }));
    sl._outs.forEach((els, i) => els.forEach(el => { el.dataset.outrank = i; }));
    for (let b = 0; b <= sl._builds.length; b++) states.push({ s, b });
  });
  const firstState = s => states.findIndex(st => st.s === s);
  const num = (v, d) => (v === undefined || v === '' || isNaN(+v)) ? d : +v;

  let cur = 0;
  let running = [];                        // Web Animations in flight
  let playing = [];                        // movies in flight
  const pendingSeeks = new Set();

  function setBuilt(el, on, root) {
    if (el.dataset.effect === 'play') {
      if (root !== deck || !el.pause) return;          // (an animated picture plays by itself)
      el.pause();
      if (on && isFinite(el.duration)) {                       // after its click: hold the last frame
        const t = Math.max(0, el.duration - 0.04);
        if (Math.abs(el.currentTime - t) > 0.01) {
          const p = new Promise(r => el.addEventListener('seeked', r, { once: true }));
          pendingSeeks.add(p); p.then(() => pendingSeeks.delete(p));
          el.currentTime = t;
        }
        el._used = true;
      } else if (el._used) { el._used = false; el.load(); }    // before its click: back to the poster
    } else el.classList.toggle('unbuilt', !on);
  }
  function stopAll() {
    for (const a of running) a.cancel();
    running = [];
    for (const v of playing) v.pause();
    playing = [];
  }
  let autoTimer = null;
  function disarm() { clearTimeout(autoTimer); autoTimer = null; }
  function arm() {                         // the next slide may be one that arrives by itself
    disarm();
    if (EXPORT) return;
    const st = states[cur], nx = states[cur + 1];
    if (!nx || nx.s === st.s || slides[nx.s].dataset.auto === undefined) return;
    autoTimer = setTimeout(() => { autoTimer = null; next(); }, num(slides[nx.s].dataset.auto, 0) * 1000);
  }
  function apply(i) {                      // show state i, no animation
    disarm();
    stopAll();
    cur = Math.max(0, Math.min(states.length - 1, i));
    const st = states[cur];
    slides.forEach((sl, s) => { sl.classList.toggle('current', s === st.s); sl.classList.remove('leaving', 'entering'); });
    slides[st.s]._builds.forEach((els, k) => els.forEach(el => setBuilt(el, k < st.b, deck)));
    syncOuts();
    changed();
  }
  function syncOuts() {                    // objects that have left by now, and where moved objects are by now
    const st = states[cur];
    slides[st.s]._outs.forEach((els, k) => els.forEach(el => el.classList.toggle('gone', k < st.b)));
    for (const sl of slides) for (const el of $$('[data-acts]', sl)) {
      const [x, y] = movedBy(el, sl === slides[st.s] ? st.b : 0);
      el.style.translate = x || y ? `${x}px ${y}px` : '';
    }
  }
  function movedBy(el, b) {                // where el's moves done before click rank b have taken it
    let x = 0, y = 0;
    for (const a of el._acts) if (a.k === 'move' && a.rank < b) { const e = a.segs[a.segs.length - 1]; x += e[6]; y += e[7]; }
    return [x, y];
  }
  function pathPoints(segs, n) {           // n + 1 points spaced evenly along a chain of cubic curves
    const pts = [];
    for (const s of segs) for (let i = 0; i <= 40; i++) {
      const t = i / 40, u = 1 - t;
      pts.push([u * u * u * s[0] + 3 * u * u * t * s[2] + 3 * u * t * t * s[4] + t * t * t * s[6],
                u * u * u * s[1] + 3 * u * u * t * s[3] + 3 * u * t * t * s[5] + t * t * t * s[7]]);
    }
    const len = [0];
    for (let i = 1; i < pts.length; i++) len.push(len[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
    const out = []; let j = 0;
    for (let i = 0; i <= n; i++) {
      const want = len[len.length - 1] * i / n;
      while (j < len.length - 2 && len[j + 1] < want) j++;
      const f = len[j + 1] > len[j] ? (want - len[j]) / (len[j + 1] - len[j]) : 0;
      out.push([pts[j][0] + f * (pts[j + 1][0] - pts[j][0]), pts[j][1] + f * (pts[j + 1][1] - pts[j][1])]);
    }
    return out;
  }

  /* ---------- animation ---------- */
  const EASE = 'cubic-bezier(0.42, 0, 0.58, 1)';
  function anim(el, frames, opts) {
    const a = el.animate(frames, { fill: 'both', easing: 'linear', ...opts });
    if (EXPORT) a.pause();
    running.push(a);
    return a;
  }
  function whenDone() {
    if (EXPORT) return;
    const mine = running.slice(), movies = playing.slice();
    Promise.all([...mine.map(a => a.finished.catch(() => {})),
                 ...movies.map(v => new Promise(r => v.addEventListener('ended', r, { once: true })))])
      .then(() => { if (running.length === mine.length && running.every((a, i) => a === mine[i])) settle(); });
  }
  function settle() {                      // animations over: leave the plain end state
    for (const a of running) a.cancel();
    running = [];
    playing = [];
    const st = states[cur];
    slides.forEach((sl, s) => { sl.classList.toggle('current', s === st.s); sl.classList.remove('leaving', 'entering'); });
    syncOuts();
    arm();
  }

  function playBuild(sl, k) {
    let total = 0;
    for (const el of sl._builds[k]) {
      const dur = num(el.dataset.dur, 0.5) * 1000, delay = num(el.dataset.delay, 0) * 1000;
      const effect = el.dataset.effect || 'dissolve';
      if (effect === 'play') {
        if (!el.play) continue;                          // an animated picture: it is already playing
        if (!EXPORT) { el._used = true; el.currentTime = 0; el.play().catch(() => {}); playing.push(el); }
        total = Math.max(total, (isFinite(el.duration) ? el.duration : 0) * 1000);
      } else {
        el.classList.remove('unbuilt');
        if (effect === 'appear') continue;
        const to = getComputedStyle(el).opacity;
        if (effect === 'drop') {                // falls in from above the slide and settles with two small bounces
          const h = el.offsetTop + el.offsetHeight;
          anim(el, [{ translate: `0 ${-h}px`, easing: 'ease-in' }, { translate: '0 0', offset: 0.6, easing: 'ease-out' }, { translate: `0 ${-0.06 * h}px`, offset: 0.75, easing: 'ease-in' },
                    { translate: '0 0', offset: 0.88, easing: 'ease-out' }, { translate: `0 ${-0.015 * h}px`, offset: 0.94, easing: 'ease-in' }, { translate: '0 0' }], { duration: dur, delay });
        } else if (effect === 'move-in') {      // slides in from the left edge of the slide
          anim(el, [{ translate: `${-(el.offsetLeft + el.offsetWidth)}px 0` }, { translate: '0 0' }], { duration: dur, delay, easing: 'ease-out' });
        } else if (effect === 'linedraw' && el.querySelector('line, path')) {      // the line is drawn from its start to its end
          const ln = el.querySelector('line, path'), L = ln.getTotalLength();
          ln.style.strokeDasharray = `${L} ${L}`;
          anim(ln, [{ strokeDashoffset: L }, { strokeDashoffset: 0 }], { duration: dur, delay });
        } else anim(el, [{ opacity: 0 }, { opacity: to }], { duration: dur, delay });
        total = Math.max(total, dur + delay);
      }
    }
    for (const { el, a } of sl._actsAt[k]) {
      const dur = a.dur * 1000, delay = a.delay * 1000;
      if (a.k === 'move') {                // along its path, from where earlier moves left it
        const [x0, y0] = movedBy(el, a.rank);
        anim(el, pathPoints(a.segs, 60).map(([x, y]) => ({ translate: `${x0 + x}px ${y0 + y}px` })), { duration: dur, delay, easing: EASE });
      } else if (a.k === 'blink') {
        const to = getComputedStyle(el).opacity, fr = [];
        for (let i = 0; i < a.n; i++) fr.push({ opacity: to }, { opacity: 0 });
        fr.push({ opacity: to });
        anim(el, fr, { duration: dur, delay, easing: 'steps(1, end)' });
      }
      total = Math.max(total, dur + delay);
    }
    for (const el of sl._outs[k]) {
      const dur = num(el.dataset.outDur, 0.5) * 1000;
      anim(el, [{ opacity: getComputedStyle(el).opacity }, { opacity: 0 }], { duration: dur });
      total = Math.max(total, dur);
    }
    whenDone();
    return total;
  }

  const objects = sl => [...sl.children].filter(el => !el.matches('.notes, .unbuilt, .gone, [data-build="0"], script, template'));
  function signature(el) {
    if (el.dataset.mm) return 'mm:' + el.dataset.mm;
    const cls = [...el.classList].filter(c => c !== 'unbuilt').sort().join('.');
    const tex = $$('[data-tex]', el).map(t => t.dataset.tex).join('\u0001');
    return [el.tagName, cls, el.dataset.src || '', el.dataset.tex || '', tex, el.textContent.trim()].join('|');
  }
  function playEnter(A, B, st) {
    const kind = B.dataset.enter || 'cut';
    const dur = num(B.dataset.duration, kind === 'cut' ? 0 : 1) * 1000;
    B._builds.forEach(els => els.forEach(el => setBuilt(el, false, deck)));
    B._outs.forEach(els => els.forEach(el => el.classList.toggle('gone', false)));
    const autoBuilds = after => {
      let end = after;
      for (const el of B._auto) {
        const d = num(el.dataset.dur, 0.5) * 1000, dl = after + num(el.dataset.delay, 0) * 1000;
        anim(el, [{ opacity: 0 }, { opacity: getComputedStyle(el).opacity }], { duration: d, delay: dl });
        end = Math.max(end, dl + d);
      }
      return end;
    };
    if (kind === 'cut' || !dur) {
      apply(cur + 1);
      if (!B._auto.length) return 0;
      const end = autoBuilds(0);
      whenDone();
      return end;
    }
    B.classList.add('current');
    if (kind === 'dissolve') {
      A.classList.add('leaving'); B.classList.add('entering');
      anim(B, [{ opacity: 0 }, { opacity: 1 }], { duration: dur, easing: EASE });
    } else if (kind === 'magic-move') {
      A.classList.add('leaving');          // the old slide stays on top; its paired objects are hidden
      const pool = new Map();
      for (const b of objects(B)) {
        const k = signature(b);
        if (!pool.has(k)) pool.set(k, []);
        pool.get(k).push(b);
      }
      const paired = new Set();
      for (const a of objects(A)) {
        const b = (pool.get(signature(a)) || []).shift();
        if (!b) { anim(a, [{ opacity: getComputedStyle(a).opacity }, { opacity: 0 }], { duration: dur, easing: EASE }); continue; }
        paired.add(b);
        const oa = getComputedStyle(a).opacity, cb = getComputedStyle(b), ob = cb.opacity;   // read before hiding a
        anim(a, [{ opacity: 0 }, { opacity: 0 }], { duration: dur });
        const dx = a.offsetLeft - b.offsetLeft, dy = a.offsetTop - b.offsetTop;
        const sx = a.offsetWidth / (b.offsetWidth || 1), sy = a.offsetHeight / (b.offsetHeight || 1);
        const own = cb.transform === 'none' ? '' : ' ' + cb.transform;
        const moved = dx || dy || sx !== 1 || sy !== 1;
        if (!moved && oa === ob) continue;
        const from = { opacity: oa }, to = { opacity: ob };
        if (moved) {
          if (!own) { b.style.transformOrigin = '0 0'; from.transform = `translate(${dx}px, ${dy}px) scale(${sx}, ${sy})`; to.transform = 'none'; }
          else { from.transform = `translate(${dx}px, ${dy}px)${own}`; to.transform = cb.transform; }
        }
        anim(b, [from, to], { duration: dur, easing: EASE });
      }
      for (const b of objects(B)) if (!paired.has(b)) anim(b, [{ opacity: 0 }, { opacity: getComputedStyle(b).opacity }], { duration: dur, easing: EASE });
    }
    const end = autoBuilds(dur);
    cur = st;
    changed();
    whenDone();
    return end;
  }

  function next() {
    if (running.length || playing.length) { apply(cur); arm(); return 0; }   // a click during an animation finishes it
    disarm();
    if (cur >= states.length - 1) return 0;
    const a = states[cur], b = states[cur + 1];
    let d;
    if (a.s === b.s) { d = playBuild(slides[b.s], b.b - 1); cur++; changed(); }
    else d = playEnter(slides[a.s], slides[b.s], cur + 1);
    if (!running.length && !playing.length) arm();
    return d;
  }
  const prev = () => apply(cur - 1);
  const gotoSlide = n => apply(firstState(Math.max(0, Math.min(slides.length - 1, n))));

  /* ---------- window: scale, address, keys ---------- */
  function fit() {
    const k = Math.min(innerWidth / W, innerHeight / H);
    deck.style.transform = `translate(${(innerWidth - W * k) / 2}px, ${(innerHeight - H * k) / 2}px) scale(${k})`;
  }
  addEventListener('resize', fit);
  fit();

  function changed() {
    if (typeof publish === 'function') { if (selEl && !slides[states[cur].s].contains(selEl)) select(null); publish(); }
    const st = states[cur];
    try { history.replaceState(null, '', '#' + (st.s + 1) + (st.b ? '.' + st.b : '')); } catch (e) { /* some file: setups refuse */ }
    updatePresenter();
  }
  function fromHash() {
    const m = /^#(\d+)(?:\.(\d+))?$/.exec(location.hash);
    if (!m) return 0;
    const s = Math.min(slides.length, +m[1]) - 1;
    return firstState(s) + Math.min(+(m[2] || 0), slides[s]._builds.length);
  }

  let typed = '';
  function onKey(e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const k = e.key;
    if (/^\d$/.test(k)) { typed += k; return; }
    let used = true;
    if (k === 'Enter' && typed) { gotoSlide(+typed - 1); typed = ''; }
    else if ((k === 'ArrowRight' && e.shiftKey) || k === ']') gotoSlide(states[cur].s + 1);
    else if ((k === 'ArrowLeft' && e.shiftKey) || k === '[') gotoSlide(states[cur].s - 1);
    else if (['ArrowRight', 'ArrowDown', ' ', 'PageDown', 'Enter', 'n'].includes(k)) next();
    else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace', 'Delete'].includes(k)) prev();
    else if (k === 'Home') apply(0);
    else if (k === 'End') apply(states.length - 1);
    else if (k === 'f') (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()).catch(() => {});
    else if (k === 'b' || k === '.') document.body.classList.toggle('blank');
    else if (k === 's') openPresenter();
    else if (k === 'e') setEdit(!editing);
    else if (k === 'c' && editing) copyReference();
    else if (k === '?' || k === 'h') help.hidden = !help.hidden;
    else if (k === 'Escape') { help.hidden = true; typed = ''; if (editing) { getSelection().removeAllRanges(); select(null); } }
    else used = false;
    if (k !== 'Enter') typed = '';
    if (used) e.preventDefault();
  }
  addEventListener('keydown', onKey);
  deck.addEventListener('click', e => {
    if (editing) { if (e.target.closest('a[href]')) e.preventDefault(); pick(e); return; }
    if (e.target.closest('a[href]')) return;            // a hyperlink opens (in a new tab), as in Keynote; it does not advance
    next();
  });

  /* ---------- edit mode: say which slide this is, select instead of advancing, tell the title what is selected ---------- */
  const TITLE = document.title;
  let editing = false, selEl = null, selInfo = {};
  const bar = document.createElement('div');
  bar.id = 'editbar';
  bar.hidden = true;
  document.body.append(bar);
  const own = sl => [...sl.children].filter(el => !el.dataset.layoutItem && !el.matches('.notes, script, template'));
  function select(el) {
    if (selEl) selEl.classList.remove('sel');
    selEl = el;
    if (selEl) selEl.classList.add('sel');
  }
  function pick(e) {
    if (String(getSelection()).trim()) { publish(); return; }             // the user has just selected text: keep it
    const sl = slides[states[cur].s];
    let top = e.target;
    while (top && top.parentElement !== sl) top = top.parentElement;
    if (!top || top.dataset.layoutItem) { select(null); publish(); return; }
    select(e.target.closest('td') || (e.target.closest('.body') && e.target.closest('p')) || top);
    publish();
  }
  function describe(node) {
    const sl = slides[states[cur].s], o = {};
    let top = node;
    while (top && top.parentElement !== sl) top = top.parentElement;
    if (!top || top.dataset.layoutItem) return o;
    o.object = own(sl).indexOf(top) + 1;
    o.kind = top.tagName.toLowerCase() + (top.classList.length ? '.' + [...top.classList].filter(c => c !== 'sel' && c !== 'unbuilt' && c !== 'gone').join('.') : '');
    const el = node.nodeType === 1 ? node : node.parentElement;
    const p = el.closest('p'), td = el.closest('td');
    if (p && p.parentElement === top) o.line = [...top.children].indexOf(p) + 1;
    if (td) o.cell = [td.parentElement.rowIndex + 1, td.cellIndex + 1];
    o.objectText = (td || (o.line ? p : top)).textContent.replace(/\s+/g, ' ').trim().slice(0, 80);
    return o;
  }
  function publish() {
    const st = states[cur], info = { slide: st.s + 1, step: st.b, slides: slides.length };
    if (editing) {
      const s = getSelection(), text = String(s).replace(/\s+/g, ' ').trim();
      if (text && s.anchorNode && slides[st.s].contains(s.anchorNode)) Object.assign(info, describe(s.anchorNode), { text: text.slice(0, 300) });
      else if (selEl) Object.assign(info, describe(selEl));
    }
    selInfo = info;
    document.title = editing ? TITLE + ' \u27e6' + JSON.stringify(info) + '\u27e7' : TITLE;
    if (editing) {
      let t = 'EDIT \u00b7 slide ' + info.slide + ' of ' + info.slides + (slides[st.s]._builds.length ? ' \u00b7 step ' + info.step : '');
      if (info.object) t += ' \u00b7 object ' + info.object + (info.line ? ', line ' + info.line : '') + (info.cell ? ', cell ' + info.cell.join(',') : '');
      if (info.text) t += ' \u00b7 \u201c' + (info.text.length > 60 ? info.text.slice(0, 60) + '\u2026' : info.text) + '\u201d';
      bar.textContent = t + '      c copies this \u00b7 e leaves';
    }
  }
  function reference() {
    const i = selInfo;
    return 'slide ' + i.slide + (i.object ? ', object ' + i.object : '') + (i.line ? ', line ' + i.line : '') + (i.cell ? ', cell row ' + i.cell[0] + ' column ' + i.cell[1] : '') +
      (i.text ? ', the text \u201c' + i.text + '\u201d' : (i.objectText ? ' (\u201c' + i.objectText + '\u201d)' : ''));
  }
  function copyReference() {
    const text = reference();
    const done = () => { bar.textContent = 'copied: ' + text; setTimeout(publish, 1500); };
    const fallback = () => { const ta = document.createElement('textarea'); ta.value = text; document.body.append(ta); ta.select(); try { document.execCommand('copy'); } catch (e) { /* no clipboard */ } ta.remove(); done(); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, fallback); else fallback();
  }
  function setEdit(on) {
    editing = on;
    document.body.classList.toggle('editing', on);
    bar.hidden = !on;
    try { sessionStorage.setItem('deck-edit', on ? '1' : ''); } catch (e) { /* private mode */ }
    if (on) { clearTimeout(idle); document.body.classList.remove('nocursor'); } else { getSelection().removeAllRanges(); select(null); }
    publish();
  }
  document.addEventListener('selectionchange', () => { if (editing) publish(); });
  let touchX = null;
  addEventListener('touchstart', e => { touchX = e.touches[0].clientX; }, { passive: true });
  addEventListener('touchend', e => { if (touchX === null) return; e.preventDefault(); (touchX < innerWidth / 3 ? prev : next)(); touchX = null; }, { passive: false });
  let idle;
  addEventListener('mousemove', () => {
    document.body.classList.remove('nocursor');
    clearTimeout(idle);
    if (!editing) idle = setTimeout(() => document.body.classList.add('nocursor'), 2500);
  });

  /* ---------- help, and getting the sources back out ---------- */
  const help = document.createElement('div');
  help.id = 'help';
  help.hidden = true;
  help.innerHTML = `<div><h2></h2><table>
    <tr><td>→ ↓ Space PageDown, click</td><td>next step</td></tr>
    <tr><td>← ↑ PageUp Backspace</td><td>previous step</td></tr>
    <tr><td>] [ &nbsp;or Shift + → ←</td><td>next / previous slide</td></tr>
    <tr><td>number, then Enter</td><td>go to that slide</td></tr>
    <tr><td>Home End</td><td>first / last</td></tr>
    <tr><td>f</td><td>full screen</td></tr>
    <tr><td>s</td><td>presenter window: notes, next slide, timer</td></tr>
    <tr><td>e</td><td>edit mode: shows the slide number; click or select text to point at something, c copies a reference to it</td></tr>
    <tr><td>b &nbsp;or .</td><td>black screen</td></tr>
    <tr><td>? &nbsp;or h</td><td>this panel</td></tr></table>
    <p>This one file holds the whole talk: slides, fonts, movies, equation sources and the tools that build it.</p>
    <p><button type="button">Save the sources as a zip</button></p></div>`;
  help.querySelector('h2').textContent = TITLE;
  help.querySelector('button').addEventListener('click', e => {
    e.stopPropagation();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([zipBytes], { type: 'application/zip' }));
    a.download = TITLE.replace(/[^\w .-]+/g, '') + ' sources.zip';
    a.click();
  });
  help.addEventListener('click', () => { help.hidden = true; });
  document.body.append(help);

  /* ---------- presenter window ---------- */
  let pw = null, t0 = 0;
  function staticSlide(i) {
    const st = states[i], c = slides[st.s].cloneNode(true);
    c.className = 'slide current';
    for (const el of $$('[data-build]', c)) {
      if (el.dataset.effect === 'play') continue;
      el.classList.toggle('unbuilt', +el.dataset.rank >= st.b);
    }
    for (const el of $$('[data-out]', c)) el.classList.toggle('gone', +el.dataset.outrank < st.b);
    for (const v of $$('video', c)) { const im = document.createElement('img'); im.src = v.poster; im.className = v.className; im.style.cssText = v.style.cssText; v.replaceWith(im); }
    return c;
  }
  function openPresenter() {
    if (pw && !pw.closed) { pw.focus(); return; }
    pw = window.open('', 'deck-presenter', 'width=1280,height=760');
    if (!pw) return;
    const d = pw.document;
    d.open(); d.write('<!DOCTYPE html><html><head><meta charset="utf-8"><title>Presenter</title></head><body class="presenter"></body></html>'); d.close();
    for (const st of $$('style')) d.head.append(d.importNode(st, true));
    for (const f of fonts) { const ff = new pw.FontFace(f.family, f.src || f.buf.slice(0), { weight: f.weight || '400', style: f.style || 'normal' }); d.fonts.add(ff); ff.load().catch(() => {}); }
    d.body.innerHTML = `<div class="pv-now"><div class="pv-frame"></div></div>
      <div class="pv-side"><div class="pv-next"><div class="pv-frame"></div></div><div class="pv-notes"></div></div>
      <div class="pv-bar"><span class="pv-count"></span><span class="pv-timer">0:00</span><span class="pv-clock"></span></div>`;
    pw.addEventListener('keydown', onKey);
    pw.addEventListener('resize', updatePresenter);
    d.querySelector('.pv-timer').addEventListener('click', () => { t0 = Date.now(); });
    t0 = Date.now();
    pw.setInterval(() => {
      if (!pw || pw.closed) return;
      const s = Math.floor((Date.now() - t0) / 1000);
      d.querySelector('.pv-timer').textContent = Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
      d.querySelector('.pv-clock').textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    }, 500);
    updatePresenter();
  }
  function updatePresenter() {
    if (!pw || pw.closed) return;
    const d = pw.document, st = states[cur];
    const put = (sel, i) => {
      const box = d.querySelector(sel), frame = box.querySelector('.pv-frame');
      frame.replaceChildren();
      if (i < states.length) frame.append(d.importNode(staticSlide(i), true));
      const k = box.clientWidth / W;
      frame.style.transform = `scale(${k})`;
      box.style.height = (H * k) + 'px';
    };
    put('.pv-now', cur);
    put('.pv-next', cur + 1);
    const notes = slides[st.s].querySelector('.notes');
    d.querySelector('.pv-notes').textContent = notes ? notes.textContent.trim() : '';
    d.querySelector('.pv-count').textContent = `slide ${st.s + 1} of ${slides.length}` + (slides[st.s]._builds.length ? `, step ${st.b} of ${slides[st.s]._builds.length}` : '');
  }

  /* ---------- hooks for the exporter (tools/deck.py pptx) ---------- */
  const settleMedia = async () => {
    await Promise.all($$('video', deck).map(v => v.readyState >= 1 || v.error || v.networkState === 3 ? 0 : new Promise(r => { v.addEventListener('loadedmetadata', r, { once: true }); v.addEventListener('error', r, { once: true }); })));
  };
  window.deck = {
    count: states.length,
    slideCount: slides.length,
    info() {
      return states.map((st, i) => {
        const sl = slides[st.s], notes = sl.querySelector('.notes');
        const o = { slide: st.s + 1, build: st.b, kind: 'cut', notes: notes ? notes.textContent.trim() : '' };
        if (i === 0) return o;
        if (st.b === 0) {
          const k = sl.dataset.enter || 'cut';
          if ((k !== 'cut' && num(sl.dataset.duration, 1) > 0) || sl._auto.length) o.kind = 'anim';
          if (sl.dataset.auto !== undefined) o.auto = num(sl.dataset.auto, 0);
          return o;
        }
        const els = sl._builds[st.b - 1], movie = els.find(el => el.dataset.effect === 'play' && el.tagName === 'VIDEO');
        if (movie) { o.kind = 'movie'; o.movie = { src: movie.dataset.src, x: movie.offsetLeft, y: movie.offsetTop, w: movie.offsetWidth, h: movie.offsetHeight, duration: movie.duration }; }
        else if (els.some(el => (el.dataset.effect || 'dissolve') !== 'appear') || sl._outs[st.b - 1].length) o.kind = 'anim';
        return o;
      });
    },
    async show(i) { apply(i); await Promise.all([...pendingSeeks]); await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); },
    async begin(i) { await this.show(i - 1); return next(); },      // export mode: animations start paused
    seek(ms) { for (const a of running) a.currentTime = ms; },
    get state() { return cur; },
    selection: () => selInfo, setEdit,
    next, prev, gotoSlide,
  };

  await settleMedia();
  apply(fromHash());
  try { if (!EXPORT && sessionStorage.getItem('deck-edit')) setEdit(true); } catch (e) { /* private mode */ }
  await document.fonts.ready;
  if (EXPORT) document.body.classList.add('nocursor', 'export');
  deck.classList.add('ready');
  window.deckReady = true;
})().catch(err => {
  document.body.insertAdjacentHTML('beforeend', '<pre style="position:fixed;left:1em;top:1em;color:#f66;font:14px monospace;white-space:pre-wrap">' +
    String(err && err.stack || err).replace(/[<&]/g, c => ({ '<': '&lt;', '&': '&amp;' }[c])) + '</pre>');
});
