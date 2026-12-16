// Drag-to-reorder on the timeline. The mouse decides where a dragged clip goes on its track:
//  - over another clip: before it (left half) or after it (right half);
//  - left of the first clip while overlapping it: at the start;
//  - past the end of the track (same track only): appended at the end, so a part can go first or last;
//  - otherwise, if the clip still overlaps another one, the nearest edge of the clip under its centre.
// The rest of the track shifts to make room. Within its own track the hole the clip left is closed first,
// so parts of a split video swap places and whatever lies after the moved range keeps its time.
// Pure functions: no store, no DOM.
const EPS = 1e-4;
const end = c => c.start + c.dur;

// Where a clip of `dur` placed at `start`, with the mouse at time `at`, would be inserted among `others`
// (clips of the target track, without the dragged one), or null for a plain move to free space.
// `append` allows joining the end of the track when the mouse is past it.
export function insertPoint(others, start, dur, at = start + dur / 2, append = false) {
  if (!others.length) return null;
  const sorted = [...others].sort((a, b) => a.start - b.start);
  const under = sorted.find(o => o.start <= at && at < end(o));
  if (under) return at < under.start + under.dur / 2 ? under.start : end(under);
  const lastEnd = Math.max(...sorted.map(end));
  if (append && at >= lastEnd - EPS) return lastEnd;
  const hits = sorted.filter(o => start < end(o) - EPS && start + dur > o.start + EPS);
  if (!hits.length) return null;
  if (at < sorted[0].start) return sorted[0].start;
  const centre = start + dur / 2;
  const overlap = o => Math.min(end(o), start + dur) - Math.max(o.start, start);
  const y = hits.find(o => o.start <= centre && centre < end(o)) || hits.reduce((a, b) => (overlap(b) > overlap(a) ? b : a));
  return centre < y.start + y.dur / 2 ? y.start : end(y);
}

// Whether a mouse past the end of the track should append: only when the clip came from that same track
// and was not already its last clip (the last clip can still be moved freely to the right).
export function canAppend(clips, id, from) {
  const x = clips.find(c => c.id === id);
  if (!x || from.track !== x.track) return false;
  return clips.some(c => c.track === x.track && c.id !== id && c.start > from.start + EPS);
}

// Applies the reorder in place. `clips` holds the dragged clip already at its drop position and track;
// `from` is where it started ({ start, track }); `at` is the time under the mouse. Returns false,
// changing nothing, when the drop is a plain move to free space.
export function reorderDrop(clips, id, from, at) {
  const x = clips.find(c => c.id === id); if (!x) return false;
  const others = clips.filter(c => c.track === x.track && c.id !== id);
  let point = insertPoint(others, x.start, x.dur, at ?? x.start + x.dur / 2, canAppend(clips, id, from));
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
