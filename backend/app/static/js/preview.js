import { tapMedia, setTapGain, untapMedia } from './meter.js';
import { rampOf, clipOffset, clipSpeedAt } from './speedramp.js';
import { S, on, emit, endOf, duration, srcSpan, assetById, canvasDims, trackById, select, change, snapshot, touch, clipById, fps, volumeAt, projectVersion } from './store.js';
import { $, clamp, h, toast } from './util.js';
import { textAnimState, revealText } from './textanim.js';
import { shapeCss } from './shapes.js';
import { transitionMap, transitionState, clipCss } from './transitions.js';
import { vfxSpec, vfxState } from './effects.js';
import { cssBlend } from './blendmodes.js';
import { visualState, baseValue, setMotionProp, hasMotion } from './clipanim.js';
import { planEmojis, emojiMap, SIZE_EM, GAP_EM } from './emojis.js';
import { lineRatio, cssFontSize } from './fontmetrics.js';

const stage = $('#stage'), wrap = $('#stage-wrap'), selbox = $('#sel-box');
stage.append(h('div', { class: 'guides' }));
let SW = 100, SH = 100, lastAspect = null;
const nodes = new Map();
let warnedNoWebGL = false;

export function fit() {
  if (!S.p) return;
  const [cw, ch] = canvasDims();
  const r = wrap.getBoundingClientRect();
  const s = Math.min((r.width - 28) / cw, (r.height - 28) / ch);
  SW = Math.max(60, Math.floor(cw * s)); SH = Math.max(60, Math.floor(ch * s));
  stage.style.width = SW + 'px'; stage.style.height = SH + 'px';
  lastAspect = S.p.aspect;
  render();
}
new ResizeObserver(() => fit()).observe(wrap);

// ---------- helpers de estilo ----------
const hexToRgb = hx => { hx = (hx || '#000000').replace('#', ''); if (hx.length === 3) hx = hx.split('').map(x => x + x).join(''); return [parseInt(hx.slice(0, 2), 16) || 0, parseInt(hx.slice(2, 4), 16) || 0, parseInt(hx.slice(4, 6), 16) || 0]; };
const rgba = (hx, a) => { const [r, g, b] = hexToRgb(hx); return `rgba(${r},${g},${b},${a})`; };
const KEYWORDS = new Set(['nunca', 'siempre', 'error', 'errores', 'secreto', 'gratis', 'increíble', 'importante', 'dinero', 'clave', 'truco', 'mejor', 'peor', 'cuidado', 'ojo', 'never', 'always', 'secret', 'free', 'mistake', 'best', 'worst', 'money', 'important']);
const isKey = w => /\d/.test(w) || KEYWORDS.has(w.toLowerCase().replace(/\W/g, '')) || (w.length > 3 && w === w.toUpperCase() && /[A-ZÁÉÍÓÚÑ]/.test(w));

export function cssFilter(fx = {}) {
  const f = [];
  const k = SH / 1080; // desenfoque relativo
  if (fx.bright) f.push(`brightness(${1 + fx.bright})`);
  if (fx.contrast != null && fx.contrast !== 1) f.push(`contrast(${fx.contrast})`);
  if (fx.sat != null && fx.sat !== 1) f.push(`saturate(${fx.sat})`);
  if (fx.gray) f.push('grayscale(1)');
  if (fx.warm > 0) f.push(`sepia(${(fx.warm * .45).toFixed(2)}) saturate(1.1)`);
  if (fx.warm < 0) f.push(`hue-rotate(${(fx.warm * 25).toFixed(0)}deg)`);
  if (fx.blur) f.push(`blur(${(fx.blur / 100 * SH).toFixed(1)}px)`);
  // Optional keys of the extra filters (hue, sepia, invert...); gamma, sharpen and grain only exist in the export, so they are approximated or skipped.
  if (fx.sepia) f.push(`sepia(${Math.min(1, fx.sepia)})`);
  if (fx.hue) f.push(`hue-rotate(${fx.hue}deg)`);
  if (fx.tint) f.push(`hue-rotate(${(fx.tint * 20).toFixed(0)}deg)`);
  if (fx.gamma && fx.gamma !== 1) f.push(`brightness(${(1 + (fx.gamma - 1) * .5).toFixed(3)})`);
  if (fx.sharpen) f.push(`contrast(${(1 + .05 * fx.sharpen).toFixed(3)})`);
  if (fx.invert) f.push('invert(1)');
  return f.join(' ') || 'none';
}
function keyAt(keys, t) {
  if (!keys || !keys.length) return .5;
  if (t <= keys[0][0]) return keys[0][1];
  for (let i = 1; i < keys.length; i++) if (t <= keys[i][0]) { const [t0, x0] = keys[i - 1], [t1, x1] = keys[i]; return t1 > t0 ? x0 + (x1 - x0) * (t - t0) / (t1 - t0) : x1; }
  return keys[keys.length - 1][1];
}
const fadeGain = (c, t, noOut = false) => {
  let f = 1;
  if (c.fadeIn > 0) f = Math.min(f, (t - c.start) / c.fadeIn);
  if (c.fadeOut > 0 && !noOut) f = Math.min(f, (endOf(c) - t) / c.fadeOut);
  return clamp(f, 0, 1);
};
const volumeGain = (c, t) => c.volKeys && c.volKeys.length ? volumeAt(c.volKeys, t - c.start, c.vol ?? 1) : (c.vol ?? 1);

// ---------- nodos ----------
function create(c) {
  let el, media = null;
  if (c.type === 'video') {
    el = h('div', { class: 'lyr media-frame' });
    media = h('video', { class: 'media-content', playsInline: true, preload: 'auto', src: `/api/assets/${c.asset}/media` });
    el.append(media);
  }
  else if (c.type === 'image') {
    el = h('div', { class: 'lyr media-frame' });
    const img = h('img', { class: 'media-content', src: `/api/assets/${c.asset}/thumb` });
    img.draggable = false; el.append(img);
  }
  else if (c.type === 'audio') { el = new Audio(); el.preload = 'auto'; el.src = `/api/assets/${c.asset}/media`; media = el; }
  else if (c.type === 'shape') { el = h('div', { class: 'lyr' }); }
  else { el = h('div', { class: 'txt' }); }
  if (c.type !== 'audio') stage.append(el);
  const n = { el, media, key: '', keyer: null };
  if (media && c.type === 'video') {
    media.addEventListener('seeked', () => { if (n.keyer && !n.keyer.unavailable) drawKeyer(n, n.keyer.clip); });
    media.addEventListener('loadeddata', () => { if (n.keyer && !n.keyer.unavailable) { drawKeyer(n, n.keyer.clip); render(); } });
  }
  return n;
}
function destroy(n) {
  if (n.media) { n.media.pause(); untapMedia(n.media); n.media.removeAttribute('src'); n.media.load && n.media.load(); }
  if (n.keyer && !n.keyer.unavailable) {
    const k = n.keyer;
    k.gl.deleteTexture(k.texture); k.gl.deleteBuffer(k.positions); k.gl.deleteBuffer(k.uvs); k.gl.deleteProgram(k.program);
    k.canvas.remove();
  }
  if (n.el.remove) n.el.remove();
}

function createKeyer(n) {
  if (n.keyer) return n.keyer.unavailable ? null : n.keyer;
  const canvas = document.createElement('canvas');
  canvas.className = 'media-content chroma-content';
  const gl = canvas.getContext('webgl', { alpha: true, premultipliedAlpha: false, antialias: false }) ||
    canvas.getContext('experimental-webgl', { alpha: true, premultipliedAlpha: false, antialias: false });
  if (!gl) {
    n.keyer = { unavailable: true };
    if (!warnedNoWebGL) { toast('La vista previa de chroma key requiere WebGL. El efecto sí se aplicará al exportar.', 'err'); warnedNoWebGL = true; }
    return null;
  }
  const compile = (type, source) => {
    const shader = gl.createShader(type); gl.shaderSource(shader, source); gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) { const err = gl.getShaderInfoLog(shader); gl.deleteShader(shader); throw new Error(err || 'No se pudo preparar el chroma key.'); }
    return shader;
  };
  try {
    const vs = compile(gl.VERTEX_SHADER, 'attribute vec2 a_pos; attribute vec2 a_uv; varying vec2 v_uv; void main(){ gl_Position=vec4(a_pos,0.0,1.0); v_uv=a_uv; }');
    const fs = compile(gl.FRAGMENT_SHADER,
      'precision mediump float; uniform sampler2D u_video; uniform vec3 u_key; uniform float u_similarity; uniform float u_blend; varying vec2 v_uv;'
      + 'vec2 uv(vec3 c){ return vec2(-0.14713*c.r-0.28886*c.g+0.436*c.b, 0.615*c.r-0.51499*c.g-0.10001*c.b); }'
      + 'void main(){ vec4 s=texture2D(u_video,v_uv); float d=distance(uv(s.rgb),uv(u_key)); float a=smoothstep(u_similarity,u_similarity+max(u_blend,0.0001),d); gl_FragColor=vec4(s.rgb,s.a*a); }');
    const program = gl.createProgram(); gl.attachShader(program, vs); gl.attachShader(program, fs); gl.linkProgram(program);
    gl.deleteShader(vs); gl.deleteShader(fs);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) || 'No se pudo preparar el chroma key.');
    const positions = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, positions);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 1,-1, -1,1, 1,1]), gl.STATIC_DRAW);
    const uvs = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, uvs);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0,0, 1,0, 0,1, 1,1]), gl.STATIC_DRAW);
    const texture = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    const keyer = { canvas, gl, program, texture, positions, uvs,
      posLoc: gl.getAttribLocation(program, 'a_pos'), uvLoc: gl.getAttribLocation(program, 'a_uv'),
      videoLoc: gl.getUniformLocation(program, 'u_video'), keyLoc: gl.getUniformLocation(program, 'u_key'),
      similarityLoc: gl.getUniformLocation(program, 'u_similarity'), blendLoc: gl.getUniformLocation(program, 'u_blend'), clip: null };
    n.el.append(canvas); n.keyer = keyer;
    return keyer;
  } catch (e) {
    n.keyer = { unavailable: true };
    if (!warnedNoWebGL) { toast('No se pudo preparar la vista previa del chroma key. El efecto sí se aplicará al exportar.', 'err'); warnedNoWebGL = true; }
    return null;
  }
}

function drawKeyer(n, c) {
  const k = n.keyer, v = n.media;
  if (!k || k.unavailable || !c || !v || v.readyState < 2) return;
  const gl = k.gl, w = v.videoWidth, h = v.videoHeight;
  if (!w || !h) return;
  if (k.canvas.width !== w || k.canvas.height !== h) { k.canvas.width = w; k.canvas.height = h; }
  const color = /^#[\da-f]{6}$/i.test(c.chroma?.color || '') ? c.chroma.color : '#00ff00';
  const rgb = [1, 3, 5].map(i => parseInt(color.slice(i, i + 2), 16) / 255);
  gl.viewport(0, 0, w, h); gl.useProgram(k.program); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
  gl.bindBuffer(gl.ARRAY_BUFFER, k.positions); gl.enableVertexAttribArray(k.posLoc); gl.vertexAttribPointer(k.posLoc, 2, gl.FLOAT, false, 0, 0);
  gl.bindBuffer(gl.ARRAY_BUFFER, k.uvs); gl.enableVertexAttribArray(k.uvLoc); gl.vertexAttribPointer(k.uvLoc, 2, gl.FLOAT, false, 0, 0);
  gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, k.texture); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
  try { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, v); }
  catch (e) { return; }
  gl.uniform1i(k.videoLoc, 0); gl.uniform3f(k.keyLoc, ...rgb);
  gl.uniform1f(k.similarityLoc, clamp(Number(c.chroma?.similarity ?? .12), .00001, 1));
  gl.uniform1f(k.blendLoc, clamp(Number(c.chroma?.blend ?? .08), 0, 1));
  gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
}

function syncMedia(n, c, tr, t, active, ext = 0) {
  const m = n.media, ramped = !!rampOf(c), sp = ramped ? clamp(clipSpeedAt(c, t - c.start), .1, 10) : clamp(c.speed || 1, .1, 8);
  let want = c.in + clipOffset(c, clamp(t - c.start, 0, c.dur + ext));   // a ramp moves the media time along its curve
  const src = assetById(c.asset);
  if (src && src.loops && m.duration > 0) want %= m.duration;           // animated GIF/WebP stickers loop, as in the export
  try {
    m.preservesPitch = !(c.audio && c.audio.pitchWithSpeed === true);   // tape-style pitch follows the speed
    m.playbackRate = sp;
    m.muted = !!(tr.muted || tr.hidden || c.mute || t >= endOf(c));   // the held tail of a transition is silent (as in the export)
    const gain = volumeGain(c, t) * fadeGain(c, t);
    m.volume = clamp(gain, 0, 1);
    const tap = tapMedia(m);                                           // WebAudio route (also feeds the level meter) lifts the 100% cap
    setTapGain(tap, gain > 1 ? gain : 1);
    if (active && S.playing) {
      if (m.paused) m.play().catch(() => {});
      if (Math.abs(m.currentTime - want) > (ramped ? .15 : .35)) m.currentTime = want;
    } else {
      if (!m.paused) m.pause();
      const target = active ? want : (t < c.start ? c.in : c.in + clipOffset(c, c.dur + ext));
      if (Math.abs(m.currentTime - target) > .04) m.currentTime = target;
    }
  } catch (e) { /* medio aún no listo */ }
}

// Visual state from the transitions around this clip: the incoming effect for its first seconds,
// the outgoing one (the clip is held past its end) for the seconds after it.
function transitionVisual(c, t, tin, tout) {
  const v = { opacity: 1, dx: 0, dy: 0, scale: 1, reveal: 1, rot: 0, blur: 0, pixel: 0, white: 0, glitch: false, clip: null };
  if (tin && t < c.start + tin.dur) Object.assign(v, transitionState(tin.type, tin.dur, t - c.start).incoming);
  if (tout && t >= endOf(c)) {
    const o = transitionState(tout.type, tout.dur, t - endOf(c)).outgoing;
    v.opacity *= o.opacity; v.dx += o.dx; v.dy += o.dy; v.blur += o.blur; v.pixel += o.pixel; v.white = Math.max(v.white, o.white); v.glitch = v.glitch || o.glitch;
  }
  return v;
}

function updateVisual(n, c, tr, t, active, z, tin = null, tout = null) {
  const el = n.el, fr = c.frame || {};
  const bw = SW * (fr.w ?? 1), bh = SH * (fr.h ?? 1);
  const tv = transitionVisual(c, t, tin, tout);
  el.style.display = active && !tr.hidden ? 'block' : 'none';
  el.style.zIndex = tin ? z + 1 : z;                    // the incoming clip is drawn over the held outgoing one
  el.style.width = bw + 'px'; el.style.height = bh + 'px';
  const mv = visualState(c, t - c.start);             // keyframes and clip animations; the static fields when the clip has none
  const vs = vfxSpec(c), ve = vs ? vfxState(vs.type, vs.amount, Math.max(0, t - c.start), c.dur) : null;
  el.style.left = (mv.x * SW - bw / 2 + (tv.dx + (ve ? ve.tx : 0)) * SW) + 'px'; el.style.top = (mv.y * SH - bh / 2 + (tv.dy + (ve ? ve.ty : 0)) * SH) + 'px';
  const sc = mv.scale * tv.scale * (ve ? ve.scale : 1);
  // Flip is a negative scale applied before the rotation (right-most transform acts first), as the export does hflip/vflip before rotate.
  el.style.transform = c.flipH === true || c.flipV === true ? `rotate(${mv.rot + tv.rot}deg) scale(${c.flipH === true ? -sc : sc}, ${c.flipV === true ? -sc : sc})` : `rotate(${mv.rot + tv.rot}deg) scale(${sc})`;
  el.style.mixBlendMode = cssBlend(c.blend);
  el.style.clipPath = tv.clip ? clipCss(tv.clip) : tv.reveal < 1 ? `inset(0 ${((1 - tv.reveal) * 100).toFixed(2)}% 0 0)` : 'none';
  el.style.opacity = mv.opacity * fadeGain(c, t, !!tout) * tv.opacity;
  const extra = [];
  if (tv.white) extra.push(`brightness(${(1 + 4 * tv.white).toFixed(2)}) saturate(${(1 - tv.white).toFixed(2)})`);
  const blurPx = (tv.blur + tv.pixel * .5 + (ve ? ve.blur : 0)) * SH;           // pixelize is approximated by a blur here
  if (blurPx > .3) extra.push(`blur(${blurPx.toFixed(1)}px)`);
  if (tv.glitch) extra.push('hue-rotate(70deg) saturate(2) contrast(1.2)');
  if (ve && ve.filter) extra.push(ve.filter);
  const base = cssFilter(c.fx);
  el.style.filter = extra.length ? (base === 'none' ? '' : base + ' ') + extra.join(' ') : base;
  // effects.css draws the overlays of the effects that are not a CSS filter (scanlines, grain, vignette, mirror line) from these attributes.
  if (vs) { el.dataset.vfx = vs.type; el.style.setProperty('--vfx-k', ve.k.toFixed(3)); } else if (el.dataset.vfx) { delete el.dataset.vfx; el.style.removeProperty('--vfx-k'); }
  const a = assetById(c.asset);
  const video = n.media && c.type === 'video' ? n.media : null;
  const wantChroma = c.type === 'video' && !!c.chroma?.enabled;
  const keyer = wantChroma ? createKeyer(n) : null;
  const keyedFrame = !!(keyer && video && video.readyState >= 2);
  if (video) video.style.visibility = keyedFrame ? 'hidden' : 'visible';
  if (n.keyer && !n.keyer.unavailable) n.keyer.canvas.style.display = keyedFrame ? 'block' : 'none';
  if (keyer) { keyer.clip = c; if (keyedFrame) drawKeyer(n, c); }
  const content = keyedFrame ? keyer.canvas : el.querySelector('.media-content');
  if (content) {
    let crop = c.crop;
    if (c.keys && c.fit === 'fill' && a && a.width && a.height) {
      const cw = Math.min(1, (a.height * bw / bh) / a.width);
      const srcT = c.in + clipOffset(c, t - c.start);
      crop = { x: clamp(keyAt(c.keys, srcT) - cw / 2, 0, 1 - cw), y: 0, w: cw, h: 1 };
    }
    const aw = a?.width || content.videoWidth || content.naturalWidth || 1;
    const ah = a?.height || content.videoHeight || content.naturalHeight || 1;
    Object.assign(content.style, { position: 'absolute', maxWidth: 'none', maxHeight: 'none', transform: 'none' });
    if (crop && aw && ah) {
      // Scale the source so the selected source rectangle covers the frame,
      // then center any excess. This replaces object-view-box, unsupported in Firefox.
      const ratios = [bw / (aw * crop.w), bh / (ah * crop.h)];
      const scale = c.fit === 'fit' ? Math.min(...ratios) : Math.max(...ratios);
      const rw = aw * scale, rh = ah * scale;
      const excessX = (crop.w * rw - bw) / 2, excessY = (crop.h * rh - bh) / 2;
      Object.assign(content.style, {
        width: rw + 'px', height: rh + 'px', objectFit: 'fill',
        left: (-crop.x * rw - excessX) + 'px', top: (-crop.y * rh - excessY) + 'px',
      });
    } else {
      Object.assign(content.style, { width: '100%', height: '100%', left: '0', top: '0', objectFit: c.fit === 'fit' ? 'contain' : 'cover' });
    }
  }
}

function updateShape(n, c, tr, t, active, z) {
  const el = n.el, s = c.shape || {};
  const w = SW * (s.w ?? .5) * (c.scale || 1), hh = SH * (s.h ?? .1) * (c.scale || 1);
  Object.assign(el.style, { display: active && !tr.hidden ? 'block' : 'none', zIndex: z, width: w + 'px', height: hh + 'px', left: (c.x * SW - w / 2) + 'px', top: (c.y * SH - hh / 2) + 'px', ...shapeCss(s, w, hh), opacity: c.opacity ?? 1, transform: `rotate(${c.rot || 0}deg)` });
}

function updateText(n, c, tr, t, active, z) {
  const el = n.el, tx = c.text || {};
  const mv = visualState(c, t - c.start), moving = hasMotion(c) && c.type === 'text';
  const base = { display: active && !tr.hidden ? 'block' : 'none', zIndex: z + 1000, left: (mv.x * SW) + 'px', top: (mv.y * SH) + 'px', maxWidth: (SW * .88) + 'px', width: 'max-content' };   // wrap at 88% of the frame like libass, not at the space left of the anchor
  let scale = 1, op = mv.opacity, dyPx = 0, blurPx = 0;
  if (c.type === 'text') {
    const fs = SH * (tx.size ?? .05) * (c.scale || 1);
    Object.assign(el.style, base, {
      fontSize: cssFontSize(fs, lineRatio(tx.font || 'Arial', tx.bold === false ? 400 : 700)) + 'px', lineHeight: fs + 'px', fontFamily: `"${tx.font || 'Arial'}", Arial, sans-serif`, color: tx.color || '#fff', fontWeight: tx.bold === false ? 400 : 700,   // libass \b1; at 800 Windows swaps Arial for Arial Black
      fontStyle: tx.italic ? 'italic' : 'normal', textTransform: tx.upper ? 'uppercase' : 'none',
      webkitTextStroke: tx.strokeW ? `${(2 * tx.strokeW * fs).toFixed(1)}px ${tx.stroke || '#000'}` : '0', paintOrder: 'stroke fill',
      background: tx.bgOpacity > .01 ? rgba(tx.bg, tx.bgOpacity) : 'transparent', padding: tx.bgOpacity > .01 ? `${.1 * fs}px ${.28 * fs}px` : '0', borderRadius: tx.bgOpacity > .01 ? .12 * fs + 'px' : '0',
      textShadow: tx.shadow ? `0 ${(fs * tx.shadow).toFixed(1)}px ${(fs * tx.shadow * 1.6).toFixed(1)}px rgba(0,0,0,.7)` : 'none',
    });
    // Keyframes / clip animations replace the text's own entrance preset, as the export does.
    const st = moving ? textAnimState('none', t - c.start, endOf(c) - t, tx.content) : textAnimState(tx.anim, t - c.start, endOf(c) - t, tx.content);
    // Unrevealed characters stay in the layout (invisible) so centred text does not shift while typing, as in the export.
    const full = tx.content || '';
    const shown = st.visibleChars == null ? full : revealText(full, st.visibleChars);
    if (el.dataset.shown !== shown || el.dataset.full !== full) {
      el.dataset.shown = shown; el.dataset.full = full; el.textContent = shown;
      if (shown.length < full.length) el.append(h('span', { class: 'txt-rest', 'aria-hidden': 'true', style: 'visibility:hidden' }, full.slice(shown.length)));
    }
    scale = st.scale * (mv.scale / (c.scale || 1)); op *= st.opacity; dyPx = st.dy * fs; blurPx = st.blur * fs;   // the font size already holds the static scale
  } else {
    const cs = { ...(S.p.captionStyle || {}), ...(c.style || {}) };
    const fs = SH * (cs.size ?? .045) * (c.scale || 1);   // libass \fs: line height, so the CSS size divides by the font's lineRatio
    const words = (c.caption && c.caption.words) || [];
    Object.assign(el.style, base, {
      fontSize: cssFontSize(fs, lineRatio(cs.font || 'Arial', 700)) + 'px', lineHeight: fs + 'px', fontFamily: `"${cs.font || 'Arial'}", Arial, sans-serif`, fontWeight: 700, textTransform: cs.upper ? 'uppercase' : 'none',
      webkitTextStroke: cs.box ? '0' : `${(2 * (cs.ow ?? .08) * fs).toFixed(1)}px ${cs.out || '#000'}`, paintOrder: 'stroke fill', color: cs.base || '#fff',
      background: cs.box ? rgba(cs.out, .75) : 'transparent', padding: cs.box ? `${.1 * fs}px ${.3 * fs}px` : '0', borderRadius: cs.box ? .15 * fs + 'px' : '0',
      textShadow: cs.glow ? `0 0 ${fs * .25}px ${cs.hl || cs.base}` : (cs.shadow ? `0 ${fs * cs.shadow}px ${fs * cs.shadow * 1.5}px rgba(0,0,0,.6)` : 'none'),
    });
    if (n.wordsRef !== words || n.keyVer !== projectVersion()) {   // the words only change with a project change: not worth stringifying every frame
      n.wordsRef = words; n.keyVer = projectVersion();
      const key = JSON.stringify(words);
      if (n.key !== key) {
        n.key = key; el.textContent = '';
        words.forEach((w, j) => { if (j) el.append(' '); el.append(h('span', { 'data-j': j }, w[0])); });
      }
    }
    const rel = t - c.start;
    let ai = -1; words.forEach((w, j) => { if (w[1] <= rel) ai = j; });
    const useHl = cs.word !== false && cs.hl, useKey = cs.keywords !== false && cs.key;
    el.childNodes.forEach(sp => {
      if (sp.nodeType !== 1 || sp.dataset.j === undefined) return;
      const j = +sp.dataset.j, w = words[j][0];
      sp.style.color = (useHl && j === ai) ? cs.hl : (useKey && isKey(w) ? cs.key : (cs.base || '#fff'));
    });
    if (cs.anim && rel < .12) scale = .85 + .15 * clamp(rel / .11, 0, 1);
    const code = captionEmoji(c);
    let img = el.querySelector(':scope > .cap-emoji');
    if (code) {
      if (!img) { img = h('img', { class: 'cap-emoji', alt: '', 'aria-hidden': 'true', draggable: 'false' }); el.append(img); }
      const src = `/emoji/${code}.png`;
      if (img.getAttribute('src') !== src) img.setAttribute('src', src);
      Object.assign(img.style, { position: 'absolute', left: '50%', transform: 'translateX(-50%)', pointerEvents: 'none',
        width: SIZE_EM * fs + 'px', height: SIZE_EM * fs + 'px', bottom: `calc(100% + ${GAP_EM * fs}px)` });   // above the first line of the text as drawn, like emojis.plan in the export
    } else if (img) img.remove();
  }
  el.style.opacity = op;
  el.style.filter = blurPx > .05 ? `blur(${blurPx.toFixed(1)}px)` : 'none';
  el.style.transform = `translate(-50%,-50%) translateY(${dyPx.toFixed(1)}px) rotate(${mv.rot}deg) scale(${scale * (c.sx ?? 1)},${scale * (c.sy ?? 1)})`;
}

// ---------- emojis over captions (same choice and place as the export: backend/app/emojis.py) ----------
let emojiWords = [], emojiCache = { ver: -1, p: null, plan: new Map() };
emojiMap().then(m => { emojiWords = m; emojiCache.ver = -1; });
function captionEmoji(c) {
  const ver = projectVersion();
  if (emojiCache.ver !== ver || emojiCache.p !== S.p) {
    emojiCache = { ver, p: S.p, plan: planEmojis(S.p.clips, S.p.captionStyle, emojiWords, id => { const tr = trackById(id); return !!tr && !tr.hidden; }) };
  }
  return emojiCache.plan.get(c.id) || null;
}

// ---------- render ----------
let tmCache = { ver: -1, p: null, fps: 0, map: null };
function transitions() {   // recomputed only when the project changed, not on every playback frame
  const ver = projectVersion(), f = fps();
  if (tmCache.ver !== ver || tmCache.p !== S.p || tmCache.fps !== f) tmCache = { ver, p: S.p, fps: f, map: transitionMap(S.p.clips, f) };
  return tmCache.map;
}
export function render() {
  if (!S.p) return;
  const t = S.t, order = S.p.tracks.map(x => x.id), live = new Set();
  const tm = transitions();
  for (const c of S.p.clips) {
    const tr = trackById(c.track); if (!tr) continue;
    const tin = tm.incoming.get(c.id) || null, tout = tm.outgoing.get(c.id) || null, ext = tout ? tout.dur : 0;
    if (!(t >= c.start - 1.2 && t <= endOf(c) + ext + .4)) continue;
    live.add(c.id);
    let n = nodes.get(c.id);
    if (!n) { n = create(c); nodes.set(c.id, n); }
    const active = t >= c.start - 1e-6 && t < endOf(c) + ext;
    const z = (order.length - order.indexOf(c.track)) * 10;
    if (c.type === 'video' || c.type === 'image') updateVisual(n, c, tr, t, active, z, tin, tout);
    else if (c.type === 'shape') updateShape(n, c, tr, t, active, z);
    else if (c.type === 'text' || c.type === 'caption') updateText(n, c, tr, t, active, z);
    if (n.media) syncMedia(n, c, tr, t, active, ext);
  }
  for (const [id, n] of nodes) if (!live.has(id)) { destroy(n); nodes.delete(id); }
  updateSel();
}

function updateSel() {
  const c = S.sel && clipById(S.sel), n = c && nodes.get(c.id);
  const ok = c && n && n.el.style && c.type !== 'audio' && n.el.style.display !== 'none' && S.t >= c.start && S.t < endOf(c);
  if (!ok) { selbox.style.display = 'none'; return; }
  const r = n.el.getBoundingClientRect(), w = wrap.getBoundingClientRect();
  Object.assign(selbox.style, { display: 'block', left: (r.left - w.left) + 'px', top: (r.top - w.top) + 'px', width: r.width + 'px', height: r.height + 'px' });
}

// ---------- reproducción ----------
let raf = 0, last = 0;
export function play() {
  if (S.playing || !S.p) return;
  if (S.t >= duration() - .05) S.t = 0;
  S.playing = true; last = performance.now(); emit('play'); loop();
}
export function pause() {
  if (!S.playing) return;
  S.playing = false; cancelAnimationFrame(raf); render(); emit('play');
}
export const toggle = () => S.playing ? pause() : play();
function loop() {
  raf = requestAnimationFrame(now => {
    if (!S.playing) return;
    const dt = Math.min(.1, (now - last) / 1000); last = now;
    S.t = Math.min(duration(), S.t + dt);
    render(); emit('time');
    if (S.t >= duration() - 1e-3) { pause(); return; }
    loop();
  });
}
export function seek(t) {
  S.t = clamp(t, 0, Math.max(duration(), 0));
  render(); emit('time');
}

// ---------- interacción en el escenario ----------
function hitTest(x, y) {
  const order = S.p.tracks.map(t => t.id);
  const cands = S.p.clips.filter(c => c.type !== 'audio' && S.t >= c.start && S.t < endOf(c) && nodes.get(c.id) && nodes.get(c.id).el.style.display !== 'none' && !(trackById(c.track) || {}).hidden);
  cands.sort((a, b) => (order.indexOf(a.track) - order.indexOf(b.track)) - (['text', 'caption'].includes(a.type) ? 100 : 0) + (['text', 'caption'].includes(b.type) ? 100 : 0));
  for (const c of cands) { const r = nodes.get(c.id).el.getBoundingClientRect(); if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) return c; }
  return null;
}
let drag = null;
stage.addEventListener('pointerdown', e => {
  if (!S.p) return;
  const c = hitTest(e.clientX, e.clientY);
  if (!c) { select(null); updateSel(); return; }
  select(c.id); updateSel();
  if ((trackById(c.track) || {}).locked) return;
  const rel = S.t - c.start;
  drag = { mode: 'move', id: c.id, x0: e.clientX, y0: e.clientY, cx: baseValue(c, 'x', rel), cy: baseValue(c, 'y', rel) };
  window.addEventListener('pointermove', onMove); window.addEventListener('pointerup', onUp);
});
const HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
selbox.replaceChildren(...HANDLES.map(k => h('i', { class: 'h ' + k, 'data-h': k })));
selbox.addEventListener('pointerdown', e => {
  const k = e.target.dataset && e.target.dataset.h; if (!k) return;
  e.stopPropagation(); e.preventDefault();
  const c = clipById(S.sel); if (!c || (trackById(c.track) || {}).locked) return;
  const r = selbox.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
  drag = { mode: 'resize', k, id: c.id, x0: e.clientX, y0: e.clientY, cx, cy, d0: Math.hypot(e.clientX - cx, e.clientY - cy) || 1, rw: r.width, rh: r.height,
    c0: { x: baseValue(c, 'x', S.t - c.start), y: baseValue(c, 'y', S.t - c.start), scale: baseValue(c, 'scale', S.t - c.start) || 1, sx: c.sx ?? 1, sy: c.sy ?? 1, frame: { w: (c.frame || {}).w ?? 1, h: (c.frame || {}).h ?? 1 }, shape: c.shape ? { ...c.shape } : null } };
  window.addEventListener('pointermove', onMove); window.addEventListener('pointerup', onUp);
});
// Estira un solo eje anclando el borde opuesto. axis 'x' | 'y'; sign +1 (este/sur) o -1 (oeste/norte)
function stretch(c, d, axis, sign, delta) {
  const horiz = axis === 'x', S0 = horiz ? SW : SH, c0 = d.c0;
  const cur = horiz ? d.rw : d.rh, nw = Math.max(18, cur + sign * delta), ratio = nw / cur;
  if (c.type === 'video' || c.type === 'image') {
    const base = (horiz ? c0.frame.w : c0.frame.h);
    c.frame = { ...(c.frame || { w: 1, h: 1 }), w: c.frame ? c.frame.w : 1, h: c.frame ? c.frame.h : 1 };
    c.frame[horiz ? 'w' : 'h'] = +clamp(base * ratio, .05, 4).toFixed(4);
  } else if (c.type === 'shape') {
    c.shape[horiz ? 'w' : 'h'] = +clamp(c0.shape[horiz ? 'w' : 'h'] * ratio, .005, 4).toFixed(4);
  } else {
    c[horiz ? 'sx' : 'sy'] = +clamp((horiz ? c0.sx : c0.sy) * ratio, .2, 5).toFixed(3);
  }
  const shift = sign * (nw - cur) / 2 / S0;
  setMotionProp(c, horiz ? 'x' : 'y', +((horiz ? c0.x : c0.y) + shift).toFixed(4), S.t - c.start);
}
function onMove(e) {
  if (!drag) return;
  const c = clipById(drag.id); if (!c) return;
  if (!drag.snapped) { snapshot(); drag.snapped = true; }  // undo entry only once something actually changes
  if (drag.mode === 'move') {
    let x = drag.cx + (e.clientX - drag.x0) / SW, y = drag.cy + (e.clientY - drag.y0) / SH;
    if (Math.abs(x - .5) < .012) x = .5;
    if (Math.abs(y - .5) < .012) y = .5;
    setMotionProp(c, 'x', +x.toFixed(4), S.t - c.start); setMotionProp(c, 'y', +y.toFixed(4), S.t - c.start);
  } else if (drag.mode === 'resize') {
    const k = drag.k, dx = e.clientX - drag.x0, dy = e.clientY - drag.y0, corner = k.length === 2;
    const c0 = drag.c0;
    if (corner && !e.shiftKey) {            // esquinas: agrandar/achicar manteniendo la forma
      setMotionProp(c, 'scale', +clamp(c0.scale * Math.hypot(e.clientX - drag.cx, e.clientY - drag.cy) / drag.d0, .05, 8).toFixed(3), S.t - c.start);
    } else {                                 // bordes (o Shift + esquina): estirar libre
      setMotionProp(c, 'x', c0.x, S.t - c.start); setMotionProp(c, 'y', c0.y, S.t - c.start); c.frame = c.frame ? { ...c.frame, ...c0.frame } : c.frame;
      if (k.includes('e') || k.includes('w')) stretch(c, drag, 'x', k.includes('e') ? 1 : -1, dx);
      if (k.includes('n') || k.includes('s')) stretch(c, drag, 'y', k.includes('s') ? 1 : -1, dy);
    }
  }
  touch('preview');   // the 'project' listener below renders once; a second render() here doubled the work of every move
}
function onUp() { drag = null; window.removeEventListener('pointermove', onMove); window.removeEventListener('pointerup', onUp); emit('inspect-refresh'); }

on('project', d => { if (S.p && S.p.aspect !== lastAspect) fit(); else render(); });
on('select', () => updateSel());
$('#tp-guides').addEventListener('click', e => { stage.classList.toggle('show-guides'); e.currentTarget.classList.toggle('on'); });
