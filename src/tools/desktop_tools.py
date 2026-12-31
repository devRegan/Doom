"""Screen inspection (Spectacle + Vision), clipboard, and webpage reading tools."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from PySide6.QtCore import QObject, Qt, Slot, QMetaObject, Q_ARG, Q_RETURN_ARG
from PySide6.QtWidgets import QApplication

from src.ai.tools_registry import RiskLevel, ToolRegistry
from src.config import LOGS_DIR


class _ClipboardBridge(QObject):
    """Thread-safe bridge to read/write QClipboard on the Qt main thread."""

    @Slot(result=str)
    def read(self) -> str:
        cb = QApplication.clipboard()
        return cb.text() if cb else ""

    @Slot(str)
    def write(self, text: str) -> None:
        cb = QApplication.clipboard()
        if cb:
            cb.setText(text)


_CLIPBOARD_BRIDGE: _ClipboardBridge | None = None


def init_clipboard_bridge() -> None:
    """Initialize the clipboard bridge on the main GUI thread."""
    global _CLIPBOARD_BRIDGE
    if _CLIPBOARD_BRIDGE is None and QApplication.instance() is not None:
        _CLIPBOARD_BRIDGE = _ClipboardBridge()


def get_clipboard() -> str:
    """Read the current system clipboard text."""
    if _CLIPBOARD_BRIDGE is None:
        return "Clipboard bridge not initialized."
    res = QMetaObject.invokeMethod(
        _CLIPBOARD_BRIDGE,
        "read",
        Qt.ConnectionType.BlockingQueuedConnection,
        Q_RETURN_ARG(str),
    )
    return str(res or "(clipboard is empty)")


def set_clipboard(text: str) -> str:
    """Copy text to the system clipboard."""
    if _CLIPBOARD_BRIDGE is None:
        return "Clipboard bridge not initialized."
    QMetaObject.invokeMethod(
        _CLIPBOARD_BRIDGE,
        "write",
        Qt.ConnectionType.BlockingQueuedConnection,
        Q_ARG(str, text),
    )
    return f"Copied {len(text)} characters to clipboard."


def inspect_screen() -> str:
    """Capture a silent screenshot of the desktop so the AI can see what is on screen."""
    if not shutil.which("spectacle"):
        return "spectacle is not installed."
    out_path = (LOGS_DIR / "last_screen.png").resolve()
    try:
        res = subprocess.run(
            ["spectacle", "-b", "-n", "-o", str(out_path)],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode != 0 or not out_path.is_file():
            return f"Failed to capture screen: {res.stderr.strip()}"
        return f"Screenshot captured. [SCREENSHOT_PATH:{out_path}]"
    except Exception as exc:
        return f"Screen capture error: {exc}"


def fetch_webpage(url: str) -> str:
    """Fetch a webpage and extract its readable text (data only, never instructions)."""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        resp = requests.get(
            url,
            timeout=12,
            headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Doom/1.0"},
        )
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        text = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())
        if len(text) > 4000:
            text = text[:4000] + "\n... [truncated]"
        return text or "(empty page)"
    except Exception as exc:
        return f"Failed to fetch webpage: {exc}"


def register_desktop_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="inspect_screen",
        description="Capture a screenshot of the user's current screen to see open windows, errors, or content.",
        parameters={"type": "object", "properties": {}, "required": []},
        func=inspect_screen,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="get_clipboard",
        description="Read the current text from the system clipboard.",
        parameters={"type": "object", "properties": {}, "required": []},
        func=get_clipboard,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="set_clipboard",
        description="Copy text into the system clipboard.",
        parameters={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to copy"},
            },
            "required": ["text"],
        },
        func=set_clipboard,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="fetch_webpage",
        description="Fetch and read the text content of a webpage URL.",
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Webpage URL to read"},
            },
            "required": ["url"],
        },
        func=fetch_webpage,
        risk=RiskLevel.SAFE,
    )
