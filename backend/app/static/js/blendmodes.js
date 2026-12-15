// Pure blend-mode tables shared by the inspector and the preview. No DOM, no store.
// The export maps the same ids to FFmpeg's `blend=all_mode=<id>` filter (see timeline_render.BLEND_MODES).
export const BLEND_MODES = ['normal', 'screen', 'multiply', 'overlay', 'lighten', 'darken', 'difference', 'addition'];
export const BLEND_LABELS = { normal: 'Normal', screen: 'Pantalla', multiply: 'Multiplicar', overlay: 'Superponer', lighten: 'Aclarar', darken: 'Oscurecer', difference: 'Diferencia', addition: 'Suma' };
export const BLEND_DEFAULT = 'normal';
const CSS = { normal: 'normal', screen: 'screen', multiply: 'multiply', overlay: 'overlay', lighten: 'lighten', darken: 'darken', difference: 'difference', addition: 'plus-lighter' };
const valid = v => typeof v === 'string' && BLEND_MODES.includes(v) ? v : BLEND_DEFAULT;
// The clip's mode; anything unknown counts as normal.
export const blendOf = c => valid(c && c.blend);
// CSS mix-blend-mode for a mode id.
export const cssBlend = mode => CSS[valid(mode)];
// FFmpeg blend all_mode name, or null when the clip keeps the plain overlay path.
export const ffmpegBlend = mode => { const m = valid(mode); return m === BLEND_DEFAULT ? null : m; };
