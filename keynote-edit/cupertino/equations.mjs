// Keynote LaTeX equations, read and written in the saved .key file.
//
// A Keynote equation is an inline image: a TSD.ImageArchive (type 3005) anchored in a text
// storage by a TSWP.DrawableAttachmentArchive (type 2003) at a U+FFFC character. What makes
// the image an equation is four extension fields on the ImageArchive:
//   100 the LaTeX source (old field)      103 the LaTeX source
//   101 character properties of the equation: 1 bold, 3 size (pt), 5 font name,
//       7 colour (TSP.Color: 1 model, 3/4/5 r g b, 6 alpha, 12 rgb space), 46.1 the colour again
//   102 baseline depth (Keynote recomputes it)
// The image's data (field 11) is only a cached PDF rendering. Keynote re-renders every
// equation from its source when it opens the deck, so the cache can be anything; it stores
// its own rendering once the equation's text is touched (see the nudge in kn-equations.sh).
// Worked out Nov 2026 (148 equations in one deck); tested on Keynote 16 and its 27.0.1 files on 2026-11-26.
//
// Inline math in slide text is written as $...$ and converted by texToEquations().
import { RawMessage } from "cupertino-files";
import { buildImageDrawable } from "./node_modules/cupertino-files/dist/tsd/images.js";

const T_IMAGE = 3005, T_ATTACHMENT = 2003;
const SRC_OLD = 100, PROPS = 101, SRC = 103;
const KIND_NOTE = 4, KIND_CELL = 5;   // TSWP.StorageArchive.KindType

// $...$ or $$...$$ on one line. Pandoc's rule keeps money out of it: the opening $ is followed
// by a non-space, the closing $ is preceded by a non-space and not followed by a digit.
// "\$" never opens or closes a span.
const BREAKS = "\\n\\r\\u2028\\u2029";
const MATH = new RegExp(`(?<![\\\\$])(\\$\\$?)(?=\\S)((?:\\\\[^${BREAKS}]|[^$\\\\${BREAKS}])+?)(?<=\\S)\\1(?![\\d$])`);

// A blank one-page PDF: the cached rendering of an equation made without a donor.
const BLANK_PDF = new TextEncoder().encode(
  "%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n" +
  "3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 10 10]>>endobj\ntrailer<</Root 1 0 R>>\n");

const ref = (id) => { const r = RawMessage.create(); r.setVarint(1, id); return r; };
const round = (x) => Math.round(x * 1000) / 1000;

function readProps(msg) {
  const p = msg.getMessage(PROPS);
  if (!p) return {};
  const c = p.getMessage(7);
  return {
    size: p.has(3) ? round(p.getFloat(3)) : undefined,
    font: p.has(5) ? p.getString(5) : undefined,
    color: c ? [round(c.getFloat(3) ?? 0), round(c.getFloat(4) ?? 0), round(c.getFloat(5) ?? 0)] : undefined,
  };
}

function writeProps(msg, fmt, override = {}) {
  const p = msg.getMessage(PROPS) ?? RawMessage.create();
  const size = override.size ?? fmt.fontSize;
  if (size !== undefined) p.setFloat(3, size);
  if (fmt.bold !== undefined) p.setBool(1, fmt.bold);
  if (fmt.fontName) p.setString(5, fmt.fontName);
  const rgb = override.color ?? (fmt.fontColor ? [fmt.fontColor.r, fmt.fontColor.g, fmt.fontColor.b] : [0, 0, 0]);
  const c = RawMessage.create();
  c.setVarint(1, 1);                                              // rgb model
  c.setFloat(3, rgb[0]); c.setFloat(4, rgb[1]); c.setFloat(5, rgb[2]); c.setFloat(6, 1);
  c.setVarint(12, !override.color && fmt.fontColor?.space === "p3" ? 2 : 1);
  p.setMessage(7, c);
  const fill = RawMessage.create(); fill.setMessage(1, c.clone());
  p.setMessage(46, fill);
  msg.setMessage(PROPS, p);
}

/** Equations anchored in one text storage: [{index, attachmentId, drawableId, tex, size, font, color}]. */
export function equationsIn(store, st) {
  const out = [];
  for (const a of st.attachments()) {
    if (a.drawableId === undefined) continue;
    const obj = store.object(a.drawableId);
    if (!obj || obj.type !== T_IMAGE) continue;
    const m = obj.message;
    if (!m.has(SRC) && !m.has(SRC_OLD)) continue;
    out.push({ index: a.index, attachmentId: a.objectId, drawableId: a.drawableId, tex: m.getString(SRC) ?? m.getString(SRC_OLD), ...readProps(m) });
  }
  return out;
}

/** Every equation on a slide (text of placeholders, shapes and text boxes), with the storage it sits in. */
export function equations(doc, slide) {
  const out = [];
  for (const st of slide.textStorages()) for (const e of equationsIn(doc.store, st)) out.push({ storageId: st.id, ...e });
  return out;
}

/** Change the LaTeX of an existing equation. Keynote re-renders it when the deck opens. */
export function setEquation(doc, drawableId, tex) {
  const obj = doc.store.object(BigInt(drawableId));
  if (!obj || obj.type !== T_IMAGE || !(obj.message.has(SRC) || obj.message.has(SRC_OLD))) throw new Error(`${drawableId} is not an equation`);
  obj.message.setString(SRC_OLD, tex); obj.message.setString(SRC, tex);
}

function findDonor(doc) {
  for (const s of doc.slides()) for (const st of s.textStorages()) {
    const e = equationsIn(doc.store, st)[0];
    if (e) return { drawable: doc.store.object(e.drawableId), attachment: doc.store.object(e.attachmentId) };
  }
  return undefined;
}

// Keynote writes paragraph-style entries with no style for paragraphs that were set through
// AppleScript; the library drops those when it rewrites the table, and the text collapses to
// 12 pt. Give each such entry the style of the paragraph before it.
function fixParagraphStyles(st) {
  const msg = st.object.message, table = msg.getMessage(5);
  if (!table) return 0;
  const entries = table.getMessages(1);
  let prev, fixed = 0;
  for (const e of entries) {
    const r = e.getMessage(2);
    if (r) prev = r; else if (prev) { e.setMessage(2, prev.clone()); fixed++; }
  }
  if (fixed) { table.setMessages(1, entries); msg.setMessage(5, table); }
  return fixed;
}

function insertEquation(doc, st, start, end, tex, donor, override) {
  const store = doc.store, comp = store.componentOf(st.id);
  const fmt = st.characterFormattingAt(start);          // the formatting of the opening $
  let drawable, attachment;
  if (donor) {
    drawable = store.createObject(T_IMAGE, comp, { cloneFrom: donor.drawable });
    const sup = drawable.message.getMessage(1);
    sup.setMessage(2, ref(st.id));                      // parent = this text storage
    sup.remove(10); sup.remove(11);                     // the donor's caption and title stay the donor's
    drawable.message.setMessage(1, sup);
    attachment = store.createObject(T_ATTACHMENT, comp, { cloneFrom: donor.attachment });
  } else {
    drawable = buildImageDrawable(store, comp, {
      data: BLANK_PDF, fileName: "equation.pdf", parentId: st.id, wrap: "text", width: 10, height: 10,
      styleId: typeof doc.mediaStyleId === "function" ? doc.mediaStyleId() : undefined,
    }).image;
    attachment = store.createObject(T_ATTACHMENT, comp);
    attachment.message.setVarint(2, 0); attachment.message.setFloat(3, 0);
    attachment.message.setVarint(4, 0); attachment.message.setFloat(5, 0);
  }
  drawable.message.setString(SRC_OLD, tex); drawable.message.setString(SRC, tex);
  writeProps(drawable.message, fmt, override);
  attachment.message.setMessage(1, ref(drawable.identifier));
  st.replaceRange(start, end, "");
  st.insertAttachment(start, attachment.identifier);
  return { size: override?.size ?? fmt.fontSize, font: fmt.fontName };
}

/**
 * Turn every $...$ in slide text into a Keynote equation, sized and coloured like the text
 * around it.
 *   opts.slides  1-based slide numbers (default: every slide)
 *   opts.dryRun  only report what would be converted; change nothing
 *   opts.size / opts.color ([r,g,b], 0..1)  override the surrounding text's size / colour
 * Returns { converted: [{slide, tex, size, font}], skipped: [{slide, tex, why}], slides: [n...] }.
 * Presenter notes and table cells can't hold equations; spans there are reported, not changed.
 */
export function texToEquations(doc, opts = {}) {
  const all = doc.slides();
  const numbers = opts.slides?.length ? [...new Set(opts.slides)].sort((a, b) => a - b) : all.map((_, i) => i + 1);
  const converted = [], skipped = [], touched = new Set();
  let donor = opts.dryRun ? undefined : findDonor(doc);
  for (const n of numbers) {
    const slide = all[n - 1];
    if (!slide) throw new Error(`no slide ${n} (deck has ${all.length})`);
    const notes = slide.notesStorage(), notesId = notes?.id;
    const storages = slide.textStorages();
    if (notes && !storages.some((st) => st.id === notesId)) storages.push(notes);
    for (const st of storages) {
      if (!MATH.test(st.text)) continue;
      const why = st.id === notesId || st.kind === KIND_NOTE ? "presenter notes" : st.kind === KIND_CELL ? "table cell" : undefined;
      if (why || opts.dryRun) {
        for (const m of st.text.matchAll(new RegExp(MATH.source, "g"))) {
          if (why) skipped.push({ slide: n, tex: m[2], why });
          else { const f = st.characterFormattingAt(m.index); converted.push({ slide: n, tex: m[2], size: opts.size ?? f.fontSize, font: f.fontName }); }
        }
        continue;
      }
      if (/\r/.test(st.text)) skipped.push({ slide: n, tex: "(warning)", why: "this text contains a raw carriage return (set through AppleScript with `return`); use linefeed, or its paragraphs will not style correctly" });
      fixParagraphStyles(st);
      let m;
      while ((m = MATH.exec(st.text))) {
        const info = insertEquation(doc, st, m.index, m.index + m[0].length, m[2], donor, opts);
        converted.push({ slide: n, tex: m[2], ...info });
        touched.add(n);
        donor ??= findDonor(doc);
      }
    }
  }
  return { converted, skipped, slides: [...touched] };
}

/** "3,7-9" -> [3,7,8,9] */
export function parseSlides(spec) {
  const out = [];
  for (const part of String(spec || "").split(",").map((s) => s.trim()).filter(Boolean)) {
    const [a, b] = part.split("-").map(Number);
    if (!Number.isInteger(a) || (b !== undefined && !Number.isInteger(b))) throw new Error(`bad slide list: ${spec}`);
    for (let n = a; n <= (b ?? a); n++) out.push(n);
  }
  return out;
}
