// Built-in sound effect library (synthesized by the server with FFmpeg) and which one suits a clip.
export const SFX_GROUPS = {
  'Efectos': { whoosh: 'Whoosh', pop: 'Pop', click: 'Clic', swoosh: 'Swoosh', ding: 'Ding',
    impact: 'Golpe grave', laser: 'Láser', static: 'Interferencia' },
  'Reacciones de meme': { boing: 'Resorte', fail: 'Fracaso', panic: 'Pánico', crickets: 'Grillos' },
};
export const SFX_LABELS = Object.assign({}, ...Object.values(SFX_GROUPS));
export const SFX_NAMES = Object.keys(SFX_LABELS);

// Suggested effect for a clip's entrance, or null when the clip has no animation or transition.
export function sfxFor(clip) {
  if (!clip) return null;
  if (clip.type === 'text') {
    const anim = clip.text?.anim;
    if (!anim || anim === 'none') return null;
    return anim === 'typewriter' ? 'click' : 'pop';
  }
  if ((clip.type === 'video' || clip.type === 'image') && clip.transIn?.type) return 'whoosh';
  return null;
}
