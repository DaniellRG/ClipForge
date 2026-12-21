// Multi-selection on the timeline: pure functions, no store, no DOM.
const EPS = 1e-4;

// Clips touched by a marquee. box: { t0, t1, y0, y1 } (seconds x pixels, any corner order);
// lanes: [{ id, top, height }] in the same pixel space as y. A shared edge is not a touch.
export function marqueeHits(box, clips, lanes) {
  const t0 = Math.min(box.t0, box.t1), t1 = Math.max(box.t0, box.t1), y0 = Math.min(box.y0, box.y1), y1 = Math.max(box.y0, box.y1);
  if (t1 - t0 <= EPS || y1 - y0 <= EPS) return [];
  const hit = new Set(lanes.filter(l => l.top < y1 && l.top + l.height > y0).map(l => l.id));
  return clips.filter(c => hit.has(c.track) && c.start < t1 - EPS && c.start + c.dur > t0 + EPS).map(c => c.id);
}

// Ctrl/Shift+click: adds the clip (it becomes the primary one) or removes it (the last remaining becomes primary).
export function toggleId(ids, primary, id) {
  if (!ids.includes(id)) return { ids: [...ids, id], primary: id };
  const rest = ids.filter(x => x !== id);
  return { ids: rest, primary: primary === id ? (rest[rest.length - 1] ?? null) : primary };
}

// Ctrl+A: every clip on an unlocked track.
export function selectableIds(clips, tracks) {
  const locked = new Set(tracks.filter(t => t.locked).map(t => t.id));
  return clips.filter(c => !locked.has(c.track)).map(c => c.id);
}

// A group move by `dx` seconds may not push the earliest clip below 0.
export function clampGroupDelta(starts, dx) {
  return starts.length ? Math.max(dx, -Math.min(...starts)) : dx;
}
