import { task, toast } from './util.js';

export async function api(path, { method, body, form } = {}) {
  const opt = { method: method || (body || form ? 'POST' : 'GET'), headers: {} };
  if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
  if (form) opt.body = form;
  let r;
  try { r = await fetch(path, opt); } catch (e) { throw new Error('No puedo hablar con la app. ¿Sigue abierta la ventana de run.bat?'); }
  let data = null;
  try { data = await r.json(); } catch (e) { /* sin cuerpo */ }
  if (!r.ok) throw new Error((data && data.error) || `Error ${r.status}`);
  return data;
}

export function pollJob(id, onProg) {
  return new Promise((res, rej) => {
    const tick = async () => {
      try {
        const j = await api('/api/jobs/' + id);
        onProg && onProg(j);
        if (j.status === 'done') return res(j.result);
        if (j.status === 'failed') return rej(new Error(j.error || 'Falló el trabajo'));
        setTimeout(tick, 700);
      } catch (e) { rej(e); }
    };
    tick();
  });
}

// Lanza un trabajo en el servidor y muestra su progreso. Devuelve el resultado.
export async function runJob(label, path, body, { silent = false } = {}) {
  const t = task(label);
  try {
    const { job_id } = await api(path, { method: 'POST', body });
    return await pollJob(job_id, j => t.update(j.progress, j.message));
  } catch (e) {
    if (!silent) toast(e.message, 'err');
    throw e;
  } finally { t.done(); }
}
