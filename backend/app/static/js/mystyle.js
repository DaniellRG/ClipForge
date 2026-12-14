// "Mi estilo": capture the look of a project, apply it to another, and read/write style files.
// Pure: no DOM or store access.

const LOOK = ['font', 'color', 'stroke', 'strokeW', 'bg', 'bgOpacity', 'bold', 'italic', 'upper', 'anim', 'shadow'];
const copy = o => JSON.parse(JSON.stringify(o));

// Format, caption style, the look of a text clip (selected one, else the first, else the saved
// default) and the silence settings. Keys with nothing to save are left out.
export function captureStyle(project, selId, settings = {}) {
  const texts = project.clips.filter(c => c.type === 'text' && c.text);
  const src = texts.find(c => c.id === selId) || texts[0];
  const data = { aspect: project.aspect, captionStyle: copy(project.captionStyle || {}) };
  if (src) { const { content, ...look } = src.text; data.text = copy(look); }
  else if (settings.textStyle) data.text = copy(settings.textStyle);
  if (settings.silence) data.silence = copy(settings.silence);
  return data;
}

// Mutates `project`; returns how many text clips were restyled. Content and text size are kept.
export function applyStyle(project, data) {
  if (data.aspect) project.aspect = data.aspect;
  if (data.captionStyle) {
    const size = data.captionStyle.size ?? (project.captionStyle || {}).size;
    project.captionStyle = { ...copy(data.captionStyle), ...(size != null ? { size } : {}) };
  }
  let n = 0;
  if (data.text) for (const c of project.clips) {
    if (c.type !== 'text' || !c.text) continue;
    for (const k of LOOK) if (k in data.text) c.text[k] = data.text[k];
    n++;
  }
  return n;
}

export const styleFile = (name, data) => JSON.stringify({ clipforge_style: 1, name, data }, null, 2);

export function parseStyleFile(text) {
  const bad = () => { throw new Error('Ese archivo no es un estilo de ClipForge válido.'); };
  if (typeof text !== 'string' || text.length > 64_000) bad();
  let f;
  try { f = JSON.parse(text); } catch (e) { bad(); }
  if (!f || typeof f !== 'object' || Array.isArray(f) || f.clipforge_style !== 1) bad();
  if (typeof f.name !== 'string' || !f.name.trim() || !f.data || typeof f.data !== 'object' || Array.isArray(f.data)) bad();
  return { name: f.name.trim(), data: f.data };
}
