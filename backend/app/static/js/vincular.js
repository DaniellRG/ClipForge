import { api } from './api.js';
import { h, icon, modal, toast, confirmBox, labelFor } from './util.js';
import {
  YT_MAX_TITLE_CHARS,
  YT_MAX_DESCRIPTION_BYTES,
  utf8ByteLength,
  validatePublishDraft,
  zonedLocalToIso,
  formatJobDue,
  availableTimeZones,
} from './vincular_logic.js';

const LABELS = {
  queued: 'Programado localmente',
  sending: 'Enviando',
  accepted: 'Aceptado por la plataforma',
  unknown: 'Resultado sin confirmar',
  failed: 'No se pudo enviar',
  cancelled: 'Cancelado',
};
const PROVIDERS = { youtube: 'YouTube', facebook: 'Facebook' };
const SVG_NS = 'http://www.w3.org/2000/svg';
const svgEl = (tag, attrs = {}) => {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  return el;
};
function providerLogo(provider, size = 18) {
  if (provider !== 'youtube' && provider !== 'facebook') return null;
  const svg = svgEl('svg', {
    class: 'vincular-brand-logo',
    width: String(size),
    height: String(size),
    viewBox: '0 0 24 24',
    'aria-hidden': 'true',
    focusable: 'false',
  });
  if (provider === 'youtube') {
    svg.append(
      svgEl('rect', { x: '1', y: '4', width: '22', height: '16', rx: '4.5', fill: '#FF0000' }),
      svgEl('path', { d: 'M9.5 8.2L16.2 12L9.5 15.8Z', fill: '#FFFFFF' }),
    );
  } else {
    svg.append(
      svgEl('circle', { cx: '12', cy: '12', r: '11', fill: '#1877F2' }),
      svgEl('path', {
        d: 'M13.2 19.1V12.6H15.4L15.75 10.1H13.2V8.5C13.2 7.78 13.4 7.29 14.44 7.29H15.85V5.06C15.61 5.03 14.77 4.95 13.8 4.95C11.77 4.95 10.38 6.19 10.38 8.46V10.1H8.2V12.6H10.38V19.1Z',
        fill: '#FFFFFF',
      }),
    );
  }
  return svg;
}
const localTimeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

export function openVincular() {
  const body = h('div', { class: 'vincular' }, h('p', { class: 'hint', role: 'status' }, 'Cargando…'));
  modal({ title: 'Vincular', wide: true, body, actions: [{ label: 'Cerrar' }], onClose: () => { open = false; } });
  let open = true, current = null, exports = [], authLinks = {};
  const load = async () => {
    try {
      [current, exports] = await Promise.all([
        api('/api/vincular/state', { method: 'POST', body: {} }),
        api('/api/exports'),
      ]);
      if (open) draw();
    } catch (error) {
      if (open) body.replaceChildren(h('p', { class: 'hint', role: 'alert' }, error.message));
    }
  };
  const disconnect = async dest => {
    if (!await confirmBox('Desvincular cuenta', 'Se borra su autorización guardada y se cancelan los envíos que todavía esperan.', 'Desvincular')) return;
    try {
      await api('/api/vincular/disconnect', { body: { dest } });
      toast('Cuenta desvinculada.', 'ok');
      await load();
    } catch (error) {
      toast(error.message, 'err');
    }
  };
  const connect = async provider => {
    try {
      const result = await api('/api/vincular/connect', { body: { provider } });
      authLinks[provider] = result.url;
      draw();
    } catch (error) {
      toast(error.message, 'err');
    }
  };
  const draw = () => {
    if (!current) return;
    const content = [];
    if (current.show_hint) {
      content.push(h(
        'p',
        { class: 'hint vincular-hint', role: 'status' },
        'Vincular envía una copia del MP4 exportado; tu exportación local permanece en Descargas. Los horarios se procesan cuando ClipForge está abierta y, si la cierras, se reanudan al abrirla.',
      ));
      api('/api/vincular/hint-seen', { body: {} }).catch(() => {});
    }
    content.push(h(
      'p',
      { class: 'hint' },
      'Las pruebas automatizadas usan proveedores simulados. Esta ventana solo usa OAuth real cuando configuras tus apps oficiales, variables de entorno y permisos aprobados. TikTok queda para una próxima etapa.',
    ));
    for (const provider of Object.keys(PROVIDERS)) {
      const info = current.providers[provider] || {};
      const accounts = current.links.filter(link => link.provider === provider);
      const ready = !!info.configured && current.secure_storage;
      const missing = Array.isArray(info.missing_env) ? info.missing_env : [];
      const subtitle = ready
        ? 'OAuth local configurado; la plataforma aún puede exigir revisión o modo público.'
        : missing.length
          ? `Faltan variables: ${missing.join(', ')}`
          : 'Configura OAuth y el llavero del sistema para conectar.';
      const connectRow = h(
        'div',
        { class: 'row vincular-provider' },
        h('div', { class: 'vincular-provider-name' },
          h('div', { class: 'vincular-provider-title' }, providerLogo(provider, 20), h('b', {}, PROVIDERS[provider])),
          h('span', { class: 'small muted' }, subtitle),
          info.redirect_uri ? h('span', { class: 'small muted' }, `Redirect: ${info.redirect_uri}`) : null),
        h('span', { class: 'pill' + (ready ? ' ok' : '') }, ready ? 'Conexión real' : 'Sin configurar'),
        h('button', { class: 'btn sm', disabled: !ready, onClick: () => connect(provider) }, providerLogo(provider, 16), 'Vincular cuenta'),
      );
      content.push(connectRow);
      if (authLinks[provider]) {
        content.push(h('p', { class: 'hint' }, h('a', {
          class: 'btn sm pri',
          href: authLinks[provider],
          target: '_blank',
          rel: 'noopener noreferrer',
        }, providerLogo(provider, 16), `Continuar autorización de ${PROVIDERS[provider]}`)));
      }
      for (const account of accounts) {
        content.push(h(
          'div',
          { class: 'it vincular-account' },
          h('div', { class: 'it-ico', 'aria-hidden': 'true' }, providerLogo(provider, 20) || icon('link')),
          h('div', { class: 't' }, h('b', {}, account.name), h('span', { class: 'small muted' }, provider === 'youtube' ? 'Canal de YouTube' : 'Página de Facebook')),
          h('button', { class: 'btn sm', onClick: () => disconnect(account.dest) }, 'Desvincular'),
        ));
      }
    }
    const liveExports = exports.filter(item => item.exists);
    content.push(h(
      'div',
      { class: 'row mt vincular-actions' },
      h('span', { class: 'small muted' }, `${current.links.length} ${current.links.length === 1 ? 'destino vinculado' : 'destinos vinculados'}`),
      h('button', {
        class: 'btn pri',
        disabled: !liveExports.length || !current.links.length,
        onClick: () => openPublish(liveExports, current.links, async () => { await load(); }),
      }, 'Enviar una exportación'),
    ));
    if (current.jobs.length) {
      content.push(h('h4', { class: 'sec' }, 'Envíos'));
      for (const job of current.jobs.slice().reverse()) {
        const providerKey = job.dest.split(':')[0];
        content.push(h(
          'div',
          { class: `it vincular-job ${job.status}` },
          h('div', { class: 'it-ico', 'aria-hidden': 'true' }, providerLogo(providerKey, 20) || icon('upload')),
          h('div', { class: 't' },
            h('b', {}, `${job.name} · ${LABELS[job.status] || job.status}`),
            h('span', { class: 'small muted' }, `${PROVIDERS[providerKey] || job.dest} · ${formatJobDue(job)}${job.remote ? ` · ID ${job.remote}` : ''}`),
            job.error ? h('span', { class: `small ${job.status === 'failed' || job.status === 'unknown' ? 'vincular-error' : 'muted'}` }, job.error) : null),
          job.status === 'queued' ? h('button', {
            class: 'btn sm',
            onClick: async () => {
              try {
                await api('/api/vincular/cancel', { body: { export: job.export, dest: job.dest } });
                await load();
              } catch (error) {
                toast(error.message, 'err');
              }
            },
          }, 'Cancelar') : null,
        ));
      }
    }
    if (!current.secure_storage) {
      content.push(h('p', { class: 'hint vincular-error', role: 'alert' }, 'Este sistema no tiene un llavero compatible. Las autorizaciones no se guardan en archivos sin cifrar.'));
    }
    body.replaceChildren(...content);
  };
  load();
}

function openPublish(exports, links, onDone) {
  const selected = new Set();
  let titleDirty = false;
  const exportSelect = h('select', {}, exports.map(item => h('option', { value: item.id }, item.name)));
  const title = h('input', { type: 'text', maxlength: YT_MAX_TITLE_CHARS, value: exports[0]?.name || '' });
  const titleCount = h('span', { class: 'small muted' });
  const description = h('textarea', { maxlength: 5000, rows: 4 });
  const descCount = h('span', { class: 'small muted' });
  const privacy = h('select', {},
    [['private', 'Privado'], ['unlisted', 'No listado'], ['public', 'Público']].map(([value, label]) => h('option', { value }, label)));
  const schedule = h('input', { type: 'checkbox' });
  const when = h('input', { type: 'datetime-local', disabled: true });
  const localTz = localTimeZone();
  const tzSelect = h('select', { disabled: true },
    availableTimeZones(localTz).map(zone => h('option', { value: zone, selected: zone === localTz }, zone)));
  const confirm = h('input', { type: 'checkbox' });
  const confirmLabel = h('span', {});
  const validation = h('p', { class: 'small vincular-error', role: 'alert' });
  const send = h('button', {
    class: 'btn pri',
    disabled: true,
    onClick: async () => {
      const draftErrors = validatePublishDraft({ title: title.value, description: description.value, destinations: [...selected] });
      if (!selected.size || !confirm.checked || draftErrors.length) return;
      let scheduled;
      if (schedule.checked) {
        scheduled = zonedLocalToIso(when.value, tzSelect.value);
        if (!scheduled || Date.parse(scheduled) <= Date.now()) {
          return toast('Elige una fecha futura válida para la zona horaria seleccionada.', 'err');
        }
      }
      send.disabled = true;
      try {
        await api('/api/vincular/publish', {
          body: {
            export: Number(exportSelect.value),
            destinations: [...selected],
            title: title.value,
            description: description.value,
            privacy: privacy.value,
            confirmed: true,
            ...(scheduled ? { when: scheduled, timeZone: tzSelect.value } : {}),
          },
        });
        dialog.close();
        toast(scheduled ? 'Envíos programados localmente.' : 'Envíos en cola.', 'ok');
        await onDone();
      } catch (error) {
        toast(error.message, 'err');
        sync();
      }
    },
  }, 'Enviar ahora');

  const destinations = h('div', { class: 'vincular-destinations' });
  const drawDestinations = () => {
    destinations.replaceChildren(...links.map(link => {
      const input = h('input', {
        type: 'checkbox',
        checked: selected.has(link.dest),
        onChange: event => {
          if (event.target.checked) selected.add(link.dest);
          else selected.delete(link.dest);
          sync();
        },
      });
      return h('label', { class: 'vincular-choice' }, input, providerLogo(link.provider, 18), h('span', {}, PROVIDERS[link.provider] || link.provider, ' · ', link.name));
    }));
  };

  const sync = () => {
    const destList = [...selected];
    const hasYouTube = destList.some(dest => dest.startsWith('youtube:'));
    when.disabled = !schedule.checked;
    tzSelect.disabled = !schedule.checked;
    privacy.disabled = !hasYouTube;
    titleCount.textContent = `${title.value.length}/${YT_MAX_TITLE_CHARS}`;
    descCount.textContent = hasYouTube
      ? `${utf8ByteLength(description.value)}/${YT_MAX_DESCRIPTION_BYTES} bytes (YouTube)`
      : `${description.value.length}/5000`;
    const errors = destList.length ? validatePublishDraft({ title: title.value, description: description.value, destinations: destList }) : [];
    validation.textContent = errors.join(' ');
    validation.hidden = !errors.length;
    confirmLabel.textContent = destList.length
      ? `Confirmo enviar una copia a ${destList.length} ${destList.length === 1 ? 'destino' : 'destinos'}${schedule.checked ? ` (${tzSelect.value})` : ' ahora'}.`
      : 'Confirmo que quiero enviar este video a los destinos seleccionados.';
    send.textContent = schedule.checked ? 'Programar envíos' : 'Enviar ahora';
    send.disabled = !destList.length || !confirm.checked || errors.length > 0;
  };

  exportSelect.addEventListener('change', () => {
    if (!titleDirty) {
      const chosen = exports.find(item => String(item.id) === exportSelect.value);
      if (chosen) title.value = String(chosen.name || '').slice(0, YT_MAX_TITLE_CHARS);
    }
    sync();
  });
  title.addEventListener('input', () => { titleDirty = true; sync(); });
  description.addEventListener('input', sync);
  schedule.addEventListener('change', sync);
  tzSelect.addEventListener('change', sync);
  confirm.addEventListener('change', sync);

  const fields = [
    h('div', { class: 'vincular-field' }, labelFor('Exportación', exportSelect), exportSelect),
    h('div', { class: 'vincular-field' }, h('div', { class: 'row vincular-label-row' }, labelFor('Título', title), titleCount), title),
    h('div', { class: 'vincular-field' }, h('div', { class: 'row vincular-label-row' }, labelFor('Descripción', description), descCount), description),
    h('div', { class: 'vincular-field' }, labelFor('Privacidad para YouTube', privacy), privacy),
    h('p', { class: 'hint' }, 'Facebook publica en la Página; la visibilidad depende de la configuración de esa Página.'),
    h('div', { class: 'vincular-field' }, h('span', {}, 'Destinos'), destinations),
    h('label', { class: 'vincular-choice' }, schedule, h('span', {}, 'Programar envío localmente')),
    h('div', { class: 'row vincular-schedule' },
      h('div', { class: 'vincular-field' }, labelFor('Fecha y hora', when), when),
      h('div', { class: 'vincular-field' }, labelFor('Zona horaria', tzSelect), tzSelect)),
    h('label', { class: 'vincular-choice' }, confirm, confirmLabel),
    validation,
    h('p', { class: 'hint' }, 'Cada destino tiene su propio estado. Si el proveedor no confirma el resultado, el envío queda sin confirmar y ClipForge no lo repite automáticamente.'),
    send,
  ];
  const body = h('div', { class: 'vincular-publish' }, ...fields);
  drawDestinations();
  const dialog = modal({ title: 'Enviar exportación', wide: true, body, actions: [{ label: 'Cerrar' }] });
  sync();
}
