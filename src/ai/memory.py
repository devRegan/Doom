"""Local persistent memory for user preferences, nicknames, and facts."""

from __future__ import annotations

import json
from pathlib import Path

from src.ai.tools_registry import RiskLevel, ToolRegistry
from src.config import PROJECT_ROOT

DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
MEMORY_FILE = DATA_DIR / "memory.json"

_SENSITIVE_KEYWORDS = ("password", "passwd", "secret", "api_key", "apikey", "token", "private_key")


def load_memories() -> dict[str, str]:
    """Load all saved memories from disk."""
    if not MEMORY_FILE.exists():
        return {}
    try:
        data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    except Exception:
        pass
    return {}


def save_memories(memories: dict[str, str]) -> None:
    """Persist memories dictionary to disk."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MEMORY_FILE.write_text(
        json.dumps(memories, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def remember_fact(key: str, value: str) -> str:
    """Save or update a user preference or fact locally."""
    clean_key = key.strip()
    if not clean_key:
        return "Memory key cannot be empty."
    low = clean_key.lower()
    if any(bad in low for bad in _SENSITIVE_KEYWORDS):
        return "BLOCKED: Sensitive credentials (passwords, API keys, tokens) are never stored in memory."

    memories = load_memories()
    memories[clean_key] = value.strip()
    save_memories(memories)
    return f"Remembered '{clean_key}' = '{value.strip()}'."


def recall_memories() -> str:
    """Return all saved memories as formatted text."""
    memories = load_memories()
    if not memories:
        return "No memories saved yet."
    return "\n".join(f"- {k}: {v}" for k, v in memories.items())


def forget_fact(key: str) -> str:
    """Delete a saved memory by key."""
    memories = load_memories()
    if key not in memories:
        return f"No memory found for '{key}'."
    del memories[key]
    save_memories(memories)
    return f"Forgot '{key}'."


def format_memories_for_prompt() -> str:
    """Format memories for inclusion in the system prompt."""
    memories = load_memories()
    if not memories:
        return ""
    lines = "\n".join(f"- {k}: {v}" for k, v in memories.items())
    return f"\n\nSaved user preferences & memory:\n{lines}"


def register_memory_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="remember_fact",
        description="Remember a user preference, nickname, or fact locally across restarts (never store passwords/keys).",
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
        description="View all saved user preferences and memories.",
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
