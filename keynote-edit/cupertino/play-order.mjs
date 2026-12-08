// Play order of a slide's builds, read and rewritten directly.
//
// cupertino-files has no build-order API. Keynote plays builds in the order of
// KN.SlideArchive.buildChunks (field 43, `repeated TSP.Reference`): one entry per
// build stage, each a reference to a KN.BuildChunkArchive. Each chunk belongs to
// one build (BuildModel.chunks()). Reordering = permuting field 43's entries.
// Tested Nov 2026, and on Keynote 16's 27.0.1 files on 2026-11-26: Keynote honoured the new order (checked by
// exporting PDF with all stages). Undocumented format detail; verify after use.

const FIELD = 43;

function decodeRef(v) {
  // a reference added in this session (slide.addBuild) is a message, not yet bytes: its field 1 is the identifier
  if (v && typeof v === "object" && !(v instanceof Uint8Array) && !Array.isArray(v) && typeof v.getVarint === "function") {
    const id = v.getVarint(1); return id === undefined ? undefined : BigInt(id);
  }
  // TSP.Reference bytes: 0x08 <varint identifier>
  const b = v instanceof Uint8Array ? v : Uint8Array.from(v);
  if (b[0] !== 0x08) return undefined;
  let n = 0n, shift = 0n;
  for (let i = 1; i < b.length; i++) {
    n |= BigInt(b[i] & 0x7f) << shift;
    if (!(b[i] & 0x80)) break;
    shift += 7n;
  }
  return n;
}

function entries(slide) {
  const msg = slide.object.message;
  return msg.fields
    .map((f, i) => ({ f, i }))
    .filter(({ f }) => f.no === FIELD)
    .map(({ f, i }) => ({ index: i, value: f.value, chunkId: decodeRef(f.value) }));
}

/** Stages in play order: [{step, chunkId, buildId, drawableId, effect, type}] (step is 1-based). */
export function playOrder(slide) {
  const byChunk = new Map();
  for (const b of slide.builds()) {
    const info = b.read();
    for (const c of b.chunks()) byChunk.set(c.id, { buildId: b.id, drawableId: info.drawableId, effect: info.effect, type: info.animationType });
  }
  return entries(slide).map((e, k) => ({ step: k + 1, chunkId: e.chunkId, ...(byChunk.get(e.chunkId) || {}) }));
}

/**
 * Rewrite the play order. `order` lists build ids (bigint or string) or chunk ids;
 * a build id stands for all of its stages, kept in their current relative order.
 * Every stage must appear exactly once.
 */
export function setPlayOrder(slide, order) {
  const cur = entries(slide);
  const stages = playOrder(slide);
  const wanted = [];
  for (const raw of order) {
    const id = BigInt(raw);
    const hits = stages.filter((s) => s.buildId === id || s.chunkId === id);
    if (!hits.length) throw new Error(`setPlayOrder: ${id} is neither a build nor a stage on this slide`);
    for (const h of hits) wanted.push(h.chunkId);
  }
  const seen = new Set(wanted.map(String));
  if (seen.size !== wanted.length || wanted.length !== cur.length)
    throw new Error(`setPlayOrder: must list every stage once (slide has ${cur.length}, got ${wanted.length}, ${seen.size} distinct)`);
  const valueOf = new Map(cur.map((e) => [String(e.chunkId), e.value]));
  const msg = slide.object.message;
  cur.forEach((e, k) => { msg.fields[e.index] = { ...msg.fields[e.index], value: valueOf.get(String(wanted[k])) }; });
  for (let p = msg; p; p = p.parent) if ("dirty" in p) p.dirty = true;
  slide.object.dirty = true;
  return playOrder(slide);
}
