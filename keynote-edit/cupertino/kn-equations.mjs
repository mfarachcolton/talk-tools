// Usage: node kn-equations.mjs <deck.key> [slides e.g. 3,7-9]
// Read-only. Prints the equations already in the deck and the $...$ spans that
// kn-equations.sh would convert. Reads the saved file, so save the deck first.
import { readFileSync } from "node:fs";
import { KeynoteDocument } from "cupertino-files";
import { equations, texToEquations, parseSlides } from "./equations.mjs";

const [file, sel] = process.argv.slice(2);
if (!file) { console.error("usage: kn-equations.mjs <deck.key> [slides]"); process.exit(2); }
const doc = KeynoteDocument.load(new Uint8Array(readFileSync(file)));
const want = parseSlides(sel);
let have = 0;
doc.slides().forEach((s, i) => {
  if (want.length && !want.includes(i + 1)) return;
  for (const e of equations(doc, s)) { have++; console.log(`slide ${i + 1}: equation ${e.drawableId}  ${e.size} pt  ${e.tex}`); }
});
const res = texToEquations(doc, { slides: want, dryRun: true });
for (const e of res.converted) console.log(`slide ${e.slide}: WOULD CONVERT  ${e.size} pt  $${e.tex}$`);
for (const e of res.skipped) console.log(`slide ${e.slide}: CANNOT CONVERT (${e.why})  $${e.tex}$`);
console.log(`${have} equation(s); ${res.converted.length} $...$ span(s) to convert; ${res.skipped.length} that can't be`);
