// Stickers panel: downloadable packs (from /api/packs) and GIPHY search (through the server, which keeps the key).
// Standalone on purpose: everything it needs from the app is injected through `deps`, so the library tabs can mount it.
//   pStickers(container, { api, h, icon, toast, runJob, addAssetClip })
// `addAssetClip(assetId)` puts a library asset on the timeline (the parent decides how).

export const GIPHY_SIGNUP_URL = 'https://developers.giphy.com/';
const GIPHY_TYPES = ['gifs', 'stickers'];

// ---------- pure helpers ----------
const decimal = n => String(n >= 10 ? Math.round(n) : Math.round(n * 10) / 10).replace('.', ',');

export function formatSize(bytes) {
  if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes < 0) return '';
  const kb = bytes / 1024;
  if (kb < 1024) return `${bytes === 0 ? 0 : Math.max(1, Math.round(kb))} KB`;
  const mb = kb / 1024;
  if (mb < 1024) return `${decimal(mb)} MB`;
  return `${decimal(mb / 1024)} GB`;
}

export function giphySearchUrl({ q = '', type = 'gifs', offset = 0 } = {}) {
  const kind = GIPHY_TYPES.includes(type) ? type : 'gifs';
  const start = Math.max(0, Math.floor(Number(offset)) || 0);
  return `/api/giphy/search?q=${encodeURIComponent(String(q).trim())}&type=${kind}&offset=${start}`;
}

export function packState(pack) {
  if (pack && pack.installed) return 'installed';
  return pack && pack.available ? 'downloadable' : 'unavailable';
}

export function packMeta(pack) {
  return [formatSize(pack && pack.size_bytes), pack && pack.license, pack && pack.attribution].filter(Boolean).join(' · ');
}

export function canLoadMore(data) {
  return !!(data && data.results && data.results.length > 0 && data.next_offset < data.total);
}

export function validKeyFormat(key) {
  return /^[A-Za-z0-9]{16,64}$/.test(String(key || '').trim());
}

// ---------- panel ----------
// Lets the font pickers reload installed pack fonts (fonts.js listens for it).
const packsChanged = () => { if (typeof window !== 'undefined') window.dispatchEvent(new Event('packs-changed')); };

export function pStickers(container, deps) {
  const { api, h, icon, toast, runJob } = deps;
  const addClip = deps.addAssetClip || deps.importAsset;
  const packsBox = h('div', { class: 'stk-packs' });
  const giphyBox = h('div', { class: 'stk-giphy' });
  container.replaceChildren(
    h('div', { class: 'stk' },
      h('div', { class: 'stk-sec' }, h('div', { class: 'stk-title' }, 'Packs'), packsBox),
      h('div', { class: 'stk-sec' }, h('div', { class: 'stk-title' }, 'GIPHY'), giphyBox)));

  const guard = fn => async (...a) => { try { return await fn(...a); } catch (e) { if (!e.cancelled) toast(e.message, 'err'); } };

  const addImported = async (assetId) => {
    if (addClip) await addClip(assetId);
    toast('Agregado a la biblioteca', 'ok');
  };

  // ----- packs -----
  async function loadPacks() {
    let data;
    try { data = await api('/api/packs'); } catch (e) { packsBox.replaceChildren(h('div', { class: 'small muted' }, e.message)); return; }
    packsBox.replaceChildren(...(data.packs || []).map(packCard));
  }

  function packCard(pack) {
    const state = packState(pack);
    const head = h('div', { class: 'stk-card-head' },
      h('div', null, h('div', { class: 'stk-name' }, pack.label), h('div', { class: 'small muted' }, packMeta(pack))),
      state === 'installed'
        ? h('button', { class: 'btn sm', title: 'Borrar este pack', onClick: guard(async () => {
            if (globalThis.confirm && !globalThis.confirm(`¿Borrar el pack "${pack.label}"? Podés volver a descargarlo cuando quieras.`)) return;
            await api(`/api/packs/${pack.id}`, { method: 'DELETE' });
            toast('Pack borrado', 'ok');
            await loadPacks();
            packsChanged();
          }) }, icon('trash'), 'Borrar')
        : h('button', { class: 'btn sm primary', disabled: state !== 'downloadable', title: state === 'unavailable' ? 'Todavía no está publicado' : 'Descargar', onClick: guard(async () => {
            await runJob(`Descargando ${pack.label}`, `/api/packs/${pack.id}/download`, {});
            await loadPacks();
            packsChanged();
          }) }, icon('download'), state === 'unavailable' ? 'Próximamente' : 'Descargar'));
    const body = state === 'installed' ? installedItems(pack)
      : (pack.items_preview && pack.items_preview.length ? h('div', { class: 'small muted' }, pack.items_preview.join(' · ')) : null);
    return h('div', { class: 'stk-card' }, head, body);
  }

  function installedItems(pack) {
    if (pack.kind === 'fonts') {
      return h('div', { class: 'small muted' }, 'Instaladas: ' + (pack.items || []).map(i => i.name.replace(/\.(ttf|otf)$/i, '')).join(' · '));
    }
    return h('div', { class: 'stk-grid' }, (pack.items || []).map(item => h('button', {
      class: 'stk-item', title: item.name, onClick: guard(async () => {
        const { asset_id } = await api(`/api/packs/${pack.id}/items/${encodeURIComponent(item.name)}/import`, { method: 'POST', body: {} });
        await addImported(asset_id);
      }),
    }, h('img', { src: item.url, alt: item.name, loading: 'lazy' }))));
  }

  // ----- GIPHY -----
  const gs = { type: 'gifs', q: '', offset: 0, total: 0, results: [] };

  async function loadGiphy() {
    let status;
    try { status = await api('/api/giphy/status'); } catch (e) { giphyBox.replaceChildren(h('div', { class: 'small muted' }, e.message)); return; }
    giphyBox.replaceChildren(status.configured ? giphySearch(status) : giphyKeyForm());
  }

  function giphyKeyForm() {
    const input = h('input', { type: 'password', class: 'inp', placeholder: 'Pegá tu clave de GIPHY', autocomplete: 'off', spellcheck: 'false' });
    const save = guard(async () => {
      if (!validKeyFormat(input.value)) { toast('Esa clave no parece válida: son letras y números, sin espacios.', 'err'); return; }
      await api('/api/giphy/key', { method: 'POST', body: { key: input.value.trim() } });
      input.value = '';
      toast('Clave guardada', 'ok');
      await loadGiphy();
    });
    return h('div', { class: 'stk-key' },
      h('div', { class: 'small' }, 'Para buscar GIFs y stickers necesitás tu propia clave gratuita de GIPHY. ',
        h('a', { href: GIPHY_SIGNUP_URL, target: '_blank', rel: 'noopener noreferrer' }, 'developers.giphy.com'), '.'),
      h('div', { class: 'stk-row' }, input, h('button', { class: 'btn sm primary', onClick: save }, 'Guardar')),
      h('div', { class: 'small muted' }, 'La clave se guarda solo en esta PC y nunca sale de la app.'));
  }

  function giphySearch(status) {
    const grid = h('div', { class: 'stk-grid' });
    const more = h('button', { class: 'btn sm', onClick: guard(() => run(true)) }, 'Ver más');
    const note = h('div', { class: 'small muted' });
    const input = h('input', { type: 'search', class: 'inp', placeholder: 'Buscar en GIPHY', onKeydown: e => { if (e.key === 'Enter') guard(() => run(false))(); } });
    const toggle = GIPHY_TYPES.map(t => h('button', {
      class: 'btn sm' + (gs.type === t ? ' active' : ''), 'aria-pressed': String(gs.type === t),
      onClick: () => { gs.type = t; toggle.forEach((b, i) => { const on = GIPHY_TYPES[i] === t; b.classList.toggle('active', on); b.setAttribute('aria-pressed', String(on)); }); if (gs.q) guard(() => run(false))(); },
    }, t === 'gifs' ? 'GIFs' : 'Stickers'));

    async function run(append) {
      const q = append ? gs.q : input.value.trim();
      if (!q) { toast('Escribí qué querés buscar.', 'err'); return; }
      const data = await api(giphySearchUrl({ q, type: gs.type, offset: append ? gs.offset : 0 }));
      gs.q = q; gs.offset = data.next_offset; gs.total = data.total;
      gs.results = append ? gs.results.concat(data.results) : data.results;
      grid.replaceChildren(...gs.results.map(r => h('button', { class: 'stk-item', title: r.title || 'GIF', onClick: guard(() => importGif(r)) },
        h('img', { src: r.preview, alt: r.title || 'GIF', loading: 'lazy' }))));
      note.textContent = gs.results.length ? '' : 'No encontré nada. Probá con otra palabra.';
      more.hidden = !canLoadMore({ results: gs.results, next_offset: gs.offset, total: gs.total });
    }

    async function importGif(r) {
      const res = await runJob('Importando de GIPHY', '/api/giphy/import', { id: r.id, type: gs.type });
      await addImported(res.asset_id);
    }

    more.hidden = true;
    return h('div', { class: 'stk-search' },
      h('div', { class: 'stk-row' }, input, h('button', { class: 'btn sm primary', onClick: guard(() => run(false)) }, icon('search'), 'Buscar')),
      h('div', { class: 'stk-row' }, ...toggle),
      note, grid, more,
      h('div', { class: 'stk-foot small muted' }, status.attribution || 'Powered by GIPHY', ' · ',
        h('button', { class: 'linkbtn', onClick: guard(async () => { await api('/api/giphy/key', { method: 'DELETE' }); await loadGiphy(); }) }, 'Quitar mi clave')));
  }

  const ready = Promise.all([loadPacks(), loadGiphy()]);
  return { ready, refresh: () => Promise.all([loadPacks(), loadGiphy()]) };
}
