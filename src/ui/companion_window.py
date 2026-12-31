"""Main frameless transparent desktop companion window with chat bubble, tray, and walking."""

from __future__ import annotations

import random

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSystemTrayIcon,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.ai.client import AIWorker
from src.ai.database import db_append_chat, db_clear_chat, db_load_recent_chat
from src.ai.tools_registry import ToolRegistry
from src.config import Settings
from src.tools.desktop_tools import init_clipboard_bridge
from src.tools.system_tools import send_notification
from src.ui.character_widget import CharacterWidget
from src.ui.confirm_dialog import ConfirmActionDialog
from src.ui.memory_dialog import MemoryDialog


_MENU_STYLE = """
QMenu {
    background-color: #0F172A;
    color: #E2E8F0;
    border: 1px solid #334155;
    border-radius: 10px;
    padding: 6px;
    font-size: 12px;
}
QMenu::item {
    padding: 7px 18px 7px 12px;
    border-radius: 6px;
    margin: 1px 0px;
}
QMenu::item:selected {
    background-color: #1E293B;
    color: #38BDF8;
}
QMenu::item:checked {
    color: #38BDF8;
    font-weight: 600;
}
QMenu::separator {
    height: 1px;
    background: #1E293B;
    margin: 5px 8px;
}
"""


def _make_tray_icon() -> QIcon:
    """Create a crisp programmatic icon for the system tray."""
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#2563EB"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(6, 10, 52, 46, 18, 18)
    p.setBrush(QColor("#0F172A"))
    p.drawRoundedRect(14, 20, 36, 20, 8, 8)
    p.setBrush(QColor("#38BDF8"))
    p.drawEllipse(22, 26, 6, 7)
    p.drawEllipse(36, 26, 6, 7)
    p.end()
    return QIcon(pm)


class CompanionWindow(QWidget):
    """Floating Doom window with animations, chat, tray, and autonomous walking."""

    def __init__(self, settings: Settings, registry: ToolRegistry) -> None:
        super().__init__()
        self.settings = settings
        self.registry = registry
        self.history: list[dict] = db_load_recent_chat(limit=16)
        self.worker: AIWorker | None = None

        self._dragging = False
        self._drag_moved = False
        self._drag_offset = QPoint()
        self._walk_enabled = True
        self._walk_dir = 1
        self._chat_open = False

        self.setWindowTitle("Doom")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        init_clipboard_bridge()

        self._build_ui()
        self._build_tray()
        self._position_bottom_right()

        # Autonomous walking timer (only active while actually walking)
        self._walk_step_timer = QTimer(self)
        self._walk_step_timer.setInterval(33)
        self._walk_step_timer.timeout.connect(self._on_walk_tick)

        # Periodically decide to stroll or rest
        self._behavior_timer = QTimer(self)
        self._behavior_timer.timeout.connect(self._on_behavior_tick)
        self._behavior_timer.start(6000)

        # Reset happy/talking/waving state back to idle after a few seconds
        self._idle_reset_timer = QTimer(self)
        self._idle_reset_timer.setSingleShot(True)
        self._idle_reset_timer.timeout.connect(self._reset_to_idle)

        # Auto-hide temporary greeting/check-in bubble if user hasn't started typing
        self._bubble_autohide_timer = QTimer(self)
        self._bubble_autohide_timer.setSingleShot(True)
        self._bubble_autohide_timer.timeout.connect(self._auto_hide_greeting_bubble)

        # Check in when left idle for a while (45 seconds)
        self._inactivity_timer = QTimer(self)
        self._inactivity_timer.setSingleShot(True)
        self._inactivity_timer.timeout.connect(self._on_long_idle)
        self._inactivity_timer.start(45000)

        # Wave and say hi shortly after launch
        QTimer.singleShot(700, self._greet_on_startup)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # Speech bubble + input panel
        self.chat_panel = QFrame(self)
        self.chat_panel.setFixedWidth(308)
        self.chat_panel.setStyleSheet(
            """
            QFrame {
                background-color: rgba(15, 23, 42, 238);
                border: 1px solid #334155;
                border-radius: 14px;
            }
            QLabel {
                border: none;
                color: #94A3B8;
                font-size: 11px;
                font-weight: 600;
            }
            QTextBrowser {
                background-color: transparent;
                border: none;
                color: #E2E8F0;
                font-size: 13px;
            }
            QLineEdit {
                background-color: #1E293B;
                color: #F8FAFC;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 5px 9px;
                font-size: 12px;
            }
            QLineEdit:focus {
                border: 1px solid #38BDF8;
            }
            QPushButton {
                background-color: #2563EB;
                color: white;
                border: none;
                border-radius: 8px;
                padding: 5px 11px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #1D4ED8;
            }
            QPushButton#miniBtn {
                background-color: #1E293B;
                color: #94A3B8;
                padding: 2px 7px;
                font-size: 11px;
                border-radius: 6px;
            }
            QPushButton#miniBtn:hover {
                background-color: #334155;
                color: #F8FAFC;
            }
            QPushButton#stopBtn {
                background-color: #DC2626;
            }
            QPushButton#stopBtn:hover {
                background-color: #B91C1C;
            }
            """
        )

        panel_layout = QVBoxLayout(self.chat_panel)
        panel_layout.setContentsMargins(10, 8, 10, 8)
        panel_layout.setSpacing(6)

        self.reply_view = QTextBrowser()
        self.reply_view.setOpenExternalLinks(True)
        self.reply_view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.reply_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.reply_view.setPlainText("Hi! Click me or type a prompt below.")
        self.reply_view.setFixedHeight(28)
        panel_layout.addWidget(self.reply_view)

        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self.prompt_input = QLineEdit()
        self.prompt_input.setPlaceholderText("Ask me to do something...")
        self.prompt_input.returnPressed.connect(self._send_prompt)

        self.send_btn = QPushButton("Go")
        self.send_btn.clicked.connect(self._send_prompt)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("stopBtn")
        self.stop_btn.clicked.connect(self._stop_worker)
        self.stop_btn.hide()

        input_row.addWidget(self.prompt_input)
        input_row.addWidget(self.send_btn)
        input_row.addWidget(self.stop_btn)
        panel_layout.addLayout(input_row)

        self.chat_panel.hide()
        root.addWidget(self.chat_panel, alignment=Qt.AlignmentFlag.AlignCenter)

        # Character widget
        self.character = CharacterWidget(self)
        root.addWidget(self.character, alignment=Qt.AlignmentFlag.AlignCenter)
        self.adjustSize()

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(_make_tray_icon(), self)
        self.tray.setToolTip("Doom")

        menu = QMenu()
        menu.setStyleSheet(_MENU_STYLE)
        self.toggle_action = QAction("Hide Doom", self)
        self.toggle_action.triggered.connect(self.toggle_visibility)
        menu.addAction(self.toggle_action)

        ask_action = QAction("Ask / Open Chat", self)
        ask_action.triggered.connect(self.open_chat_and_show)
        menu.addAction(ask_action)

        mem_action = QAction("Memory...", self)
        mem_action.triggered.connect(self._open_memory_dialog)
        menu.addAction(mem_action)

        walk_action = QAction("Toggle Walking", self)
        walk_action.setCheckable(True)
        walk_action.setChecked(True)
        walk_action.triggered.connect(self.set_walk_enabled)
        menu.addAction(walk_action)

        menu.addSeparator()
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self._quit_app)
        menu.addAction(quit_action)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.toggle_visibility()

    def _position_bottom_right(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        x = geo.right() - self.width() - 32
        y = geo.bottom() - self.height() - 12
        self.move(x, y)

    def toggle_visibility(self) -> None:
        if self.isVisible():
            self.hide()
            self.toggle_action.setText("Show Doom")
        else:
            self.show()
            self.raise_()
            self.activateWindow()
            self.toggle_action.setText("Hide Doom")

    def open_chat_and_show(self) -> None:
        if not self.isVisible():
            self.toggle_visibility()
        if not self._chat_open:
            self._toggle_chat(True)
        self.prompt_input.setFocus()

    def set_walk_enabled(self, enabled: bool) -> None:
        self._walk_enabled = enabled
        if not enabled:
            self._walk_step_timer.stop()
            if self.character.state == "walking":
                self.character.set_state("idle")

    def _clamp_to_screen(self, x: int, y: int) -> tuple[int, int]:
        """Keep the window comfortably inside the primary screen's available geometry."""
        screen = QApplication.primaryScreen()
        if not screen:
            return x, max(0, y)
        geo = screen.availableGeometry()
        cx = max(geo.left() + 8, min(geo.right() - self.width() - 8, x))
        cy = max(geo.top() + 8, min(geo.bottom() - self.height() - 8, y))
        return cx, cy

    def _fit_reply_height(self) -> None:
        """Resize the reply box to fit its text cleanly without leaving a huge empty box."""
        doc = self.reply_view.document()
        width = max(260, self.chat_panel.width() - 22)
        doc.setTextWidth(width)
        h = int(doc.size().height()) + 6
        self.reply_view.setFixedHeight(max(26, min(200, h)))
        old_bottom = self.y() + self.height()
        self.adjustSize()
        nx, ny = self._clamp_to_screen(self.x(), old_bottom - self.height())
        self.move(nx, ny)

    def _toggle_chat(self, force: bool | None = None) -> None:
        self._chat_open = (not self._chat_open) if force is None else force
        self.chat_panel.setVisible(self._chat_open)
        if self._chat_open:
            self._fit_reply_height()
            self._walk_step_timer.stop()
            self.character.set_state("idle")
            self.prompt_input.setFocus()
        else:
            old_bottom = self.y() + self.height()
            self.adjustSize()
            nx, ny = self._clamp_to_screen(self.x(), old_bottom - self.height())
            self.move(nx, ny)

    # --- Autonomous walking ---

    def _on_behavior_tick(self) -> None:
        if (
            not self._walk_enabled
            or self._dragging
            or self._chat_open
            or self.worker is not None
            or not self.isVisible()
        ):
            return

        if self.character.state == "idle" and random.random() < 0.4:
            self._walk_dir = random.choice([-1, 1])
            self.character.set_facing(self._walk_dir)
            self.character.set_state("walking")
            self._walk_step_timer.start()
        elif self.character.state == "walking":
            self._walk_step_timer.stop()
            self.character.set_state("idle")

    def _on_walk_tick(self) -> None:
        if (
            self.character.state != "walking"
            or not self._walk_enabled
            or self._dragging
            or self._chat_open
            or self.worker is not None
            or not self.isVisible()
        ):
            self._walk_step_timer.stop()
            return

        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        nx = self.x() + self._walk_dir * 2
        if nx <= geo.left() + 12:
            nx = geo.left() + 12
            self._walk_dir = 1
            self.character.set_facing(1)
        elif nx + self.width() >= geo.right() - 12:
            nx = geo.right() - self.width() - 12
            self._walk_dir = -1
            self.character.set_facing(-1)
        self.move(nx, self.y())

    def _reset_to_idle(self) -> None:
        if self.worker is None and self.character.state in ("happy", "talking", "error", "waving"):
            self.character.set_state("idle")

    def _open_memory_dialog(self) -> None:
        MemoryDialog(self).exec()

    def _clear_chat(self) -> None:
        self.history.clear()
        db_clear_chat()
        self.reply_view.setPlainText("Chat cleared. What can I help with?")
        if self._chat_open:
            self._fit_reply_height()

    def _show_temporary_bubble(self, message: str, state: str = "waving", duration_ms: int = 6000) -> None:
        if not self.isVisible() or self.worker is not None:
            return
        self.character.set_state(state)
        self.reply_view.setPlainText(message)
        if not self._chat_open:
            self._chat_open = True
            self.chat_panel.setVisible(True)
        self._fit_reply_height()
        self._idle_reset_timer.start(min(duration_ms, 4500))
        self._bubble_autohide_timer.start(duration_ms)

    def _auto_hide_greeting_bubble(self) -> None:
        if self._chat_open and not self.prompt_input.text().strip() and not self.prompt_input.hasFocus() and self.worker is None:
            self._toggle_chat(False)

    def _greet_on_startup(self) -> None:
        self._show_temporary_bubble("Hi! 👋 I'm Doom, here whenever you need me.", state="waving", duration_ms=5500)

    def _on_long_idle(self) -> None:
        if self.worker is None and not self._dragging and self.isVisible():
            prompts = [
                "Hey! 👋 Need any work done? I can open apps, run commands, or write code!",
                "I'm ready whenever you are! Want me to open something or check anything?",
                "Still here! Click me if you'd like help with anything on your PC.",
            ]
            self._show_temporary_bubble(random.choice(prompts), state="waving", duration_ms=7000)
        self._inactivity_timer.start(60000)

    # --- Mouse dragging & context menu ---

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_moved = False
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            if self.character.state == "walking":
                self.character.set_state("idle")
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            self._drag_moved = True
            # On native Wayland, startSystemMove delegates dragging to KWin smoothly.
            if (
                QApplication.platformName() == "wayland"
                and self.windowHandle() is not None
            ):
                self._dragging = False
                self.windowHandle().startSystemMove()
            else:
                self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            was_click = not self._drag_moved
            self._dragging = False
            if self._drag_moved:
                nx, ny = self._clamp_to_screen(self.x(), self.y())
                self.move(nx, ny)
            if was_click and self.character.geometry().contains(event.position().toPoint()):
                self._toggle_chat()
            event.accept()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self._dragging = False
        super().focusOutEvent(event)

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(_MENU_STYLE)
        chat_act = menu.addAction("Hide Chat" if self._chat_open else "Ask / Chat")
        chat_act.triggered.connect(lambda: self._toggle_chat())

        clear_act = menu.addAction("Clear Chat")
        clear_act.triggered.connect(self._clear_chat)

        walk_act = menu.addAction("Disable Walking" if self._walk_enabled else "Enable Walking")
        walk_act.triggered.connect(lambda: self.set_walk_enabled(not self._walk_enabled))

        mem_act = menu.addAction("Memory...")
        mem_act.triggered.connect(self._open_memory_dialog)

        hide_act = menu.addAction("Hide to Tray")
        hide_act.triggered.connect(self.toggle_visibility)

        menu.addSeparator()
        quit_act = menu.addAction("Quit Doom")
        quit_act.triggered.connect(self._quit_app)
        menu.exec(global_pos)

    def _quit_app(self) -> None:
        """Stop timers/workers cleanly and exit the application."""
        self._walk_step_timer.stop()
        self._behavior_timer.stop()
        self._idle_reset_timer.stop()
        self._bubble_autohide_timer.stop()
        self._inactivity_timer.stop()
        self.character.stop_animation()
        if self.worker is not None:
            self.worker.stop()
            self.worker.wait(1000)
        self.tray.hide()
        QApplication.quit()

    # --- AI prompt handling ---

    def _send_prompt(self) -> None:
        text = self.prompt_input.text().strip()
        if not text or self.worker is not None:
            return

        self.prompt_input.clear()
        self.prompt_input.setEnabled(False)
        self.send_btn.hide()
        self.stop_btn.show()
        db_append_chat("user", text)
        self.reply_view.setPlainText("Thinking...")
        self._fit_reply_height()
        self._idle_reset_timer.stop()
        self._bubble_autohide_timer.stop()
        self._inactivity_timer.start(60000)

        self.worker = AIWorker(self.settings, self.registry, self.history, text, self)
        self.worker.state_changed.connect(self.character.set_state)
        self.worker.status_update.connect(self._on_status_update)
        self.worker.confirm_requested.connect(self._on_confirm_requested)
        self.worker.finished_reply.connect(self._on_finished_reply)
        self.worker.error_occurred.connect(self._on_error)
        self.worker.start()

    def _on_status_update(self, status: str) -> None:
        self.reply_view.setPlainText(status)
        if self._chat_open:
            self._fit_reply_height()

    def _stop_worker(self) -> None:
        if self.worker is not None:
            self.worker.stop()

    def _on_confirm_requested(self, tool_name: str, summary: str, details: str) -> None:
        dlg = ConfirmActionDialog(tool_name, summary, details, self)
        approved = dlg.exec() == ConfirmActionDialog.DialogCode.Accepted
        if self.worker is not None:
            self.worker.provide_confirmation(approved)

    def _cleanup_worker(self) -> None:
        if self.worker is not None:
            self.history = self.worker.history
            self.worker.deleteLater()
            self.worker = None
        self.prompt_input.setEnabled(True)
        self.stop_btn.hide()
        self.send_btn.show()
        self.prompt_input.setFocus()

    def _on_finished_reply(self, reply: str) -> None:
        db_append_chat("assistant", reply)
        self.reply_view.setMarkdown(reply)
        self._cleanup_worker()
        self._fit_reply_height()
        self._idle_reset_timer.start(3200)
        if not self.isVisible():
            send_notification("Doom", reply[:160])

    def _on_error(self, message: str) -> None:
        self.reply_view.setPlainText(f"Error: {message}")
        self._cleanup_worker()
        self._fit_reply_height()
        self._idle_reset_timer.start(4000)
        if not self.isVisible():
            send_notification("Doom Error", message[:160])
