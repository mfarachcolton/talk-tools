const WANT = globalThis.__want;   // array of slide numbers or null
const LAYOUTS = globalThis.__layouts;   // names of layouts to read, or null: those of the slides read
const NOSLIDES = WANT && WANT.length === 0;
const S = await slides.getSlides();
const styles = {};
const getStyle = async (uuid) => { if (!uuid || styles[uuid]) return; const d = await text.getStyleDetail(uuid); styles[uuid] = d; if (d.parentUUID) await getStyle(d.parentUUID); };
const out = { slides: [], styles };
const doText = async (id, storageId) => {
  const t = {};
  try { t.text = (await text.getText(storageId))[0].segment.text; } catch (e) { t.textErr = String(e.message); return t; }
  try { const ov = await text.getStyleOverview(storageId); t.paras = ov.paragraphs.map(p => ({ r: [p.range.location, p.range.length], ps: p.paragraphStyle?.uuid, ls: p.listStyle?.uuid, lsn: p.listStyle?.name }));
        for (const p of t.paras) { await getStyle(p.ps); } } catch (e) { t.parasErr = String(e.message); }
  try { const cs = await text.getCharacterStyles(storageId, undefined, "none"); t.runs = cs.map(c => ({ r: [c.range.location, c.range.length], s: c.styleRef.uuid })); for (const c of t.runs) await getStyle(c.s); } catch (e) { t.runsErr = String(e.message); }
  try { const p = []; for (const q of (t.paras || [])) { try { p.push((await text.getParagraphIndentLevel(storageId, { location: q.r[0], length: Math.max(1, q.r[1]) }))); } catch (e) { p.push(null); } } t.indent = p; } catch (e) {}
  if (id) { try { const L = await textLayout.getTextboxLayout(id); t.layout = { overflow: L.textOverflow, shrink: L.shrinkTextToFit, auto: L.autoResize, lines: L.lines.map(l => ({ r: [l.range.location, l.range.length], g: [l.glyphRect.x, l.glyphRect.y, l.glyphRect.width, l.glyphRect.height], l: [l.lineRect.x, l.lineRect.y, l.lineRect.width, l.lineRect.height] })) }; } catch (e) { t.layoutErr = String(e.message); } }
  return t;
};
const doObj = async (o, phmap) => {
  const r = { raw: o };
  const b = o[o.canvasObjectType] || {};
  const p = phmap.get(o.id.objectUUID); if (p) { r.ph = p.type; r.phTag = p.tag; }
  const sid = b.text?.storageId || (p && p.textStorageIdentifier);
  if (sid) r.t = await doText(o.id, sid);
  for (const bt of ["in", "out"]) { try { const bb = await animations.getObjectBuild(o.id, bt); if (bb && bb.effectIdentifier && bb.effectIdentifier !== "none") r["build_" + bt] = bb; } catch (e) { r["buildErr_" + bt] = String(e.message); } }
  if (b.children && b.children.objects?.length) { try { const ids = b.children.objects.map(c => c.id); r.children = [];   // asked 16 at a time: Keynote answers at most 16 objects per request
    for (let i = 0; i < ids.length; i += 16) { const kids = await objectProperties.getObjectProperties(ids.slice(i, i + 16)); for (const k of kids) r.children.push(await doObj(k, phmap)); }
    if (r.children.length !== ids.length) r.childErr = `${r.children.length} of ${ids.length} members read`; } catch (e) { r.childErr = String(e.message); } }
  return r;
};
out.count = S.length;
out.layoutOf = Object.fromEntries(S.map((s) => [s.number, s.slideLayoutName]));
for (const s of S) {
  if (WANT && !WANT.includes(s.number)) continue;
  const e = { number: s.number, skipped: s.skipped, layout: s.slideLayoutName, depth: s.depth, id: s.id, placeholders: s.placeholders };
  try { e.transition = await animations.getSlideTransition(s.id); } catch (x) { e.transitionErr = String(x.message); }
  try { e.bg = await slides.getSlideBackgroundFill(s.id); } catch (x) { e.bgErr = String(x.message); }
  if (s.presenterNotesTextStorageIdentifier) { try { e.notes = (await text.getText(s.presenterNotesTextStorageIdentifier))[0].segment.text; } catch (x) { e.notes = ""; } }
  const phmap = new Map(s.placeholders.map(p => [p.objectModelIdentifier.objectUUID, p]));
  const os = await slides.getSlideObjects(s.id);
  const R = globalThis.__objs;      // [from, to): only these of the slide's objects (a slide too slow to read in one script)
  e.objCount = os.length; e.objs = [];
  for (let i = 0; i < os.length; i++) { if (R && (i < R[0] || i >= R[1])) continue; e.objs.push(await doObj(os[i], phmap)); }
  out.slides.push(e);
}
try { out.doc = await document.getDocumentInfo(); } catch (e) { out.doc = { error: String(e.message) }; }
out.layouts = {};
if (globalThis.__nolayouts) return out;
for (const name of new Set(LAYOUTS || out.slides.map(s => s.layout))) {
  try { const os = await slides.getSlideLayoutObjects(name); out.layouts[name] = []; for (const o of os) out.layouts[name].push(await doObj(o, new Map())); }
  catch (e) { out.layouts[name] = { error: String(e.message) }; }
}
return out;
