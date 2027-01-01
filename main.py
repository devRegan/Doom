"""Entry point for the Doom desktop assistant."""

from __future__ import annotations

import os
import sys

from PySide6.QtGui import QFont
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from src.config import load_settings
from src.tools import build_default_registry
from src.ui.companion_window import CompanionWindow

SERVER_NAME = "doom_single_instance"


def main() -> int:
    # On KDE Plasma Wayland, XWayland (xcb) allows smooth autonomous walking
    # across screen coordinates while keeping transparency and always-on-top.
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" and "QT_QPA_PLATFORM" not in os.environ:
        os.environ["QT_QPA_PLATFORM"] = "xcb"

    app = QApplication(sys.argv)
    app.setApplicationName("Doom")
    app.setDesktopFileName("doom")
    app.setQuitOnLastWindowClosed(False)
    app_font = QFont("Noto Sans", 10)
    app_font.setStyleHint(QFont.StyleHint.SansSerif)
    app.setFont(app_font)

    # Single-instance check: if already running, ask it to show & open chat.
    probe = QLocalSocket()
    probe.connectToServer(SERVER_NAME)
    if probe.waitForConnected(250):
        probe.write(b"show")
        probe.flush()
        probe.waitForBytesWritten(250)
        probe.disconnectFromServer()
        return 0

    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    server.listen(SERVER_NAME)

    settings = load_settings()
    registry = build_default_registry()
    window = CompanionWindow(settings, registry)

    def on_new_connection() -> None:
        conn = server.nextPendingConnection()
        if conn:
            conn.waitForReadyRead(200)
            window.open_chat_and_show()
            conn.close()

    server.newConnection.connect(on_new_connection)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
