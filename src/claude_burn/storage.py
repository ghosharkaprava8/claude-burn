"""SQLite history storage for claude-burn sessions."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from claude_burn.config import data_dir, db_path
from claude_burn.models import StoredSession


SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    project TEXT NOT NULL DEFAULT '',
    last_seen TEXT NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
    cache_read_tokens INTEGER NOT NULL DEFAULT 0,
    turn_count INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0.0,
    is_estimated INTEGER NOT NULL DEFAULT 1,
    transcript_path TEXT NOT NULL DEFAULT '',
    last_turn_input_tokens INTEGER NOT NULL DEFAULT 0,
    last_turn_output_tokens INTEGER NOT NULL DEFAULT 0,
    last_turn_cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
    last_turn_cache_read_tokens INTEGER NOT NULL DEFAULT 0,
    last_turn_model TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sessions_last_seen ON sessions(last_seen DESC);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def _resolve_path(path: Optional[Path]) -> Path:
    return path or db_path()


_LAST_TURN_COLUMNS = [
    ("last_turn_input_tokens", "INTEGER NOT NULL DEFAULT 0"),
    ("last_turn_output_tokens", "INTEGER NOT NULL DEFAULT 0"),
    ("last_turn_cache_creation_tokens", "INTEGER NOT NULL DEFAULT 0"),
    ("last_turn_cache_read_tokens", "INTEGER NOT NULL DEFAULT 0"),
    ("last_turn_model", "TEXT NOT NULL DEFAULT ''"),
    ("summary", "TEXT NOT NULL DEFAULT ''"),
]


def _migrate(conn: sqlite3.Connection) -> None:
    cur = conn.execute("PRAGMA table_info(sessions)")
    existing = {row[1] for row in cur.fetchall()}
    for col, decl in _LAST_TURN_COLUMNS:
        if col not in existing:
            conn.execute(f"ALTER TABLE sessions ADD COLUMN {col} {decl}")


def init_db(path: Optional[Path] = None) -> Path:
    p = _resolve_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(p)) as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.commit()
    return p


@contextmanager
def connect(path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    p = _resolve_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p))
    try:
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.row_factory = sqlite3.Row
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert_session(s: StoredSession, path: Optional[Path] = None) -> None:
    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO sessions (
                session_id, project, last_seen, model,
                input_tokens, output_tokens, cache_creation_tokens, cache_read_tokens,
                turn_count, cost_usd, is_estimated, transcript_path,
                last_turn_input_tokens, last_turn_output_tokens,
                last_turn_cache_creation_tokens, last_turn_cache_read_tokens, last_turn_model,
                summary
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                project = excluded.project,
                last_seen = excluded.last_seen,
                model = excluded.model,
                input_tokens = excluded.input_tokens,
                output_tokens = excluded.output_tokens,
                cache_creation_tokens = excluded.cache_creation_tokens,
                cache_read_tokens = excluded.cache_read_tokens,
                turn_count = excluded.turn_count,
                cost_usd = excluded.cost_usd,
                is_estimated = excluded.is_estimated,
                transcript_path = excluded.transcript_path,
                last_turn_input_tokens = excluded.last_turn_input_tokens,
                last_turn_output_tokens = excluded.last_turn_output_tokens,
                last_turn_cache_creation_tokens = excluded.last_turn_cache_creation_tokens,
                last_turn_cache_read_tokens = excluded.last_turn_cache_read_tokens,
                last_turn_model = excluded.last_turn_model,
                summary = excluded.summary
            """,
            (
                s.session_id, s.project, s.last_seen, s.model,
                s.input_tokens, s.output_tokens, s.cache_creation_tokens, s.cache_read_tokens,
                s.turn_count, s.cost_usd, 1 if s.is_estimated else 0, s.transcript_path,
                s.last_turn_input_tokens, s.last_turn_output_tokens,
                s.last_turn_cache_creation_tokens, s.last_turn_cache_read_tokens, s.last_turn_model,
                s.summary,
            ),
        )


def _row_to_session(r: sqlite3.Row) -> StoredSession:
    return StoredSession(
        session_id=r["session_id"],
        project=r["project"],
        last_seen=r["last_seen"],
        model=r["model"],
        input_tokens=r["input_tokens"],
        output_tokens=r["output_tokens"],
        cache_creation_tokens=r["cache_creation_tokens"],
        cache_read_tokens=r["cache_read_tokens"],
        turn_count=r["turn_count"],
        cost_usd=r["cost_usd"],
        is_estimated=bool(r["is_estimated"]),
        transcript_path=r["transcript_path"],
        last_turn_input_tokens=r["last_turn_input_tokens"] if "last_turn_input_tokens" in r.keys() else 0,
        last_turn_output_tokens=r["last_turn_output_tokens"] if "last_turn_output_tokens" in r.keys() else 0,
        last_turn_cache_creation_tokens=r["last_turn_cache_creation_tokens"] if "last_turn_cache_creation_tokens" in r.keys() else 0,
        last_turn_cache_read_tokens=r["last_turn_cache_read_tokens"] if "last_turn_cache_read_tokens" in r.keys() else 0,
        last_turn_model=r["last_turn_model"] if "last_turn_model" in r.keys() else "",
        summary=r["summary"] if "summary" in r.keys() else "",
    )


def get_session(session_id: str, path: Optional[Path] = None) -> Optional[StoredSession]:
    with connect(path) as conn:
        cur = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,))
        row = cur.fetchone()
    return _row_to_session(row) if row else None


def latest_session(path: Optional[Path] = None) -> Optional[StoredSession]:
    with connect(path) as conn:
        cur = conn.execute("SELECT * FROM sessions ORDER BY last_seen DESC LIMIT 1")
        row = cur.fetchone()
    return _row_to_session(row) if row else None


def sessions_since(iso_start: str, path: Optional[Path] = None) -> list[StoredSession]:
    with connect(path) as conn:
        cur = conn.execute(
            "SELECT * FROM sessions WHERE last_seen >= ? ORDER BY last_seen DESC",
            (iso_start,),
        )
        rows = cur.fetchall()
    return [_row_to_session(r) for r in rows]


def all_sessions(path: Optional[Path] = None) -> list[StoredSession]:
    with connect(path) as conn:
        cur = conn.execute("SELECT * FROM sessions ORDER BY last_seen DESC")
        rows = cur.fetchall()
    return [_row_to_session(r) for r in rows]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def set_meta(key: str, value: str, path: Optional[Path] = None) -> None:
    with connect(path) as conn:
        conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def get_meta(key: str, path: Optional[Path] = None) -> Optional[str]:
    with connect(path) as conn:
        cur = conn.execute("SELECT value FROM meta WHERE key = ?", (key,))
        row = cur.fetchone()
    return row["value"] if row else None
