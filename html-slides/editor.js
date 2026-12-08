/* Deck editor: editing the talk in the browser. Loaded only when the talk is shown by `deck.py edit` (talkedit), a
   small server on this Mac that writes every change straight back into the .html file; any current browser (tested in Safari and Chrome).

   In edit mode (key e; on by default here) a bar at the bottom holds the tools. On the slide:
     click             select an object (as in edit mode anywhere); drag a selected object to move it (it snaps to the
                       edges and centres of the other objects and of the slide; hold Cmd not to snap)
     handles           resize: pictures keep their proportions from a corner (Shift: freely); text boxes change width
     double-click      edit the text (Esc or a click elsewhere ends it); $...$ typed in text becomes an equation;
                       double-click an equation to change its LaTeX
     arrows            nudge the selected object 1 px (Shift: 10 px); with nothing selected they move through the talk
     Delete            delete the selected object     Cmd+D  duplicate it     Return  edit its text
     Cmd+Z, Shift+Cmd+Z   undo, redo (kept by the server, also across reloads)
   What is changed here is what html2key carries into Keynote: text and its styles, places and sizes, new text boxes,
   copies, deleted objects, colours, notes, copied, deleted and moved slides.

   The page holds the slides as the engine laid them out; this script keeps a second copy, the source (slides.html as the
   server has it), and changes both. The source is what is saved: one slide's <section> at a time is rewritten, the rest is
   sent back exactly as it came. */
(async () => {
  'use strict';
  const CFG = window.DECK_EDIT;
  if (!CFG) return;
  const BASE = '/' + CFG.token + '/';
  while (!window.deckReady) await new Promise(r => setTimeout(r, 50));
  const deckEl = document.getElementById('deck');
  const W = 1920, H = 1080, SVGNS = 'http://www.w3.org/2000/svg';
  const live = [...deckEl.querySelectorAll(':scope > section.slide')];
  const editing = () => document.body.classList.contains('editing');
  const K = () => deckEl.getBoundingClientRect().width / W;
  const r1 = v => Math.round(v * 10) / 10;

  /* ---------- the source: slides.html, one <section> per slide ---------- */
  let version = CFG.version, eqs = new Set(), head = '', tail = '', secs = [], counts = { undo: 0, redo: 0 };
  const SEC_RE = /(<!-- \d+ -->\s*)?<section\b[\s\S]*?<\/section>/g;
  function parseSource(text) {
    const parts = []; let m; SEC_RE.lastIndex = 0;
    while ((m = SEC_RE.exec(text))) parts.push({ start: m.index, end: m.index + m[0].length, pre: m[1] || '', body: m[0].slice((m[1] || '').length) });
    head = text.slice(0, parts.length ? parts[0].start : text.length);
    secs = parts.map((p, i) => ({ pre: p.pre, body: p.body, gap: text.slice(p.end, i + 1 < parts.length ? parts[i + 1].start : text.length), el: null }));
    tail = secs.length ? secs[secs.length - 1].gap : '';
  }
  function written(s) {                      // a parsed section written back in the file's own spelling
    let h = s.el.outerHTML;
    if (!s.body.includes('<tbody')) h = h.replace(/<\/?tbody>/g, '');
    h = h.replace(/\u200b/g, '&#8203;');
    h = h.replace(/<(path|line|rect|circle|ellipse|polyline|polygon|stop|use|image|feGaussianBlur|feOffset)\b([^<>]*)><\/\1>/g, '<$1$2/>');
    return h;
  }
  const serialize = () => head + secs.map(s => s.pre + (s.el ? written(s) : s.body) + s.gap).join('');
  function secEl(i) {                       // that slide's <section>, parsed (from now on it is written from the parsed copy)
    const s = secs[i];
    if (!s.el) s.el = new DOMParser().parseFromString('<!doctype html><body>' + s.body, 'text/html').body.firstElementChild;
    return s.el;
  }
  async function loadSource() {
    const j = await (await fetch(BASE + 'source', { cache: 'no-store' })).json();
    version = j.version; eqs = new Set(j.eqs); counts = { undo: j.undo, redo: j.redo };
    parseSource(j.slides);
  }
  await loadSource();
  if (secs.length !== live.length) { console.warn('editor: the source has', secs.length, 'slides, the page', live.length); }

  const liveOwn = sl => [...sl.children].filter(el => !el.dataset.layoutItem && !el.matches('.notes, script, template'));
  const srcOwn = sec => [...sec.children].filter(el => !el.matches('aside.notes, .notes, script, template'));
  const slideOf = el => live.indexOf(el.closest('section.slide'));
  function topOf(el) {
    const sl = el && el.closest && el.closest('section.slide');
    if (!sl) return null;
    while (el && el.parentElement !== sl) el = el.parentElement;
    return el && !el.dataset.layoutItem && !el.matches('.notes') ? el : null;
  }
  function srcOf(top) {                      // the source element of an object on the page
    const s = slideOf(top), i = liveOwn(live[s]).indexOf(top);
    const own = srcOwn(secEl(s));
    if (i < 0 || own.length !== liveOwn(live[s]).length) throw new Error('the page and its source disagree on slide ' + (s + 1) + ': reload the page');
    return own[i];
  }
  function setCss(el, props) {               // change some properties in a style attribute, leaving the rest exactly as written
    const parts = (el.getAttribute('style') || '').split(';').map(s => s.trim()).filter(Boolean);
    for (const [k, v] of Object.entries(props)) {
      const i = parts.findIndex(p => p.slice(0, p.indexOf(':')).trim() === k);
      if (v === null) { if (i >= 0) parts.splice(i, 1); }
      else if (i >= 0) parts[i] = k + ':' + v; else parts.push(k + ':' + v);
    }
    if (parts.length) el.setAttribute('style', parts.join(';')); else el.removeAttribute('style');
  }
  const geo = el => { const c = getComputedStyle(el); return { l: parseFloat(c.left) || 0, t: parseFloat(c.top) || 0, w: parseFloat(c.width) || el.offsetWidth, h: parseFloat(c.height) || el.offsetHeight }; };
  const cur = () => { const i = window.deck.state; return window.deck.info()[i].slide - 1; };

  /* ---------- saving ---------- */
  let timer = null, saving = false, again = false, reloadAfter = false;
  const post = (what, body) => fetch(BASE + what, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  function changed(reload, now) {
    if (reload) reloadAfter = true;
    clearTimeout(timer);
    status('changed');
    timer = setTimeout(save, reload || now ? 0 : 400);
  }
  let pendingHash = null;                    // after a change of slides: show the slide it concerned
  function reloadPage(hash) {
    hash = hash || pendingHash;
    if (hash) history.replaceState(null, '', '#' + hash);
    location.reload();
  }
  async function save() {
    timer = null;
    if (saving) { again = true; return; }
    saving = true; status('saving');
    try {
      const r = await post('save', { slides: serialize(), version });
      const j = await r.json();
      if (r.status === 409) { status('The talk was changed outside the editor: reloading', true); setTimeout(() => reloadPage(), 1500); return; }
      if (!r.ok) {
        status('Not saved', true);
        alert('That change could not be saved, so it was undone:\n\n' + (j.error || r.status));
        reloadPage(); return;
      }
      version = j.version; counts = { undo: j.undo, redo: j.redo };
      if (j.newEq && j.newEq.length) reloadAfter = true;
      status('saved');
    } catch (e) {
      status('Not saved: the editor has stopped. Run talkedit again (the page is kept until you leave it).', true);
      saving = false; return;
    }
    saving = false;
    if (again) { again = false; return save(); }
    if (reloadAfter && !timer) reloadPage();
  }
  addEventListener('pagehide', () => {
    if (timer) { clearTimeout(timer); navigator.sendBeacon(BASE + 'save', new Blob([JSON.stringify({ slides: serialize(), version })], { type: 'application/json' })); }
  });
  addEventListener('beforeunload', e => { if (saving) { e.preventDefault(); e.returnValue = ''; } });
  const ping = () => post('ping').catch(() => {});
  ping(); setInterval(ping, 20000);
  // what is on screen and selected, for deck.py selection (any system): sent whenever the player's report in the title changes
  let viewTimer = null;
  const sendView = () => { clearTimeout(viewTimer); viewTimer = setTimeout(() => {
    const v = Object.assign({}, window.deck.selection ? window.deck.selection() : {}, { editing: editing(), front: document.visibilityState === 'visible' && document.hasFocus(), at: Date.now() / 1000 });
    if (textEl) v.editingText = true;
    post('state', v).catch(() => {});
  }, 250); };
  new MutationObserver(sendView).observe(document.querySelector('title') || document.head, { childList: true, characterData: true, subtree: true });
  addEventListener('focus', sendView); addEventListener('blur', sendView); document.addEventListener('visibilitychange', sendView);
  sendView();
  // the file changed outside the editor (Claude, html2key, another program): show the new version
  setInterval(async () => {
    if (document.hidden || timer || saving || textEl) return;
    try {
      const j = await (await fetch(BASE + 'poll', { cache: 'no-store' })).json();
      if (j.version && j.version !== version && !timer && !saving && !textEl) { status('The talk changed: showing the new version'); reloadPage(); }
    } catch (e) { /* the editor has stopped: the next save says so */ }
  }, 2000);
  async function undoRedo(what) {
    endText(); clearTimeout(timer); if (timer || saving) await save();
    status(what === 'undo' ? 'undoing' : 'redoing');
    const j = await (await post(what, {})).json();
    if (j.nothing) { status('nothing to ' + what); return; }
    if (j.error) { status(j.error, true); return; }
    reloadPage();
  }

  /* ---------- the tools ---------- */
  const css = document.createElement('style');
  css.textContent = `
    #edtools { position: fixed; left: 50%; bottom: 10px; transform: translateX(-50%); z-index: 11; display: none; gap: 4px; align-items: center;
               padding: 6px 8px; border-radius: 12px; background: rgba(28, 28, 30, .92); color: #fff; box-shadow: 0 4px 18px rgba(0,0,0,.35);
               font: 500 14px/1 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; white-space: nowrap; user-select: none; -webkit-user-select: none; }
    body.editing #edtools { display: flex; }
    #edtools button, #edtools label { font: inherit; color: inherit; background: transparent; border: 0; border-radius: 7px; padding: 6px 9px; cursor: pointer; }
    #edtools button:hover, #edtools label:hover { background: rgba(255,255,255,.14); }
    #edtools button:disabled { opacity: .35; cursor: default; background: transparent; }
    #edtools .sep { width: 1px; align-self: stretch; background: rgba(255,255,255,.2); margin: 2px 4px; }
    #edtools input[type=color] { width: 22px; height: 22px; padding: 0; border: 0; background: none; vertical-align: middle; cursor: pointer; }
    #edstatus { min-width: 70px; padding: 0 8px; color: #9ad79a; font-size: 13px; }
    #edstatus.bad { color: #ff8a80; white-space: normal; max-width: 420px; line-height: 1.3; }
    #edframe { position: fixed; z-index: 8; pointer-events: none; outline: 1.5px solid #0a84ff; display: none; }
    #edframe i { position: absolute; width: 10px; height: 10px; margin: -6px 0 0 -6px; background: #fff; border: 1.5px solid #0a84ff; border-radius: 2px; pointer-events: auto; }
    .edguide { position: fixed; z-index: 8; background: #ff2d92; pointer-events: none; }
    #ednotes { position: fixed; left: 10px; right: 10px; bottom: 62px; z-index: 11; display: none; }
    #ednotes textarea { width: 100%; box-sizing: border-box; height: 150px; border-radius: 10px; border: 0; padding: 10px 12px; resize: vertical;
                        font: 17px/1.45 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; background: rgba(250,250,250,.97); color: #111; }
    #edlatex { position: fixed; z-index: 12; display: none; padding: 8px; border-radius: 10px; background: #1c1c1e; box-shadow: 0 4px 18px rgba(0,0,0,.4); }
    #edlatex input { width: 520px; font: 16px Menlo, monospace; padding: 6px 8px; border-radius: 6px; border: 0; }
    #edlatex div { color: #bbb; font: 12px -apple-system, sans-serif; margin-top: 5px; }
    #edhelp { position: fixed; left: 50%; bottom: 62px; transform: translateX(-50%); z-index: 11; display: none; max-width: 760px; padding: 14px 20px;
              border-radius: 12px; background: rgba(28,28,30,.96); color: #eee; font: 14px/1.5 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; }
    #edhelp td { padding: 2px 18px 2px 0; vertical-align: top; } #edhelp td:first-child { color: #c9b3ff; white-space: nowrap; }
    body.editing [contenteditable=true] { outline: 2px solid #0a84ff !important; outline-offset: 3px; cursor: text; caret-color: #0a84ff; -webkit-user-select: text; user-select: text; }
    body.editing #deck .sel { cursor: move; }
    body.edit-dragging, body.edit-dragging * { cursor: grabbing !important; }`;
  document.head.append(css);

  const bar = document.createElement('div');
  bar.id = 'edtools';
  const B = (label, title, fn, cls) => { const b = document.createElement('button'); b.type = 'button'; b.innerHTML = label; b.title = title; if (cls) b.className = cls;
    b.addEventListener('mousedown', e => e.preventDefault());           // keep the text being edited, and its selection
    b.addEventListener('click', e => { e.stopPropagation(); fn(); }); bar.append(b); return b; };
  const sep = () => { const s = document.createElement('span'); s.className = 'sep'; bar.append(s); };
  B('+ Text', 'New text box', newText);
  B('+ Aside', 'New handwritten aside (+); $...$ in it is handwritten math', () => newText(true));
  const bDup = B('Duplicate', 'Duplicate the selected object (Cmd+D)', duplicate);
  const bDel = B('Delete', 'Delete the selected object (Delete)', del);
  sep();
  const bB = B('<b>B</b>', 'Bold (Cmd+B)', () => fmt('bold'));
  const bI = B('<i>I</i>', 'Italic (Cmd+I)', () => fmt('italic'));
  const bU = B('<u>U</u>', 'Underline (Cmd+U)', () => fmt('underline'));
  const colorLabel = document.createElement('label'); colorLabel.title = 'Colour: of the selected text while editing it, else of the object (its text, or its fill)';
  const color = document.createElement('input'); color.type = 'color'; color.value = '#57068c';
  colorLabel.append(color); bar.append(colorLabel);
  let savedRange = null;
  colorLabel.addEventListener('mousedown', () => { const s = getSelection(); savedRange = s.rangeCount ? s.getRangeAt(0).cloneRange() : null; });
  color.addEventListener('click', e => e.stopPropagation());
  color.addEventListener('change', () => paint(color.value));
  sep();
  B('Notes', 'Presenter notes of this slide', toggleNotes);
  B('Copy slide', 'Put a copy of this slide after it', copySlide);
  B('&#9664;', 'Move this slide one earlier', () => moveSlide(-1));
  B('&#9654;', 'Move this slide one later', () => moveSlide(1));
  B('Delete slide', 'Delete this slide', delSlide);
  sep();
  const bUndo = B('&#8630;', 'Undo (Cmd+Z)', () => undoRedo('undo'));
  const bRedo = B('&#8631;', 'Redo (Shift+Cmd+Z)', () => undoRedo('redo'));
  B('?', 'How editing works', () => { help.style.display = help.style.display === 'block' ? 'none' : 'block'; });
  const stat = document.createElement('span'); stat.id = 'edstatus'; bar.append(stat);
  document.body.append(bar);
  function status(what, bad) {
    stat.classList.toggle('bad', !!bad);
    stat.textContent = { changed: '• changed', saving: 'Saving…', saved: 'Saved' }[what] || what;
    bUndo.disabled = !counts.undo && what !== 'changed'; bRedo.disabled = !counts.redo;
  }
  status('saved'); stat.textContent = 'Saved · edits go into the file';

  const help = document.createElement('div'); help.id = 'edhelp';
  help.innerHTML = `<table>
    <tr><td>click, then drag</td><td>select an object, then move it; it snaps to other objects and the slide (Cmd: no snapping)</td></tr>
    <tr><td>handles</td><td>resize; a picture keeps its proportions from a corner (Shift: freely); text boxes change width</td></tr>
    <tr><td>double-click, or Return</td><td>edit the text; Esc or a click elsewhere ends it. <b>$x^2$</b> typed in text becomes an equation</td></tr>
    <tr><td>double-click an equation</td><td>change its LaTeX</td></tr>
    <tr><td>arrows</td><td>nudge 1 px (Shift: 10 px); with nothing selected (Esc) they move through the talk</td></tr>
    <tr><td>+</td><td>new handwritten aside (Lemma Hand): type its text, Esc when done; <b>$x^2$</b> in it is handwritten math</td></tr>
    <tr><td>Delete, Cmd+D</td><td>delete, duplicate the selected object</td></tr>
    <tr><td>Cmd+Z, Shift+Cmd+Z</td><td>undo, redo</td></tr>
    <tr><td>e</td><td>leave edit mode (play the talk); e again comes back</td></tr></table>
    <p style="margin:10px 0 0;color:#aaa">Every change is saved into the .html file at once. <i>html2key</i> carries them into the Keynote deck.</p>`;
  help.addEventListener('click', () => { help.style.display = 'none'; });
  document.body.append(help);
  if (!/Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)) {     // Linux, Windows: the key is Ctrl
    help.innerHTML = help.innerHTML.replace(/Cmd/g, 'Ctrl');
    for (const b of bar.querySelectorAll('button')) b.title = b.title.replace(/Cmd/g, 'Ctrl');
  }

  /* ---------- selection frame and handles ---------- */
  const frame = document.createElement('div'); frame.id = 'edframe';
  const HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
  const hEls = {};
  for (const h of HANDLES) { const i = document.createElement('i'); i.dataset.h = h; i.style.cursor = h + '-resize'; frame.append(i); hEls[h] = i; }
  document.body.append(frame);
  let textEl = null;                                     // the element whose text is being edited
  const selTop = () => { const s = deckEl.querySelector('.slide.current .sel') || deckEl.querySelector('.sel'); const t = s && topOf(s); return t && live[cur()] === t.parentElement ? t : null; };
  const isPicture = el => el.matches('img, video, .pic, .crop');
  const isText = el => el.matches('.t, .body, .title, h1, .box, .r') && !el.matches('.pic');
  const rotated = el => /rotate\(/.test(el.getAttribute('style') || '');
  function resizable(el) {
    if (rotated(el) || el.matches('table, .tb')) return null;
    if (el.matches('.t, .body, .title, h1')) return ['e', 'w'];
    if (el.tagName.toLowerCase() === 'svg' && !el.getAttribute('viewBox')) return null;
    return HANDLES;
  }
  function place() {
    const t = selTop();
    const on = editing() && t && !textEl;
    frame.style.display = on ? 'block' : 'none';
    bDup.disabled = bDel.disabled = !t;
    for (const b of [bB, bI, bU]) b.disabled = !t && !textEl;
    if (!on) return;
    const r = t.getBoundingClientRect();
    Object.assign(frame.style, { left: r.left + 'px', top: r.top + 'px', width: r.width + 'px', height: r.height + 'px' });
    const can = resizable(t) || [];
    for (const h of HANDLES) {
      const e = hEls[h];
      e.style.display = can.includes(h) ? 'block' : 'none';
      e.style.left = (h.includes('w') ? 0 : h.includes('e') ? 100 : 50) + '%';
      e.style.top = (h.includes('n') ? 0 : h.includes('s') ? 100 : 50) + '%';
    }
  }
  let raf = 0;
  const replace = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; place(); }); };
  new MutationObserver(replace).observe(deckEl, { subtree: true, attributes: true, attributeFilter: ['class', 'style'] });
  new MutationObserver(() => { replace(); slideChanged(); if (!editing()) { endText(); hideLatex(); help.style.display = 'none'; } }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
  addEventListener('resize', replace);
  deckEl.addEventListener('click', e => { if (editing() && !(textEl && textEl.contains(e.target))) for (const s of deckEl.querySelectorAll('.sel')) s.classList.remove('sel'); }, true);
  function selectEl(el) {
    for (const s of deckEl.querySelectorAll('.sel')) s.classList.remove('sel');
    if (el) el.classList.add('sel');
    replace();
  }

  /* ---------- moving and resizing, with guides ---------- */
  const guides = [];
  function showGuides(xs, ys) {
    for (const g of guides) g.remove(); guides.length = 0;
    const dr = deckEl.getBoundingClientRect(), k = K();
    for (const x of xs) { const g = document.createElement('div'); g.className = 'edguide'; Object.assign(g.style, { left: dr.left + x * k + 'px', top: dr.top + 'px', width: '1px', height: H * k + 'px' }); document.body.append(g); guides.push(g); }
    for (const y of ys) { const g = document.createElement('div'); g.className = 'edguide'; Object.assign(g.style, { left: dr.left + 'px', top: dr.top + y * k + 'px', width: W * k + 'px', height: '1px' }); document.body.append(g); guides.push(g); }
  }
  function stageRect(el) {
    const dr = deckEl.getBoundingClientRect(), r = el.getBoundingClientRect(), k = K();
    return { x: (r.left - dr.left) / k, y: (r.top - dr.top) / k, w: r.width / k, h: r.height / k };
  }
  function targets(t) {
    const xs = [0, W / 2, W], ys = [0, H / 2, H];
    for (const o of [...live[cur()].children]) {
      if (o === t || o.matches('.notes, .bg, template, script') || getComputedStyle(o).display === 'none') continue;
      const r = stageRect(o); if (r.w <= 0 || r.h <= 0 || r.w >= W - 1) continue;
      xs.push(r.x, r.x + r.w / 2, r.x + r.w); ys.push(r.y, r.y + r.h / 2, r.y + r.h);
    }
    return { xs, ys };
  }
  function snap(vals, cands, tol) {                 // the shift that puts one of vals on one of cands, if one is within tol
    let best = null;
    for (const v of vals) for (const c of cands) { const d = c - v; if (Math.abs(d) <= tol && (!best || Math.abs(d) < Math.abs(best.d))) best = { d, at: c }; }
    return best;
  }
  let drag = null;
  document.addEventListener('mousedown', e => {
    if (!editing() || e.button !== 0 || e.target.closest('#edtools, #ednotes, #edlatex, #edhelp, #editbar')) return;
    if (textEl && textEl.contains(e.target)) return;
    const h = e.target.closest('#edframe i');
    const t = selTop();
    if (!t) return;
    if (!h && (!t.contains(e.target) || e.detail > 1)) return;
    e.preventDefault(); e.stopPropagation();
    const r = stageRect(t), k = K(), g = geo(t);
    drag = { t, h: h && h.dataset.h, x0: e.clientX, y0: e.clientY, l: g.l, tp: g.t, w: g.w, hh: g.h,
             r, moved: false, tg: targets(t), k,
             inner: t.matches('.crop') ? [...t.children].filter(c => c.matches('img')).map(c => { const q = geo(c); return { c, l: q.l, t: q.t, w: q.w, h: q.h }; }) : [] };
  }, true);
  addEventListener('mousemove', e => {
    if (!drag) return;
    const d = drag, k = d.k;
    let dx = (e.clientX - d.x0) / k, dy = (e.clientY - d.y0) / k;
    if (!d.moved && Math.hypot(e.clientX - d.x0, e.clientY - d.y0) < 3) return;
    d.moved = true; document.body.classList.add('edit-dragging');
    const tol = 6 / k, gx = [], gy = [];
    if (!d.h) {
      if (!e.metaKey && !e.ctrlKey) {
        const sx = snap([d.r.x + dx, d.r.x + dx + d.r.w / 2, d.r.x + dx + d.r.w], d.tg.xs, tol); if (sx) { dx += sx.d; gx.push(sx.at); }
        const sy = snap([d.r.y + dy, d.r.y + dy + d.r.h / 2, d.r.y + dy + d.r.h], d.tg.ys, tol); if (sy) { dy += sy.d; gy.push(sy.at); }
      }
      d.nl = r1(d.l + dx); d.nt = r1(d.tp + dy);
      d.t.style.left = d.nl + 'px'; d.t.style.top = d.nt + 'px';
    } else {
      const h = d.h; let l = d.l, tp = d.tp, w = d.w, hh = d.hh;
      if (h.includes('e')) w = d.w + dx; if (h.includes('w')) { w = d.w - dx; }
      if (h.includes('s')) hh = d.hh + dy; if (h.includes('n')) { hh = d.hh - dy; }
      if (!e.metaKey && !e.ctrlKey) {                    // the moving edge snaps
        if (h.includes('e')) { const s = snap([d.r.x + (w - d.w) + d.r.w], d.tg.xs, tol); if (s) { w += s.d; gx.push(s.at); } }
        if (h.includes('w')) { const s = snap([d.r.x + (d.w - w)], d.tg.xs, tol); if (s) { w -= s.d; gx.push(s.at); } }
        if (h.includes('s')) { const s = snap([d.r.y + (hh - d.hh) + d.r.h], d.tg.ys, tol); if (s) { hh += s.d; gy.push(s.at); } }
        if (h.includes('n')) { const s = snap([d.r.y + (d.hh - hh)], d.tg.ys, tol); if (s) { hh -= s.d; gy.push(s.at); } }
      }
      if (h.length === 2 && isPicture(d.t) && !e.shiftKey) {     // a corner of a picture: keep its proportions
        const f = Math.max(w / d.w, hh / d.hh); w = d.w * f; hh = d.hh * f; gx.length = gy.length = 0;
      }
      w = Math.max(4, w); hh = Math.max(4, hh);
      if (h.includes('w')) l = d.l + d.w - w; if (h.includes('n')) tp = d.tp + d.hh - hh;
      d.nl = r1(l); d.nt = r1(tp); d.nw = r1(w); d.nh = r1(hh);
      d.t.style.left = d.nl + 'px'; d.t.style.top = d.nt + 'px'; d.t.style.width = d.nw + 'px';
      if (resizable(d.t) === HANDLES) d.t.style.height = d.nh + 'px';
      for (const c of d.inner) { const fx = w / d.w, fy = hh / d.hh;
        Object.assign(c.c.style, { left: r1(c.l * fx) + 'px', top: r1(c.t * fy) + 'px', width: r1(c.w * fx) + 'px', height: r1(c.h * fy) + 'px' }); }
    }
    showGuides(gx, gy); place();
  });
  addEventListener('mouseup', () => {
    if (!drag) return;
    const d = drag; drag = null;
    document.body.classList.remove('edit-dragging'); showGuides([], []);
    if (!d.moved) return;
    const s = srcOf(d.t), props = { left: d.nl + 'px', top: d.nt + 'px' };
    if (d.h) { props.width = d.nw + 'px'; if (resizable(d.t) === HANDLES) props.height = d.nh + 'px'; }
    setCss(s, props);
    if (d.h && d.inner.length) {
      const si = [...s.children].filter(c => c.matches('img'));
      d.inner.forEach((c, i) => si[i] && setCss(si[i], { left: c.c.style.left, top: c.c.style.top, width: c.c.style.width, height: c.c.style.height }));
    }
    changed();
    const stopClick = ev => { ev.stopPropagation(); ev.preventDefault(); };
    addEventListener('click', stopClick, { capture: true, once: true });
    setTimeout(() => removeEventListener('click', stopClick, { capture: true }), 0);
  });
  function nudge(dx, dy) {
    const t = selTop(); if (!t) return;
    const g = geo(t), l = r1(g.l + dx), tp = r1(g.t + dy);
    t.style.left = l + 'px'; t.style.top = tp + 'px';
    setCss(srcOf(t), { left: l + 'px', top: tp + 'px' }); changed(); place();
  }

  /* ---------- objects: new text, duplicate, delete, colour ---------- */
  function insertObj(s, liveEl, srcEl, after) {
    const sec = secEl(s), notes = sec.querySelector(':scope > aside.notes'), lnotes = live[s].querySelector(':scope > .notes');
    const nl = () => sec.ownerDocument.createTextNode('\n  ');
    if (after) { const sa = srcOf(after); after.after(liveEl); sa.after(nl(), srcEl); }
    else { (lnotes ? lnotes.before(liveEl) : live[s].append(liveEl)); (notes ? notes.before(srcEl, nl()) : sec.append(nl(), srcEl, sec.ownerDocument.createTextNode('\n'))); }
  }
  function newText(aside) {
    endText();
    const s = cur(), html = aside ? '<div class="t aside" style="left:660px;top:480px;width:600px;font-size:44px">aside</div>'
                                  : '<div class="t l" style="left:660px;top:480px;width:600px;font-size:44px">Text</div>';
    const make = doc => { const d = doc.createElement('div'); d.innerHTML = html; return d.firstChild; };
    const le = make(document), se = make(secEl(s).ownerDocument);
    insertObj(s, le, se);
    changed(); selectEl(le); startText(le, true);
  }
  function scrubIds(el) { for (const n of [el, ...el.querySelectorAll('[data-k]')]) n.removeAttribute('data-k'); }
  function duplicate() {
    const t = selTop(); if (!t) return;
    endText();
    const s = cur(), src = srcOf(t), sc = src.cloneNode(true), lc = t.cloneNode(true);
    scrubIds(sc); scrubIds(lc);
    for (const el of [sc, lc]) for (const a of ['data-build', 'data-out', 'data-acts', 'data-mm', 'data-rank', 'data-outrank', 'data-dur', 'data-delay', 'data-effect', 'data-out-dur']) el.removeAttribute(a);
    lc.classList.remove('sel', 'unbuilt', 'gone'); lc.style.translate = '';
    const g = geo(t), l = r1(g.l + 20), tp = r1(g.t + 20);
    lc.style.left = l + 'px'; lc.style.top = tp + 'px'; setCss(sc, { left: l + 'px', top: tp + 'px' });
    insertObj(s, lc, sc, t);
    changed(); selectEl(lc);
  }
  function del() {
    const t = selTop(); if (!t) return;
    endText();
    const s = srcOf(t), ws = s.previousSibling;
    if (ws && ws.nodeType === 3 && !ws.data.trim()) ws.remove();
    s.remove(); t.remove();
    changed(); selectEl(null);
  }
  function paint(hex) {
    if (textEl) {
      textEl.focus();
      if (savedRange) { const s = getSelection(); s.removeAllRanges(); s.addRange(savedRange); }
      document.execCommand('styleWithCSS', false, true);
      document.execCommand('foreColor', false, hex);
      return;
    }
    const t = selTop(); if (!t) return;
    const s = srcOf(t);
    if (t.tagName.toLowerCase() === 'svg') {
      const g = t.querySelector('path, rect, ellipse, polygon, polyline, line'), gs = s.querySelector('path, rect, ellipse, polygon, polyline, line');
      if (!g || !gs) return;
      const a = g.tagName === 'line' || g.getAttribute('fill') === 'none' ? 'stroke' : 'fill';
      g.setAttribute(a, hex); gs.setAttribute(a, hex);
    } else if (t.matches('.r, .box') && !t.textContent.trim()) {
      t.style.background = hex; setCss(s, { background: hex });
    } else if (isText(t)) {
      t.style.color = hex; setCss(s, { color: hex });
      for (const n of [...t.querySelectorAll('[style*="color"]')]) n.style.color = '';
      for (const n of [...s.querySelectorAll('[style*="color"]')]) setCss(n, { color: null });
    } else return;
    changed();
  }
  function fmt(cmd) {
    if (textEl) { document.execCommand('styleWithCSS', false, false); document.execCommand(cmd); return; }
    const t = selTop(); if (!t || !isText(t)) return;
    startText(t); document.execCommand('selectAll'); document.execCommand('styleWithCSS', false, false); document.execCommand(cmd); endText();
  }

  /* ---------- text ---------- */
  const ATOMS = '.tex, .bul, .bulimg, .lbl, .tbg, img, svg, video';
  let textBefore = '', textSrc = null;
  function scrub(c) {                         // a copy of the page's text as the source writes it
    c.querySelectorAll('svg.chart-drawn').forEach(n => n.remove());
    for (const t of c.querySelectorAll('.tex')) {
      const tex = t.dataset.tex !== undefined ? t.dataset.tex : t.textContent;
      t.replaceChildren(document.createTextNode(tex)); t.removeAttribute('data-tex'); t.classList.remove('tex-missing');
    }
    for (const n of [c, ...c.querySelectorAll('*')]) {
      for (const a of ['contenteditable', 'spellcheck', 'data-rank', 'data-outrank']) n.removeAttribute(a);
      n.classList.remove('sel', 'unbuilt', 'gone');
      if (n.getAttribute('class') === '') n.removeAttribute('class');
      if (n.hasAttribute('data-src')) { n.removeAttribute('src'); n.removeAttribute('href'); }
      if (n.hasAttribute('data-poster')) n.removeAttribute('poster');
      if (n.style && n.style.translate) n.style.removeProperty('translate');
      if (n.getAttribute('style') === '') n.removeAttribute('style');
    }
    return c;
  }
  function dollars(root) {                    // $...$ typed into text: an equation
    const found = [], walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), nodes = [];
    while (walker.nextNode()) if (!walker.currentNode.parentElement.closest('.tex') && walker.currentNode.data.includes('$')) nodes.push(walker.currentNode);
    for (const n of nodes) {
      const parts = n.data.split(/\$([^$\n]+?)\$/);
      if (parts.length < 3) continue;
      const frag = document.createDocumentFragment();
      parts.forEach((p, i) => {
        if (i % 2 === 0) { if (p) frag.append(p); return; }
        const sp = document.createElement('span'); sp.className = n.parentElement && n.parentElement.closest('.aside') ? 'tex hand' : 'tex'; sp.textContent = p.trim(); frag.append(sp); found.push(p.trim());
      });
      n.replaceWith(frag);
    }
    return found;
  }
  function cellOf(td) { return [td.parentElement.rowIndex, td.cellIndex]; }
  function srcText(el) {                       // the source element holding that text: the object, or a cell of a table
    const top = topOf(el), s = srcOf(top);
    if (el === top) return s;
    const [r, c] = cellOf(el), tb = s.matches('table') ? s : s.querySelector('table');
    return tb && tb.rows[r] && tb.rows[r].cells[c];
  }
  function startText(el, selectAllText) {
    if (textEl === el) return;
    endText();
    textSrc = srcText(el);
    if (!textSrc) return;
    textEl = el;
    textBefore = scrub(el.cloneNode(true)).innerHTML;
    for (const a of el.querySelectorAll(ATOMS)) a.setAttribute('contenteditable', 'false');
    el.setAttribute('contenteditable', 'true'); el.spellcheck = false;
    el.focus();
    const s = getSelection();
    if (selectAllText) { const r = document.createRange(); r.selectNodeContents(el); s.removeAllRanges(); s.addRange(r); }
    else if (!s.rangeCount || !el.contains(s.anchorNode)) { const r = document.createRange(); r.selectNodeContents(el); r.collapse(false); s.removeAllRanges(); s.addRange(r); }
    place();
  }
  function endText() {
    if (!textEl) return;
    const el = textEl, srcEl = textSrc; textEl = null; textSrc = null;
    el.removeAttribute('contenteditable');
    for (const a of el.querySelectorAll('[contenteditable]')) a.removeAttribute('contenteditable');
    const c = scrub(el.cloneNode(true));
    const tex = dollars(c);
    // pieces that are not text (a text box's fill, picture bullets, pictures) are written as the source has them
    const la = [...c.querySelectorAll('.tbg, .bulimg, img, video')], sa = [...srcEl.querySelectorAll('.tbg, .bulimg, img, video')];
    if (la.length === sa.length) la.forEach((a, i) => a.replaceWith(document.importNode(sa[i], true)));
    const html = c.innerHTML;
    place();
    if (html === textBefore) return;
    srcEl.innerHTML = html;
    changed(tex.length > 0);                     // a new equation: the page is reloaded to draw it
  }
  document.addEventListener('dblclick', e => {
    if (!editing() || e.target.closest('#edtools, #ednotes, #edlatex, #edhelp')) return;
    const tx = e.target.closest('.tex');
    if (tx && !(textEl && textEl.contains(tx))) { e.preventDefault(); return editLatex(tx); }
    const top = topOf(e.target);
    if (!top || !live[cur()].contains(top)) return;
    const td = e.target.closest('td');
    const el = td && top.contains(td) ? td : isText(top) ? top : null;
    if (el) startText(el);
  });
  document.addEventListener('focusout', e => {
    if (!textEl || e.target !== textEl) return;
    if (e.relatedTarget && e.relatedTarget.closest && e.relatedTarget.closest('#edtools')) return;
    setTimeout(() => { if (textEl && document.activeElement !== textEl && !(document.activeElement && document.activeElement.closest('#edtools'))) endText(); }, 0);
  });
  document.addEventListener('paste', e => {
    if (!textEl || !textEl.contains(e.target)) return;
    e.preventDefault();
    document.execCommand('insertText', false, (e.clipboardData || window.clipboardData).getData('text/plain'));
  });

  /* ---------- LaTeX of an equation ---------- */
  const lx = document.createElement('div'); lx.id = 'edlatex';
  lx.innerHTML = '<input type="text" spellcheck="false"><div>Return: change the equation · Esc: leave it</div>';
  document.body.append(lx);
  const lxIn = lx.querySelector('input');
  let lxTarget = null;
  function editLatex(tx) {
    endText();
    const top = topOf(tx); if (!top) return;
    lxTarget = { top, i: [...top.querySelectorAll('.tex')].indexOf(tx) };
    const r = tx.getBoundingClientRect();
    lx.style.display = 'block';
    lx.style.left = Math.max(8, Math.min(innerWidth - 560, r.left)) + 'px';
    lx.style.top = (r.bottom + 10 + 80 < innerHeight ? r.bottom + 10 : Math.max(8, r.top - 80)) + 'px';
    lxIn.value = tx.dataset.tex || tx.textContent;
    lxIn.focus(); lxIn.select();
  }
  function hideLatex() { lx.style.display = 'none'; lxTarget = null; }
  lxIn.addEventListener('keydown', e => {
    e.stopPropagation();
    if (e.key === 'Escape') { hideLatex(); }
    else if (e.key === 'Enter') {
      const v = lxIn.value.trim(), t = lxTarget; hideLatex();
      if (!t || !v) return;
      const s = [...srcText(t.top).querySelectorAll('.tex')][t.i];
      if (!s || s.textContent.trim() === v) return;
      s.textContent = v;
      changed(!eqs.has(v));
    }
  });
  lxIn.addEventListener('blur', () => setTimeout(hideLatex, 100));

  /* ---------- presenter notes ---------- */
  const notes = document.createElement('div'); notes.id = 'ednotes';
  notes.innerHTML = '<textarea placeholder="Presenter notes for this slide"></textarea>';
  document.body.append(notes);
  const ta = notes.querySelector('textarea');
  let notesSlide = -1;
  function toggleNotes() { const on = notes.style.display !== 'block'; notes.style.display = on ? 'block' : 'none'; if (on) { fillNotes(); ta.focus(); } }
  function fillNotes() { notesSlide = cur(); const a = secEl(notesSlide).querySelector(':scope > aside.notes'); ta.value = a ? a.textContent.trim() : ''; }
  ta.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Escape') { ta.blur(); notes.style.display = 'none'; } });
  ta.addEventListener('input', () => {
    const s = notesSlide, sec = secEl(s);
    let a = sec.querySelector(':scope > aside.notes'), la = live[s].querySelector(':scope > .notes');
    if (!a) { a = sec.ownerDocument.createElement('aside'); a.className = 'notes'; sec.append(a); }
    if (!la) { la = document.createElement('aside'); la.className = 'notes'; live[s].append(la); }
    a.textContent = ta.value; la.textContent = ta.value;
    changed();
  });
  let shown = -1;
  function slideChanged() {
    const s = cur();
    if (s === shown) return;
    shown = s; endText(); hideLatex();
    if (notes.style.display === 'block') fillNotes();
  }
  setInterval(slideChanged, 300);

  /* ---------- slides ---------- */
  function renumber() { secs.forEach((s, i) => { s.pre = '<!-- ' + (i + 1) + ' -->\n'; s.gap = i + 1 < secs.length ? '\n\n' : tail; }); }
  function copySlide() {
    endText();
    const s = cur(), c = secs[s];
    secs.splice(s + 1, 0, { pre: '', body: c.el ? written(c) : c.body, gap: '\n\n', el: null });
    renumber(); reloadAfter = true; changed(true); pendingHash = String(s + 2);
  }
  function delSlide() {
    endText();
    if (secs.length < 2) return;
    const s = cur();
    if (!confirm('Delete slide ' + (s + 1) + '? (Undo brings it back.)')) return;
    secs.splice(s, 1);
    renumber(); changed(true); pendingHash = String(Math.max(1, s));
  }
  function moveSlide(d) {
    endText();
    const s = cur(), t = s + d;
    if (t < 0 || t >= secs.length) return;
    [secs[s], secs[t]] = [secs[t], secs[s]];
    renumber(); changed(true); pendingHash = String(t + 1);
  }

  /* ---------- keys ---------- */
  addEventListener('keydown', e => {
    if (!editing()) return;
    const cmd = e.metaKey || e.ctrlKey, k = e.key;
    if (e.target.closest && e.target.closest('#ednotes, #edlatex')) return;
    if (cmd && k.toLowerCase() === 's') { e.preventDefault(); e.stopPropagation(); endText(); if (timer) { clearTimeout(timer); save(); } return; }
    if (textEl) {
      e.stopPropagation();                                      // typing is not for the player
      if (k === 'Escape') { e.preventDefault(); const t = textEl; endText(); selectEl(topOf(t)); textEl = null; place(); }
      else if (k === 'Enter' && !e.shiftKey && !textEl.matches('.body, td')) { e.preventDefault(); document.execCommand('insertLineBreak'); }
      return;
    }
    if (cmd && k.toLowerCase() === 'z') { e.preventDefault(); e.stopPropagation(); undoRedo(e.shiftKey ? 'redo' : 'undo'); return; }
    if (cmd && k.toLowerCase() === 'y') { e.preventDefault(); e.stopPropagation(); undoRedo('redo'); return; }
    if (k === '+' && !cmd) { e.preventDefault(); e.stopPropagation(); newText(true); return; }   // + : a new handwritten aside, ready to type
    const t = selTop();
    if (!t) return;
    let used = true;
    try {
    if (cmd && k.toLowerCase() === 'd') duplicate();
    else if (cmd && ['b', 'i', 'u'].includes(k.toLowerCase())) fmt({ b: 'bold', i: 'italic', u: 'underline' }[k.toLowerCase()]);
    else if (cmd) used = false;
    else if (k === 'Delete' || k === 'Backspace') del();
    else if (k === 'ArrowLeft') nudge(e.shiftKey ? -10 : -1, 0);
    else if (k === 'ArrowRight') nudge(e.shiftKey ? 10 : 1, 0);
    else if (k === 'ArrowUp') nudge(0, e.shiftKey ? -10 : -1);
    else if (k === 'ArrowDown') nudge(0, e.shiftKey ? 10 : 1);
    else if (k === 'Enter') { const s = deckEl.querySelector('.sel'); const td = s && s.closest('td'); if (td || isText(t)) startText(td || t); else used = false; }
    else used = false;
    } catch (err) { status(String(err.message || err), true); }
    if (used) { e.preventDefault(); e.stopPropagation(); }
  }, true);
  addEventListener('error', e => { if (String(e.message).includes('source disagree')) status(e.message.replace(/^Uncaught (Error: )?/, ''), true); });

  /* ---------- start in edit mode ---------- */
  try { if (sessionStorage.getItem('deck-edit') === null) window.deck.setEdit(true); } catch (err) { window.deck.setEdit(true); }
  place();
  status('saved'); stat.textContent = 'Saved · edits go into the file';
})().catch(err => console.error('editor:', err));
