// Catalogue and argument validation of the edit tools the assistant can call. Pure: no DOM or store access.
import { FILTERS, VFX_TYPES } from './effects.js';
import { TEXT_STYLES } from './textstyles.js';
import { SFX_NAMES } from './sfx.js';

export const MAX_CALLS_PER_RUN = 40;
const MAX_TEXT_TOTAL = 20000, MAX_ID = 100, MAX_TIME = 36000;

// Mirrors CAPTION_PRESETS (ai.py) and ASPECTS (store.js); the node tests compare them.
const CAPTION_PRESET_IDS = ['clasico', 'sobrio', 'cine', 'documental', 'amarillo', 'karaoke', 'karaoke_cian', 'karaoke_verde', 'palabra_rosa',
  'ritmo', 'palabra_suave', 'neon', 'neon_verde', 'neon_rosa', 'aura', 'laser', 'caja', 'caja_amarilla', 'caja_roja', 'caja_verde', 'caja_azul',
  'minimal', 'fino', 'bloque', 'editorial', 'marco_blanco', 'marco_oscuro', 'marco_rosa', 'marco_violeta', 'impacto', 'pop', 'reel', 'directo',
  'meme', 'manuscrito'];
const ASPECT_IDS = ['9:16', '16:9', '1:1', '4:5', '3:4'];

const str = (description, maxLength = MAX_ID) => ({ type: 'string', description, maxLength });
const num = (description, minimum, maximum) => ({ type: 'number', description, minimum, maximum });
const oneOf = (values, description) => ({ type: 'string', enum: values, description });
const bool = description => ({ type: 'boolean', description });

const clipId = str('Id del clip.');
const timelineAt = description => num(`${description}, en segundos de la línea de tiempo.`, 0, MAX_TIME);

const tool = (name, description, properties, required = Object.keys(properties)) =>
  ({ name, description, parameters: { type: 'object', properties, required, additionalProperties: false } });

export const TOOLS = [
  tool('get_project', 'Devuelve los clips de la línea de tiempo con su id, tipo, pista, inicio y fin en segundos, el formato y el clip seleccionado. Usala antes de editar para conocer los ids.', {}),
  tool('split_clip', 'Corta un clip en dos en el segundo «at» de la línea de tiempo (no del video original).',
    { clip_id: clipId, at: timelineAt('Punto de corte') }),
  tool('delete_range', 'Borra de un clip el tramo entre «from» y «to», en segundos de la línea de tiempo, y cierra el hueco en su pista.',
    { clip_id: clipId, from: timelineAt('Inicio del tramo'), to: timelineAt('Fin del tramo') }),
  tool('remove_silences', 'Quita los silencios de un clip de video y cierra los huecos en todas las pistas.', { clip_id: clipId }),
  tool('remove_retakes', 'Quita las tomas repetidas de un clip de video (conserva la última). Transcribe el video si hace falta.', { clip_id: clipId }),
  tool('add_captions', 'Genera subtítulos a partir de la voz, para un clip o, sin «clip_id», para todos los videos.', { clip_id: clipId }, []),
  tool('set_caption_style', 'Cambia el estilo de todos los subtítulos y/o activa los emojis. Indicá «preset», «emojis» o ambos.',
    { preset: oneOf(CAPTION_PRESET_IDS, 'Estilo de subtítulos.'), emojis: bool('Agregar emojis a los subtítulos.') }, []),
  tool('add_text', 'Agrega un texto en pantalla en el segundo «at» de la línea de tiempo.',
    { text: str('Texto a mostrar.', 200), at: timelineAt('Momento en que aparece'), duration: num('Duración en segundos.', .2, 60),
      style: oneOf(TEXT_STYLES.map(s => s.id), 'Estilo del texto.'), position: oneOf(['top', 'middle', 'bottom'], 'Posición vertical: arriba, centro o abajo.') },
    ['text', 'at', 'duration', 'style']),
  tool('add_voiceover', 'Genera una voz en off local y la agrega en el segundo «at» de la línea de tiempo.',
    { text: str('Texto que dice la voz.', 5000), at: timelineAt('Momento en que empieza'),
      voice: str('Id de una voz descargada; sin él se usa la predeterminada.'), speed: num('Velocidad de la voz.', .5, 2) },
    ['text', 'at']),
  tool('add_sound_effect', 'Agrega un efecto de sonido en el segundo «at» de la línea de tiempo.',
    { name: oneOf(SFX_NAMES, 'Efecto de sonido.'), at: timelineAt('Momento en que suena') }),
  tool('auto_zoom', 'Hace zooms cortos en los momentos fuertes (gritos, risas, golpes) de un clip de video.',
    { clip_id: clipId, intensity: oneOf(['suave', 'medio', 'fuerte'], 'Intensidad del zoom.') }),
  tool('reframe_follow_speaker', 'Reencuadra un clip de video siguiendo a la persona que aparece.', { clip_id: clipId }),
  tool('clean_voice', 'Limpia la voz (menos ruido, más clara, volumen parejo) de un clip o, sin «clip_id», de todos los videos.', { clip_id: clipId }, []),
  tool('set_filter', 'Aplica un filtro de color a un clip de video o imagen («none» lo quita).',
    { clip_id: clipId, filter: oneOf(FILTERS.map(f => f.id), 'Filtro.') }),
  tool('set_effect', 'Aplica un efecto animado a un clip de video o imagen.',
    { clip_id: clipId, effect: oneOf(VFX_TYPES, 'Efecto.'), amount: num('Intensidad de 0 a 1.', 0, 1) }, ['clip_id', 'effect']),
  tool('set_speed', 'Cambia la velocidad de un clip de video o audio; su duración en la línea de tiempo se ajusta sola.',
    { clip_id: clipId, speed: num('Multiplicador de velocidad (1 es normal).', .25, 4) }),
  tool('set_fades', 'Pone los fundidos de entrada y salida de un clip, en segundos (0 los quita).',
    { clip_id: clipId, fade_in: num('Fundido de entrada en segundos.', 0, 2), fade_out: num('Fundido de salida en segundos.', 0, 2) }),
  tool('set_volume', 'Cambia el volumen de un clip o lo silencia. Indicá «volume», «mute» o ambos.',
    { clip_id: clipId, volume: num('Volumen: 1 es el original, 2 el doble.', 0, 2), mute: bool('Silenciar el clip.') }, ['clip_id']),
  tool('set_aspect', 'Cambia el formato (proporción) de todo el proyecto.', { aspect: oneOf(ASPECT_IDS, 'Proporción.') }),
  tool('set_layout', 'Acomoda un clip de video en el cuadro: llenar, ajustar o ajustar con fondo desenfocado.',
    { clip_id: clipId, layout: oneOf(['fill', 'fit', 'blur'], 'fill llena el cuadro, fit muestra todo, blur agrega fondo desenfocado.') }),
  tool('auto_pace', 'Corta un clip cada pocos segundos y alterna zooms para dar ritmo; no cambia la duración total.', { clip_id: clipId }),
  tool('select_clip', 'Selecciona un clip para que la persona lo vea.', { clip_id: clipId }),
  tool('read_transcript', 'Devuelve lo que se dice en un clip de video, frase por frase, con su inicio y fin en la línea de tiempo. Transcribe el video si hace falta.',
    { clip_id: clipId }),
  tool('find_scenes', 'Devuelve los cambios de escena (cortes de cámara) dentro de un clip de video, en segundos de la línea de tiempo.', { clip_id: clipId }),
  tool('find_strong_moments', 'Devuelve los momentos fuertes (gritos, risas, golpes) de un clip de video, en segundos de la línea de tiempo.', { clip_id: clipId }),
  tool('find_best_clips', 'Busca en un medio de la biblioteca los mejores momentos para publicar como clips cortos; devuelve título, inicio y fin en segundos del medio original y un puntaje.',
    { media_id: num('Id del medio (ver get_project).', 1, 1e9), count: num('Cuántos clips buscar.', 1, 10),
      min: num('Duración mínima de cada clip, en segundos.', 3, 600), max: num('Duración máxima de cada clip, en segundos.', 5, 900) }, ['media_id']),
  tool('add_clip', 'Agrega al final de la línea de tiempo un clip con el tramo «from»–«to» (segundos del medio original) de un medio de la biblioteca.',
    { media_id: num('Id del medio (ver get_project).', 1, 1e9), from: num('Inicio en el medio original, en segundos.', 0, MAX_TIME),
      to: num('Fin en el medio original, en segundos.', 0, MAX_TIME) }),
];

// Tools that only look; they are not listed as changes of the run.
export const READ_TOOLS = new Set(['get_project', 'read_transcript', 'find_scenes', 'find_strong_moments', 'find_best_clips']);

// Rules that involve two arguments; each returns an error message or nothing.
const CROSS_CHECKS = {
  delete_range: a => a.to <= a.from && '«to» tiene que ser mayor que «from».',
  add_clip: a => a.to - a.from < .5 && '«to» tiene que ser al menos medio segundo mayor que «from».',
  find_best_clips: a => a.min !== undefined && a.max !== undefined && a.max <= a.min && '«max» tiene que ser mayor que «min».',
  set_caption_style: a => a.preset === undefined && a.emojis === undefined && 'Indicá «preset» o «emojis».',
  set_volume: a => a.volume === undefined && a.mute === undefined && 'Indicá «volume» o «mute».',
};

const fail = error => ({ ok: false, error });

export function validateCall(name, args = {}) {
  const found = TOOLS.find(t => t.name === name);
  if (!found) return fail(`No existe la herramienta «${String(name).slice(0, 60)}».`);
  if (!args || typeof args !== 'object' || Array.isArray(args)) return fail('Los argumentos tienen que ser un objeto.');
  const total = Object.values(args).reduce((n, v) => n + (typeof v === 'string' ? v.length : 0), 0);
  if (total > MAX_TEXT_TOTAL) return fail(`Los textos no pueden sumar más de ${MAX_TEXT_TOTAL} caracteres.`);
  const { properties, required } = found.parameters, out = {};
  for (const [key, spec] of Object.entries(properties)) {
    const value = args[key];
    if (value === undefined || value === null || (typeof value === 'string' && !value.trim())) {
      if (required.includes(key)) return fail(`Falta el argumento «${key}».`);
      continue;
    }
    if (spec.type === 'number') {
      if (typeof value !== 'number' || !Number.isFinite(value)) return fail(`«${key}» tiene que ser un número.`);
      out[key] = Math.min(spec.maximum, Math.max(spec.minimum, value));
      continue;
    }
    if (spec.type === 'boolean') {
      if (typeof value !== 'boolean') return fail(`«${key}» tiene que ser verdadero o falso.`);
    } else {
      if (typeof value !== 'string') return fail(`«${key}» tiene que ser un texto.`);
      if (spec.enum && !spec.enum.includes(value)) return fail(`«${key}» tiene que ser uno de: ${spec.enum.join(', ')}.`);
      if (value.length > spec.maxLength) return fail(`«${key}» puede tener hasta ${spec.maxLength} caracteres.`);
    }
    out[key] = value;
  }
  const problem = CROSS_CHECKS[name] && CROSS_CHECKS[name](out);
  return problem ? fail(problem) : { ok: true, args: out };
}
