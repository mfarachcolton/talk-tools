// html2key, in the saved file (kn-roundtrip.sh): what Keynote's interface cannot change. Jobs come from html2key in
// globalThis.__H2K (set by the small module html2key writes, which imports this one):
//   acts   {n, did, acts: [{k: 'move', segs, dur} | {k: 'blink', n, dur}], before: [...]}   actions (moves along a path, blinks)
//   links  {n, did, text, links: [[start, end, url]]}                                     a text's links, all of them
//   paths  {n, did, d, w, h}                                                              a shape's outline (SVG path, box size)
//   pfills {n, did | null, file, technique}                                               a picture fill (null: the slide's background)
//   charts {n, did, type, rows, cols, data}                                               a chart's data
//   images {n, did, file, w, h}                                                           a picture (in a group) that shows another file
//   orders {n, stages}                                                                    the order and start of a slide's builds
// Each job that cannot be done says why on a line that starts with "FAILED".
const BASE = process.env.HOME + "/.claude/skills/keynote-edit/cupertino/node_modules/cupertino-files/dist/";
const { RawMessage } = await import(BASE + "base/protobuf.js");
const { TextStorage } = await import(BASE + "tswp/textstorage.js");
const { chartsOf, CHART_TYPE_IDS, DrawableModel } = await import(BASE + "index.js");
const { PathElementType } = await import(BASE + "tsd/paths.js");
const { readFileSync } = await import("node:fs");

export default async function (doc, h) {
  const J = globalThis.__H2K;
  const fail = (what, why) => h.log("FAILED " + what + ": " + why);
  const obj = (did) => { try { return doc.store.object(BigInt(did)); } catch { return null; } };
  // Keynote's object ids (what its interface calls objectUUID) -> ids in the file: the package's map of them
  const U = new Map();
  try {
    for (const c of doc.store.packageMetadata.message.getMessages(3)) for (const e of c.getMessages(11)) {
      const u = e.getMessage(2); if (!u) continue;
      const b = new Uint8Array(16), dv = new DataView(b.buffer);
      dv.setBigUint64(0, BigInt.asUintN(64, BigInt(u.getVarint(1) ?? 0n)), true); dv.setBigUint64(8, BigInt.asUintN(64, BigInt(u.getVarint(2) ?? 0n)), true);
      const x = [...b].map((v) => v.toString(16).padStart(2, "0")).join("").toUpperCase();
      U.set(`${x.slice(0, 8)}-${x.slice(8, 12)}-${x.slice(12, 16)}-${x.slice(16, 20)}-${x.slice(20)}`, String(e.getVarint(1)));
    }
  } catch (e) { h.log("note: could not read the object map: " + e.message); }
  for (const list of Object.values(J)) for (const job of list) {          // jobs that name an object by Keynote's id only
    if (job.uuid && U.has(job.uuid)) job.did = U.get(job.uuid);
    for (const st of job.stages || []) if (st.uuid && U.has(st.uuid)) st.did = U.get(st.uuid);
  }

  // ---- the text storage a drawable shows (a text box or shape: field 4; a title or body placeholder: its field 1, then 4)
  function storageOf(did) {
    const o = obj(did); if (!o) return null;
    for (const path of [[4], [1, 4], [2]]) {
      try { let x = o.message; for (const f of path.slice(0, -1)) x = x.getMessage(f); const r = x?.getMessage(path.at(-1)); if (!r) continue;
        const so = doc.store.object(r.getVarint(1)); const st = new TextStorage(doc.store, so); if (typeof st.text === "string") return st; } catch {}
    }
    return null;
  }
  // where each character of the talk's text is in Keynote's: the talk drops tabs and runs of spaces, writes line breaks as \n
  function mapPos(talk, kt) {
    const pos = []; let j = 0;
    const ok = (c, k) => c === k || (c === "\n" && /[\n\u2028\u2029\u000b]/.test(k)) || (c === " " && /[\s\u00a0]/.test(k));
    for (const c of talk) {
      while (j < kt.length && !ok(c, kt[j])) j++;
      if (j >= kt.length) return null;
      pos.push(j++);
    }
    return pos;
  }

  // ---- actions
  const f32 = (m, no, v) => m.setFloat(no, v);
  const pt = (x, y) => { const m = RawMessage.create(); f32(m, 1, x); f32(m, 2, y); return m; };
  function pathMessage(segs) {                           // field 22 of an action build: the path relative to where the object starts
    const nodes = [];
    const P = [segs[0].slice(0, 2)], IN = [segs[0].slice(0, 2)], OUT = [];
    for (const s of segs) { OUT.push(s.slice(2, 4)); IN.push(s.slice(4, 6)); P.push(s.slice(6, 8)); }
    OUT.push(P[P.length - 1]);
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (let i = 0; i < P.length; i++) {
      const n = RawMessage.create();
      n.setMessage(1, pt(IN[i][0], IN[i][1])); n.setMessage(2, pt(P[i][0], P[i][1])); n.setMessage(3, pt(OUT[i][0], OUT[i][1])); n.setVarint(4, 1);
      nodes.push(n);
      x0 = Math.min(x0, P[i][0]); y0 = Math.min(y0, P[i][1]); x1 = Math.max(x1, P[i][0]); y1 = Math.max(y1, P[i][1]);
    }
    const list = RawMessage.create(); for (const n of nodes) list.addMessage(1, n); list.setVarint(2, 0);
    const path = RawMessage.create(); path.setMessage(1, list); path.setMessage(2, pt(x1 - x0, y1 - y0));
    const m22 = RawMessage.create(); m22.setVarint(1, 0); m22.setVarint(2, 0); m22.setMessage(8, path);
    return m22;
  }
  function setAction(b, a) {                              // a build's path or blink count, and its duration
    const msg = b.object.message, attrs = msg.getMessage(4) || RawMessage.create();
    if (a.k === "move") { attrs.setMessage(22, pathMessage(a.segs)); if (!attrs.has(13)) attrs.setVarint(13, 3); }
    else { attrs.setVarint(23, 0); attrs.setVarint(24, a.n); }
    const anim = attrs.getMessage(18);
    if (anim && a.dur != null) { anim.setDouble(3, a.dur); attrs.setMessage(18, anim); }
    msg.setMessage(4, attrs); msg.markDirty?.();
    if (a.dur != null) for (const c of b.chunks()) { const cm = doc.store.object(c.id).message; cm.setDouble(4, a.dur); cm.markDirty?.(); }
  }
  for (const job of J.acts || []) {
    if (!job.did) { fail("slide " + job.n + " actions", "could not find the object in the file"); continue; }
    const s = h.slide(job.n), did = BigInt(job.did);
    const mine = s.builds().filter((b) => { const r = b.read(); return String(r.drawableId) === String(did) && r.animationType === "Action"; });
    const effOf = (a) => a.k === "move" ? "apple:action-motion-path" : "apple:action-blink";
    const used = new Set();
    for (const a of job.acts) {
      let b = mine.find((x) => !used.has(x) && x.read().effect === effOf(a));
      if (!b) { try { b = s.addBuild({ drawableId: did, effect: effOf(a), type: "Action", duration: a.dur ?? 0.5 }); } catch (e) { fail("slide " + job.n + " action", e.message); continue; } }
      used.add(b); setAction(b, a);
    }
    for (const b of mine) if (!used.has(b)) s.removeBuild(b.id);
    h.log("slide " + job.n + ": actions of object " + job.did);
  }

  // ---- links
  for (const job of J.links || []) {
    let st = job.did ? storageOf(job.did) : null;
    if (!st) {                                          // a new text (or one on a copied slide): the slide's text that holds the talk's
      let best = null;
      const all = [...h.slide(job.n).textStorages()];
      for (const x of all) { const p = mapPos(job.text, x.text); if (p && (!best || x.text.length < best.text.length)) best = x; }
      st = best;
    }
    if (!st) { fail("slide " + job.n + " links", "could not find its text in Keynote"); continue; }
    const kt = st.text, pos = mapPos(job.text, kt);
    if (!pos) { fail("slide " + job.n + " links", "its text in Keynote does not match the talk's"); continue; }
    st.removeLinks(0, kt.length);
    for (const [a, e, url] of job.links) {
      if (e <= a) continue;
      st.insertLink(pos[a], pos[e - 1] + 1, url, { characterStyle: false });
    }
    h.log("slide " + job.n + ": links " + job.links.map((l) => l[2]).join(" "));
  }

  // ---- outlines: a shape's path (elements [type, [x, y], ...] in the box's own pixels), and its box when the path left it
  const TYPES = { M: PathElementType.MOVE_TO, L: PathElementType.LINE_TO, Q: PathElementType.QUAD_CURVE_TO, C: PathElementType.CURVE_TO, Z: PathElementType.CLOSE_SUBPATH };
  for (const job of J.paths || []) {
    const o = obj(job.did);
    let tn = ""; try { tn = new DrawableModel(doc.store, o).typeName; } catch {}
    const shape = o && (tn === "TSWP.ShapeInfoArchive" ? o.message.getMessage(1) : o.message);
    const ps = shape?.getMessage(3); let bz = ps?.getMessage(5);
    if (ps && !bz && !ps.has(7)) {                      // a preset shape (rectangle, rounded rectangle, star...): it becomes a drawn one
      for (const f of [3, 4, 6, 8]) if (ps.has(f)) ps.remove(f);
      bz = RawMessage.create();
    }
    if (!bz) { fail("slide " + job.n + " outline", "object " + job.did + " has no outline of its own (a placeholder or a connection line)"); continue; }
    const path = RawMessage.create();
    for (const [t, ...P] of job.els) {
      const e = RawMessage.create(); e.setVarint(1, TYPES[t]);
      for (const [x, y] of P) e.addMessage(2, pt(x, y));
      path.addMessage(1, e);
    }
    const nat = RawMessage.create(); nat.setFloat(1, job.nw); nat.setFloat(2, job.nh);
    bz.setMessage(2, nat); bz.setMessage(3, path); ps.setMessage(5, bz); shape.setMessage(3, ps);
    if (shape !== o.message) o.message.setMessage(1, shape);
    o.message.markDirty?.();
    if (job.geo) { try { new DrawableModel(doc.store, o).setGeometry(job.geo); } catch (e) { fail("slide " + job.n + " outline", "its new box: " + e.message); } }
    h.log("slide " + job.n + ": outline of object " + job.did);
  }

  // ---- a drawable's own style, before changing it: a style shared with other objects is copied first. The library's copy
  // clears the name and identifier on field 1 of the style, which for a text-holding shape's style (TSWP.ShapeStyleArchive)
  // is not the TSS.StyleArchive but the TSD.ShapeStyleArchive around it, so it removes that one's super: copied here instead.
  const { makeRef } = await import(BASE + "tsp/schema.js");
  function ownStyle(o) {
    const st = new DrawableModel(doc.store, o).style(); if (!st) return null;
    const others = doc.store.referrers(st.id).filter((id) => String(id) !== String(o.identifier));
    const src = st.styleObject, outer = src?.message.getMessage(1), inner = outer?.getMessage(1);
    const nested = inner && inner.has(5) && !outer.has(5);          // field 1 holds a style that holds the StyleArchive (its stylesheet is field 5)
    if (!others.length || !nested || !st.ownedBy) return st;
    const clone = doc.store.createObject(src.type, doc.store.componentOf(src.identifier), { cloneFrom: src });
    const cs = clone.message.getMessage(1), sa = cs.getMessage(1);
    sa.remove(1); sa.remove(2); sa.setMessage(3, makeRef(src.identifier));    // anonymous, parented on the style it copies
    cs.setMessage(1, sa); clone.message.setMessage(1, cs);
    const sheetRef = sa.getMessage(5), sheet = sheetRef ? doc.store.object(sheetRef.getVarint(1)) : undefined;
    if (sheet) { sheet.message.addMessage(1, makeRef(clone.identifier)); sheet.setObjectReferences([...new Set([...sheet.getObjectReferences(), clone.identifier])]); }
    const { container, field } = st.ownedBy;
    container.setMessage(field, makeRef(clone.identifier));
    doc.store.retargetReference(o, st.id, clone.identifier);
    // the stylesheet lists the copy too, so the library would copy it once more (and that copy loses its nested super): the copy is ours already
    const own = new DrawableModel(doc.store, o).style(); Object.defineProperty(own, "ownedBy", { value: undefined, writable: true }); return own;
  }

  // ---- picture fills (of a shape, or of the slide's background)
  for (const job of J.pfills || []) {
    try {
      const bytes = new Uint8Array(readFileSync(job.file));
      const { dataId } = doc.store.addDataFile(bytes, job.file.split("/").pop());
      const fill = { kind: "image", image: { dataId, technique: job.technique } };
      if (job.bg) h.slide(job.n).setBackground(fill);
      else { const o = obj(job.did); if (!o) throw new Error("could not find the object in the file");
             const st = ownStyle(o); if (!st) throw new Error("it has no style to fill"); st.set({ fill }); }
      h.log("slide " + job.n + ": picture fill " + job.file.split("/").pop());
    } catch (e) { fail("slide " + job.n + " picture fill", e.message); }
  }

  // ---- pictures that show another file now (those in groups: the others are replaced through Keynote's interface)
  const { Image } = await import(BASE + "tsd/schema.js");
  for (const job of J.images || []) {
    try {
      const o = obj(job.did); if (!o) throw new Error("no object " + job.did);
      const m = o.message, ref = m.getMessage(Image.DATA); if (!ref) throw new Error("it is not a picture");
      const { dataId } = doc.store.addDataFile(new Uint8Array(readFileSync(job.file)), job.file.split("/").pop());
      const r2 = ref.clone(); r2.setVarint(1, dataId); m.setMessage(Image.DATA, r2);
      m.remove(12); m.remove(Image.ORIGINAL_DATA);                       // the old file's thumbnail and its original (before adjustments)
      const ns = RawMessage.create(); ns.setFloat(1, job.w); ns.setFloat(2, job.h); m.setMessage(Image.NATURAL_SIZE, ns);
      m.markDirty?.();
      h.log("slide " + job.n + ": picture " + job.file.split("/").pop());
    } catch (e) { fail("slide " + job.n + " picture", e.message); }
  }

  // ---- charts: their data
  const charts = new Map(chartsOf(doc.store).map((c) => [String(c.id), c]));
  for (const job of J.charts || []) {
    const c = charts.get(String(job.did));
    if (!c) { fail("slide " + job.n + " chart", "no chart " + job.did); continue; }
    try {
      if (job.type && job.type !== c.chartType && CHART_TYPE_IDS.has(job.type)) c.setChartType(job.type);
      while (c.rowCount > job.rows.length) c.removeSeries(c.rowCount - 1);
      while (c.columnCount > job.cols.length) c.removeCategory(c.columnCount - 1);
      const V = (v) => (v === null || v === "" || v === undefined || isNaN(+v)) ? { type: "empty" } : { type: "number", value: +v };
      while (c.rowCount < job.rows.length) c.addSeries(job.rows[c.rowCount], job.cols.map(() => ({ type: "empty" })));
      while (c.columnCount < job.cols.length) c.addCategory(job.cols[c.columnCount], job.rows.map(() => ({ type: "empty" })));
      job.rows.forEach((r, i) => c.setRowName(i, r)); job.cols.forEach((r, i) => c.setColumnName(i, r));
      c.setData(job.data.map((row) => row.map(V)));
      h.log("slide " + job.n + ": chart data");
    } catch (e) { fail("slide " + job.n + " chart", e.message); }
  }

  // ---- the order and start of a slide's builds (after the actions above, so new ones are in the list)
  for (const p of J.orders || []) {
    if (p.srcn && p.stages.some((st) => !st.uuid)) {     // a copy of a slide: its objects are the original's, in the same order
      const a = h.slide(p.srcn).drawables(), b = h.slide(p.n).drawables(), map = new Map();
      a.forEach((d, i) => { if (b[i]) map.set(String(d.id), String(b[i].id)); });
      for (const st of p.stages) st.did = map.get(st.did) || st.did;
    }
    const po = h.playOrder(p.n), builds = h.slide(p.n).builds();
    const byId = new Map(builds.map((b) => [String(b.id), b]));
    const used = new Set(), ids = [];
    for (const st of p.stages) {
      const e = po.find((x) => String(x.drawableId) === st.did && (x.type || "In") === st.type && x.buildId !== undefined && !used.has(String(x.buildId)));
      if (!e) { fail("slide " + p.n + " build order", "no " + st.type + " build for object " + st.did); continue; }
      used.add(String(e.buildId)); ids.push(e.buildId);
      const b = byId.get(String(e.buildId));
      if (b && st.single && b.chunks().length === 1) h.setBuildStart(b, { automatic: st.automatic, delay: st.delay });
    }
    for (const x of po) if (x.buildId !== undefined && !used.has(String(x.buildId))) { used.add(String(x.buildId)); ids.push(x.buildId); }
    h.setPlayOrder(p.n, ids);
  }
}
