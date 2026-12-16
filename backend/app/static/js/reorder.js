// Drag-to-reorder on the timeline: a clip dropped over other clips of a track is inserted at the nearest
// clip edge (before or after the clip under its centre) and the rest of that track shifts to make room.
// When it moves within its own track, the hole it leaves is closed first, so parts of a split video swap
// places and everything after the moved range keeps its time. Pure functions: no store, no DOM.
const EPS = 1e-4;
const end = c => c.start + c.dur;

// Where a clip of `dur` placed at `start` would be inserted among `others` (clips of the target track,
// without the dragged one), or null when it does not overlap any of them (a plain move to free space).
export function insertPoint(others, start, dur) {
  const hits = others.filter(o => start < end(o) - EPS && start + dur > o.start + EPS);
  if (!hits.length) return null;
  const centre = start + dur / 2;
  const overlap = o => Math.min(end(o), start + dur) - Math.max(o.start, start);
  const y = hits.find(o => o.start <= centre && centre < end(o)) || hits.reduce((a, b) => (overlap(b) > overlap(a) ? b : a));
  return centre < y.start + y.dur / 2 ? y.start : end(y);
}

// Applies the reorder in place. `clips` holds the dragged clip already at its drop position and track;
// `from` is where it started ({ start, track }). Returns false, changing nothing, when the drop is not
// over another clip.
export function reorderDrop(clips, id, from) {
  const x = clips.find(c => c.id === id); if (!x) return false;
  const others = clips.filter(c => c.track === x.track && c.id !== id);
  let point = insertPoint(others, x.start, x.dur);
  if (point == null) return false;
  if (from.track === x.track) {               // close the hole the clip left behind
    const hole = from.start + x.dur;
    for (const o of others) if (o.start >= hole - EPS) o.start -= x.dur;
    if (point >= hole - EPS) point -= x.dur;
  }
  for (const o of others) if (o.start >= point - EPS) o.start += x.dur;
  x.start = Math.max(0, point);
  return true;
}
