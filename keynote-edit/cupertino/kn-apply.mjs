// Usage: node kn-apply.mjs <deck.key> <edit.mjs>
// <edit.mjs> must `export default function (doc, h) { ... }` where doc is a
// cupertino-files KeynoteDocument and h = { slide(n) (1-based), playOrder(n), setPlayOrder(n, ids), magicMove(n), setMagicMove(n, opts),
// equations(n), texToEquations(opts), setEquation(drawableId, tex), image(drawableId), setBuildStart(build, opts), parseSlides(spec), log, hexColor, colorFill }.
// (Edit modules can't import cupertino-files themselves: they live elsewhere.)
// Edits the file in place, atomically (temp file + rename). Does not touch
// Keynote; kn-roundtrip.sh handles closing/reopening the deck.
import { readFileSync, writeFileSync, renameSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
import { KeynoteDocument, hexColor, colorFill, imagesOf } from "cupertino-files";
import { playOrder, setPlayOrder } from "./play-order.mjs";
import { magicMove, setMagicMove } from "./magic-move.mjs";
import { equations, texToEquations, setEquation, parseSlides } from "./equations.mjs";
import { BuildFields, BuildChunkFields, BuildAttributesFields, AnimationAttributesFields } from "./node_modules/cupertino-files/dist/keynote/builds.js";

const [file, editPath] = process.argv.slice(2);
if (!file || !editPath) { console.error("usage: kn-apply.mjs <deck.key> <edit.mjs>"); process.exit(2); }
const doc = KeynoteDocument.load(new Uint8Array(readFileSync(file)));
if (!doc.compatibility().canRoundTrip) { console.error("refusing: library cannot round-trip this deck:", doc.compatibilitySummary()); process.exit(3); }
const slides = doc.slides();
const h = {
  hexColor, colorFill,
  slide: (n) => { const s = slides[n - 1]; if (!s) throw new Error(`no slide ${n} (deck has ${slides.length})`); return s; },
  playOrder: (n) => playOrder(h.slide(n)),                 // [{step, chunkId, buildId, drawableId, effect, type}]
  setPlayOrder: (n, ids) => setPlayOrder(h.slide(n), ids), // build ids (all their stages) or stage ids, in play order
  magicMove: (n) => magicMove(h.slide(n)),                // {effect, duration, textMatch, fadeUnmatched, timingCurve}
  setMagicMove: (n, o) => setMagicMove(h.slide(n), o),     // o: {textMatch, fadeUnmatched, timingCurve}
  equations: (n) => equations(doc, h.slide(n)),            // [{storageId, index, drawableId, tex, size, font, color}]
  texToEquations: (o) => texToEquations(doc, o),           // $...$ in slide text -> Keynote equations; o: {slides, dryRun, size, color}
  setEquation: (id, tex) => setEquation(doc, id, tex),     // new LaTeX for an existing equation
  // An image by drawable id (ids from kn-inspect), with crop(), setCrop({x, y, width, height}) in the image's own points, setVisibleFrame(rect).
  image: (id) => { const im = imagesOf(doc.store).find((x) => x.id === BigInt(id)); if (!im) throw new Error(`${id} is not an image`); return im; },
  // When a build starts. build: what s.addBuild() returned or an item of s.builds(). {automatic: true} = without a click
  // (after the previous build, or after the transition if it is the slide's first); delay = seconds to wait before it starts.
  setBuildStart: (build, { automatic, delay } = {}) => {
    for (const c of build.chunks()) {
      const m = doc.store.object(c.id).message;
      if (automatic !== undefined) m.setBool(BuildChunkFields.AUTOMATIC, automatic);
      if (delay !== undefined) m.setDouble(BuildChunkFields.DELAY, delay);
    }
    const msg = build.object.message, attrs = msg.getMessage(BuildFields.ATTRIBUTES), anim = attrs?.getMessage(BuildAttributesFields.ANIMATION_ATTRIBUTES);
    if (anim) {
      if (automatic !== undefined) anim.setBool(AnimationAttributesFields.IS_AUTOMATIC, automatic);
      if (delay !== undefined) anim.setDouble(AnimationAttributesFields.DELAY, delay);
      attrs.setMessage(BuildAttributesFields.ANIMATION_ATTRIBUTES, anim); msg.setMessage(BuildFields.ATTRIBUTES, attrs);
    }
  },
  parseSlides,
  log: (...a) => console.log(...a.map((x) => typeof x === "object" ? JSON.stringify(x, (k, v) => typeof v === "bigint" ? v.toString() : v) : x)),
};
const mod = await import(pathToFileURL(resolve(editPath)).href);
await mod.default(doc, h);
const problems = doc.audit();
if (problems.length) { console.error("refusing to save; audit found:", JSON.stringify(problems)); process.exit(4); }
const tmp = file.replace(/\.key$/, "") + `.cupertino-tmp-${process.pid}.key`;
writeFileSync(tmp, doc.save());
renameSync(tmp, file);
console.log("saved", file);
