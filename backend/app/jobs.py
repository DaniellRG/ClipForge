import json, threading, traceback
from .db import ex, one

_LOCK = threading.Lock()  # un trabajo pesado a la vez (cola simple)


def start_job(type_, fn, retry_data=None):
    jid = ex("INSERT INTO jobs(type,status,message,retry_data) VALUES(?,?,?,?)",
             (type_, "queued", "En cola", json.dumps(retry_data) if retry_data is not None else None))

    def upd(progress=None, message=None):
        ex("UPDATE jobs SET progress=COALESCE(?,progress), message=COALESCE(?,message), updated_at=CURRENT_TIMESTAMP WHERE id=?",
           (None if progress is None else round(progress, 1), message, jid))
    upd.job_id = jid

    def run():
        with _LOCK:
            try:
                ex("UPDATE jobs SET status='running', message='Trabajando…' WHERE id=?", (jid,))
                res = fn(upd)
                ex("UPDATE jobs SET status='done', progress=100, message='Listo', result=? WHERE id=?", (json.dumps(res), jid))
            except Exception as e:
                traceback.print_exc()
                ex("UPDATE jobs SET status='failed', error=?, message='Error' WHERE id=?", (str(e), jid))

    threading.Thread(target=run, daemon=True).start()
    return jid


def set_retry_data(jid, data):
    ex("UPDATE jobs SET retry_data=? WHERE id=?", (json.dumps(data), jid))


def get_job(jid):
    j = one("SELECT * FROM jobs WHERE id=?", (jid,))
    if j:
        j.pop("retry_data", None)
    if j and j.get("result"):
        j["result"] = json.loads(j["result"])
    return j
