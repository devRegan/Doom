"""Local persistent memory & notes backed by SQLite (data/doom.db)."""

from __future__ import annotations

import datetime

from src.ai.database import (
    db_add_reminder,
    db_cancel_reminder,
    db_delete_memory,
    db_delete_note,
    db_list_reminders,
    db_load_memories,
    db_save_memories,
    db_save_note,
    db_search_chat,
    db_search_notes,
    db_upsert_memory,
)
from src.ai.tools_registry import RiskLevel, ToolRegistry

_SENSITIVE_KEYWORDS = ("password", "passwd", "secret", "api_key", "apikey", "token", "private_key")


def load_memories() -> dict[str, str]:
    """Load all saved memories from the local database."""
    return db_load_memories()


def save_memories(memories: dict[str, str]) -> None:
    """Persist memories dictionary to the local database."""
    db_save_memories(memories)


def remember_fact(key: str, value: str) -> str:
    """Save or update a user preference or fact locally."""
    clean_key = key.strip()
    if not clean_key:
        return "Memory key cannot be empty."
    low = clean_key.lower()
    if any(bad in low for bad in _SENSITIVE_KEYWORDS):
        return "BLOCKED: Sensitive credentials (passwords, API keys, tokens) are never stored in memory."

    clean_val = value.strip()
    db_upsert_memory(clean_key, clean_val)
    return f"Remembered '{clean_key}' = '{clean_val}'."


def recall_memories() -> str:
    """Return all saved memories as formatted text."""
    memories = load_memories()
    if not memories:
        return "No memories saved yet."
    return "\n".join(f"- {k}: {v}" for k, v in memories.items())


def forget_fact(key: str) -> str:
    """Delete a saved memory by key."""
    if not db_delete_memory(key):
        return f"No memory found for '{key}'."
    return f"Forgot '{key}'."


def save_note(title: str, content: str, tags: str = "") -> str:
    """Save a structured note to the local SQLite database."""
    if not title.strip() or not content.strip():
        return "Both title and content are required to save a note."
    note_id = db_save_note(title, content, tags)
    return f"Saved note #{note_id}: '{title.strip()}'."


def search_notes(query: str = "") -> str:
    """Search saved notes in the local SQLite database (or list recent notes if query is empty)."""
    rows = db_search_notes(query)
    if not rows:
        return "No matching notes found."
    lines = []
    for r in rows:
        tag_str = f" [{r['tags']}]" if r.get("tags") else ""
        lines.append(f"#{r['id']} | {r['title']}{tag_str}: {r['content']}")
    return "\n".join(lines)


def delete_note(note_id: int) -> str:
    """Delete a saved note by ID."""
    if not db_delete_note(int(note_id)):
        return f"No note found with ID #{note_id}."
    return f"Deleted note #{note_id}."


def search_chat_history(query: str) -> str:
    """Search past conversation messages stored in the local database."""
    if not query.strip():
        return "Please provide a search query."
    rows = db_search_chat(query)
    if not rows:
        return "No matching past messages found."
    return "\n".join(f"{r['role']}: {r['content']}" for r in rows)


def set_reminder(minutes: float, message: str) -> str:
    """Schedule a local reminder that notifies the user after N minutes."""
    clean_msg = message.strip()
    if not clean_msg:
        return "Reminder message cannot be empty."
    mins = max(0.05, min(10080.0, float(minutes)))
    due_utc = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=mins)
    due_local = due_utc.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    rid = db_add_reminder(clean_msg, due_utc.isoformat())
    return f"Reminder #{rid} set for {due_local}: '{clean_msg}'."


def list_reminders() -> str:
    """List all upcoming active reminders."""
    rows = db_list_reminders(include_fired=False)
    if not rows:
        return "No upcoming reminders."
    lines = []
    for r in rows:
        try:
            dt = datetime.datetime.fromisoformat(r["due_at"]).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            dt = r["due_at"]
        lines.append(f"#{r['id']} [{dt}] {r['message']}")
    return "\n".join(lines)


def cancel_reminder(reminder_id: int) -> str:
    """Cancel an active reminder by its ID."""
    if not db_cancel_reminder(int(reminder_id)):
        return f"No reminder found with ID #{reminder_id}."
    return f"Cancelled reminder #{reminder_id}."


def format_memories_for_prompt() -> str:
    """Format memories and recent notes for inclusion in the system prompt."""
    parts: list[str] = []
    memories = load_memories()
    if memories:
        lines = "\n".join(f"- {k}: {v}" for k, v in memories.items())
        parts.append(f"Saved user preferences & memory:\n{lines}")

    notes = db_search_notes(limit=8)
    if notes:
        note_lines = "\n".join(f"- #{n['id']} {n['title']}: {n['content'][:120]}" for n in notes)
        parts.append(f"Recent saved notes:\n{note_lines}")

    return ("\n\n" + "\n\n".join(parts)) if parts else ""


def register_memory_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="remember_fact",
        description="Remember a user preference, nickname, or fact in the local database (never store passwords/keys).",
        parameters={
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "Short label (e.g. 'preferred_browser', 'music_taste')"},
                "value": {"type": "string", "description": "Value to remember"},
            },
            "required": ["key", "value"],
        },
        func=remember_fact,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="recall_memories",
        description="View all saved user preferences and memories from the local database.",
        parameters={"type": "object", "properties": {}, "required": []},
        func=recall_memories,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="forget_fact",
        description="Delete a saved memory by its key.",
        parameters={
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "Memory key to remove"},
            },
            "required": ["key"],
        },
        func=forget_fact,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="save_note",
        description="Save a note, todo, or structured info to the local SQLite database.",
        parameters={
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short note title"},
                "content": {"type": "string", "description": "Note body"},
                "tags": {"type": "string", "description": "Optional comma-separated tags"},
            },
            "required": ["title", "content"],
        },
        func=save_note,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="search_notes",
        description="Search saved notes in the local database (leave query empty to list recent notes).",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Optional search keyword"},
            },
            "required": [],
        },
        func=search_notes,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="delete_note",
        description="Delete a saved note from the local database by its ID number.",
        parameters={
            "type": "object",
            "properties": {
                "note_id": {"type": "integer", "description": "Note ID (e.g. 1)"},
            },
            "required": ["note_id"],
        },
        func=delete_note,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="search_chat_history",
        description="Search past conversation messages stored in the local database.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Keyword to search in past chats"},
            },
            "required": ["query"],
        },
        func=search_chat_history,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="set_reminder",
        description="Schedule a desktop reminder/timer for N minutes from now.",
        parameters={
            "type": "object",
            "properties": {
                "minutes": {"type": "number", "description": "Minutes until the reminder fires (e.g. 5 or 0.5)"},
                "message": {"type": "string", "description": "Reminder message to display"},
            },
            "required": ["minutes", "message"],
        },
        func=set_reminder,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="list_reminders",
        description="List all pending reminders stored in the local database.",
        parameters={"type": "object", "properties": {}, "required": []},
        func=list_reminders,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="cancel_reminder",
        description="Cancel a scheduled reminder by its ID.",
        parameters={
            "type": "object",
            "properties": {
                "reminder_id": {"type": "integer", "description": "Reminder ID to cancel"},
            },
            "required": ["reminder_id"],
        },
        func=cancel_reminder,
        risk=RiskLevel.SAFE,
    )
