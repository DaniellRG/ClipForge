// Downloaded font packs in the editor preview: every installed .ttf/.otf becomes a FontFace so text and captions
// render with it. The exporter reads the same files (backend adds fontsdir to the ass filter).
import { api } from './api.js';
import { emit } from './store.js';
import { familyFromFile } from './textstyles.js';

const faces = new Map();            // family -> FontFace
let families = new Set();
let inflight = null;

export const installedFamilies = () => families;

// Re-reads /api/packs, registers new fonts, drops removed ones. Resolves true when the set of families changed.
export function refreshPackFonts() {
  if (typeof document === 'undefined' || !document.fonts) return Promise.resolve(false);
  inflight = (inflight || Promise.resolve()).then(load).catch(() => false);
  return inflight;
}

async function load() {
  let data;
  try { data = await api('/api/packs'); } catch (e) { return false; }
  const wanted = new Map();
  for (const pack of Array.isArray(data) ? data : (data && data.packs) || []) {
    if (pack.kind !== 'fonts' || !pack.installed) continue;
    for (const item of pack.items || []) {
      const fam = familyFromFile(item.name);
      if (!wanted.has(fam)) wanted.set(fam, item.url);
    }
  }
  let changed = false;
  for (const [fam, face] of [...faces]) if (!wanted.has(fam)) { document.fonts.delete(face); faces.delete(fam); changed = true; }
  for (const [fam, url] of wanted) {
    if (faces.has(fam)) continue;
    try {
      const face = new FontFace(fam, `url("${url}")`);
      await face.load();
      document.fonts.add(face);
      faces.set(fam, face);
      changed = true;
    } catch (e) { /* a broken file never blocks the rest */ }
  }
  families = new Set(faces.keys());
  if (changed) emit('fonts', { families: [...families] });
  return changed;
}

// Options for the font <select>: installed pack fonts first (marked), then the system list.
export function fontOptions(system) {
  const pack = [...families].sort((a, b) => a.localeCompare(b));
  return [...pack.map(f => [f, `★ ${f}`]), ...system.filter(f => !families.has(f))];
}

if (typeof window !== 'undefined') {
  window.addEventListener('packs-changed', () => { refreshPackFonts(); });
  refreshPackFonts();
}
