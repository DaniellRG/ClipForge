// Text style catalogue for the Texto panel (pure data + helpers, no DOM). Presets that want a downloadable
// display font name it in style.font and a system `fallback`; resolveStyle picks whichever is installed.
import { normalizeText } from './effects.js';

export const textBase = (o) => ({ content: 'Tu texto', font: 'Arial', size: .05, color: '#ffffff', stroke: '#000000', strokeW: .06, bg: '#000000', bgOpacity: 0, bold: true, italic: false, upper: false, anim: 'none', shadow: 0, ...o });

export const TEXT_CATEGORIES = [['basic', 'Básico'], ['titles', 'Títulos'], ['glow', 'Neón y brillo'], ['outline', 'Contorno'], ['box', 'Caja y resaltado'],
  ['hand', 'Manuscrito'], ['retro', 'Retro'], ['social', 'Redes sociales']];

// S(id, label, category, y, overrides, fallbackFont?)
const S = (id, label, cat, y, o, fallback) => ({ id, label, cat, y, style: textBase(o), ...(fallback ? { fallback } : {}) });
export const TEXT_STYLES = [
  // The original twelve (ids/values/order are part of saved projects and "Mi estilo": do not change).
  S('simple', 'Simple', 'basic', .5, { content: 'Texto simple' }),
  S('negrita', 'Negrita', 'basic', .5, { content: 'Negrita', font: 'Arial Black', size: .06 }),
  S('titulo', 'Título', 'titles', .3, { content: 'TÍTULO', font: 'Arial Black', size: .085, upper: true, strokeW: .08 }),
  S('subtitulo', 'Subtítulo', 'box', .86, { content: 'Subtítulo', size: .036, bg: '#000000', bgOpacity: .6, strokeW: 0 }),
  S('tercio', 'Tercio inferior', 'box', .82, { content: 'Nombre Apellido', size: .04, bg: '#ff2e63', bgOpacity: .92, strokeW: 0 }),
  S('cita', 'Cita', 'basic', .5, { content: '“Una gran frase”', font: 'Georgia', italic: true, bold: false, size: .05, strokeW: .03 }),
  S('impacto', 'Impacto', 'social', .3, { content: 'NO TE LO PIERDAS', font: 'Impact', size: .085, color: '#ffe14a', upper: true, strokeW: .1, anim: 'pop' }),
  S('neon', 'Neón', 'glow', .4, { content: 'NEON NIGHTS', font: 'Segoe UI Black', size: .06, color: '#7df9ff', stroke: '#25003d', strokeW: .08, shadow: .06 }),
  S('manuscrito', 'Manuscrito', 'hand', .5, { content: 'Con cariño', font: 'Segoe Print', italic: true, size: .055, strokeW: .05 }),
  S('alerta', 'Alerta', 'outline', .25, { content: 'ATENCIÓN', font: 'Impact', size: .08, color: '#ff3b3b', upper: true, strokeW: .1, anim: 'pop' }),
  S('caja-amarilla', 'Caja amarilla', 'box', .5, { content: 'Leé esto', size: .05, color: '#111111', bg: '#ffd400', bgOpacity: 1, strokeW: 0 }),
  S('pop', 'Pop', 'social', .45, { content: 'Pop!', font: 'Comic Sans MS', size: .07, color: '#ff8a00', stroke: '#2b1055', strokeW: .12, anim: 'pop' }),
  // Básico
  S('elegante', 'Elegante', 'basic', .5, { content: 'Elegancia', font: 'Georgia', bold: false, size: .055, strokeW: .02, shadow: .03 }),
  S('moderno', 'Moderno', 'basic', .5, { content: 'Moderno', font: 'Segoe UI', size: .05, strokeW: .03, anim: 'fade' }),
  S('maquina', 'Monoespaciado', 'basic', .5, { content: 'codigo_listo', font: 'Courier New', size: .045, strokeW: .03 }),
  // Títulos
  S('titulo-anton', 'Título grande', 'titles', .3, { content: 'TÍTULO GRANDE', font: 'Anton', size: .1, upper: true, strokeW: .06, anim: 'pop' }, 'Impact'),
  S('titulo-bebas', 'Título limpio', 'titles', .3, { content: 'TÍTULO LIMPIO', font: 'Bebas Neue', size: .11, upper: true, strokeW: 0, shadow: .03 }, 'Arial Black'),
  S('titulo-montserrat', 'Título sólido', 'titles', .3, { content: 'Título sólido', font: 'Montserrat ExtraBold', size: .075, strokeW: .04, anim: 'slide' }, 'Segoe UI Black'),
  S('titulo-poppins', 'Título redondeado', 'titles', .3, { content: 'Título redondeado', font: 'Poppins Black', size: .07, strokeW: .03, anim: 'fade' }, 'Segoe UI Black'),
  S('cinematico', 'Cinematográfico', 'titles', .45, { content: 'LA PELÍCULA', font: 'Times New Roman', bold: false, size: .07, upper: true, color: '#f5e6c8', strokeW: .02, shadow: .04, anim: 'fade' }),
  // Neón y brillo
  S('neon-rosa', 'Neón rosa', 'glow', .4, { content: 'NEON ROSA', font: 'Segoe UI Black', size: .06, color: '#ff8ad8', stroke: '#3a0030', strokeW: .08, shadow: .07 }),
  S('neon-verde', 'Neón verde', 'glow', .4, { content: 'NEON VERDE', font: 'Segoe UI Black', size: .06, color: '#b6ff6b', stroke: '#0b2b00', strokeW: .08, shadow: .07 }),
  S('neon-azul', 'Neón azul', 'glow', .4, { content: 'NEON AZUL', font: 'Segoe UI Black', size: .06, color: '#6fb1ff', stroke: '#001a40', strokeW: .08, shadow: .07 }),
  S('dorado', 'Brillo dorado', 'glow', .4, { content: 'Dorado', font: 'Georgia', size: .065, color: '#ffd54a', stroke: '#5a3b00', strokeW: .07, shadow: .08 }),
  // Contorno
  S('contorno-negro', 'Contorno negro', 'outline', .5, { content: 'CONTORNO', font: 'Arial Black', size: .07, upper: true, strokeW: .14 }),
  S('contorno-rojo', 'Contorno rojo', 'outline', .5, { content: 'CONTORNO', font: 'Arial Black', size: .07, upper: true, stroke: '#d61f3c', strokeW: .14 }),
  S('contorno-azul', 'Contorno azul', 'outline', .5, { content: 'CONTORNO', font: 'Arial Black', size: .07, upper: true, stroke: '#1f4fd8', strokeW: .14 }),
  S('contorno-fino', 'Contorno fino', 'outline', .5, { content: 'Contorno fino', font: 'Segoe UI', size: .055, strokeW: .03 }),
  // Caja y resaltado
  S('caja-negra', 'Caja negra', 'box', .5, { content: 'Caja negra', size: .05, bg: '#000000', bgOpacity: .85, strokeW: 0 }),
  S('caja-blanca', 'Caja blanca', 'box', .5, { content: 'Caja blanca', size: .05, color: '#111111', bg: '#ffffff', bgOpacity: 1, strokeW: 0 }),
  S('caja-roja', 'Caja roja', 'box', .5, { content: 'EN VIVO', font: 'Segoe UI Black', size: .045, bg: '#d61f3c', bgOpacity: 1, strokeW: 0 }),
  S('caja-verde', 'Caja verde', 'box', .5, { content: 'Listo', size: .05, color: '#0b2b12', bg: '#5cff7a', bgOpacity: 1, strokeW: 0 }),
  S('marcador', 'Marcador', 'box', .5, { content: 'Lo importante', font: 'Segoe UI Black', size: .05, color: '#111111', bg: '#fff200', bgOpacity: .92, strokeW: 0 }),
  // Manuscrito
  S('pincel', 'Pincel', 'hand', .5, { content: 'A mano alzada', font: 'Permanent Marker', size: .06, bold: false, strokeW: .05, anim: 'pop' }, 'Segoe Print'),
  S('cursiva', 'Cursiva', 'hand', .5, { content: 'Con estilo', font: 'Pacifico', size: .065, bold: false, color: '#ffd1f0', stroke: '#5a1745', strokeW: .05 }, 'Segoe Print'),
  S('nota', 'Nota', 'hand', .5, { content: 'No te olvides', font: 'Segoe Print', size: .05, color: '#ffe14a', strokeW: .05 }),
  // Retro
  S('comic', 'Cómic', 'retro', .4, { content: '¡BOOM!', font: 'Bangers', size: .09, upper: true, bold: false, color: '#ffe14a', stroke: '#c1121f', strokeW: .12, anim: 'bounce' }, 'Comic Sans MS'),
  S('dibujo', 'Dibujo animado', 'retro', .4, { content: 'Divertido', font: 'Luckiest Guy', size: .08, bold: false, color: '#ffffff', stroke: '#1b6ca8', strokeW: .12, anim: 'bounce' }, 'Arial Black'),
  S('maquina-escribir', 'Máquina de escribir', 'retro', .5, { content: 'Había una vez…', font: 'Courier New', size: .045, strokeW: .02, anim: 'typewriter' }),
  S('vintage', 'Vintage', 'retro', .5, { content: 'Vintage', font: 'Georgia', italic: true, size: .06, color: '#f3d9a4', stroke: '#4a2c0f', strokeW: .06, shadow: .02 }),
  // Redes sociales
  S('viral', 'Viral', 'social', .3, { content: 'MIRÁ ESTO', font: 'Anton', size: .1, upper: true, color: '#ffe14a', strokeW: .09, anim: 'pop' }, 'Impact'),
  S('reel', 'Reel', 'social', .35, { content: 'Reel del día', font: 'Poppins Black', size: .07, strokeW: .08, anim: 'bounce' }, 'Segoe UI Black'),
  S('directo', 'Directo', 'social', .12, { content: '● EN DIRECTO', font: 'Bahnschrift', size: .04, bg: '#e11d48', bgOpacity: 1, strokeW: 0, anim: 'slide' }),
  S('comentario', 'Comentario', 'social', .75, { content: 'Qué buen video', font: 'Segoe UI', size: .04, bold: false, color: '#111111', bg: '#ffffff', bgOpacity: .95, strokeW: 0, anim: 'zoom' }),
];

export const byId = id => TEXT_STYLES.find(s => s.id === id);

// Items grouped by category in catalogue order; matches label or category name, ignoring case and accents.
export function searchStyles(query = '') {
  const q = normalizeText(query);
  return TEXT_CATEGORIES.map(([id, label]) => ({ id, label, items: TEXT_STYLES.filter(s => s.cat === id && (!q || normalizeText(s.label).includes(q) || normalizeText(label).includes(q))) }))
    .filter(g => g.items.length);
}

// The style to use given the installed pack families: the pack font when present, else the system fallback (missing=true).
export function resolveStyle(entry, installed) {
  const style = { ...entry.style };
  let missing = false;
  if (entry.fallback && !(installed && installed.has(style.font))) { style.font = entry.fallback; missing = true; }
  return { style, missing };
}

// "BebasNeue-Regular.ttf" -> "Bebas Neue"; "Poppins-Black.otf" -> "Poppins Black" (non-RIBBI weights are their own family).
const RIBBI = new Set(['regular', 'normal', 'book', 'bold', 'italic', 'bolditalic', 'oblique']);
const words = s => s.replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/[_]+/g, ' ').trim();
export function familyFromFile(name) {
  const stem = String(name).replace(/\.(ttf|otf)$/i, '');
  const [base, ...rest] = stem.split('-');
  const style = rest.join('-');
  if (!style || RIBBI.has(style.toLowerCase())) return words(base);
  return `${words(base)} ${style.replace(/-/g, " ")}`;
}
