"""Local SQLite database for Doom memories, notes, and chat history."""

from __future__ import annotations

import datetime
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator

from src.config import APP_DATA_DIR, PROJECT_ROOT

DATA_DIR = APP_DATA_DIR
DB_PATH = DATA_DIR / "doom.db"
LEGACY_DATA_DIR = PROJECT_ROOT / "data"
LEGACY_MEMORY_FILE = LEGACY_DATA_DIR / "memory.json"

if not DB_PATH.exists() and (LEGACY_DATA_DIR / "doom.db").is_file():
    legacy_db = LEGACY_DATA_DIR / "doom.db"
    source = sqlite3.connect(f"{legacy_db.as_uri()}?mode=ro", uri=True)
    destination = sqlite3.connect(str(DB_PATH))
    try:
        source.backup(destination)
    except Exception:
        destination.close()
        source.close()
        DB_PATH.unlink(missing_ok=True)
        raise
    else:
        destination.close()
        source.close()


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


@contextmanager
def _connect(db_path: Path = DB_PATH) -> Generator[sqlite3.Connection, None, None]:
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

            CREATE TABLE IF NOT EXISTS workflows (
                name TEXT PRIMARY KEY COLLATE NOCASE,
                instructions TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ui_prefs (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message TEXT NOT NULL,
                due_at TEXT NOT NULL,
                repeat_minutes REAL NOT NULL DEFAULT 0,
                fired INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_reminders_pending_due
                ON reminders (fired, due_at);
            """
        )
        reminder_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(reminders)").fetchall()
        }
        if "repeat_minutes" not in reminder_columns:
            conn.execute(
                "ALTER TABLE reminders ADD COLUMN repeat_minutes REAL NOT NULL DEFAULT 0"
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


def db_load_prompt_memories(
    limit: int = 100,
    value_limit: int = 600,
    db_path: Path = DB_PATH,
) -> list[dict[str, str]]:
    """Load a bounded, recent subset of memories for model context."""
    count = max(1, min(200, int(limit)))
    value_chars = max(1, min(2000, int(value_limit)))
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT key, substr(value, 1, ?) AS value
            FROM memories
            ORDER BY updated_at DESC, key ASC
            LIMIT ?
            """,
            (value_chars + 1, count),
        ).fetchall()
        return [
            {
                "key": row["key"],
                "value": row["value"][:value_chars] + ("..." if len(row["value"]) > value_chars else ""),
            }
            for row in rows
        ]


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


def db_search_notes(
    query: str = "",
    limit: int = 20,
    db_path: Path = DB_PATH,
    content_limit: int | None = None,
) -> list[dict[str, Any]]:
    q = f"%{query.strip()}%"
    count = max(1, min(100, int(limit)))
    with _connect(db_path) as conn:
        content = "content" if content_limit is None else "substr(content, 1, ?)"
        selected = f"SELECT id, title, {content} AS content, tags, updated_at FROM notes"
        max_content = max(1, min(10000, int(content_limit or 1)))
        if query.strip():
            rows = conn.execute(
                f"{selected} WHERE title LIKE ? OR content LIKE ? OR tags LIKE ? ORDER BY id DESC LIMIT ?",
                ((max_content, q, q, q, count) if content_limit is not None else (q, q, q, count)),
            ).fetchall()
        else:
            rows = conn.execute(
                f"{selected} ORDER BY id DESC LIMIT ?",
                ((max_content, count) if content_limit is not None else (count,)),
            ).fetchall()
        return [dict(r) for r in rows]


def db_delete_note(note_id: int, db_path: Path = DB_PATH) -> bool:
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        return cur.rowcount > 0


# --- Workflows ---


def db_save_workflow(name: str, instructions: str, db_path: Path = DB_PATH) -> None:
    now = _utc_now()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO workflows (name, instructions, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                instructions = excluded.instructions,
                updated_at = excluded.updated_at
            """,
            (name.strip(), instructions.strip(), now),
        )


def db_list_workflows(limit: int = 50, db_path: Path = DB_PATH) -> list[dict[str, str]]:
    count = max(1, min(100, int(limit)))
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT name, instructions, updated_at FROM workflows ORDER BY updated_at DESC LIMIT ?",
            (count,),
        ).fetchall()
        return [dict(row) for row in rows]


def db_load_workflow(name: str, db_path: Path = DB_PATH) -> dict[str, str] | None:
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT name, instructions, updated_at FROM workflows WHERE name = ?",
            (name.strip(),),
        ).fetchone()
        return dict(row) if row else None


def db_delete_workflow(name: str, db_path: Path = DB_PATH) -> bool:
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM workflows WHERE name = ?", (name.strip(),))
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
    count = max(1, min(100, int(limit)))
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT role, content, created_at
            FROM chat_history
            WHERE content LIKE ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (q, count),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]


def db_clear_chat(db_path: Path = DB_PATH) -> None:
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM chat_history")


# --- UI Preferences ---


def db_get_pref(key: str, default: str = "", db_path: Path = DB_PATH) -> str:
    with _connect(db_path) as conn:
        row = conn.execute("SELECT value FROM ui_prefs WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def db_set_pref(key: str, value: str, db_path: Path = DB_PATH) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO ui_prefs (key, value)
            VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, str(value)),
        )


# --- Reminders ---


def db_add_reminder(
    message: str,
    due_at_iso: str,
    repeat_minutes: float = 0,
    db_path: Path = DB_PATH,
) -> int:
    now = _utc_now()
    repeat = max(0.0, min(10080.0, float(repeat_minutes)))
    with _connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO reminders (message, due_at, repeat_minutes, fired, created_at) VALUES (?, ?, ?, 0, ?)",
            (message.strip(), due_at_iso, repeat, now),
        )
        return int(cur.lastrowid)


def db_list_reminders(include_fired: bool = False, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        if include_fired:
            rows = conn.execute(
                "SELECT id, message, due_at, repeat_minutes, fired FROM reminders ORDER BY due_at ASC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, message, due_at, repeat_minutes, fired FROM reminders WHERE fired = 0 ORDER BY due_at ASC"
            ).fetchall()
        return [dict(r) for r in rows]


def db_pop_due_reminders(now_iso: str | None = None, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    cutoff = now_iso or _utc_now()
    now = datetime.datetime.fromisoformat(cutoff).astimezone(datetime.timezone.utc)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT id, message, due_at, repeat_minutes FROM reminders WHERE fired = 0 AND due_at <= ? ORDER BY due_at ASC",
            (cutoff,),
        ).fetchall()
        due: list[dict[str, Any]] = []
        for row in rows:
            due.append({"id": row["id"], "message": row["message"], "due_at": row["due_at"]})
            repeat = float(row["repeat_minutes"] or 0)
            if repeat > 0:
                scheduled = datetime.datetime.fromisoformat(row["due_at"]).astimezone(datetime.timezone.utc)
                interval = datetime.timedelta(minutes=repeat)
                missed_intervals = int((now - scheduled) // interval)
                next_due = scheduled + interval * (missed_intervals + 1)
                conn.execute(
                    "UPDATE reminders SET due_at = ? WHERE id = ?",
                    (next_due.isoformat(), row["id"]),
                )
            else:
                conn.execute("UPDATE reminders SET fired = 1 WHERE id = ?", (row["id"],))
        return due


def db_snooze_reminder(
    reminder_id: int,
    minutes: float,
    db_path: Path = DB_PATH,
) -> bool:
    delay = max(1.0, min(10080.0, float(minutes)))
    due_at = (
        datetime.datetime.now(datetime.timezone.utc)
        + datetime.timedelta(minutes=delay)
    ).isoformat()
    with _connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE reminders SET due_at = ?, fired = 0 WHERE id = ?",
            (due_at, reminder_id),
        )
        return cur.rowcount > 0


def db_cancel_reminder(reminder_id: int, db_path: Path = DB_PATH) -> bool:
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
        return cur.rowcount > 0
