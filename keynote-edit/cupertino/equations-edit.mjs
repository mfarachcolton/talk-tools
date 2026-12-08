// Edit module run by kn-equations.sh: converts $...$ in slide text to Keynote equations.
// KN_EQ_SLIDES = "3,7-9" (empty: all slides); KN_EQ_REPORT = file that receives the result as JSON.
import { writeFileSync } from "node:fs";
export default function (doc, h) {
  const res = h.texToEquations({ slides: h.parseSlides(process.env.KN_EQ_SLIDES) });
  for (const e of res.converted) h.log(`  slide ${e.slide}: $${e.tex}$  (${e.size} pt)`);
  for (const e of res.skipped) h.log(`  NOT converted, slide ${e.slide}: ${e.tex}  [${e.why}]`);
  h.log(`equations inserted: ${res.converted.length} on ${res.slides.length} slide(s)`);
  if (process.env.KN_EQ_REPORT) writeFileSync(process.env.KN_EQ_REPORT, JSON.stringify(res));
}
