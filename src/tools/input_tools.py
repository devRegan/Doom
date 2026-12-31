"""Keyboard typing and shortcut tools using ydotool (Wayland-compatible)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import time

from PySide6.QtWidgets import QApplication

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


_CLICK_CODES: dict[str, str] = {
    "left": "0xC0",
    "right": "0xC1",
    "middle": "0xC2",
}


def _screen_size() -> tuple[int, int]:
    """Return primary screen (width, height) in pixels."""
    app = QApplication.instance()
    if app is not None:
        screen = app.primaryScreen()
        if screen is not None:
            geo = screen.geometry()
            if geo.width() > 0 and geo.height() > 0:
                return geo.width(), geo.height()
    return 1920, 1080


def _ydotool_has_abs() -> bool:
    """Return True if ydotoold virtual device advertises EV_ABS (started with -T)."""
    try:
        text = Path("/proc/bus/input/devices").read_text(encoding="utf-8", errors="ignore")
        in_ydotool = False
        for line in text.splitlines():
            if line.startswith("N: ") and "ydotoold" in line.lower():
                in_ydotool = True
            elif in_ydotool and line.startswith("B: ABS="):
                return True
            elif in_ydotool and not line.strip():
                in_ydotool = False
    except Exception:
        pass
    return False


def _move_pixels(px: int, py: int) -> tuple[bool, str]:
    """Move OS cursor to pixel (px, py) using absolute EV_ABS if available, else relative homing."""
    if _ydotool_has_abs():
        res = subprocess.run(
            ["ydotool", "mousemove", "--absolute", "-x", str(px), "-y", str(py)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return res.returncode == 0, res.stderr.strip()

    # Fallback for relative-only ydotoold: home to top-left (0, 0), then step smoothly to (px, py)
    # so KDE pointer acceleration doesn't overshoot a single large jump.
    subprocess.run(
        ["ydotool", "mousemove", "--", "-4000", "-4000"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=5,
    )
    time.sleep(0.02)

    chunks = max(1, min(30, max(abs(px), abs(py)) // 60))
    prev_x = 0
    prev_y = 0
    for i in range(1, chunks + 1):
        tx = int(px * (i / chunks))
        ty = int(py * (i / chunks))
        res = subprocess.run(
            ["ydotool", "mousemove", "--", str(tx - prev_x), str(ty - prev_y)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode != 0:
            return False, res.stderr.strip()
        prev_x, prev_y = tx, ty
        time.sleep(0.008)
    return True, ""


def move_cursor(x: int, y: int) -> str:
    """Move the OS mouse cursor using normalized 0..1000 screen coordinates."""
    if not shutil.which("ydotool"):
        return "ydotool is not installed."
    nx = max(0, min(1000, int(x)))
    ny = max(0, min(1000, int(y)))
    sw, sh = _screen_size()
    px = int(nx / 1000.0 * sw)
    py = int(ny / 1000.0 * sh)
    try:
        ok, err = _move_pixels(px, py)
        if not ok:
            return f"ydotool mousemove failed: {err}"
        return f"Moved cursor to ({nx}, {ny}) -> ({px}px, {py}px)."
    except Exception as exc:
        return f"Failed to move cursor: {exc}"


def click_screen(x: int, y: int, button: str = "left", double: bool = False) -> str:
    """Move the OS cursor to (x, y) and perform a full click (down+up) safely."""
    if not shutil.which("ydotool"):
        return "ydotool is not installed."
    btn = button.strip().lower()
    code = _CLICK_CODES.get(btn)
    if not code:
        return f"Unsupported button '{button}'. Use 'left', 'right', or 'middle'."

    move_res = move_cursor(x, y)
    if not move_res.startswith("Moved cursor"):
        return move_res

    cmd = ["ydotool", "click"]
    if double:
        cmd.extend(["-r", "2"])
    cmd.append(code)
    try:
        res = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode != 0:
            return f"ydotool click failed: {res.stderr.strip()}"
        kind = "Double-clicked" if double else "Clicked"
        return f"{kind} {btn} button at ({max(0, int(x))}, {max(0, int(y))})."
    except Exception as exc:
        return f"Failed to click: {exc}"


def scroll_screen(amount: int, x: int | None = None, y: int | None = None) -> str:
    """Scroll the mouse wheel vertically (positive=up, negative=down), optionally at (x, y)."""
    if not shutil.which("ydotool"):
        return "ydotool is not installed."
    if x is not None and y is not None:
        move_res = move_cursor(x, y)
        if not move_res.startswith("Moved cursor"):
            return move_res

    steps = max(-30, min(30, int(amount)))
    if steps == 0:
        return "Scrolled 0."
    unit = 1 if steps > 0 else -1
    try:
        for _ in range(abs(steps)):
            res = subprocess.run(
                ["ydotool", "mousemove", "-w", "--", "0", str(unit)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode != 0:
                return f"ydotool scroll failed: {res.stderr.strip()}"
            time.sleep(0.035)
        direction = "up" if steps > 0 else "down"
        return f"Scrolled {direction} by {abs(steps)}."
    except Exception as exc:
        return f"Failed to scroll: {exc}"


def drag_screen(start_x: int, start_y: int, end_x: int, end_y: int) -> str:
    """Press left button at (start_x, start_y), drag smoothly to (end_x, end_y), and always release."""
    if not shutil.which("ydotool"):
        return "ydotool is not installed."
    sx = max(0, min(1000, int(start_x)))
    sy = max(0, min(1000, int(start_y)))
    ex = max(0, min(1000, int(end_x)))
    ey = max(0, min(1000, int(end_y)))

    move_res = move_cursor(sx, sy)
    if not move_res.startswith("Moved cursor"):
        return move_res

    sw, sh = _screen_size()
    down_ok = False
    try:
        res_down = subprocess.run(
            ["ydotool", "click", "0x40"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res_down.returncode != 0:
            return f"ydotool mouse down failed: {res_down.stderr.strip()}"
        down_ok = True
        time.sleep(0.12)

        has_abs = _ydotool_has_abs()
        steps = 20
        prev_px = int((sx / 1000.0) * sw)
        prev_py = int((sy / 1000.0) * sh)
        for i in range(1, steps + 1):
            t = i / steps
            px = int(((sx + (ex - sx) * t) / 1000.0) * sw)
            py = int(((sy + (ey - sy) * t) / 1000.0) * sh)
            if has_abs:
                cmd = ["ydotool", "mousemove", "--absolute", "-x", str(px), "-y", str(py)]
            else:
                cmd = ["ydotool", "mousemove", "--", str(px - prev_px), str(py - prev_py)]
            subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=3,
            )
            prev_px, prev_py = px, py
            time.sleep(0.018)

        time.sleep(0.06)
        return f"Dragged from ({sx}, {sy}) to ({ex}, {ey})."
    except Exception as exc:
        return f"Failed to drag: {exc}"
    finally:
        if down_ok:
            subprocess.run(
                ["ydotool", "click", "0x80"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=5,
            )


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
    registry.register(
        name="move_cursor",
        description="Move the OS mouse cursor using normalized 0..1000 coordinates (0,0=top-left, 1000,1000=bottom-right).",
        parameters={
            "type": "object",
            "properties": {
                "x": {"type": "integer", "description": "Normalized X coordinate (0..1000)"},
                "y": {"type": "integer", "description": "Normalized Y coordinate (0..1000)"},
            },
            "required": ["x", "y"],
        },
        func=move_cursor,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="click_screen",
        description="Move the OS cursor to normalized (x, y) in 0..1000 space and perform a mouse click.",
        parameters={
            "type": "object",
            "properties": {
                "x": {"type": "integer", "description": "Normalized X coordinate (0..1000)"},
                "y": {"type": "integer", "description": "Normalized Y coordinate (0..1000)"},
                "button": {"type": "string", "description": "'left' (default), 'right', or 'middle'"},
                "double": {"type": "boolean", "description": "True for double-click (default false)"},
            },
            "required": ["x", "y"],
        },
        func=click_screen,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="scroll_screen",
        description="Scroll the mouse wheel up (positive) or down (negative), optionally moving to normalized (x, y) in 0..1000 first.",
        parameters={
            "type": "object",
            "properties": {
                "amount": {"type": "integer", "description": "Wheel steps (+up, -down, e.g. 5 or -5)"},
                "x": {"type": "integer", "description": "Optional normalized X coordinate (0..1000)"},
                "y": {"type": "integer", "description": "Optional normalized Y coordinate (0..1000)"},
            },
            "required": ["amount"],
        },
        func=scroll_screen,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="drag_screen",
        description="Drag and drop on screen from normalized (start_x, start_y) to (end_x, end_y) in 0..1000 space.",
        parameters={
            "type": "object",
            "properties": {
                "start_x": {"type": "integer", "description": "Start normalized X coordinate (0..1000)"},
                "start_y": {"type": "integer", "description": "Start normalized Y coordinate (0..1000)"},
                "end_x": {"type": "integer", "description": "End normalized X coordinate (0..1000)"},
                "end_y": {"type": "integer", "description": "End normalized Y coordinate (0..1000)"},
            },
            "required": ["start_x", "start_y", "end_x", "end_y"],
        },
        func=drag_screen,
        risk=RiskLevel.CONFIRM,
    )
