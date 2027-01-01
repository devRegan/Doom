"""Screen inspection (Spectacle + Vision), clipboard, and webpage reading tools."""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Slot, QMetaObject, Q_ARG, Q_RETURN_ARG
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QApplication

from src.ai.tools_registry import RiskLevel, ToolRegistry
from src.config import LOGS_DIR, PROTECTED_FILES, load_settings, path_is_within_allowed_dirs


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


def inspect_screen(active_window: bool = False) -> str:
    """Capture a silent screenshot of the desktop or active window so the AI can see it."""
    if not shutil.which("spectacle"):
        return "spectacle is not installed."
    try:
        fd, raw_path = tempfile.mkstemp(prefix="doom-screen-", suffix=".png", dir=LOGS_DIR)
        os.close(fd)
    except OSError as exc:
        return f"Could not create a temporary screenshot file: {exc}"
    out_path = Path(raw_path).resolve()
    cmd = ["spectacle", "-a" if active_window else "-f", "-b", "-n", "-o", str(out_path)]
    try:
        res = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode != 0 or not out_path.is_file():
            out_path.unlink(missing_ok=True)
            return f"Failed to capture screen: {res.stderr.strip()}"
        img = QImage(str(out_path))
        size_note = f" ({img.width()}x{img.height()})" if not img.isNull() else ""
        return f"Screenshot captured{size_note}. [SCREENSHOT_PATH:{out_path}]"
    except Exception as exc:
        out_path.unlink(missing_ok=True)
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


def create_drawing(
    path: str,
    shapes: list[dict[str, Any]],
    width: int = 800,
    height: int = 600,
    background: str = "#FFFFFF",
    open_after: bool = True,
) -> str:
    """Draw shapes, lines, stars, hearts, polygons, or text onto a PNG canvas and optionally open it."""
    target = Path(path).expanduser()
    if target.suffix.lower() != ".png":
        target = target.with_suffix(".png")
    target = target.resolve()
    if target in PROTECTED_FILES:
        return f"BLOCKED: {target.name} is a protected file and cannot be modified."
    if not path_is_within_allowed_dirs(target, load_settings().allowed_dirs):
        return f"Access denied: {target} is outside ALLOWED_DIRS."

    w = max(64, min(2560, int(width)))
    h = max(64, min(2560, int(height)))
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(background or "#FFFFFF"))

    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    for item in shapes:
        kind = str(item.get("type", "circle")).lower()
        stroke = QColor(str(item.get("color", "#1E293B")))
        sw = float(item.get("stroke_width", 3))
        painter.setPen(QPen(stroke, sw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))

        fill_val = item.get("fill")
        if fill_val:
            painter.setBrush(QColor(str(fill_val)))
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)

        x = float(item.get("x", w / 2))
        y = float(item.get("y", h / 2))

        if kind == "circle":
            r = float(item.get("r", item.get("radius", 60)))
            painter.drawEllipse(QPointF(x, y), r, r)
        elif kind == "ellipse":
            rx = float(item.get("rx", item.get("w", 100) / 2))
            ry = float(item.get("ry", item.get("h", 60) / 2))
            painter.drawEllipse(QPointF(x, y), rx, ry)
        elif kind in ("rect", "rectangle"):
            rw = float(item.get("w", item.get("width", 120)))
            rh = float(item.get("h", item.get("height", 80)))
            painter.drawRoundedRect(QRectF(x, y, rw, rh), float(item.get("radius", 0)), float(item.get("radius", 0)))
        elif kind == "line":
            x2 = float(item.get("x2", x + 100))
            y2 = float(item.get("y2", y))
            painter.drawLine(QPointF(x, y), QPointF(x2, y2))
        elif kind == "triangle":
            size = float(item.get("size", 80))
            poly = QPolygonF([
                QPointF(x, y - size * 0.6),
                QPointF(x - size * 0.55, y + size * 0.45),
                QPointF(x + size * 0.55, y + size * 0.45),
            ])
            painter.drawPolygon(poly)
        elif kind == "star":
            r_out = float(item.get("r", item.get("size", 70)))
            r_in = r_out * 0.42
            pts = []
            for i in range(10):
                ang = math.radians(-90 + i * 36)
                rad = r_out if i % 2 == 0 else r_in
                pts.append(QPointF(x + rad * math.cos(ang), y + rad * math.sin(ang)))
            painter.drawPolygon(QPolygonF(pts))
        elif kind == "heart":
            s = float(item.get("size", 70)) / 32.0
            hp = QPainterPath()
            hp.moveTo(x, y + 10 * s)
            hp.cubicTo(x - 22 * s, y - 6 * s, x - 16 * s, y - 28 * s, x, y - 12 * s)
            hp.cubicTo(x + 16 * s, y - 28 * s, x + 22 * s, y - 6 * s, x, y + 10 * s)
            painter.drawPath(hp)
        elif kind == "polygon":
            raw_pts = item.get("points") or []
            if len(raw_pts) >= 2:
                painter.drawPolygon(QPolygonF([QPointF(float(p[0]), float(p[1])) for p in raw_pts]))
        elif kind == "text":
            txt = str(item.get("text", ""))
            font = QFont("Sans Serif", int(item.get("font_size", 22)))
            painter.setFont(font)
            painter.drawText(QPointF(x, y), txt)

    painter.end()
    target.parent.mkdir(parents=True, exist_ok=True)
    if not img.save(str(target), "PNG"):
        return f"Failed to save drawing to {target}."

    msg = f"Saved drawing ({w}x{h}) to {target}."
    if open_after and shutil.which("xdg-open"):
        subprocess.Popen(
            ["xdg-open", str(target)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        msg += " Opened in image viewer."
    return msg


def create_svg_drawing(
    path: str,
    shapes: list[dict[str, Any]],
    width: int = 1200,
    height: int = 800,
    background: str = "#FFFFFF",
    open_after: bool = True,
) -> str:
    """Create an editable, scalable SVG illustration using the same shape vocabulary as PNG drawing."""
    target = Path(path).expanduser()
    if target.suffix.lower() != ".svg":
        target = target.with_suffix(".svg")
    target = target.resolve()
    if target in PROTECTED_FILES:
        return f"BLOCKED: {target.name} is a protected file and cannot be modified."
    if not path_is_within_allowed_dirs(target, load_settings().allowed_dirs):
        return f"Access denied: {target} is outside ALLOWED_DIRS."

    width = max(64, min(4096, int(width)))
    height = max(64, min(4096, int(height)))
    root = ET.Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "width": str(width),
            "height": str(height),
            "viewBox": f"0 0 {width} {height}",
        },
    )

    def color(value: Any, fallback: str) -> str:
        candidate = QColor(str(value))
        return candidate.name() if candidate.isValid() else fallback

    bg = QColor(background or "#FFFFFF")
    ET.SubElement(
        root,
        "rect",
        {
            "width": "100%",
            "height": "100%",
            "fill": bg.name() if bg.isValid() else "#FFFFFF",
        },
    )

    for item in shapes[:500]:
        kind = str(item.get("type", "circle")).lower()
        stroke = color(item.get("color", "#1E293B"), "#1E293B")
        fill_value = item.get("fill")
        fill = color(fill_value, "none") if fill_value else "none"
        try:
            x = float(item.get("x", width / 2))
            y = float(item.get("y", height / 2))
            stroke_width = max(0.0, min(100.0, float(item.get("stroke_width", 3))))
            attrs = {"stroke": stroke, "stroke-width": str(stroke_width), "fill": fill}
            if kind == "circle":
                radius = max(0.0, float(item.get("r", item.get("radius", 60))))
                ET.SubElement(root, "circle", {"cx": str(x), "cy": str(y), "r": str(radius), **attrs})
            elif kind == "ellipse":
                rx = max(0.0, float(item.get("rx", item.get("w", 100) / 2)))
                ry = max(0.0, float(item.get("ry", item.get("h", 60) / 2)))
                ET.SubElement(root, "ellipse", {"cx": str(x), "cy": str(y), "rx": str(rx), "ry": str(ry), **attrs})
            elif kind in ("rect", "rectangle"):
                rw = max(0.0, float(item.get("w", item.get("width", 120))))
                rh = max(0.0, float(item.get("h", item.get("height", 80))))
                radius = max(0.0, float(item.get("radius", 0)))
                ET.SubElement(
                    root,
                    "rect",
                    {"x": str(x), "y": str(y), "width": str(rw), "height": str(rh), "rx": str(radius), **attrs},
                )
            elif kind == "line":
                ET.SubElement(
                    root,
                    "line",
                    {"x1": str(x), "y1": str(y), "x2": str(float(item.get("x2", x + 100))),
                     "y2": str(float(item.get("y2", y))), **attrs},
                )
            elif kind in ("triangle", "polygon"):
                if kind == "triangle":
                    size = float(item.get("size", 80))
                    points = [
                        (x, y - size * 0.6),
                        (x - size * 0.55, y + size * 0.45),
                        (x + size * 0.55, y + size * 0.45),
                    ]
                else:
                    points = [(float(point[0]), float(point[1])) for point in item.get("points", [])]
                if len(points) >= 2:
                    ET.SubElement(
                        root,
                        "polygon",
                        {"points": " ".join(f"{px},{py}" for px, py in points), **attrs},
                    )
            elif kind == "star":
                radius = max(0.0, float(item.get("r", item.get("size", 70))))
                points = []
                for index in range(10):
                    angle = math.radians(-90 + index * 36)
                    current_radius = radius if index % 2 == 0 else radius * 0.42
                    points.append(
                        (x + current_radius * math.cos(angle), y + current_radius * math.sin(angle))
                    )
                ET.SubElement(
                    root,
                    "polygon",
                    {"points": " ".join(f"{px},{py}" for px, py in points), **attrs},
                )
            elif kind == "heart":
                scale = float(item.get("size", 70)) / 32.0
                path_data = (
                    f"M {x} {y + 10 * scale} "
                    f"C {x - 22 * scale} {y - 6 * scale}, {x - 16 * scale} {y - 28 * scale}, {x} {y - 12 * scale} "
                    f"C {x + 16 * scale} {y - 28 * scale}, {x + 22 * scale} {y - 6 * scale}, {x} {y + 10 * scale}"
                )
                ET.SubElement(root, "path", {"d": path_data, **attrs})
            elif kind == "text":
                text = ET.SubElement(
                    root,
                    "text",
                    {
                        "x": str(x),
                        "y": str(y),
                        "fill": stroke,
                        "font-family": "sans-serif",
                        "font-size": str(max(6, min(256, int(item.get("font_size", 22))))),
                    },
                )
                text.text = str(item.get("text", ""))
        except (TypeError, ValueError, IndexError, OverflowError):
            return f"Invalid geometry in SVG shape {kind!r}; drawing was not saved."

    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        ET.ElementTree(root).write(target, encoding="utf-8", xml_declaration=True)
    except OSError as exc:
        return f"Failed to save SVG drawing to {target}: {exc}"

    message = f"Saved editable SVG drawing ({width}x{height}, {min(len(shapes), 500)} shapes) to {target}."
    if len(shapes) > 500:
        message += " Only the first 500 shapes were included."
    if open_after and shutil.which("xdg-open"):
        subprocess.Popen(
            ["xdg-open", str(target)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        message += " Opened in the default SVG application."
    return message


def register_desktop_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="inspect_screen",
        description="Capture a screenshot of the user's screen or active window to see open apps, errors, or content.",
        parameters={
            "type": "object",
            "properties": {
                "active_window": {
                    "type": "boolean",
                    "description": "If true, capture only the currently focused window for sharper text (default false)",
                },
            },
            "required": [],
        },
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
    registry.register(
        name="create_drawing",
        description="Draw shapes (circle, ellipse, rect, line, triangle, star, heart, polygon, text) onto a PNG image and open it.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Output PNG path (e.g. '~/Pictures/drawing.png')"},
                "shapes": {
                    "type": "array",
                    "description": "List of shape dicts with 'type' (circle, rect, line, triangle, star, heart, polygon, text), 'x', 'y', 'color', 'fill', 'r'/'w'/'h'/'size'/'text'",
                    "items": {"type": "object"},
                },
                "width": {"type": "integer", "description": "Canvas width (default 800)"},
                "height": {"type": "integer", "description": "Canvas height (default 600)"},
                "background": {"type": "string", "description": "Background hex color (default '#FFFFFF')"},
                "open_after": {"type": "boolean", "description": "Open image viewer afterward (default true)"},
            },
            "required": ["path", "shapes"],
        },
        func=create_drawing,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="create_svg_drawing",
        description=(
            "Create an editable scalable SVG illustration. Shapes can be opened in Inkscape, Krita, "
            "or the system's default SVG app."
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Output .svg path"},
                "shapes": {
                    "type": "array",
                    "description": "Shapes: circle, ellipse, rect, line, triangle, star, heart, polygon, or text",
                    "items": {"type": "object"},
                },
                "width": {"type": "integer", "description": "Canvas width (64-4096, default 1200)"},
                "height": {"type": "integer", "description": "Canvas height (64-4096, default 800)"},
                "background": {"type": "string", "description": "Background color"},
                "open_after": {"type": "boolean", "description": "Open the SVG after saving"},
            },
            "required": ["path", "shapes"],
        },
        func=create_svg_drawing,
        risk=RiskLevel.CONFIRM,
    )
