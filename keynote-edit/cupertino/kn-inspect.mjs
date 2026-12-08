// Usage: node kn-inspect.mjs <deck.key> [slideNumbers e.g. 3,7-9]
// Prints, per slide: drawables (id, type, geometry), placeholder text,
// equations (LaTeX source), builds and transition; then the deck's catalogue of effect ids
// (reuse these strings when adding builds/transitions).
import { readFileSync } from "node:fs";
import { KeynoteDocument } from "cupertino-files";
import { playOrder } from "./play-order.mjs";
import { magicMove } from "./magic-move.mjs";
import { equations } from "./equations.mjs";

const [file, sel] = process.argv.slice(2);
if (!file) { console.error("usage: kn-inspect.mjs <deck.key> [slides]"); process.exit(2); }
const doc = KeynoteDocument.load(new Uint8Array(readFileSync(file)));
const want = new Set();
if (sel) for (const part of sel.split(",")) {
  const [a, b] = part.split("-").map(Number);
  for (let n = a; n <= (b || a); n++) want.add(n);
}
const r = (o) => JSON.stringify(o, (k, v) => typeof v === "bigint" ? v.toString() : typeof v === "number" ? Math.round(v * 100) / 100 : v);
const short = (s) => JSON.stringify((s || "").replace(/\n/g, " / ").slice(0, 100));

console.log(doc.compatibilitySummary());
console.log("layouts:", doc.masterSlides().map((m) => m.name).join(" | "));
const buildFx = {}, transFx = {};
doc.slides().forEach((s, i) => {
  const n = i + 1;
  const builds = s.builds().map((b) => b.read());
  builds.forEach((b) => (buildFx[`${b.effect} (${b.animationType})`] = (buildFx[`${b.effect} (${b.animationType})`] || 0) + 1));
  const t = s.transition();
  if (t && t.effect !== "none") transFx[t.effect] = (transFx[t.effect] || 0) + 1;
  if (want.size && !want.has(n)) return;
  let title = "", body = "";
  try { title = s.title || ""; } catch {}
  try { body = s.body || ""; } catch {}
  console.log(`\n=== slide ${n}  title=${short(title)}  transition=${t ? r(t) : "-"}`);
  if (body) console.log(`  body=${short(body)}`);
  for (const p of s.placeholders()) console.log(`  placeholder ${p.role} id=${p.id}`);
  for (const d of s.drawables()) {
    let g = {}; try { g = d.geometry(); } catch {}
    console.log(`  drawable id=${d.id} ${d.typeName} x=${Math.round(g.x)} y=${Math.round(g.y)} w=${Math.round(g.width)} h=${Math.round(g.height)}`);
  }
  for (const e of equations(doc, s)) console.log(`  equation id=${e.drawableId} in text ${e.storageId} at ${e.index}: ${e.size} pt  ${e.tex}`);
  for (const b of builds) console.log(`  build id=${b.id} on=${b.drawableId} ${b.animationType} ${b.effect} ${b.delivery} dur=${b.duration} delay=${b.delay} stages=${b.chunks?.length}`);
  if (t && /magic-move/.test(t.effect)) try { console.log(`  magic move: ${r(magicMove(s))}`); } catch {}
  const po = playOrder(s);
  if (po.length) console.log(`  play order: ${po.map((p) => `${p.step}:build ${p.buildId} (${p.type} on ${p.drawableId})`).join("  ")}`);
});
console.log("\nbuild effects used in this deck:", r(buildFx));
console.log("transition effects used in this deck:", r(transFx));
