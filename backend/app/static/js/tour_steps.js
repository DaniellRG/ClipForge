// Guided tour content and the rule that decides what to show. Pure: no DOM, tested with node --test.
// A step points at `target` (a CSS selector); without one it shows centered.

export const WELCOME = [
  { title: '¡Bienvenido a ClipForge Studio!', text: 'Te muestro en un minuto dónde está cada cosa. Podés saltar el tutorial cuando quieras y volver a verlo desde Ayuda.' },
  { target: '#library', title: 'Medios', text: 'Importá tus videos, audios e imágenes. Arrastralos a la línea de tiempo para empezar a editar.' },
  { target: '#rail', title: 'Herramientas', text: 'Acá cambiás de panel: Texto, Subtítulos, IA, Formas, Stickers, Escenas, Filtros, Efectos y más.' },
  { target: '#rail [data-tab="ai"]', title: 'IA', text: 'Busca los mejores momentos para clips, hace subtítulos automáticos, quita silencios y reencuadra el video.' },
  { target: '#preview', title: 'Vista previa', text: 'Mirá cómo queda. Tocá un elemento para moverlo o cambiarle el tamaño, y usá pantalla completa para verlo grande.' },
  { target: '#timeline', title: 'Línea de tiempo', text: 'Ordená los clips en pistas. Con S cortás en el cursor, arrastrás para mover y Ctrl+Z deshace.' },
  { target: '#inspector', title: 'Propiedades', text: 'Elegí un clip para cambiar su tamaño, velocidad, volumen, fundidos y efectos.' },
  { target: '#btn-assistant', title: 'Asistente de IA', text: 'Charlá con una IA sobre tus clips o pedile que los edite por vos: cortes, subtítulos, voz y más.' },
  { target: '#btn-export', title: 'Exportar', text: 'Cuando esté listo, exportá el video para TikTok, Reels o Shorts.' },
  { target: '#btn-help', title: 'Ayuda', text: 'Acá están los atajos de teclado y el botón para ver este tutorial otra vez. ¡Listo, a editar!' },
];

// News per feature release, shown once after updating. Maintenance releases have no entry, so nothing shows.
export const WHATS_NEW = {
  '1.0.24': [
    { target: '#btn-assistant', title: 'Nuevo: asistente de IA', text: 'Charlá sobre tus clips con Claude, GPT, Gemini, OpenRouter o gratis en tu PC con Ollama. Si le pedís que edite, corta, subtitula, pone voz y más; «Deshacer lo de la IA» revierte todo.' },
  ],
  '1.0.25': [
    { target: '#btn-assistant', title: 'Nuevo en el asistente', text: 'En la configuración elegís el modelo de una lista con los gratis marcados, y un círculo en el chat muestra cuántos tokens usa la conversación.' },
  ],
  '1.0.26': [
    { target: '#btn-help', title: 'Nuevo: tutorial', text: 'Ahora hay un recorrido por el programa. Volvé a verlo cuando quieras desde Ayuda → «Ver tutorial».' },
  ],
  '1.0.29': [
    { target: '#btn-export', title: 'Exportación simplificada', text: 'En Exportar y Descargas quitamos la vista previa de 15 s y la descarga redundante en escritorio. El video final queda centrado con «Abrir carpeta» en el pie.' },
    { target: '#rail [data-tab="sounds"]', title: 'Nuevo: biblioteca Sonidos', text: 'En la barra lateral izquierda, pestaña «Sonidos», tienes 12 efectos locales para escuchar, descargar en WAV e insertar en la línea de tiempo.' },
  ],
  '1.0.30': [
    { target: '#rail [data-tab="sounds"]', title: 'Sonidos renovados', text: 'Explora los efectos, escucha una muestra y descarga el WAV desde cada fila.' },
  ],
  '1.0.31': [
    { target: '#btn-export', title: 'Elige cómo exportar', text: 'En Exportar → Codificación, Automático intenta usar la GPU y puede reiniciar la exportación con la CPU si falla. Elige GPU o CPU para usar solo esa opción.' },
  ],
};

export function cmpVersion(a, b) {
  const pa = String(a).split('.').map(Number), pb = String(b).split('.').map(Number);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0);
    if (d) return d;
  }
  return 0;
}

// `state` = saved tour state or null; `before` = a version (or true) when the app was used before the tour existed.
export function tourFor(state, before, current) {
  if (!state && !before) return { kind: 'welcome', title: 'Tutorial', steps: WELCOME };
  const seen = state && state.seen ? state.seen : typeof before === 'string' ? before : current;
  const steps = Object.keys(WHATS_NEW)
    .filter(v => cmpVersion(v, seen) > 0 && cmpVersion(v, current) <= 0)
    .sort(cmpVersion)
    .flatMap(v => WHATS_NEW[v]);
  return steps.length ? { kind: 'new', title: `Novedades de la versión ${current}`, steps } : null;
}

export const doneState = current => ({ welcome: true, seen: current });
