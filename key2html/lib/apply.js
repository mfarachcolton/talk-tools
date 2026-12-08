// html2key: carry out a list of changes in the open deck (Keynote's own interface, one undo step per script).
// globalThis.__ops is set before this runs. Ids are Keynote object UUIDs, or "new:N" for something made earlier in the run
// (globalThis.__made maps those, and the ids of objects on duplicated slides).
const made = globalThis.__made ??= {};
const all = await slides.getSlides();
const ROOT = all[0].id.rootUUID;
const ID = (u) => ({ rootUUID: ROOT, objectUUID: made[u] || u });
const slideOf = async (u) => { const s = (await slides.getSlides()).find((x) => x.id.objectUUID === (made[u] || u)); if (!s) throw new Error('no slide ' + u); return s; };
const live = async (u) => (await objectProperties.getObjectProperties([ID(u)]))[0];
const geo = (o) => (o[o.canvasObjectType] || {}).geometry || {};
const col = (hex, a = 1) => { const v = parseInt(hex.slice(1), 16); return { kind: 'rgba', rgba: { red: ((v >> 16) & 255) / 255, green: ((v >> 8) & 255) / 255, blue: (v & 255) / 255, alpha: a, colorSpace: 'srgb', headroom: 1 } }; };
const kfill = (f) => f.kind !== 'gradient' ? f : { ...f, gradient: { ...f.gradient, stops: f.gradient.stops.map((s) => ({ ...s, color: col(s.color[0], s.color[1]) })) } };
const fixProps = (p) => { const q = { ...p }; if (q.color) { q.characterFill = { kind: 'color', color: q.color }; delete q.color; } return q; };
async function storageOf(u, slideU) {
  const o = await live(u), b = o[o.canvasObjectType] || {};
  if (b.text?.storageId) return b.text.storageId;
  const s = await slideOf(slideU), p = s.placeholders.find((x) => x.objectModelIdentifier.objectUUID === (made[u] || u));
  if (p?.textStorageIdentifier) return p.textStorageIdentifier;
  throw new Error('object has no text');
}
const textOf = async (st) => (await text.getText(st))[0].segment.text;
async function styleRuns(st, runs) { for (const r of runs) if (r.len > 0) await text.setTextFormatting(st, { location: r.loc, length: r.len }, fixProps(r.props)); }
async function newText(cid, op) {
  const [tb] = await insertTextBox.insertTextBoxes(1, cid), st = tb.text.storageId;
  const cur = await textOf(st);
  await text.setText(st, [{ range: { location: 0, length: cur.length }, expectedText: cur, replacement: op.text }]);
  if (op.align) await text.setTextFormatting(st, { location: 0, length: op.text.length }, { alignment: op.align });
  await styleRuns(st, op.runs);
  if (op.w) await objectSize.setObjectWidth([tb.id], op.w);
  await objectPosition.setObjectPosition([tb.id], op.x, op.y);
  if (op.angle) await objectRotation.setObjectRotation([tb.id], op.angle);
  if (op.opacity != null && op.opacity < 1) await objectOpacity.setObjectOpacity([tb.id], op.opacity);
  return tb.id.objectUUID;
}
const results = [];
for (const [i, op] of globalThis.__ops.entries()) {
  try {
    let ret = null;
    switch (op.op) {
      case 'move': { const g = geo(await live(op.id)); await objectPosition.setObjectPosition([ID(op.id)], g.position.x + op.dx, g.position.y + op.dy); break; }
      case 'size': { const g = geo(await live(op.id));
        if (op.dh == null) await objectSize.setObjectWidth([ID(op.id)], g.size.width + op.dw);
        else await objectSize.setObjectSize([ID(op.id)], g.size.width + op.dw, g.size.height + op.dh); break; }
      case 'rotate': await objectRotation.setObjectRotation([ID(op.id)], op.angle); break;
      case 'opacity': await objectOpacity.setObjectOpacity([ID(op.id)], op.v); break;
      case 'del': await objectDeletion.deleteObjects([ID(op.id)]); break;
      case 'fill': await objectFill.setShapeFill([ID(op.id)], op.fill ? kfill(op.fill) : op.hex ? { kind: 'color', color: col(op.hex, op.alpha ?? 1) } : null); break;
      case 'stroke': await objectStroke.setObjectStroke([ID(op.id)], op.hex ? { kind: 'line', line: { width: op.width, pattern: op.pattern || 'solid', color: col(op.hex) } } : { kind: 'empty' }); break;
      case 'text': {
        const st = await storageOf(op.id, op.slide), cur = await textOf(st);
        if (cur !== op.expect) throw new Error('its text in Keynote is no longer what was converted: left as it is');
        if (op.edits.length) await text.setText(st, op.edits.map((e) => ({ range: { location: e.loc, length: e.len }, expectedText: e.exp, replacement: e.rep })));
        await styleRuns(st, op.runs); break;
      }
      case 'settext': {                                       // the whole text of a title or body (of a new slide)
        let st;
        try { st = await storageOf(op.id, op.slide); }
        catch (e) {                                           // the layout has no such placeholder: a text box where it was
          ret = await newText(await slides.getSlideContainerId((await slideOf(op.slide)).id), { ...op, runs: op.fullRuns, x: op.x - 4, y: op.y - 4 }); break;
        }
        const cur = await textOf(st);
        await text.setText(st, [{ range: { location: 0, length: cur.length }, expectedText: cur, replacement: op.text }]);
        await styleRuns(st, op.runs); break;
      }
      case 'newtext': ret = await newText(await slides.getSlideContainerId((await slideOf(op.slide)).id), op); made[op.tag] = ret; break;
      case 'newshape': {
        const [sh] = await insertShape.insertShapes([op.shape || 'square'], await slides.getSlideContainerId((await slideOf(op.slide)).id));
        await objectSize.setObjectSize([sh.id], op.w, op.h); await objectPosition.setObjectPosition([sh.id], op.x, op.y);
        await objectFill.setShapeFill([sh.id], op.fill ? { kind: 'color', color: col(op.fill, op.fillAlpha ?? 1) } : null);     // null: no fill
        await objectStroke.setObjectStroke([sh.id], op.stroke ? { kind: 'line', line: { width: op.strokeWidth || 1, pattern: 'solid', color: col(op.stroke) } } : { kind: 'empty' });
        if (op.angle) await objectRotation.setObjectRotation([sh.id], op.angle);
        if (op.text) { const st = sh.text.storageId, c0 = await textOf(st);
          await text.setText(st, [{ range: { location: 0, length: c0.length }, expectedText: c0, replacement: op.text }]); await styleRuns(st, op.runs); }
        ret = made[op.tag] = sh.id.objectUUID; break;
      }
      case 'newline': {
        const [ln] = await insertLineSegment.insertLineSegments([{ startX: op.x1, startY: op.y1, endX: op.x2, endY: op.y2 }], await slides.getSlideContainerId((await slideOf(op.slide)).id));
        await objectStroke.setObjectStroke([ln.id], { kind: 'line', line: { width: op.width || 1, pattern: op.pattern || 'solid', color: col(op.hex || '#000000') } });
        if (op.head || op.tail) await lineEnds.setLineEnds([ln.id], op.head || 'none', op.tail || 'none');
        ret = made[op.tag] = ln.id.objectUUID; break;
      }
      case 'notes': { const s = await slideOf(op.slide), st = s.presenterNotesTextStorageIdentifier, cur = await textOf(st);
        await text.setText(st, [{ range: { location: 0, length: cur.length }, expectedText: cur, replacement: op.text }]); break; }
      case 'bg': await slides.setSlideBackgroundFill((await slideOf(op.slide)).id, op.fill ? kfill(op.fill) : op.layout ? null : { kind: 'color', color: col(op.hex, op.alpha ?? 1) }); break;
      case 'layout': await slides.setSlideLayout((await slideOf(op.slide)).id, op.layout); break;
      case 'delslide': await slides.deleteSlides([(await slideOf(op.slide)).id]); break;
      case 'addslide': { const s = await slides.addSlide(op.layout || undefined, op.after ? (await slideOf(op.after)).id : undefined);
        made[op.tag] = s.id.objectUUID; ret = s.id.objectUUID;
        const s2 = await slideOf(op.tag);                     // its title and body: so the slide's own title can be filled in
        for (const p of s2.placeholders) made[op.tag + ':' + p.type] ??= p.objectModelIdentifier.objectUUID;
        break; }
      case 'dupslide': {
        const src = await slideOf(op.slide), s = await slides.duplicateSlide(src.id, op.after ? (await slideOf(op.after)).id : src.id);
        made[op.tag] = s.id.objectUUID; ret = s.id.objectUUID;
        // pair every object of the copy with its original, members of groups too
        const pair = async (a, b) => {
          for (let j = 0; j < Math.min(a.length, b.length); j++) {
            made[op.tag + ':' + a[j].id.objectUUID] = b[j].id.objectUUID;
            const ka = (a[j][a[j].canvasObjectType] || {}).children?.objects, kb = (b[j][b[j].canvasObjectType] || {}).children?.objects;
            if (ka?.length && kb?.length) {
              const ra = [], rb = [];
              for (let q = 0; q < ka.length; q += 16) ra.push(...await objectProperties.getObjectProperties(ka.slice(q, q + 16).map((c) => c.id)));
              for (let q = 0; q < kb.length; q += 16) rb.push(...await objectProperties.getObjectProperties(kb.slice(q, q + 16).map((c) => c.id)));
              await pair(ra, rb);
            }
          }
        };
        await pair(await slides.getSlideObjects(src.id), await slides.getSlideObjects(s.id));
        const s2 = await slideOf(op.tag);
        for (const p of s2.placeholders) made[op.tag + ':' + p.type] ??= p.objectModelIdentifier.objectUUID;
        break;
      }
      case 'splitparas': {                                    // one text per paragraph that builds, each where its paragraph was
        const src = ID(op.id), st = await storageOf(op.id, op.slide), full = await textOf(st);
        const P = []; let a = 0;
        for (const p of full.split(new RegExp('[' + String.fromCharCode(10, 0x2029) + ']'))) { if (p.trim()) P.push([a, p.length]); a += p.length + 1; }
        if (P.length !== op.tags.length) throw new Error('the text has ' + P.length + ' paragraphs in Keynote, the talk ' + op.tags.length);
        const first = (lay, loc) => (lay.lines.find((l) => l.range.location <= loc && loc < l.range.location + Math.max(1, l.range.length)) || {}).glyphRect;
        const L0 = await textLayout.getTextboxLayout(src), off = [];
        for (const [q, [loc, len]] of P.entries()) {
          const g0 = first(L0, loc); if (!g0) throw new Error('paragraph ' + (q + 1) + ' is not laid out in Keynote');
          const [cp] = await objectDuplication.duplicateObjects([src]), cst = cp[cp.canvasObjectType].text.storageId, cur = await textOf(cst);
          const edits = [];                                   // keep only this paragraph (later text first, so the earlier range stays put)
          if (loc + len < cur.length) edits.push({ range: { location: loc + len, length: cur.length - loc - len }, expectedText: cur.slice(loc + len), replacement: '' });
          if (loc > 0) edits.push({ range: { location: 0, length: loc }, expectedText: cur.slice(0, loc), replacement: '' });
          for (const e of edits) await text.setText(cst, [e]);
          for (const b of ['in', 'out']) try { await animations.setObjectBuild(cp.id, b, 'none'); } catch (e) {}
          const g1 = first(await textLayout.getTextboxLayout(cp.id), 0);
          const pos = (await live(cp.id.objectUUID)), gg = geo(pos).position;
          await objectPosition.setObjectPosition([cp.id], gg.x + g0.x - g1.x, gg.y + g0.y - g1.y);
          if (Math.abs(g1.height - g0.height) > 0.02 * g0.height) off.push(q + 1);
          made[op.tags[q]] = cp.id.objectUUID;
        }
        try { await objectDeletion.deleteObjects([src]); } catch (e) { await text.setText(st, [{ range: { location: 0, length: full.length }, expectedText: full, replacement: '' }]); }
        ret = off.length ? 'paragraphs ' + off.join(', ') + ' came out at another size' : null;
        break;
      }
      case 'order': {                                         // put these slides in this order (each right after the one before it)
        for (let j = 1; j < op.slides.length; j++) await slides.moveSlides([(await slideOf(op.slides[j])).id], (await slideOf(op.slides[j - 1])).id);
        break;
      }
      case 'build': {
        if (op.remove) { await animations.setObjectBuild(ID(op.id), op.type, 'none'); break; }
        const list = await animations.getObjectBuildsList(ID(op.id), op.type);
        const e = list.find((b) => b.effectIdentifier === op.effect) || list.find((b) => b.displayName.toLowerCase() === (op.name || '').toLowerCase());
        if (!e) throw new Error('no ' + op.type + ' build ' + (op.name || op.effect));
        await animations.setObjectBuild(ID(op.id), op.type, e.effectIdentifier);
        if (op.duration != null) await animations.setObjectBuildAttributes(ID(op.id), op.type, op.duration);
        break;
      }
      case 'transition': {
        const s = await slideOf(op.slide);
        if (!op.effect) { await animations.setSlideTransition(s.id, 'none'); break; }
        const list = await animations.getSlideTransitionsList(), e = list.find((t) => t.effectIdentifier.includes(op.effect) || t.displayName.toLowerCase() === op.effect);
        if (!e) throw new Error('no transition ' + op.effect);
        await animations.setSlideTransition(s.id, e.effectIdentifier);
        await animations.setSlideTransitionAttributes(s.id, op.duration, op.delay ?? 0, !!op.automatic);
        break;
      }
      default: throw new Error('unknown change ' + op.op);
    }
    results.push({ i, ok: true, ret });
  } catch (e) { results.push({ i, ok: false, err: String(e.message || e).slice(0, 300) }); }
}
return results;
