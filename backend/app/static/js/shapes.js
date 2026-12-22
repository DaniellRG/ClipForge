// Shape kinds for the "Formas" panel: pure geometry/CSS so it can be unit-tested (node --test) and mirrored by the FFmpeg export
// (timeline_render.py builds the same shapes with geq). A clip is {type:'shape', shape:{kind?, w, h, color, stroke?}}; a missing kind is a plain rectangle.

export const SHAPE_KINDS = [
  { id: 'rect', label: 'Rectángulo' }, { id: 'rounded', label: 'Redondeado' }, { id: 'pill', label: 'Píldora' },
  { id: 'ellipse', label: 'Círculo / elipse' }, { id: 'triangle', label: 'Triángulo' }, { id: 'diamond', label: 'Rombo' },
  { id: 'star', label: 'Estrella' }, { id: 'heart', label: 'Corazón' }, { id: 'ring', label: 'Aro' },
  { id: 'outline', label: 'Marco' }, { id: 'arrow', label: 'Flecha' }, { id: 'bubble', label: 'Globo de diálogo' },
];
const KIND_IDS = new Set(SHAPE_KINDS.map(k => k.id));
export const SHAPE_GROUPS = ['Básicas', 'Contornos', 'Flechas y llamadas', 'Barras y fondos'];

export const DEFAULT_STROKE = .12;            // outline width as a fraction of the shorter side
const ROUND = { rounded: .25, pill: .5 };      // corner radius as a fraction of the shorter side

// [id, name, group, kind, w, h, color, y, opacity, stroke?]  (w/h are fractions of the canvas; circles use h = w * 9/16 on a 9:16 canvas)
const C = 9 / 16;
const SQ = 'sq';                              // square on screen: h follows the project aspect (presetSize)
const RAW = [
  ['cuadro-blanco', 'Cuadro', 'Barras y fondos', 'rect', .5, .25, '#ffffff', .5, 1],
  ['circulo', 'Círculo', 'Básicas', 'ellipse', .3, SQ, '#ff2e63', .5, 1],
  ['elipse', 'Elipse', 'Básicas', 'ellipse', .5, .12, '#4aa8ff', .5, 1],
  ['triangulo', 'Triángulo', 'Básicas', 'triangle', .3, SQ, '#ffe14a', .5, 1],
  ['rombo', 'Rombo', 'Básicas', 'diamond', .3, SQ, '#a066ff', .5, 1],
  ['estrella', 'Estrella', 'Básicas', 'star', .3, SQ, '#ffe14a', .5, 1],
  ['corazon', 'Corazón', 'Básicas', 'heart', .3, SQ, '#ff2e63', .5, 1],
  ['redondeado', 'Redondeado', 'Básicas', 'rounded', .5, .12, '#ffffff', .5, 1],
  ['pildora', 'Píldora', 'Básicas', 'pill', .5, .06, '#ff2e63', .5, 1],
  ['cuadrado', 'Cuadrado', 'Básicas', 'rect', .3, SQ, '#4aa8ff', .5, 1],
  ['marco', 'Marco', 'Contornos', 'outline', .6, .3, '#ffffff', .5, 1, .04],
  ['marco-grueso', 'Marco grueso', 'Contornos', 'outline', .6, .3, '#ffe14a', .5, 1, .12],
  ['aro', 'Aro', 'Contornos', 'ring', .3, SQ, '#ffffff', .5, 1, .08],
  ['aro-fino', 'Aro fino', 'Contornos', 'ring', .4, SQ, '#ff2e63', .5, 1, .03],
  ['linea', 'Línea', 'Contornos', 'rect', .7, .006, '#ffe14a', .8, 1],
  ['divisor', 'Divisor', 'Contornos', 'rect', .35, .004, '#ffffff', .5, .8],
  ['subrayado', 'Subrayado', 'Contornos', 'rect', .5, .01, '#ff2e63', .7, 1],
  ['flecha', 'Flecha', 'Flechas y llamadas', 'arrow', .3, .12, '#ffe14a', .5, 1],
  ['flecha-grande', 'Flecha grande', 'Flechas y llamadas', 'arrow', .5, .2, '#ff2e63', .5, 1],
  ['globo', 'Globo', 'Flechas y llamadas', 'bubble', .5, .2, '#ffffff', .5, 1],
  ['globo-amarillo', 'Globo amarillo', 'Flechas y llamadas', 'bubble', .55, .22, '#ffe14a', .5, 1],
  ['barra-rosa', 'Barra', 'Barras y fondos', 'rect', .8, .08, '#ff2e63', .86, 1],
  ['franja', 'Franja', 'Barras y fondos', 'rect', 1, .14, '#000000', .86, .6],
  ['marco-blanco', 'Marco blanco', 'Barras y fondos', 'rect', .9, .5, '#ffffff', .5, .15],
  ['barra-naranja', 'Barra naranja', 'Barras y fondos', 'rect', .5, .05, '#ffa21f', .75, 1],
  ['fondo-texto', 'Fondo de texto', 'Barras y fondos', 'rounded', .86, .1, '#000000', .8, .7],
  ['titulo', 'Barra de título', 'Barras y fondos', 'pill', .8, .06, '#000000', .12, .6],
];
export const SHAPE_PRESETS = RAW.map(([id, name, group, kind, w, h, color, y, op, stroke]) =>
  ({ id, name, group, kind, w, h: h === SQ ? w * C : h, color, y, op, ...(h === SQ ? { square: true } : {}), ...(stroke ? { stroke } : {}) }));

// Size of a preset on a canvas of aspect aw:ah. Square presets (circle, star, heart…) keep equal sides on any aspect.
export function presetSize(p, aw = 9, ah = 16) {
  return p.square ? { w: p.w, h: +(p.w * aw / ah).toFixed(4) } : { w: p.w, h: p.h };
}

export const kindOf = s => (s && KIND_IDS.has(s.kind) ? s.kind : 'rect');
export const hasStroke = kind => kind === 'ring' || kind === 'outline';
export const strokePx = (s, w, h) => Math.max(1, Math.round(Math.min(.5, Math.max(.02, Number(s && s.stroke) || DEFAULT_STROKE)) * Math.min(w, h)));

const pct = n => `${+(n * 100).toFixed(2)}%`;
const poly = pts => `polygon(${pts.map(([x, y]) => `${pct(x)} ${pct(y)}`).join(', ')})`;
const arc = (cx, cy, r, a0, a1, n) => Array.from({ length: n + 1 }, (_, i) => { const t = (a0 + (a1 - a0) * i / n) * Math.PI / 180; return [cx + r * Math.cos(t), cy + r * Math.sin(t)]; });

// 5-point star, outer radius 1 / inner 0.381966, normalised to its own bounding box (x +-0.9511, y -1..0.809).
export const STAR_INNER = .381966, STAR_X = Math.sin(72 * Math.PI / 180), STAR_H = 1 + Math.cos(36 * Math.PI / 180);
export function starPoints() {
  return Array.from({ length: 10 }, (_, i) => {
    const a = i * 36 * Math.PI / 180, r = i % 2 ? STAR_INNER : 1;
    return [(Math.sin(a) * r / STAR_X + 1) / 2, (-Math.cos(a) * r + 1) / STAR_H];
  });
}

// Heart = square rotated 45deg (side 1) plus two half-discs on its upper edges, normalised to its bounding box.
export const HEART_D = Math.SQRT1_2, HEART_X = .5 + HEART_D / 2, HEART_H = HEART_X + HEART_D;
export function heartPoints() {
  const raw = [[0, HEART_D], [-HEART_D, 0], ...arc(-HEART_D / 2, -HEART_D / 2, .5, 135, 315, 14).slice(1), ...arc(HEART_D / 2, -HEART_D / 2, .5, 225, 405, 14).slice(1), [HEART_D, 0]];
  return raw.map(([x, y]) => [(x / HEART_X + 1) / 2, (y + HEART_X) / HEART_H]);
}

export const ARROW_POINTS = [[0, .35], [.6, .35], [.6, 0], [1, .5], [.6, 1], [.6, .65], [0, .65]];

// Speech bubble: rounded body over the top 80% plus a tail at the bottom left. Tail edges: left x = .15-.03t, right x = .35-.23t, t = (y-.78)/.22.
export const BUBBLE_BODY = .8, BUBBLE_TAIL = { x0: .15, x1: .35, tip: .12, y0: .78 };
export function bubblePoints(w, h) {
  const bh = BUBBLE_BODY * h, r = ROUND.rounded * Math.min(w, bh), rx = r / w, ry = r / h, n = 6;
  const corner = (cx, cy, a0) => arc(cx, cy, 1, a0, a0 + 90, n).map(([x, y]) => [cx + (x - cx) * rx, cy + (y - cy) * ry]);
  const T = BUBBLE_TAIL, at = y => { const t = (y - T.y0) / (1 - T.y0); return [T.x0 + (T.tip - T.x0) * t, T.x1 + (T.tip - T.x1) * t]; };
  const [lx, rxp] = at(BUBBLE_BODY);
  return [...corner(rx, ry, 180), ...corner(1 - rx, ry, 270), ...corner(1 - rx, BUBBLE_BODY - ry, 0), [rxp, BUBBLE_BODY], [T.tip, 1], [lx, BUBBLE_BODY], ...corner(rx, BUBBLE_BODY - ry, 90)];
}

// Style for the preview element (all keys always present so a reused element is fully reset when the kind changes).
export function shapeCss(s, w, h) {
  s = s || {};
  const kind = kindOf(s), color = s.color || '#fff', css = { background: color, borderRadius: '', border: '', clipPath: '', boxSizing: 'border-box' };
  if (ROUND[kind]) css.borderRadius = `${+(ROUND[kind] * Math.min(w, h)).toFixed(2)}px`;
  else if (kind === 'ellipse') css.borderRadius = '50%';
  else if (kind === 'ring' || kind === 'outline') {
    css.background = 'transparent';
    css.border = `${strokePx(s, w, h)}px solid ${color}`;
    if (kind === 'ring') css.borderRadius = '50%';
  } else if (kind === 'triangle') css.clipPath = poly([[.5, 0], [1, 1], [0, 1]]);
  else if (kind === 'diamond') css.clipPath = poly([[.5, 0], [1, .5], [.5, 1], [0, .5]]);
  else if (kind === 'star') css.clipPath = poly(starPoints());
  else if (kind === 'heart') css.clipPath = poly(heartPoints());
  else if (kind === 'arrow') css.clipPath = poly(ARROW_POINTS);
  else if (kind === 'bubble') css.clipPath = poly(bubblePoints(w, h));
  return css;
}

// Pixel size of a preset's tile preview (canvas assumed 9:16 so presets keep their proportions).
export function tileSize(p, maxW, maxH) {
  const rw = p.w * 9, rh = p.h * 16, k = Math.min(maxW / rw, maxH / rh);
  return { w: Math.max(3, Math.round(rw * k)), h: Math.max(3, Math.round(rh * k)) };
}
