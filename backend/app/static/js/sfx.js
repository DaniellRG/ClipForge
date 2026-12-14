// Built-in sound effect library (synthesized by the server with FFmpeg) and which one suits a clip.
export const SFX_NAMES = ['whoosh', 'pop', 'click', 'swoosh', 'ding'];
export const SFX_LABELS = { whoosh: 'Whoosh', pop: 'Pop', click: 'Clic', swoosh: 'Swoosh', ding: 'Ding' };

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
