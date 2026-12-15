// Which library media belong to a project. Pure: no DOM, no store.
// A project owns the ids in its optional `media` list (media imported while it was open, or brought in from other
// projects) plus every asset its clips use, so projects saved before the list existed keep showing their media.
const valid = id => id != null && id !== '';

export function projectAssetIds(p) {
  const ids = new Set();
  if (!p) return ids;
  for (const id of Array.isArray(p.media) ? p.media : []) if (valid(id)) ids.add(id);
  for (const c of Array.isArray(p.clips) ? p.clips : []) if (c && valid(c.asset)) ids.add(c.asset);
  return ids;
}

// Adds ids to p.media (created on demand, no duplicates); true when something was added.
export function addMedia(p, ids) {
  const media = Array.isArray(p.media) ? p.media : [];
  let changed = false;
  for (const id of ids) if (valid(id) && !media.includes(id)) { media.push(id); changed = true; }
  if (changed || Array.isArray(p.media)) p.media = media;
  return changed;
}

// Undo/redo restore an older copy of the project; media that joined it since then stays.
export function keepMedia(current, restored) {
  if (current && Array.isArray(current.media) && current.media.length) addMedia(restored, current.media);
  return restored;
}

// Asset ids present now but not at the previous load; none on the first load (known === null).
export const newAssetIds = (known, assets) => (known ? assets.filter(a => !known.has(a.id)).map(a => a.id) : []);
