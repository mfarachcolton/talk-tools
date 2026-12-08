// Magic Move options (the inspector pop-ups computer use can't reach from the background).
//
// They live in KN.TransitionAttributesArchive, the parent of the slide's AnimationAttributes:
//   13 fade unmatched objects (bool)   15 timing curve (1 linear, 2 ease in, 3 ease out, 4 ease in+out)
//   16 text matching (1 objects, 2 words, 3 characters)
// Read from a Keynote-authored deck (defaults 1 / 4 / 1). Tested Nov 2026 (and on Keynote 16's 27.0.1 files, 2026-11-26):
// setting 16 = 3 gave a visible character morph in an exported movie.
// The transition belongs to the slide being LEFT (slide n animates n -> n+1).

const F = { fadeUnmatched: 13, timingCurve: 15, textMatch: 16 };
const TEXT = { objects: 1, words: 2, characters: 3 };
const CURVE = { linear: 1, easeIn: 2, easeOut: 3, easeInOut: 4 };
const name = (map, v) => Object.keys(map).find((k) => map[k] === v) ?? v;

function attrs(slide) {
  const a = slide.animationAttributes()?.parent;
  if (!a) throw new Error(`slide ${slide.index} has no transition; set Magic Move with AppleScript first`);
  return a;
}

export function magicMove(slide) {
  const a = attrs(slide);
  const t = slide.transition();
  return {
    effect: t.effect, duration: t.duration,
    textMatch: name(TEXT, a.getUint(F.textMatch)),
    fadeUnmatched: a.getUint(F.fadeUnmatched) !== 0,
    timingCurve: name(CURVE, a.getUint(F.timingCurve)),
  };
}

/** opts: { textMatch: "objects"|"words"|"characters", fadeUnmatched: bool, timingCurve: "linear"|"easeIn"|"easeOut"|"easeInOut" } */
export function setMagicMove(slide, opts) {
  const a = attrs(slide);
  if (opts.textMatch !== undefined) {
    if (!(opts.textMatch in TEXT)) throw new Error(`textMatch must be one of ${Object.keys(TEXT)}`);
    a.setVarint(F.textMatch, TEXT[opts.textMatch]);
  }
  if (opts.timingCurve !== undefined) {
    if (!(opts.timingCurve in CURVE)) throw new Error(`timingCurve must be one of ${Object.keys(CURVE)}`);
    a.setVarint(F.timingCurve, CURVE[opts.timingCurve]);
  }
  if (opts.fadeUnmatched !== undefined) a.setVarint(F.fadeUnmatched, opts.fadeUnmatched ? 1 : 0);
  for (let p = a; p; p = p.parent) if ("dirty" in p) p.dirty = true;
  slide.object.dirty = true;
  return magicMove(slide);
}
