import { task, toast } from './util.js';
import { notifyJob } from './notifications.js';

export async function api(path, { method, body, form } = {}) {
  const opt = { method: method || (body || form ? 'POST' : 'GET'), headers: {} };
  if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
  if (form) opt.body = form;
  let r;
  try { r = await fetch(path, opt); } catch (e) { throw new Error('No puedo hablar con la app. ¿Sigue abierta la ventana de run.bat?'); }
  let data = null;
  try { data = await r.json(); } catch (e) { /* sin cuerpo */ }
  if (!r.ok) { const e = new Error((data && data.error) || `Error ${r.status}`); e.status = r.status; e.data = data; throw e; }
  return data;
}

export const cancelJob = id => api(`/api/jobs/${id}/cancel`, { method: 'POST', body: {} });

// Polls a job until it ends. Survives a few transient network errors; `t` (a task() card) gets a cancel button.
export function pollJob(id, onProg, t) {
  if (t && t.cancelable) t.cancelable(() => cancelJob(id).catch(e => toast(e.message, 'err')));
  let failures = 0;
  return new Promise((res, rej) => {
    const tick = async () => {
      let j;
      try { j = await api('/api/jobs/' + id); failures = 0; }
      catch (e) {
        if (e.status === 404 || ++failures > 5) return rej(e);
        return setTimeout(tick, 700 * failures);
      }
      onProg && onProg(j);
      if (j.status === 'done') { notifyJob(j); return res(j.result); }
      if (j.status === 'cancelled') { const e = new Error('Cancelado.'); e.cancelled = true; return rej(e); }
      if (j.status === 'failed' || j.status === 'interrupted') { notifyJob(j); return rej(new Error(j.error || 'Falló el trabajo')); }
      setTimeout(tick, 700);
    };
    tick();
  });
}

// Lanza un trabajo en el servidor y muestra su progreso. Devuelve el resultado.
export async function runJob(label, path, body, { silent = false } = {}) {
  const t = task(label);
  try {
    const { job_id } = await api(path, { method: 'POST', body });
    return await pollJob(job_id, j => t.update(j.progress, j.message), t);
  } catch (e) {
    if (!silent) toast(e.message, e.cancelled ? '' : 'err');
    throw e;
  } finally { t.done(); }
}
