import sqlite3
from contextlib import closing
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
CREATE TABLE IF NOT EXISTS caption_styles(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, data TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def _conn():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def init_db():
    with closing(_conn()) as c:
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
