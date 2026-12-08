"""SQLite storage with FTS5 full-text search.

Schema
------
meetings(id, title, source, started_at, ended_at, language)
segments(id, meeting_id, start_s, end_s, speaker, text)
notes(meeting_id, kind, content, created_at)
segments_fts  -- external-content FTS5 index over segments.text
"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meetings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    source      TEXT NOT NULL DEFAULT 'live',
    started_at  TEXT NOT NULL,
    ended_at    TEXT,
    language    TEXT
);

CREATE TABLE IF NOT EXISTS segments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    start_s    REAL NOT NULL,
    end_s      REAL NOT NULL,
    speaker    TEXT,
    text       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_segments_meeting ON segments(meeting_id, start_s);

CREATE TABLE IF NOT EXISTS notes (
    meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (meeting_id, kind)
);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS segments_fts
USING fts5(text, content='segments', content_rowid='id');

CREATE TRIGGER IF NOT EXISTS segments_ai AFTER INSERT ON segments BEGIN
    INSERT INTO segments_fts(rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS segments_ad AFTER DELETE ON segments BEGIN
    INSERT INTO segments_fts(segments_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
CREATE TRIGGER IF NOT EXISTS segments_au AFTER UPDATE ON segments BEGIN
    INSERT INTO segments_fts(segments_fts, rowid, text) VALUES ('delete', old.id, old.text);
    INSERT INTO segments_fts(rowid, text) VALUES (new.id, new.text);
END;
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class SegmentRow:
    id: int
    meeting_id: int
    start_s: float
    end_s: float
    speaker: str | None
    text: str


@dataclass(frozen=True)
class SearchHit:
    segment: SegmentRow
    meeting_title: str
    snippet: str


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # The HUD feeds audio from a worker thread; serialise access with a lock
        # instead of opening a connection per thread.
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._init_schema()

    # -- lifecycle ----------------------------------------------------------
    def _init_schema(self) -> None:
        try:
            self._conn.executescript(SCHEMA)
            self._conn.executescript(FTS_SCHEMA)
            self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self._conn.commit()
        except sqlite3.OperationalError as exc:
            if "fts5" in str(exc).lower():
                raise RuntimeError(
                    "this Python's SQLite was built without FTS5; use a standard "
                    "python.org / distro build of Python 3.10-3.12"
                ) from exc
            raise

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    # -- meetings -----------------------------------------------------------
    def create_meeting(self, title: str, source: str = "live", started_at: str | None = None) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO meetings (title, source, started_at) VALUES (?, ?, ?)",
                (title, source, started_at or utcnow()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def end_meeting(self, meeting_id: int, language: str | None = None) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE meetings SET ended_at = ?, language = COALESCE(?, language) WHERE id = ?",
                (utcnow(), language, meeting_id),
            )
            self._conn.commit()

    def get_meeting(self, meeting_id: int) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM meetings WHERE id = ?", (meeting_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_meetings(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT m.*, (SELECT COUNT(*) FROM segments s WHERE s.meeting_id = m.id) AS segment_count "
                "FROM meetings m ORDER BY m.started_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    # -- segments -----------------------------------------------------------
    def add_segment(
        self,
        meeting_id: int,
        start_s: float,
        end_s: float,
        text: str,
        speaker: str | None = None,
    ) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO segments (meeting_id, start_s, end_s, speaker, text) VALUES (?, ?, ?, ?, ?)",
                (meeting_id, start_s, end_s, speaker, text),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def segments(self, meeting_id: int) -> list[SegmentRow]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM segments WHERE meeting_id = ? ORDER BY start_s", (meeting_id,)
            ).fetchall()
        return [
            SegmentRow(r["id"], r["meeting_id"], r["start_s"], r["end_s"], r["speaker"], r["text"])
            for r in rows
        ]

    def transcript_text(self, meeting_id: int) -> str:
        return "\n".join(seg.text for seg in self.segments(meeting_id))

    # -- notes --------------------------------------------------------------
    def set_note(self, meeting_id: int, kind: str, content: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO notes (meeting_id, kind, content, created_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(meeting_id, kind) DO UPDATE SET content = excluded.content, "
                "created_at = excluded.created_at",
                (meeting_id, kind, content, utcnow()),
            )
            self._conn.commit()

    def get_note(self, meeting_id: int, kind: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT content FROM notes WHERE meeting_id = ? AND kind = ?", (meeting_id, kind)
            ).fetchone()
        return row["content"] if row else None

    # -- search -------------------------------------------------------------
    def search(self, query: str, limit: int = 20) -> list[SearchHit]:
        query = query.strip()
        if not query:
            return []
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT s.*, m.title AS meeting_title,
                       snippet(segments_fts, 0, '[', ']', '…', 12) AS snippet
                FROM segments_fts
                JOIN segments s ON s.id = segments_fts.rowid
                JOIN meetings m ON m.id = s.meeting_id
                WHERE segments_fts MATCH ?
                ORDER BY bm25(segments_fts)
                LIMIT ?
                """,
                (_fts_query(query), limit),
            ).fetchall()
        return [
            SearchHit(
                segment=SegmentRow(
                    r["id"], r["meeting_id"], r["start_s"], r["end_s"], r["speaker"], r["text"]
                ),
                meeting_title=r["meeting_title"],
                snippet=r["snippet"],
            )
            for r in rows
        ]


def _fts_query(raw: str) -> str:
    """Turn free text into a safe FTS5 AND query with prefix matching."""
    tokens = [tok for tok in "".join(c if c.isalnum() else " " for c in raw).split() if tok]
    if not tokens:
        return '""'
    return " AND ".join(f'"{tok}"*' for tok in tokens)
