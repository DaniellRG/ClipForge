// Multi-selection in the Medios library: pure functions, no store, no DOM.
// A selection is { ids, anchor }; `order` is the list of ids as displayed.
import { toggleId } from './selection.js';

// Click selects one; Ctrl/Cmd toggles it; Shift selects from the anchor to it (Ctrl+Shift adds that range).
export function clickSelect({ ids, anchor }, id, order, { toggle = false, range = false } = {}) {
  const from = order.indexOf(anchor), to = order.indexOf(id);
  if (range && from >= 0 && to >= 0) {
    const span = order.slice(Math.min(from, to), Math.max(from, to) + 1);
    return { ids: mergeHits(ids, span, toggle), anchor };
  }
  if (toggle) return { ids: toggleId(ids, null, id).ids, anchor: id };
  return { ids: [id], anchor: id };
}

// Cards touched by a marquee. box: { x0, y0, x1, y1 } (any corner order), in the same space as the card rects.
export function marqueeCards(box, cards) {
  const left = Math.min(box.x0, box.x1), right = Math.max(box.x0, box.x1), top = Math.min(box.y0, box.y1), bottom = Math.max(box.y0, box.y1);
  return cards.filter(c => c.left < right && c.right > left && c.top < bottom && c.bottom > top).map(c => c.id);
}

export const mergeHits = (base, hits, additive) => additive ? [...base, ...hits.filter(id => !base.includes(id))] : [...hits];

export const selectAll = order => ({ ids: [...order], anchor: order[0] ?? null });

export function pruneSelection({ ids, anchor }, order) {
  const shown = new Set(order);
  return { ids: ids.filter(id => shown.has(id)), anchor: shown.has(anchor) ? anchor : null };
}
