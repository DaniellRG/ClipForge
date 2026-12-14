// Local recovery drafts, one per tab and project: cfs.project-recovery.<pid>.<tab>
// A tab only removes its own draft after a save, so another tab's unsaved work survives.
const PREFIX = 'cfs.project-recovery.';

export const draftKey = (pid, tab) => `${PREFIX}${pid}.${tab}`;

function parse(raw) {
  try { const d = JSON.parse(raw); return d && d.data ? d : null; } catch (e) { return null; }
}

// Keys of this project's drafts, including the pre-tab shared key "cfs.project-recovery.<pid>".
function keysOf(st, pid) {
  const own = `${PREFIX}${pid}`, out = [];
  for (let i = 0; i < st.length; i++) {
    const k = st.key(i);
    if (k === own || (k && k.startsWith(own + '.'))) out.push(k);
  }
  return out;
}

export function writeDraft(st, pid, tab, data, savedAt = Date.now()) {
  st.setItem(draftKey(pid, tab), JSON.stringify({ savedAt, data }));
  return savedAt;
}

export const readOwnDraft = (st, pid, tab) => parse(st.getItem(draftKey(pid, tab)));

export function newestDraft(st, pid) {
  let best = null;
  for (const k of keysOf(st, pid)) {
    const d = parse(st.getItem(k));
    if (d && (!best || (d.savedAt || 0) > (best.savedAt || 0))) best = d;
  }
  return best;
}

// Removes every draft of the project, or only the given tab's one.
export function removeDrafts(st, pid, { only } = {}) {
  for (const k of only === undefined ? keysOf(st, pid) : [draftKey(pid, only)]) st.removeItem(k);
}

// Drops drafts older than maxAge (and unreadable ones) for every project.
export function pruneDrafts(st, now = Date.now(), maxAge = 30 * 86400000) {
  const stale = [];
  for (let i = 0; i < st.length; i++) {
    const k = st.key(i);
    if (!k || !k.startsWith(PREFIX)) continue;
    const d = parse(st.getItem(k));
    if (!d || (d.savedAt !== undefined && now - d.savedAt > maxAge)) stale.push(k);
  }
  stale.forEach(k => st.removeItem(k));
}

// Same project content regardless of object key order (the server stores JSON with sorted keys,
// the editor builds new clips in its own order, so comparing JSON text gives false differences).
const canonical = v => Array.isArray(v) ? v.map(canonical)
  : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).sort().map(k => [k, canonical(v[k])])) : v;
export const sameProjectData = (a, b) => JSON.stringify(canonical(a)) === JSON.stringify(canonical(b));
