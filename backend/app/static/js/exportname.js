// Name the export dialog proposes: the media of the earliest video clip (the name the clip was created with),
// else the project's name.
export function defaultExportName(project, assets) {
  const video = (project.clips || []).filter(c => c.type === 'video' && c.asset != null).sort((a, b) => a.start - b.start)[0];
  const asset = video && (assets || []).find(a => a.id === video.asset);
  const fromAsset = asset && asset.name ? asset.name.replace(/\.[a-z0-9]{2,4}$/i, '').trim() : '';
  return fromAsset || (project.name || '').trim() || 'video';
}
