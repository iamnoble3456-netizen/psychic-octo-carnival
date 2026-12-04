"""SQLite state machine + job log for clips."""
import hashlib
import json
import sqlite3
import time
from pathlib import Path

from config import settings as S

SCHEMA = """
CREATE TABLE IF NOT EXISTS clips(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT, source_id TEXT, title TEXT, creator TEXT, url TEXT,
  license TEXT, attribution TEXT, path TEXT, sha256 TEXT UNIQUE,
  duration REAL, state TEXT, notes TEXT, created REAL, updated REAL,
  UNIQUE(source, source_id)
);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, clip_id INTEGER, ts REAL, kind TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS downloads(day TEXT, source TEXT, n INTEGER, PRIMARY KEY(day, source));
CREATE TABLE IF NOT EXISTS metrics(
  id INTEGER PRIMARY KEY AUTOINCREMENT, post_id INTEGER, taken_at TEXT, views INTEGER, likes INTEGER, comments INTEGER,
  avg_view_pct REAL, avg_view_sec REAL, subs_gained INTEGER
);
CREATE TABLE IF NOT EXISTS bumper_history(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, idx INTEGER, folder TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS bgm_history(id INTEGER PRIMARY KEY AUTOINCREMENT, track TEXT, folder TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS ingest_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, source TEXT, query TEXT, page INTEGER,
  found INTEGER, new INTEGER, verified INTEGER, held INTEGER);
CREATE TABLE IF NOT EXISTS posts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, folder TEXT UNIQUE, title TEXT, clip_ids TEXT,
  state TEXT DEFAULT 'DRAFT', scheduled_at TEXT, youtube_id TEXT, error TEXT, created REAL, updated REAL
);
"""


def conn() -> sqlite3.Connection:
    S.WORK.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(S.DB_PATH)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def downloads_today(c, source: str) -> int:
    r = c.execute("SELECT n FROM downloads WHERE day=date('now') AND source=?", (source,)).fetchone()
    return r["n"] if r else 0


def bump_downloads(c, source: str):
    c.execute("INSERT INTO downloads(day,source,n) VALUES(date('now'),?,1) "
              "ON CONFLICT(day,source) DO UPDATE SET n=n+1", (source,))


def log_event(c, clip_id, kind, detail=""):
    c.execute("INSERT INTO events(clip_id,ts,kind,detail) VALUES(?,?,?,?)",
              (clip_id, time.time(), kind, detail))


def set_state(c, clip_id: int, state: str, note: str = ""):
    assert state in S.STATES, state
    c.execute("UPDATE clips SET state=?, updated=? WHERE id=?", (state, time.time(), clip_id))
    log_event(c, clip_id, "state", f"{state} {note}".strip())
    c.commit()


def add_clip(c, *, source, source_id, title, creator, url, license, attribution, path, duration):
    """Insert clip; returns (id, created_bool). Dedupes on (source,source_id) and sha256."""
    row = c.execute("SELECT id FROM clips WHERE source=? AND source_id=?", (source, source_id)).fetchone()
    if row:
        return row["id"], False
    digest = sha256_file(Path(path))
    dup = c.execute("SELECT id FROM clips WHERE sha256=?", (digest,)).fetchone()
    if dup:
        return dup["id"], False
    now = time.time()
    cur = c.execute(
        "INSERT INTO clips(source,source_id,title,creator,url,license,attribution,path,sha256,duration,state,created,updated)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (source, source_id, title, creator, url, license, attribution, str(path), digest, duration, "DISCOVERED", now, now))
    c.commit()
    return cur.lastrowid, True


def agent_inbox(kind: str, message: str, **extra):
    S.LOGS.mkdir(parents=True, exist_ok=True)
    with open(S.AGENT_INBOX, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time(), "kind": kind, "message": message, **extra}) + "\n")
