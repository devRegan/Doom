"""Keyboard typing and shortcut tools using ydotool (Wayland-compatible)."""

from __future__ import annotations

import ctypes
import ctypes.util
import os
from pathlib import Path
import shutil
import subprocess
import threading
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
_SCROLL_STEP_INTERVAL = 1 / 60

_XTEST_LOCK = threading.Lock()
_XTEST_BACKEND: "_XTestBackend | None" = None
_XTEST_CHECKED = False


class _XTestBackend:
    """Low-overhead XTest pointer input for X11 and XWayland sessions."""

    def __init__(self) -> None:
        x11_path = ctypes.util.find_library("X11")
        xtst_path = ctypes.util.find_library("Xtst")
        if not x11_path or not xtst_path:
            raise OSError("X11/XTest libraries are unavailable")

        self._x11 = ctypes.CDLL(x11_path)
        self._xtst = ctypes.CDLL(xtst_path)
        self._x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self._x11.XOpenDisplay.restype = ctypes.c_void_p
        self._x11.XDefaultScreen.argtypes = [ctypes.c_void_p]
        self._x11.XDefaultScreen.restype = ctypes.c_int
        self._x11.XDisplayWidth.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self._x11.XDisplayWidth.restype = ctypes.c_int
        self._x11.XDisplayHeight.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self._x11.XDisplayHeight.restype = ctypes.c_int
        self._x11.XFlush.argtypes = [ctypes.c_void_p]
        self._x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self._xtst.XTestFakeMotionEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ulong
        ]
        self._xtst.XTestFakeMotionEvent.restype = ctypes.c_int
        self._xtst.XTestFakeButtonEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong
        ]
        self._xtst.XTestFakeButtonEvent.restype = ctypes.c_int
        self._xtst.XTestQueryExtension.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
        ]
        self._xtst.XTestQueryExtension.restype = ctypes.c_int

        self._display = self._x11.XOpenDisplay(None)
        if not self._display:
            raise OSError("Could not connect to the X11/XWayland display")
        event_base = ctypes.c_int()
        error_base = ctypes.c_int()
        major = ctypes.c_int()
        minor = ctypes.c_int()
        if not self._xtst.XTestQueryExtension(
            self._display,
            ctypes.byref(event_base),
            ctypes.byref(error_base),
            ctypes.byref(major),
            ctypes.byref(minor),
        ):
            self._x11.XCloseDisplay(self._display)
            raise OSError("The X11 server does not support the XTest extension")
        screen = self._x11.XDefaultScreen(self._display)
        self.width = self._x11.XDisplayWidth(self._display, screen)
        self.height = self._x11.XDisplayHeight(self._display, screen)
        if self.width <= 0 or self.height <= 0:
            self._x11.XCloseDisplay(self._display)
            raise OSError("The X11/XWayland display has invalid dimensions")

    def move(self, x: int, y: int) -> bool:
        with _XTEST_LOCK:
            ok = self._xtst.XTestFakeMotionEvent(
                self._display, -1, x, y, 0
            )
            self._x11.XFlush(self._display)
            return bool(ok)

    def button(self, button: int, pressed: bool) -> bool:
        with _XTEST_LOCK:
            ok = self._xtst.XTestFakeButtonEvent(
                self._display, button, int(pressed), 0
            )
            self._x11.XFlush(self._display)
            return bool(ok)


def _get_xtest_backend() -> _XTestBackend | None:
    """Connect once to XTest when a usable X11/XWayland display is available."""
    global _XTEST_BACKEND, _XTEST_CHECKED
    if not _XTEST_CHECKED:
        try:
            _XTEST_BACKEND = _XTestBackend()
        except OSError:
            _XTEST_BACKEND = None
        _XTEST_CHECKED = True
    return _XTEST_BACKEND


def _selected_xtest_backend() -> _XTestBackend | None:
    """Prefer XTest only on X11; Wayland defaults to its system-wide ydotool backend."""
    choice = os.getenv("DOOM_INPUT_BACKEND", "auto").strip().lower()
    if choice not in ("auto", "xtest", "ydotool"):
        choice = "auto"
    if choice == "ydotool":
        return None
    if choice == "auto" and os.getenv("XDG_SESSION_TYPE", "").lower() == "wayland":
        return None
    return _get_xtest_backend()


def mouse_backend_name() -> str:
    """Describe the selected mouse input backend without injecting any events."""
    if _selected_xtest_backend() is not None:
        return "XTest (X11)"
    if shutil.which("ydotool"):
        return "ydotool"
    return "unavailable"


def _has_mouse_backend() -> bool:
    return _selected_xtest_backend() is not None or shutil.which("ydotool") is not None


def _screen_size() -> tuple[int, int]:
    """Return the active X11/XWayland desktop size, or the Qt primary screen size."""
    backend = _selected_xtest_backend()
    if backend is not None:
        return backend.width, backend.height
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
    except OSError:
        return False
    return False


def ydotool_absolute_supported() -> bool:
    """Report whether the active ydotoold virtual device advertises absolute coordinates."""
    return _ydotool_has_abs()


def _move_pixels(px: int, py: int) -> tuple[bool, str]:
    """Move the OS cursor with XTest when available, falling back to ydotool."""
    backend = _selected_xtest_backend()
    if backend is not None and backend.move(px, py):
        return True, ""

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
    home_res = subprocess.run(
        ["ydotool", "mousemove", "--", "-4000", "-4000"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=5,
    )
    if home_res.returncode != 0:
        return False, home_res.stderr.strip()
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


def _normalized_to_pixels(x: int, y: int, width: int, height: int) -> tuple[int, int]:
    """Convert normalized screen coordinates to pixels inside the screen bounds."""
    return (
        min(width - 1, int(x / 1000.0 * width)),
        min(height - 1, int(y / 1000.0 * height)),
    )


def move_cursor(x: int, y: int) -> str:
    """Move the OS mouse cursor using normalized 0..1000 screen coordinates."""
    if not _has_mouse_backend():
        return "No supported mouse input backend is available (XTest or ydotool)."
    nx = max(0, min(1000, int(x)))
    ny = max(0, min(1000, int(y)))
    sw, sh = _screen_size()
    px, py = _normalized_to_pixels(nx, ny, sw, sh)
    try:
        ok, err = _move_pixels(px, py)
        if not ok:
            return f"ydotool mousemove failed: {err}"
        backend = _selected_xtest_backend()
        backend_name = "XTest" if backend is not None else (
            "ydotool absolute" if _ydotool_has_abs() else "ydotool relative"
        )
        return f"Moved cursor to ({nx}, {ny}) -> ({px}px, {py}px) using {backend_name}."
    except Exception as exc:
        return f"Failed to move cursor: {exc}"


def click_screen(
    x: int,
    y: int,
    button: str = "left",
    double: bool = False,
    modifiers: list[str] | None = None,
) -> str:
    """Move the OS cursor to (x, y) and click, optionally holding selection modifiers."""
    if not _has_mouse_backend():
        return "No supported mouse input backend is available (XTest or ydotool)."
    btn = button.strip().lower()
    code = _CLICK_CODES.get(btn)
    if not code:
        return f"Unsupported button '{button}'. Use 'left', 'right', or 'middle'."

    modifier_codes: list[int] = []
    for modifier in modifiers or []:
        key = modifier.strip().lower()
        if key not in ("ctrl", "control", "shift", "alt", "super", "meta"):
            return f"Unsupported modifier '{modifier}'. Use ctrl, shift, alt, or super."
        modifier_code = _KEYCODES[key]
        if modifier_code not in modifier_codes:
            modifier_codes.append(modifier_code)

    move_res = move_cursor(x, y)
    if not move_res.startswith("Moved cursor"):
        return move_res

    xtest_backend = _selected_xtest_backend()
    use_xtest_click = xtest_backend is not None and not modifier_codes
    if not use_xtest_click and not shutil.which("ydotool"):
        return "ydotool is required for modifier-clicks in this session."

    cmd = ["ydotool", "click"]
    if double:
        cmd.extend(["-r", "2"])
    cmd.append(code)
    failure: str | None = None
    release_failure: str | None = None
    modifiers_may_be_held = False
    button_may_be_held = False
    try:
        if use_xtest_click:
            button_code = {"left": 1, "middle": 2, "right": 3}[btn]
            clicks = 2 if double else 1
            for click_index in range(clicks):
                if not xtest_backend.button(button_code, True):
                    failure = "XTest mouse-button press failed."
                    break
                button_may_be_held = True
                time.sleep(0.035)
                if not xtest_backend.button(button_code, False):
                    release_failure = "XTest mouse-button release failed."
                    break
                button_may_be_held = False
                if click_index + 1 < clicks:
                    time.sleep(0.08)
        elif modifier_codes:
            modifiers_may_be_held = True
            press = subprocess.run(
                ["ydotool", "key", *(f"{key}:1" for key in modifier_codes)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if press.returncode != 0:
                failure = f"ydotool modifier press failed: {press.stderr.strip()}"
            else:
                res = subprocess.run(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if res.returncode != 0:
                    failure = f"ydotool click failed: {res.stderr.strip()}"
        else:
            res = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode != 0:
                failure = f"ydotool click failed: {res.stderr.strip()}"
    except Exception as exc:
        failure = f"Failed to click: {exc}"
    finally:
        if button_may_be_held and xtest_backend is not None:
            if not xtest_backend.button({"left": 1, "middle": 2, "right": 3}[btn], False):
                release_failure = "XTest mouse-button release failed."
        if modifiers_may_be_held:
            try:
                release = subprocess.run(
                    ["ydotool", "key", *(f"{key}:0" for key in reversed(modifier_codes))],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if release.returncode != 0:
                    release_failure = f"ydotool modifier release failed: {release.stderr.strip()}"
            except Exception as exc:
                release_failure = f"Failed to release click modifiers: {exc}"

    if failure and release_failure:
        return f"{failure}; {release_failure}"
    if failure:
        return failure
    if release_failure:
        return release_failure
    kind = "Double-clicked" if double else "Clicked"
    suffix = f" with {', '.join(modifiers or [])}" if modifier_codes else ""
    return f"{kind} {btn} button at ({max(0, int(x))}, {max(0, int(y))}){suffix}."


def scroll_screen(amount: int, x: int | None = None, y: int | None = None) -> str:
    """Scroll the mouse wheel vertically (positive=up, negative=down), optionally at (x, y)."""
    if (x is None) != (y is None):
        return "Both x and y coordinates are required to position the scroll."
    if not _has_mouse_backend():
        return "No supported mouse input backend is available (XTest or ydotool)."
    if x is not None and y is not None:
        move_res = move_cursor(x, y)
        if not move_res.startswith("Moved cursor"):
            return move_res

    steps = max(-30, min(30, int(amount)))
    if steps == 0:
        return "Scrolled 0."
    unit = 1 if steps > 0 else -1
    try:
        backend = _selected_xtest_backend()
        if backend is not None:
            button_code = 4 if unit > 0 else 5
            for _ in range(abs(steps)):
                if not backend.button(button_code, True):
                    return "XTest mouse-wheel press failed."
                if not backend.button(button_code, False):
                    return "XTest mouse-wheel release failed."
                time.sleep(_SCROLL_STEP_INTERVAL)
            direction = "up" if steps > 0 else "down"
            return f"Scrolled {direction} by {abs(steps)} using XTest."

        if not shutil.which("ydotool"):
            return "ydotool is not installed."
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
            time.sleep(_SCROLL_STEP_INTERVAL)
        direction = "up" if steps > 0 else "down"
        return f"Scrolled {direction} by {abs(steps)}."
    except Exception as exc:
        return f"Failed to scroll: {exc}"


def drag_screen(start_x: int, start_y: int, end_x: int, end_y: int) -> str:
    """Press left button at (start_x, start_y), drag smoothly to (end_x, end_y), and always release."""
    if not _has_mouse_backend():
        return "No supported mouse input backend is available (XTest or ydotool)."
    sx = max(0, min(1000, int(start_x)))
    sy = max(0, min(1000, int(start_y)))
    ex = max(0, min(1000, int(end_x)))
    ey = max(0, min(1000, int(end_y)))

    move_res = move_cursor(sx, sy)
    if not move_res.startswith("Moved cursor"):
        return move_res

    sw, sh = _screen_size()
    start_px, start_py = _normalized_to_pixels(sx, sy, sw, sh)
    end_px, end_py = _normalized_to_pixels(ex, ey, sw, sh)
    down_attempted = False
    failure: str | None = None
    release_failure: str | None = None
    backend = _selected_xtest_backend()
    try:
        down_attempted = True
        if backend is not None:
            if not backend.button(1, True):
                failure = "XTest mouse down failed."
        else:
            res_down = subprocess.run(
                ["ydotool", "click", "0x40"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res_down.returncode != 0:
                failure = f"ydotool mouse down failed: {res_down.stderr.strip()}"

        if failure is None:
            time.sleep(0.16)

            has_abs = _ydotool_has_abs() if backend is None else False
            distance = max(abs(end_px - start_px), abs(end_py - start_py))
            steps = max(20, min(80, distance // 20))
            prev_px = start_px
            prev_py = start_py
            for i in range(1, steps + 1):
                t = i / steps
                px = round(start_px + (end_px - start_px) * t)
                py = round(start_py + (end_py - start_py) * t)
                if backend is not None:
                    if not backend.move(px, py):
                        failure = f"XTest drag movement failed at step {i}/{steps}."
                        break
                elif has_abs:
                    cmd = ["ydotool", "mousemove", "--absolute", "-x", str(px), "-y", str(py)]
                else:
                    cmd = ["ydotool", "mousemove", "--", str(px - prev_px), str(py - prev_py)]
                if backend is None:
                    res_move = subprocess.run(
                        cmd,
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        timeout=3,
                    )
                    if res_move.returncode != 0:
                        failure = (
                            f"ydotool drag movement failed at step {i}/{steps}: "
                            f"{res_move.stderr.strip()}"
                        )
                        break
                prev_px, prev_py = px, py
                time.sleep(0.02)

            if failure is None:
                time.sleep(0.1)
    except Exception as exc:
        failure = f"Failed to drag: {exc}"
    finally:
        if down_attempted:
            try:
                if backend is not None:
                    if not backend.button(1, False):
                        release_failure = "XTest mouse release failed."
                else:
                    release = subprocess.run(
                        ["ydotool", "click", "0x80"],
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    if release.returncode != 0:
                        release_failure = f"ydotool mouse release failed: {release.stderr.strip()}"
            except Exception as exc:
                release_failure = f"Failed to release mouse button: {exc}"

    if failure and release_failure:
        return f"{failure}; {release_failure}"
    if failure:
        return failure
    if release_failure:
        return release_failure
    backend_name = "XTest" if backend is not None else (
        "ydotool absolute" if has_abs else "ydotool relative"
    )
    return f"Dragged from ({sx}, {sy}) to ({ex}, {ey}) using {backend_name}."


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
        description="Move the OS cursor to normalized (x, y) in 0..1000 space and click; use ctrl/shift modifiers to select multiple files.",
        parameters={
            "type": "object",
            "properties": {
                "x": {"type": "integer", "description": "Normalized X coordinate (0..1000)"},
                "y": {"type": "integer", "description": "Normalized Y coordinate (0..1000)"},
                "button": {"type": "string", "description": "'left' (default), 'right', or 'middle'"},
                "double": {"type": "boolean", "description": "True for double-click (default false)"},
                "modifiers": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["ctrl", "shift", "alt", "super"]},
                    "description": "Optional keys held during the click (e.g. ['ctrl'] to add a file to the selection).",
                },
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
