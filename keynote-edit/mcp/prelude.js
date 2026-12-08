// Helpers for km js (Keynote Creator Studio MCP). Slide numbers are the numbers Keynote shows
// (skipped slides have none). Coordinates are points from the slide's top-left corner.
const H = {
  _S: null,
  async slides() { return this._S ??= await slides.getSlides(); },
  async slide(n) { const s = (await this.slides()).find((x) => x.number === n); if (!s) throw new Error("no slide numbered " + n); return s; },
  async cid(n) { return slides.getSlideContainerId((await this.slide(n)).id); },
  flat(o) {
    const b = o[o.canvasObjectType] || {}, g = b.geometry || {};
    return { id: o.id, kind: o.kind, x: g.position?.x, y: g.position?.y, w: g.size?.width, h: g.size?.height, angle: g.angle || 0,
             opacity: b.opacity, text: b.text?.preview, storageId: b.text?.storageId, truncated: b.text?.previewTruncated };
  },
  // Every object on slide n, back to front: {i, id, kind, x, y, w, h, angle, opacity, text, storageId}. An equation reads as U+FFFC in text.
  // ph is "title" / "body" / "slideNumber" / "userDefined" for the layout's placeholders (a body placeholder left where the
  // layout puts it has no x, y, w, h).
  async objs(n) {
    const s = await this.slide(n), ph = new Map(s.placeholders.map((p) => [p.objectModelIdentifier.objectUUID, p]));
    const out = (await slides.getSlideObjects(s.id)).map((o, i) => ({ i, ...this.flat(o) }));
    for (const o of out) {
      const p = ph.get(o.id.objectUUID); if (!p) continue;
      o.ph = p.type;
      if (o.storageId == null && p.textStorageIdentifier) { o.storageId = p.textStorageIdentifier; o.text = await this.text(o.storageId); }
    }
    return out;
  },
  // The object at index i of objs(n), or the single object whose text contains t.
  async obj(n, it) { if (typeof it !== "number") return this.one(n, it); const o = (await this.objs(n))[it]; if (!o) throw new Error(`slide ${n} has no object ${it}`); return o; },
  // Forget the cached slide list: call after adding, deleting, moving or skipping slides in the same script.
  refresh() { this._S = null; },
  // Duplicate slide n; the copy becomes slide n + 1 (its objects pair with the originals for Magic Move). Returns n + 1.
  async dupSlide(n) { const s = await this.slide(n); await slides.duplicateSlide(s.id, s.id); this.refresh(); return n + 1; },
  // Geometry of one object or several ({id} objects from objs/find/addText, or raw ids).
  _ids(o) { return [].concat(o).map((x) => x.id && x.id.objectUUID ? x.id : x); },
  async move(o, x, y) { await objectPosition.setObjectPosition(this._ids(o), x, y); },
  async resize(o, w, h) { await objectSize.setObjectSize(this._ids(o), w, h); },
  async opacity(o, v) { await objectOpacity.setObjectOpacity(this._ids(o), v); },   // 0..1
  async rotate(o, deg) { await objectRotation.setObjectRotation(this._ids(o), deg); },
  async del(o) { await objectDeletion.deleteObjects(this._ids(o)); },
  // Presenter notes of slide n: read, or replace with s.
  async notes(n, s) {
    const st = (await this.slide(n)).presenterNotesTextStorageIdentifier;
    if (s === undefined) return st ? this.text(st) : "";
    if (!st) throw new Error("slide " + n + " has no notes storage"); await this.setText(st, s);
  },
  // Objects on slide n whose text contains t (string) or matches t (RegExp).
  async find(n, t) { return (await this.objs(n)).filter((o) => o.text != null && (t instanceof RegExp ? t.test(o.text) : o.text.includes(t))); },
  async one(n, t) { const m = await this.find(n, t); if (m.length !== 1) throw new Error(`slide ${n}: ${m.length} objects match ${t}`); return m[0]; },
  color(hex, alpha = 1) {
    const v = parseInt(String(hex).replace("#", ""), 16);
    return { kind: "rgba", rgba: { red: ((v >> 16) & 255) / 255, green: ((v >> 8) & 255) / 255, blue: (v & 255) / 255, alpha, colorSpace: "srgb", headroom: 1 } };
  },
  fill(hex, alpha = 1) { return { kind: "color", color: this.color(hex, alpha) }; },
  line(hex, width = 1, pattern = "solid") { return { kind: "line", line: { width, pattern, color: this.color(hex) } }; },
  async text(storageId) { return (await text.getText(storageId))[0].segment.text; },
  // Replace the whole text of a storage. Destroys inline equations in it: use replace() to keep them.
  async setText(storageId, s) {
    const cur = await this.text(storageId);
    if (cur !== s) await text.setText(storageId, [{ range: { location: 0, length: cur.length }, expectedText: cur, replacement: s }]);
  },
  // Replace the first occurrence of a by b, leaving the rest (and any equations) alone.
  async replace(storageId, a, b) {
    const cur = await this.text(storageId), i = cur.indexOf(a);
    if (i < 0) throw new Error("text not found: " + a);
    await text.setText(storageId, [{ range: { location: i, length: a.length }, expectedText: a, replacement: b }]);
  },
  // props: fontName, fontSize, color ("#RRGGBB"), alignment, underline, baseline, bold, italic, ... over range (default: all).
  async style(storageId, props, range) {
    const p = { ...props };
    if (typeof p.color === "string") { p.characterFill = { kind: "color", color: p.color }; delete p.color; }
    const r = range || { location: 0, length: (await this.text(storageId)).length };
    if (r.length > 0) await text.setTextFormatting(storageId, r, p);
  },
  // The style at character loc as Keynote reports it: {fontName, fontSize, bold, characterFill, alignment, ...}.
  // RIGHT for text boxes and shapes; WRONG for layout placeholders (title, body): their own overrides are not reported
  // (a 52 pt body read as 48). For placeholder text read size, font and colour with AppleScript instead.
  async styleAt(storageId, loc = 0) {
    const chain = async (uuid) => { const d = uuid ? await text.getStyleDetail(uuid) : null; return d ? { ...(await chain(d.parentUUID)), ...(d.properties || {}) } : {}; };
    const r = { location: loc, length: 1 };
    const ov = await text.getStyleOverview(storageId, r), cs = await text.getCharacterStyles(storageId, r, "none");
    return { ...(await chain(ov.paragraphs?.[0]?.paragraphStyle?.uuid)), ...(await chain(cs?.[0]?.styleRef?.uuid)) };
  },
  // New text box on slide n. x, y is its top-left corner; w its width. Returns {id, storageId}.
  async addText(n, { text: s, x, y, w, font = "HelveticaNeue-Bold", size = 40, color = "#000000", align = "center", opacity, angle }) {
    const [tb] = await insertTextBox.insertTextBoxes(1, await this.cid(n)), st = tb.text.storageId;
    await this.setText(st, s);
    await this.style(st, { fontName: font, fontSize: size, color, alignment: align });
    if (w != null) await objectSize.setObjectWidth([tb.id], w);
    if (x != null) await objectPosition.setObjectPosition([tb.id], x, y);
    if (angle) await objectRotation.setObjectRotation([tb.id], angle);
    if (opacity != null) await objectOpacity.setObjectOpacity([tb.id], opacity);
    return { id: tb.id, storageId: st };
  },
  // New basic shape on slide n (shape names: insertShape.listBasicShapes()). fill and stroke are "#RRGGBB". Returns {id, storageId}.
  async addShape(n, { shape = "square", x, y, w, h, fill, stroke, strokeWidth = 1, opacity, angle }) {
    const [sh] = await insertShape.insertShapes([shape], await this.cid(n));
    if (w != null) await objectSize.setObjectSize([sh.id], w, h);
    if (x != null) await objectPosition.setObjectPosition([sh.id], x, y);
    if (fill) await objectFill.setShapeFill([sh.id], this.fill(fill));
    if (stroke) await objectStroke.setObjectStroke([sh.id], this.line(stroke, strokeWidth));
    if (angle) await objectRotation.setObjectRotation([sh.id], angle);
    if (opacity != null) await objectOpacity.setObjectOpacity([sh.id], opacity);
    return { id: sh.id, storageId: sh.text?.storageId };
  },
  // Build In / Build Out by display name ("Dissolve", "Appear", ...); the effect id differs by kind of object.
  async build(id, name, { type = "in", duration } = {}) {
    const list = await animations.getObjectBuildsList(id, type), e = list.find((b) => b.displayName.toLowerCase() === name.toLowerCase());
    if (!e) throw new Error(`no ${type} build named ${name}; have: ${list.map((b) => b.displayName).join(", ")}`);
    await animations.setObjectBuild(id, type, e.effectIdentifier);
    return duration != null ? animations.setObjectBuildAttributes(id, type, duration) : animations.getObjectBuild(id, type);
  },
  // Transition leaving slide n, by display name ("Magic Move", "Dissolve", "None").
  async transition(n, name, { duration, delay, automatic } = {}) {
    const s = await this.slide(n);
    if (name.toLowerCase() === "none") return animations.setSlideTransition(s.id, "none");
    const list = await animations.getSlideTransitionsList(), e = list.find((t) => t.displayName.toLowerCase() === name.toLowerCase());
    if (!e) throw new Error("no transition named " + name);
    await animations.setSlideTransition(s.id, e.effectIdentifier);
    return (duration != null || delay != null || automatic != null) ? animations.setSlideTransitionAttributes(s.id, duration, delay, automatic) : animations.getSlideTransition(s.id);
  },
};
