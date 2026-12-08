// Reads the saved .key file: per slide, text storages with character formatting runs, equations, builds, play order.
import { readFileSync, writeFileSync } from "node:fs";
const BASE = process.env.HOME + "/.claude/skills/keynote-edit/cupertino/";
const { KeynoteDocument, tablesOf, chartsOf, ChartSeriesStyle } = await import(BASE + "node_modules/cupertino-files/dist/index.js");
const { playOrder } = await import(BASE + "play-order.mjs");
const { magicMove } = await import(BASE + "magic-move.mjs");
const { equationsIn } = await import(BASE + "equations.mjs");
const { DrawableModel } = await import(BASE + "node_modules/cupertino-files/dist/tsd/drawables.js");
const { TextStorage } = await import(BASE + "node_modules/cupertino-files/dist/tswp/textstorage.js");

const [file, outFile] = process.argv.slice(2);
const doc = KeynoteDocument.load(new Uint8Array(readFileSync(file)));
const J = (o) => JSON.stringify(o, (k, v) => typeof v === "bigint" ? v.toString() : v);
const refId = (m, f) => { try { const r = m.getMessage(f); return r ? r.getUint(1) : undefined; } catch { return undefined; } };

function runs(st) {
  const text = st.text, out = [];
  let prev = null;
  for (let i = 0; i < text.length; i++) {
    let f; try { f = st.characterFormattingAt(i); } catch (e) { f = { err: String(e.message) }; }
    const key = J([f.fontName, f.fontSize, f.bold, f.italic, f.fontColor, f.superscript, f.baselineShift, f.underline, f.strikethru, f.tracking, f.capitalization]);
    if (prev && prev.key === key) prev.end = i + 1;
    else { prev = { key, start: i, end: i + 1, f: { fontName: f.fontName, fontSize: f.fontSize, bold: f.bold, italic: f.italic, color: f.fontColor, superscript: f.superscript, baselineShift: f.baselineShift, underline: f.underline, strikethru: f.strikethru, tracking: f.tracking, capitalization: f.capitalization } }; out.push(prev); }
  }
  return out.map(({ start, end, f }) => ({ start, end, f }));
}

function storageInfo(st) {
    const x = { id: st.id, kind: st.kind, text: st.text };
    try { x.runs = runs(st); } catch (err) { x.runsErr = String(err.message); }
    try { x.paras = st.paragraphs().map((p) => { const h = st.paragraph(p.index); let ls, lsn, sn; try { ls = h.listStyleId; lsn = h.listStyleName; } catch {} try { sn = h.styleName; } catch {} return { start: p.start, end: p.end, styleId: p.styleId, styleName: sn, listStyleId: ls, listStyleName: lsn }; }); } catch (err) { x.parasErr = String(err.message); }
    try { x.links = st.links().map((l) => ({ start: l.start, end: l.end, url: l.url })); } catch (err) { x.linksErr = String(err.message); }
    try { x.eqs = equationsIn(doc.store, st).map((q) => {
      const r = { index: q.index, tex: q.tex, size: q.size, font: q.font, color: q.color, drawableId: q.drawableId };
      try {
        const obj = doc.store.object(q.drawableId), m = obj.message;
        const g = new DrawableModel(doc.store, obj).geometry(); r.w = g.width; r.h = g.height;
        if (m.has(102)) r.depth = m.getFloat(102);
        const dataId = m.getMessage(11)?.getVarint(1); if (dataId !== undefined) r.fileName = doc.store.dataFileName(dataId);
      } catch {}
      return r; }); } catch (err) { x.eqErr = String(err.message); }
    return x;
}

// One drawable; a group (TSD.GroupArchive: field 2 = its members) also lists its members, recursively.
function describe(obj, id, typeName, g) {
  const m = obj.message;
  const dd = { id, type: typeName, g };
  if (typeName === "TSD.GroupArchive") {
    dd.children = [];
    let refs = []; try { refs = m.getMessages(2) || []; } catch {}
    for (const r of refs) {
      let c; try { c = doc.store.object(r.getVarint(1)); } catch {}
      if (!c) continue;
      let dm, cg = {}; try { dm = new DrawableModel(doc.store, c); cg = dm.geometry() || {}; } catch {}
      dd.children.push(describe(c, dm ? dm.id : r.getVarint(1), dm ? dm.typeName : undefined, cg));
    }
  } else for (const f of [2, 3, 4]) { const r = refId(m, f); if (r !== undefined) dd["ref" + f] = r; }
  // an equation that stands on the slide by itself: an image carrying its LaTeX (fields 103/100), size and colour (101), depth (102)
  if (typeName === "TSD.ImageArchive") { try {
    if (m.has(103) || m.has(100)) {
      dd.tex = m.getString(103) ?? m.getString(100);
      const p = m.getMessage(101);
      if (p) { if (p.has(3)) dd.eqsize = p.getFloat(3); const c = p.getMessage(7); if (c) dd.eqcolor = [c.getFloat(3) ?? 0, c.getFloat(4) ?? 0, c.getFloat(5) ?? 0]; }
      if (m.has(102)) dd.depth = m.getFloat(102);
      const dataId = m.getMessage(11)?.getVarint(1); if (dataId !== undefined) dd.fileName = doc.store.dataFileName(dataId);
    } } catch {} }
  return dd;
}


// An action build's settings (the build's field 4): a motion path (field 22: its points relative to where the object starts,
// each with the handle before it (1), the point (2) and the handle after it (3)), and a blink's count (field 24).
function pb(b) {                                   // protobuf bytes -> [{no, w, v}]
  const out = []; let i = 0; const dv = new DataView(b.buffer, b.byteOffset, b.byteLength);
  const vi = () => { let r = 0, s = 1; for (;;) { const x = b[i++]; r += (x & 127) * s; s *= 128; if (!(x & 128)) return r; } };
  while (i < b.length) { const k = vi(), no = Math.floor(k / 8), w = k & 7;
    if (w === 0) out.push({ no, w, v: vi() }); else if (w === 1) { out.push({ no, w, v: dv.getFloat64(i, true) }); i += 8; }
    else if (w === 5) { out.push({ no, w, v: dv.getFloat32(i, true) }); i += 4; }
    else if (w === 2) { const n = vi(); out.push({ no, w, v: b.subarray(i, i + n) }); i += n; } else throw new Error("wire " + w); }
  return out;
}
function actionOf(b) {
  const m = b.object.message.getMessage(4), r = {};
  if (!m) return r;
  for (const f of m.fields) {
    if (f.no === 24 && typeof f.value !== "object") r.blinks = Number(f.value);
    if (f.no !== 22 || !(f.value instanceof Uint8Array)) continue;
    const xy = (bytes) => { const q = pb(bytes); return [q.find((x) => x.no === 1)?.v ?? 0, q.find((x) => x.no === 2)?.v ?? 0]; };
    const path = pb(f.value).find((x) => x.no === 8); if (!path) continue;
    const list = pb(path.v).find((x) => x.no === 1); if (!list) continue;
    r.path = pb(list.v).filter((x) => x.no === 1).map((node) => { const q = pb(node.v);
      const g = (n) => { const e = q.find((x) => x.no === n); return e ? xy(e.v) : null; };
      const p = g(2); return { in: g(1) || p, p, out: g(3) || p }; });
  }
  return r;
}

const out = [];
doc.slides().forEach((s, i) => {
  const e = { n: i + 1, skipped: s.isSkipped, transition: s.transition(), drawables: [], storages: [], builds: [], order: [] };
  try { if (e.transition && /magic-move/.test(e.transition.effect)) e.magic = magicMove(s); } catch {}
  for (const d of s.drawables()) {
    let g = {}; try { g = d.geometry(); } catch {}
    const m = d.object.message;
    e.drawables.push(describe(d.object, d.id, d.typeName, g));
  }
  for (const p of s.placeholders()) e.drawables.push({ placeholder: p.role, id: p.id });
  const seen = new Set();
  for (const st of s.textStorages()) { seen.add(String(st.id)); e.storages.push(storageInfo(st)); }
  // the text of a group's members is not among the slide's own storages: read each from the member's reference to it
  const more = (list) => { for (const d of list) { if (d.ref4 !== undefined && !seen.has(String(d.ref4))) { seen.add(String(d.ref4));
        try { const o = doc.store.object(BigInt(d.ref4)); if (o) e.storages.push(storageInfo(new TextStorage(doc.store, o))); } catch {} }
      if (d.children) more(d.children); } };
  more(e.drawables);
  for (const b of s.builds()) { const r = b.read(); if (/action/.test(r.effect || "")) { try { Object.assign(r, actionOf(b)); } catch (err) { r.actionErr = String(err.message); } } e.builds.push(r); }
  e.order = playOrder(s);
  out.push(e);
});
writeFileSync(outFile, J(out));

// ---- tables: sizes, fills, borders and text of every cell, keyed by the id of the table's drawable
const tables = {};
const tryv = (f, d) => { try { const v = f(); return v === undefined ? d : v; } catch { return d; } };
for (const t of tryv(() => tablesOf(doc.store), [])) {
  try {
    if (!t.infoObject) continue;
    const id = String(new DrawableModel(doc.store, t.infoObject).id);
    const R = t.rowCount, C = t.columnCount;
    const band = (r, c) => r < t.headerRowCount ? "headerRow" : (r >= R - t.footerRowCount ? "footerRow" : (c < t.headerColumnCount ? "headerColumn" : "body"));
    const bands = {};
    let TextStyle;
    for (const b of ["body", "headerRow", "headerColumn", "footerRow"]) {
      const cs = tryv(() => t.bandStyle(b)?.cell(), {}), ts = tryv(() => t.bandTextStyle(b), undefined);
      if (ts) TextStyle = ts.constructor;
      const rs = tryv(() => ts.resolved(), undefined) || {};          // with what the style inherits
      bands[b] = { cell: cs, char: rs.character || tryv(() => ts.character(), {}), para: rs.paragraph || tryv(() => ts.paragraph(), {}) };
    }
    const cells = [];
    for (let r = 0; r < R; r++) {
      const row = [];
      for (let c = 0; c < C; c++) {
        const x = { text: tryv(() => t.cellText(r, c), ""), band: band(r, c), fmt: tryv(() => t.cellFormatting(r, c), {}), borders: tryv(() => t.cellBorders(r, c), {}) };
        const v = tryv(() => t.cellValue(r, c), undefined);
        if (v && v.type !== "text" && v.type !== "string") { x.value = v; x.format = tryv(() => t.cellFormat(r, c), undefined); }
        if (tryv(() => t.isCovered(r, c), false)) x.covered = true;
        // "No Fill" set on the cell itself: its style carries a fill that is empty (the library reads that as no setting at all)
        const pr = tryv(() => t.cellStyle(r, c).object.message.getMessage(11), undefined);
        if (pr && tryv(() => pr.has(1) && pr.getMessage(1).fields.length === 0, false)) x.nofill = true;
        if (tryv(() => !!t.richTextStorage(r, c), false)) x.rich = true;
        const own = tryv(() => t.textStyle(r, c), undefined);          // the cell's own text style, if it has one
        if (own && TextStyle) { x.char = tryv(() => new TextStyle(doc.store, own.object).character(), undefined); x.para = tryv(() => new TextStyle(doc.store, own.object).paragraph(), undefined); }
        row.push(x);
      }
      cells.push(row);
    }
    tables[id] = { rows: [...Array(R).keys()].map((r) => t.rowHeight(r)), cols: [...Array(C).keys()].map((c) => t.columnWidth(c)),
      hiddenRows: [...Array(R).keys()].filter((r) => tryv(() => t.isRowHidden(r), false)), hiddenCols: [...Array(C).keys()].filter((c) => tryv(() => t.isColumnHidden(c), false)),
      headerRows: t.headerRowCount, headerCols: t.headerColumnCount, footerRows: t.footerRowCount, nameVisible: tryv(() => t.nameVisible, false),
      merges: tryv(() => t.merges(), []), style: tryv(() => t.tableStyle()?.table(), {}), bands, cells };
  } catch (e) { /* a table that cannot be read stays a picture */ }
}
writeFileSync(outFile.replace(/\.json$/, "-tables.json"), J(tables));

// ---- list styles in use (TSWP.ListStyleArchive): per level, what marks a paragraph (nothing, a picture, a string, a number) and how
// A picture's file in the deck; or, for one of Keynote's own built-in pictures (not stored in the deck), "app:" and its name,
// which the deck's list of data (object 2, field 4: id, digest, name) gives.
function dataName(id) {
  const fn = tryv(() => doc.store.dataFileName(id), undefined);
  if (fn) return fn;
  for (const d of tryv(() => doc.store.object(2n).message.getMessages(4), [])) if (tryv(() => d.getVarint(1), undefined) === id) { const n = tryv(() => d.getString(3), ""); return n ? "app:" + n : null; }
  return null;
}
const lists = {};
const f32 = (b) => new DataView(b.buffer, b.byteOffset, 4).getFloat32(0, true);
const utf8 = new TextDecoder();
for (const sl of out) for (const st of sl.storages) for (const p of st.paras || []) {
  const id = p.listStyleId === undefined ? undefined : String(p.listStyleId);
  if (id === undefined || id in lists) continue;
  lists[id] = null;
  try {
    // a style that is a variation of another holds only what it changes: look up the chain (TSS.StyleArchive, field 1; its parent, field 3)
    const chain = []; let cur = BigInt(id);
    for (let k = 0; k < 8 && cur !== undefined; k++) { const mm = tryv(() => doc.store.object(cur).message, undefined); if (!mm) break; chain.push(mm); cur = tryv(() => mm.getMessage(1).getMessage(3).getVarint(1), undefined); }
    const all = (no) => { for (const mm of chain) { const v = mm.fields.filter((f) => f.no === no).map((f) => f.value); if (v.length) return v; } return []; };
    const first = (f) => { for (const mm of chain) { const v = tryv(() => f(mm), undefined); if (v !== undefined && v !== null && !(Array.isArray(v) && !v.length)) return v; } return undefined; };
    const m = chain[0];
    const geo = first((mm) => mm.getMessages(14).map((g) => ({ scale: g.has(1) ? g.getFloat(1) : 1, offset: g.has(2) ? g.getFloat(2) : 0 }))) || [];
    let color; const c = first((mm) => mm.has(21) ? mm.getMessage(21) : undefined);
    if (c) color = { r: c.getFloat(3) ?? 0, g: c.getFloat(4) ?? 0, b: c.getFloat(5) ?? 0, space: tryv(() => Number(c.getVarint(12)) === 2 ? "p3" : "srgb", "srgb") };
    lists[id] = { types: all(11).map(Number), textIndents: all(12).map(f32), indents: all(13).map(f32), geo, numberTypes: all(15).map(Number),
      strings: all(16).map((b) => typeof b === "string" ? b : utf8.decode(b)), tiered: all(25).map((v) => Number(v) !== 0), color, font: first((mm) => mm.has(23) ? mm.getString(23) : undefined),
      images: (first((mm) => mm.getMessages(17)) || []).map((im) => tryv(() => dataName(im.getMessage(3).getVarint(1)), null)) };
  } catch {}
}
writeFileSync(outFile.replace(/\.json$/, "-lists.json"), J(lists));

// ---- charts: type and data (the talk shows Keynote's picture of each, and redraws it from this data once it is edited)
const charts = {};
const hex = (c) => { if (!c) return null; const v = [c.r ?? c.red ?? 0, c.g ?? c.green ?? 0, c.b ?? c.blue ?? 0]; return "#" + v.map((x) => Math.round(Math.min(1, Math.max(0, x)) * 255).toString(16).padStart(2, "0")).join("").toUpperCase(); };
for (const c of tryv(() => chartsOf(doc.store), [])) {
  try {
    const val = (v) => v && v.type === "number" ? v.value : null;
    // a series style usually holds no colour of its own: it inherits from the theme's preset (TSS.StyleArchive field 3 = parent)
    const fillOf = (s) => {
      for (let o = s.object, hop = 0; o && hop < 8; hop++) {
        const f = tryv(() => new ChartSeriesStyle(doc.store, o, s.index).fill(), undefined);
        if (f && f.kind === "color") return hex(f.color);
        if (f && f.kind === "gradient") return hex(tryv(() => f.gradient.stops[0].color, null));
        const par = tryv(() => o.message.getMessage(1).getMessage(3), null);
        o = par ? tryv(() => doc.store.resolve(par), undefined) : undefined;
      }
      return null;
    };
    const colors = tryv(() => { const ss = c.seriesStyles(), out = []; for (const s of ss) out[s.index] = fillOf(s); return [...out].map((v) => v ?? null); }, []);
    charts[String(c.id)] = { type: c.chartType, rows: c.rowNames(), cols: c.columnNames(), data: c.data().map((r) => r.map(val)), dir: c.seriesDirection, colors };
  } catch (e) { /* a chart that cannot be read stays a picture only */ }
}
writeFileSync(outFile.replace(/\.json$/, "-charts.json"), J(charts));
console.log("slides", out.length);
