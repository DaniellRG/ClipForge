import json, threading, traceback
from .db import ex, ex_count, one, q

_LOCK = threading.Lock()  # un trabajo pesado a la vez (cola simple)
_CANCEL = {}  # job id -> threading.Event, only while the job is queued or running
_CURRENT = threading.local()  # cancel event of the job running on this thread (read by run_ffmpeg)
TERMINAL = ("done", "failed", "cancelled", "interrupted", "retried")


class JobCancelled(Exception):
    """Raised at a cancellation checkpoint (progress update or FFmpeg poll)."""


def cancel_requested():
    event = getattr(_CURRENT, "event", None)
    return bool(event and event.is_set())


def current_event():
    """Cancel event of the job running on this thread, or None outside jobs."""
    return getattr(_CURRENT, "event", None)


def check_cancelled():
    if cancel_requested():
        raise JobCancelled("Cancelado por el usuario")


# A bug or a broken install, not something the app wrote for the user: the console keeps the traceback.
_INTERNAL_ERRORS = (NameError, TypeError, AttributeError, LookupError, ArithmeticError, AssertionError)


def _public_error(e):
    """Text of a failed job for the user: messages the app raises are kept, Python's own are replaced."""
    if isinstance(e, ImportError):
        return f"Falta un componente de ClipForge{f' ({e.name})' if e.name else ''}. Volvé a instalar la aplicación."
    if isinstance(e, _INTERNAL_ERRORS):
        return "Ocurrió un error interno. Revisá la consola de la aplicación para ver los detalles."
    return str(e)


def start_job(type_, fn, retry_data=None, cleanup=None, lock=None):
    """lock: serialises this job on a lock of its own instead of the shared heavy-job lock (e.g. a download)."""
    run_lock = lock or _LOCK
    jid = ex("INSERT INTO jobs(type,status,message,retry_data) VALUES(?,?,?,?)",
             (type_, "queued", "En cola", json.dumps(retry_data) if retry_data is not None else None))
    event = threading.Event()
    _CANCEL[jid] = event

    def upd(progress=None, message=None):
        if event.is_set():
            raise JobCancelled("Cancelado por el usuario")
        ex("UPDATE jobs SET progress=COALESCE(?,progress), message=COALESCE(?,message), updated_at=CURRENT_TIMESTAMP WHERE id=?",
           (None if progress is None else round(progress, 1), message, jid))
    upd.job_id = jid

    def run_cleanup():
        if cleanup:
            try:
                cleanup()
            except Exception:
                traceback.print_exc()

    def run():
        with run_lock:
            try:
                # Compare-and-set: a job cancelled while queued is never started.
                if event.is_set() or not ex_count("UPDATE jobs SET status='running', message='Trabajando…' WHERE id=? AND status='queued'", (jid,)):
                    run_cleanup()
                    return
                _CURRENT.event = event
                res = fn(upd)
                ex("UPDATE jobs SET status='done', progress=100, message='Listo', result=?, retry_data=NULL WHERE id=?",
                   (json.dumps(res), jid))
            except Exception as e:
                if not event.is_set():
                    traceback.print_exc()
                run_cleanup()  # before publishing the terminal state, so pollers never see leftovers
                if event.is_set():
                    ex("UPDATE jobs SET status='cancelled', message='Cancelado', retry_data=NULL, updated_at=CURRENT_TIMESTAMP WHERE id=?", (jid,))
                else:
                    ex("UPDATE jobs SET status='failed', error=?, message='Error' WHERE id=?", (_public_error(e), jid))
            finally:
                _CURRENT.event = None
                _CANCEL.pop(jid, None)

    threading.Thread(target=run, daemon=True).start()
    return jid


def cancel_job(jid):
    """Request cancellation. Returns 'cancelled', 'cancelling', 'finished' or None (unknown job)."""
    event = _CANCEL.get(jid)
    if event is None:
        return "finished" if one("SELECT id FROM jobs WHERE id=?", (jid,)) else None
    event.set()
    if ex_count("UPDATE jobs SET status='cancelled', message='Cancelado', retry_data=NULL, updated_at=CURRENT_TIMESTAMP "
                "WHERE id=? AND status='queued'", (jid,)):
        return "cancelled"
    return "cancelling"


def cancel_jobs_of_type(type_):
    """Cancel every queued or running job of a type (e.g. the auto preview when an export starts). Returns how many."""
    n = 0
    for row in q("SELECT id FROM jobs WHERE type=? AND status IN ('queued','running')", (type_,)):
        if cancel_job(row["id"]) in ("cancelled", "cancelling"):
            n += 1
    return n


def claim_retry(jid):
    """Atomically retire a failed/interrupted job so it can be retried exactly once."""
    return bool(ex_count("UPDATE jobs SET status='retried', message='Reintentado' WHERE id=? AND status IN ('failed','interrupted')", (jid,)))


def set_retry_data(jid, data):
    ex("UPDATE jobs SET retry_data=? WHERE id=?", (json.dumps(data), jid))


def get_job(jid):
    j = one("SELECT * FROM jobs WHERE id=?", (jid,))
    if j:
        j.pop("retry_data", None)
    if j and j.get("result"):
        j["result"] = json.loads(j["result"])
    return j
