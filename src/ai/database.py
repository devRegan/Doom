"""Local SQLite database for Doom memories, notes, and chat history."""

from __future__ import annotations

import datetime
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from src.config import PROJECT_ROOT

DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "doom.db"
LEGACY_MEMORY_FILE = DATA_DIR / "memory.json"


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


@contextmanager
def _connect(db_path: Path = DB_PATH) -> Iterator[sqlite3.Connection]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path = DB_PATH) -> None:
    """Create tables if they do not exist and migrate legacy memory.json if present."""
    with _connect(db_path) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS memories (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                tags TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )

        # One-time migration from legacy data/memory.json
        if db_path == DB_PATH and LEGACY_MEMORY_FILE.exists():
            count = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            if count == 0:
                try:
                    raw = json.loads(LEGACY_MEMORY_FILE.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        now = _utc_now()
                        conn.executemany(
                            "INSERT OR IGNORE INTO memories (key, value, updated_at) VALUES (?, ?, ?)",
                            [(str(k), str(v), now) for k, v in raw.items()],
                        )
                except Exception:
                    pass


init_db()


# --- Memories ---


def db_load_memories(db_path: Path = DB_PATH) -> dict[str, str]:
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT key, value FROM memories ORDER BY key ASC").fetchall()
        return {row["key"]: row["value"] for row in rows}


def db_save_memories(memories: dict[str, str], db_path: Path = DB_PATH) -> None:
    now = _utc_now()
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM memories")
        conn.executemany(
            "INSERT INTO memories (key, value, updated_at) VALUES (?, ?, ?)",
            [(str(k), str(v), now) for k, v in memories.items()],
        )


def db_upsert_memory(key: str, value: str, db_path: Path = DB_PATH) -> None:
    now = _utc_now()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO memories (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, now),
        )


def db_delete_memory(key: str, db_path: Path = DB_PATH) -> bool:
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM memories WHERE key = ?", (key,))
        return cur.rowcount > 0


# --- Notes ---


def db_save_note(title: str, content: str, tags: str = "", db_path: Path = DB_PATH) -> int:
    now = _utc_now()
    with _connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO notes (title, content, tags, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (title.strip(), content.strip(), tags.strip(), now, now),
        )
        return int(cur.lastrowid)


def db_search_notes(query: str = "", limit: int = 20, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    q = f"%{query.strip()}%"
    with _connect(db_path) as conn:
        if query.strip():
            rows = conn.execute(
                """
                SELECT id, title, content, tags, updated_at
                FROM notes
                WHERE title LIKE ? OR content LIKE ? OR tags LIKE ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (q, q, q, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, title, content, tags, updated_at FROM notes ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]


def db_delete_note(note_id: int, db_path: Path = DB_PATH) -> bool:
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        return cur.rowcount > 0


# --- Chat History ---


def db_append_chat(role: str, content: str, db_path: Path = DB_PATH) -> None:
    if not content.strip():
        return
    with _connect(db_path) as conn:
        conn.execute(
            "INSERT INTO chat_history (role, content, created_at) VALUES (?, ?, ?)",
            (role, content, _utc_now()),
        )


def db_load_recent_chat(limit: int = 16, db_path: Path = DB_PATH) -> list[dict[str, str]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT role, content FROM chat_history ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


def db_search_chat(query: str, limit: int = 12, db_path: Path = DB_PATH) -> list[dict[str, str]]:
    q = f"%{query.strip()}%"
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT role, content, created_at
            FROM chat_history
            WHERE content LIKE ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (q, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]


def db_clear_chat(db_path: Path = DB_PATH) -> None:
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM chat_history")
