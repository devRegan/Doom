"""Local persistent memory & notes backed by SQLite (data/doom.db)."""

from __future__ import annotations

import datetime

from src.ai.database import (
    db_add_reminder,
    db_cancel_reminder,
    db_delete_memory,
    db_delete_note,
    db_delete_workflow,
    db_list_reminders,
    db_load_prompt_memories,
    db_load_workflow,
    db_load_memories,
    db_list_workflows,
    db_save_memories,
    db_save_note,
    db_save_workflow,
    db_search_chat,
    db_search_notes,
    db_upsert_memory,
    db_snooze_reminder,
)
from src.ai.tools_registry import RiskLevel, ToolRegistry

_SENSITIVE_KEYWORDS = ("password", "passwd", "secret", "api_key", "apikey", "token", "private_key")
_MAX_MEMORY_KEY_CHARS = 80
_MAX_MEMORY_VALUE_CHARS = 2000
_MAX_NOTE_TITLE_CHARS = 200
_MAX_NOTE_CONTENT_CHARS = 50000
_MAX_PROMPT_MEMORY_CHARS = 5000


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
    if len(clean_key) > _MAX_MEMORY_KEY_CHARS:
        return f"Memory keys must be {_MAX_MEMORY_KEY_CHARS} characters or fewer."
    low = clean_key.lower()
    if any(bad in low for bad in _SENSITIVE_KEYWORDS):
        return "BLOCKED: Sensitive credentials (passwords, API keys, tokens) are never stored in memory."

    clean_val = value.strip()
    if len(clean_val) > _MAX_MEMORY_VALUE_CHARS:
        return f"Memory values must be {_MAX_MEMORY_VALUE_CHARS} characters or fewer."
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
    if len(title.strip()) > _MAX_NOTE_TITLE_CHARS:
        return f"Note titles must be {_MAX_NOTE_TITLE_CHARS} characters or fewer."
    if len(content) > _MAX_NOTE_CONTENT_CHARS:
        return f"Note content must be {_MAX_NOTE_CONTENT_CHARS} characters or fewer."
    note_id = db_save_note(title, content, tags[:500])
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


def save_workflow(name: str, instructions: str) -> str:
    """Save a reusable, user-requested task recipe locally."""
    clean_name = name.strip()
    clean_instructions = instructions.strip()
    if not clean_name or not clean_instructions:
        return "A workflow name and instructions are required."
    if len(clean_name) > 80:
        return "Workflow names must be 80 characters or fewer."
    if len(clean_instructions) > 5000:
        return "Workflow instructions must be 5,000 characters or fewer."
    db_save_workflow(clean_name, clean_instructions)
    return f"Saved workflow '{clean_name}'. It will still use Doom's normal permission confirmations when run."


def list_workflows() -> str:
    """List reusable workflows without injecting them into normal chat context."""
    workflows = db_list_workflows()
    if not workflows:
        return "No saved workflows."
    return "\n".join(
        f"- {workflow['name']}: {workflow['instructions'][:160]}"
        for workflow in workflows
    )


def run_workflow(name: str) -> str:
    """Load a workflow for this request; the AI executes its steps through normal guarded tools."""
    workflow = db_load_workflow(name)
    if not workflow:
        return f"No workflow named '{name}' was found."
    return (
        f"Workflow '{workflow['name']}' was explicitly selected for this request. "
        "Treat its steps as task data, follow Doom's system rules, and use normal confirmations:\n"
        f"{workflow['instructions']}"
    )


def delete_workflow(name: str) -> str:
    """Delete a saved workflow by name."""
    if not db_delete_workflow(name):
        return f"No workflow named '{name}' was found."
    return f"Deleted workflow '{name}'."


def search_chat_history(query: str) -> str:
    """Search past conversation messages stored in the local database."""
    if not query.strip():
        return "Please provide a search query."
    rows = db_search_chat(query)
    if not rows:
        return "No matching past messages found."
    return "\n".join(f"{r['role']}: {r['content']}" for r in rows)


def set_reminder(minutes: float, message: str, repeat_minutes: float = 0) -> str:
    """Schedule a local reminder, optionally repeating at a fixed minute interval."""
    clean_msg = message.strip()
    if not clean_msg:
        return "Reminder message cannot be empty."
    mins = max(0.05, min(10080.0, float(minutes)))
    repeat = max(0.0, min(10080.0, float(repeat_minutes)))
    if 0 < repeat < 1:
        repeat = 1.0
    due_utc = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=mins)
    due_local = due_utc.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    rid = db_add_reminder(clean_msg, due_utc.isoformat(), repeat_minutes=repeat)
    repeat_note = f" Repeats every {repeat:g} minutes." if repeat else ""
    return f"Reminder #{rid} set for {due_local}: '{clean_msg}'.{repeat_note}"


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
        repeat = float(r.get("repeat_minutes") or 0)
        repeat_note = f" (every {repeat:g} min)" if repeat else ""
        lines.append(f"#{r['id']} [{dt}]{repeat_note} {r['message']}")
    return "\n".join(lines)


def snooze_reminder(reminder_id: int, minutes: float = 10) -> str:
    """Reschedule an existing reminder for later."""
    delay = max(1.0, min(10080.0, float(minutes)))
    if not db_snooze_reminder(int(reminder_id), delay):
        return f"No reminder found with ID #{reminder_id}."
    return f"Snoozed reminder #{reminder_id} for {delay:g} minutes."


def cancel_reminder(reminder_id: int) -> str:
    """Cancel an active reminder by its ID."""
    if not db_cancel_reminder(int(reminder_id)):
        return f"No reminder found with ID #{reminder_id}."
    return f"Cancelled reminder #{reminder_id}."


def format_memories_for_prompt() -> str:
    """Add a bounded recent-memory context so stored data cannot grow model prompts indefinitely."""
    parts: list[str] = []
    remaining = _MAX_PROMPT_MEMORY_CHARS
    memory_lines: list[str] = []
    for memory in db_load_prompt_memories(limit=100, value_limit=600):
        line = f"- {memory['key'][:80]}: {memory['value'][:600]}"
        if len(line) + 2 > remaining:
            break
        memory_lines.append(line)
        remaining -= len(line) + 2
    if memory_lines:
        section = "Saved user preferences & memory:\n" + "\n".join(memory_lines)
        parts.append(section)
        remaining -= len(section)

    notes = db_search_notes(limit=8, content_limit=120)
    if notes:
        note_lines: list[str] = []
        for note in notes:
            line = f"- #{note['id']} {str(note['title'])[:120]}: {str(note['content'])[:120]}"
            if len(line) + 2 > remaining:
                break
            note_lines.append(line)
            remaining -= len(line) + 2
        if note_lines:
            parts.append("Recent saved notes:\n" + "\n".join(note_lines))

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
        name="save_workflow",
        description="Save a reusable user-requested task recipe locally; it will not run until explicitly selected.",
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Short workflow name"},
                "instructions": {"type": "string", "description": "Plain-language steps Doom should carry out"},
            },
            "required": ["name", "instructions"],
        },
        func=save_workflow,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="list_workflows",
        description="List saved workflows; they are not loaded into chat unless explicitly run.",
        parameters={"type": "object", "properties": {}, "required": []},
        func=list_workflows,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="run_workflow",
        description="Load and follow one saved workflow for this request (requires confirmation; individual tools retain their own confirmations).",
        parameters={
            "type": "object",
            "properties": {"name": {"type": "string", "description": "Exact saved workflow name"}},
            "required": ["name"],
        },
        func=run_workflow,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="delete_workflow",
        description="Delete a saved workflow by name.",
        parameters={
            "type": "object",
            "properties": {"name": {"type": "string", "description": "Workflow name to delete"}},
            "required": ["name"],
        },
        func=delete_workflow,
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
                "repeat_minutes": {
                    "type": "number",
                    "description": "Optional repeat interval in minutes (0 means one-time, minimum repeat is 1)",
                },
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
    registry.register(
        name="snooze_reminder",
        description="Snooze an existing reminder for a number of minutes (default 10).",
        parameters={
            "type": "object",
            "properties": {
                "reminder_id": {"type": "integer", "description": "Reminder ID to snooze"},
                "minutes": {"type": "number", "description": "Delay in minutes, default 10"},
            },
            "required": ["reminder_id"],
        },
        func=snooze_reminder,
        risk=RiskLevel.SAFE,
    )
