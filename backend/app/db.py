import json
import sqlite3
from contextlib import closing, contextmanager
from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, kind TEXT DEFAULT 'video', source_type TEXT, source_url TEXT,
  path TEXT, proxy_path TEXT, duration_ms INTEGER, width INTEGER, height INTEGER, fps REAL, has_audio INTEGER,
  transcribed INTEGER DEFAULT 0, detected_language TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS words(
  id INTEGER PRIMARY KEY AUTOINCREMENT, asset_id INTEGER, start_ms INTEGER, end_ms INTEGER, text TEXT, prob REAL);
CREATE INDEX IF NOT EXISTS idx_words ON words(asset_id,start_ms);
CREATE TABLE IF NOT EXISTS segments(
  id INTEGER PRIMARY KEY AUTOINCREMENT, asset_id INTEGER, start_ms INTEGER, end_ms INTEGER, text TEXT, confidence REAL);
CREATE INDEX IF NOT EXISTS idx_segs ON segments(asset_id,start_ms);
CREATE TABLE IF NOT EXISTS projects(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, data TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS ai_clips(
  id INTEGER PRIMARY KEY AUTOINCREMENT, asset_id INTEGER, start_ms INTEGER, end_ms INTEGER, title TEXT,
  total INTEGER, label TEXT, parts_json TEXT, reasons_json TEXT, text TEXT, batch INTEGER,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS exports(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, name TEXT, file_path TEXT, width INTEGER, height INTEGER,
  fps REAL, duration_ms INTEGER, size_bytes INTEGER, warning TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT, status TEXT DEFAULT 'queued', progress REAL DEFAULT 0,
  message TEXT, error TEXT, result TEXT, retry_data TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS project_snapshots(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER NOT NULL, revision INTEGER, name TEXT, data TEXT NOT NULL,
  reason TEXT NOT NULL, label TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_snapshots ON project_snapshots(project_id,id);
CREATE TABLE IF NOT EXISTS styles(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL, data TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS caption_styles(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, data TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def _conn():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with closing(_conn()) as c:
        c.execute("PRAGMA journal_mode=WAL")  # stored in the database file: set once here, not on every connection
        c.executescript(SCHEMA)
        asset_columns = {row[1] for row in c.execute("PRAGMA table_info(assets)")}
        if "detected_language" not in asset_columns:
            c.execute("ALTER TABLE assets ADD COLUMN detected_language TEXT")
        job_columns = {row[1] for row in c.execute("PRAGMA table_info(jobs)")}
        if "retry_data" not in job_columns:
            c.execute("ALTER TABLE jobs ADD COLUMN retry_data TEXT")
        project_columns = {row[1] for row in c.execute("PRAGMA table_info(projects)")}
        if "revision" not in project_columns:
            c.execute("ALTER TABLE projects ADD COLUMN revision INTEGER NOT NULL DEFAULT 0")
        # Retry payloads are only useful while a job can still be retried.
        c.execute("UPDATE jobs SET retry_data=NULL WHERE status NOT IN ('failed','interrupted','queued','running')")
        c.commit()


def recover_interrupted_jobs():
    """Mark jobs left queued/running by a previous process. Call only from the process that owns the server,
    never on import, or a second launch would break the jobs of the instance already running."""
    ex("UPDATE jobs SET status='interrupted',message='Interrumpido al cerrar la aplicación' WHERE status IN ('queued','running')")


def prune_old_jobs(days=30):
    """Finished jobs older than `days` are history nobody reads; active ones are never touched."""
    return ex_count("DELETE FROM jobs WHERE status IN ('done','failed','cancelled','interrupted','retried') "
                    "AND COALESCE(updated_at,created_at) < datetime('now', ?)", (f"-{int(days)} days",))


def q(sql, args=()):
    with closing(_conn()) as c:
        rows = [dict(r) for r in c.execute(sql, args).fetchall()]
        c.commit()
        return rows


def one(sql, args=()):
    r = q(sql, args)
    return r[0] if r else None


def ex(sql, args=()):
    with closing(_conn()) as c:
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid


def ex_count(sql, args=()):
    """Execute a write and return how many rows it changed (for compare-and-set updates)."""
    with closing(_conn()) as c:
        cur = c.execute(sql, args)
        c.commit()
        return cur.rowcount


# ---------- project saves and snapshots ----------
SNAPSHOT_EVERY_S = 300   # an automatic copy of the previous version at most this often
KEEP_AUTO = 30           # automatic copies kept per project
KEEP_RESTORE = 10        # "before restore" copies kept per project (own pool: restores never push out autos)
KEEP_MANUAL = 50         # versions saved by the user kept per project


@contextmanager
def _write_tx():
    """One IMMEDIATE transaction: concurrent writers wait instead of interleaving read and write."""
    c = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    c.row_factory = sqlite3.Row
    try:
        c.execute("BEGIN IMMEDIATE")  # a lock timeout here propagates as is: there is nothing to roll back
    except BaseException:
        c.close()
        raise
    try:
        yield c
        c.execute("COMMIT")
    except BaseException:
        c.execute("ROLLBACK")
        raise
    finally:
        c.close()


def _snapshot(c, row, reason, label=None):
    c.execute("INSERT INTO project_snapshots(project_id,revision,name,data,reason,label) VALUES(?,?,?,?,?,?)",
              (row["id"], row["revision"], row["name"], row["data"], reason, label))
    keep = {"auto": KEEP_AUTO, "restore": KEEP_RESTORE, "manual": KEEP_MANUAL}[reason]
    c.execute("DELETE FROM project_snapshots WHERE project_id=? AND reason=? AND id NOT IN "
              "(SELECT id FROM project_snapshots WHERE project_id=? AND reason=? ORDER BY id DESC LIMIT ?)",
              (row["id"], reason, row["id"], reason, keep))


def _changed(old_json, new_json):
    try:
        return json.loads(old_json) != json.loads(new_json)
    except (TypeError, ValueError):
        return True


def save_project(pid, name, data_json, revision=None):
    """Compare-and-set save. Returns ("ok", new_revision), ("conflict", current_revision) or ("missing", None).
    Before overwriting, keeps the previous version as an automatic snapshot when the last snapshot is old."""
    with _write_tx() as c:
        row = c.execute("SELECT id,name,data,revision FROM projects WHERE id=?", (pid,)).fetchone()
        if not row:
            return "missing", None
        if revision is not None and row["revision"] != revision:
            return "conflict", row["revision"]
        if _changed(row["data"], data_json):
            recent = c.execute("SELECT 1 FROM project_snapshots WHERE project_id=? AND created_at > datetime('now', ?)",
                               (pid, f"-{int(SNAPSHOT_EVERY_S)} seconds")).fetchone()
            if not recent or SNAPSHOT_EVERY_S <= 0:
                _snapshot(c, row, "auto")
        c.execute("UPDATE projects SET name=?, data=?, revision=revision+1, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                  (name, data_json, pid))
        return "ok", row["revision"] + 1


def create_snapshot(pid, label=None):
    with _write_tx() as c:
        row = c.execute("SELECT id,name,data,revision FROM projects WHERE id=?", (pid,)).fetchone()
        if not row:
            return None
        _snapshot(c, row, "manual", label)
        return c.execute("SELECT max(id) FROM project_snapshots WHERE project_id=?", (pid,)).fetchone()[0]


def delete_project(pid):
    with _write_tx() as c:
        c.execute("DELETE FROM projects WHERE id=?", (pid,))
        c.execute("DELETE FROM project_snapshots WHERE project_id=?", (pid,))


def restore_snapshot(pid, sid, revision):
    """Puts a snapshot back as the project's current version, keeping the replaced version as a snapshot.
    Returns ("ok", new_revision), ("conflict", current_revision) or ("missing", None)."""
    with _write_tx() as c:
        row = c.execute("SELECT id,name,data,revision FROM projects WHERE id=?", (pid,)).fetchone()
        snap = c.execute("SELECT name,data FROM project_snapshots WHERE id=? AND project_id=?", (sid, pid)).fetchone()
        if not row or not snap:
            return "missing", None
        if row["revision"] != revision:
            return "conflict", row["revision"]
        _snapshot(c, row, "restore", "Antes de restaurar")
        c.execute("UPDATE projects SET name=?, data=?, revision=revision+1, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                  (snap["name"], snap["data"], pid))
        return "ok", row["revision"] + 1


def replace_transcription(asset_id, segments, words, detected_language):
    with closing(_conn()) as c:
        try:
            c.execute("BEGIN IMMEDIATE")
            c.execute("DELETE FROM segments WHERE asset_id=?", (asset_id,))
            c.execute("DELETE FROM words WHERE asset_id=?", (asset_id,))
            c.executemany("INSERT INTO segments(asset_id,start_ms,end_ms,text,confidence) VALUES(?,?,?,?,?)", segments)
            c.executemany("INSERT INTO words(asset_id,start_ms,end_ms,text,prob) VALUES(?,?,?,?,?)", words)
            cur = c.execute("UPDATE assets SET transcribed=1, detected_language=? WHERE id=?", (detected_language, asset_id))
            if cur.rowcount != 1:
                raise RuntimeError("El medio ya no existe; no guardé la transcripción.")
            c.commit()
        except Exception:
            c.rollback()
            raise
