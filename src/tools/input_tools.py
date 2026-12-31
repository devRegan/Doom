"""Keyboard typing and shortcut tools using ydotool (Wayland-compatible)."""

from __future__ import annotations

import shutil
import subprocess

from src.ai.tools_registry import RiskLevel, ToolRegistry

# Linux evdev keycodes from /usr/include/linux/input-event-codes.h
_KEYCODES: dict[str, int] = {
    "esc": 1,
    "escape": 1,
    "1": 2,
    "2": 3,
    "3": 4,
    "4": 5,
    "5": 6,
    "6": 7,
    "7": 8,
    "8": 9,
    "9": 10,
    "0": 11,
    "backspace": 14,
    "tab": 15,
    "q": 16,
    "w": 17,
    "e": 18,
    "r": 19,
    "t": 20,
    "y": 21,
    "u": 22,
    "i": 23,
    "o": 24,
    "p": 25,
    "enter": 28,
    "return": 28,
    "ctrl": 29,
    "control": 29,
    "a": 30,
    "s": 31,
    "d": 32,
    "f": 33,
    "g": 34,
    "h": 35,
    "j": 36,
    "k": 37,
    "l": 38,
    "shift": 42,
    "z": 44,
    "x": 45,
    "c": 46,
    "v": 47,
    "b": 48,
    "n": 49,
    "m": 50,
    "alt": 56,
    "space": 57,
    "f1": 59,
    "f2": 60,
    "f3": 61,
    "f4": 62,
    "f5": 63,
    "f11": 87,
    "up": 103,
    "left": 105,
    "right": 106,
    "down": 108,
    "delete": 111,
    "super": 125,
    "meta": 125,
}


def type_text(text: str) -> str:
    """Type text into the currently focused window using ydotool."""
    if not shutil.which("ydotool"):
        return "ydotool is not installed."
    try:
        res = subprocess.run(
            ["ydotool", "type", "--", text],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode != 0:
            return f"ydotool type failed: {res.stderr.strip()}"
        return f"Typed {len(text)} characters."
    except Exception as exc:
        return f"Failed to type text: {exc}"


def press_shortcut(shortcut: str) -> str:
    """Press a key or keyboard shortcut (e.g. 'ctrl+w', 'ctrl+2', 'ctrl+tab', 'enter')."""
    if not shutil.which("ydotool"):
        return "ydotool is not installed."

    parts = [p.strip().lower() for p in shortcut.split("+") if p.strip()]
    if not parts:
        return "No shortcut provided."

    codes: list[int] = []
    for p in parts:
        if p not in _KEYCODES:
            return f"Unsupported key '{p}' in shortcut '{shortcut}'."
        codes.append(_KEYCODES[p])

    events = [f"{c}:1" for c in codes] + [f"{c}:0" for c in reversed(codes)]
    try:
        res = subprocess.run(
            ["ydotool", "key", *events],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode != 0:
            return f"ydotool key failed: {res.stderr.strip()}"
        return f"Pressed shortcut: {shortcut}"
    except Exception as exc:
        return f"Failed to press shortcut: {exc}"


def register_input_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="type_text",
        description="Type text into the currently focused window using ydotool.",
        parameters={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to type"},
            },
            "required": ["text"],
        },
        func=type_text,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="press_shortcut",
        description=(
            "Press a key or keyboard shortcut in the focused window "
            "(e.g. 'ctrl+w' to close tab, 'ctrl+2' to switch to tab 2, 'ctrl+t' for new tab, 'enter')."
        ),
        parameters={
            "type": "object",
            "properties": {
                "shortcut": {"type": "string", "description": "Shortcut like 'ctrl+w' or 'alt+tab'"},
            },
            "required": ["shortcut"],
        },
        func=press_shortcut,
        risk=RiskLevel.CONFIRM,
    )
