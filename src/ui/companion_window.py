"""Main frameless transparent desktop companion window with chat bubble, tray, and walking."""

from __future__ import annotations

import os
import random

from dataclasses import replace

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPainter, QPixmap, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QSystemTrayIcon,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.ai.client import AIWorker
from src.ai.database import (
    db_append_chat,
    db_clear_chat,
    db_get_pref,
    db_load_recent_chat,
    db_pop_due_reminders,
    db_set_pref,
)
from src.ai.tools_registry import ToolRegistry
from src.characters import CHARACTERS, DOOM_ROBOT_ID, get_character
from src.config import Settings
from src.tools.desktop_tools import init_clipboard_bridge
from src.tools.system_tools import send_notification
from src.ui.character_widget import CharacterWidget
from src.ui.confirm_dialog import ConfirmActionDialog
from src.ui.memory_dialog import MemoryDialog
from src.ui.settings_dialog import SettingsDialog


_MENU_STYLE = """
QMenu {
    background-color: #0F172A;
    color: #E2E8F0;
    border: 1px solid #334155;
    border-radius: 10px;
    padding: 6px;
    font-family: "Noto Sans";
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
    p.setBrush(QColor("#38BDF8"))
    p.drawEllipse(36, 26, 6, 7)
    p.end()
    return QIcon(pm)


class CompanionWindow(QWidget):
    """Floating Doom window with animations, chat, tray, and autonomous walking."""

    def __init__(self, settings: Settings, registry: ToolRegistry) -> None:
        super().__init__()
        self.settings = replace(
            settings,
            model=db_get_pref("model", settings.model) or settings.model,
            base_url=db_get_pref("base_url", settings.base_url) or settings.base_url,
        )
        self.registry = registry
        self.history: list[dict] = self._load_clean_history()
        self.worker: AIWorker | None = None
        self._pending_user_text: str = ""
        self._reduce_motion = db_get_pref("reduce_motion", "0") == "1"
        os.environ["DOOM_INPUT_BACKEND"] = db_get_pref(
            "input_backend", os.getenv("DOOM_INPUT_BACKEND", "auto")
        )

        self._dragging = False
        self._drag_moved = False
        self._drag_offset = QPoint()
        self._walk_enabled = db_get_pref("walk_enabled", "1") == "1"
        if self._reduce_motion:
            self._walk_enabled = False
        self._safe_mode = db_get_pref("safe_mode", "0" if settings.auto_approve else "1") == "1"
        self._walk_dir = 1
        self._chat_open = False
        self._chat_width = max(240, min(680, int(db_get_pref("chat_width", "316") or 316)))
        saved_h = db_get_pref("reply_height", "")
        self._user_reply_height: int | None = int(saved_h) if saved_h.isdigit() else None
        self._resize_edge: str | None = None
        self._resize_start_pos = QPoint()
        self._resize_start_w = self._chat_width
        self._resize_start_h = 28
        self._resize_start_geo = self.geometry()
        self._fade_anim: QPropertyAnimation | None = None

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
        self.character_id = db_get_pref("character_id", DOOM_ROBOT_ID) or DOOM_ROBOT_ID
        if not self.character.set_character(self.character_id):
            self.character_id = DOOM_ROBOT_ID
            self.character.set_character(self.character_id)
        self.character.set_reduced_motion(self._reduce_motion)
        self._build_tray()
        self._restore_or_position()
        self._focus_chat_shortcut = QShortcut(QKeySequence("Ctrl+Meta+L"), self)
        self._focus_chat_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._focus_chat_shortcut.activated.connect(self.open_chat_and_show)
        self._close_chat_shortcut = QShortcut(QKeySequence("Escape"), self)
        self._close_chat_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._close_chat_shortcut.activated.connect(self._close_chat_if_open)

        if self._reduce_motion:
            self.setWindowOpacity(1.0)
        else:
            self.setWindowOpacity(0.0)
            self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
            self._fade_anim.setDuration(240)
            self._fade_anim.setStartValue(0.0)
            self._fade_anim.setEndValue(1.0)
            self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._fade_anim.start()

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

        # Check due reminders every 5 seconds
        self._reminder_timer = QTimer(self)
        self._reminder_timer.setInterval(5000)
        self._reminder_timer.timeout.connect(self._check_reminders)
        self._reminder_timer.start()

        # Sleep / idle check-in timer (90 seconds)
        self._inactivity_timer = QTimer(self)
        self._inactivity_timer.setSingleShot(True)
        self._inactivity_timer.timeout.connect(self._on_long_idle)
        self._inactivity_timer.start(90000)

        # Wave and say hi shortly after launch
        QTimer.singleShot(700, self._greet_on_startup)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # Speech bubble + input panel
        self.chat_panel = QFrame(self)
        self.chat_panel.setFixedWidth(self._chat_width)
        self.chat_panel.setMouseTracking(True)
        self.chat_panel.installEventFilter(self)
        self.chat_panel.setStyleSheet(
            """
            QFrame#chatPanel {
                background-color: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(19, 30, 52, 244),
                    stop:1 rgba(11, 18, 34, 244)
                );
                border: 1px solid #334155;
                border-radius: 16px;
            }
            QFrame#resizePill {
                background-color: #334155;
                border: none;
                border-radius: 2px;
            }
            QLabel {
                border: none;
                color: #94A3B8;
                font-family: "Noto Sans";
                font-size: 11px;
                font-weight: 600;
            }
            QTextBrowser {
                background-color: transparent;
                border: none;
                color: #E2E8F0;
                font-family: "Noto Sans";
                font-size: 13px;
                selection-background-color: #2563EB;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 6px;
                margin: 2px 0px 2px 2px;
            }
            QScrollBar::handle:vertical {
                background: #475569;
                border-radius: 3px;
                min-height: 24px;
            }
            QScrollBar::handle:vertical:hover {
                background: #38BDF8;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
                background: transparent;
            }
            QLineEdit {
                background-color: rgba(30, 41, 59, 220);
                color: #F8FAFC;
                border: 1px solid #334155;
                border-radius: 9px;
                padding: 6px 10px;
                font-family: "Noto Sans";
                font-size: 12px;
            }
            QLineEdit:focus {
                border: 1px solid #38BDF8;
                background-color: #1E293B;
            }
            QPushButton {
                background-color: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 #3B82F6,
                    stop:1 #2563EB
                );
                color: white;
                border: none;
                border-radius: 9px;
                padding: 6px 13px;
                font-family: "Noto Sans";
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #1D4ED8;
            }
            QPushButton:pressed {
                background-color: #1E40AF;
            }
            QPushButton#stopBtn {
                background-color: #DC2626;
            }
            QPushButton#stopBtn:hover {
                background-color: #B91C1C;
            }
            """
        )
        self.chat_panel.setObjectName("chatPanel")

        panel_layout = QVBoxLayout(self.chat_panel)
        panel_layout.setContentsMargins(11, 6, 11, 10)
        panel_layout.setSpacing(6)

        resize_pill = QFrame()
        resize_pill.setObjectName("resizePill")
        resize_pill.setFixedSize(36, 4)
        panel_layout.addWidget(resize_pill, alignment=Qt.AlignmentFlag.AlignCenter)

        self.reply_view = QTextBrowser()
        self.reply_view.setOpenExternalLinks(True)
        self.reply_view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.reply_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.reply_view.document().setDefaultStyleSheet(
            "a { color: #38BDF8; } "
            "code { background-color: #1E293B; color: #93C5FD; padding: 1px 4px; } "
            "pre { background-color: #0B1120; padding: 6px; border-radius: 6px; }"
        )
        self.reply_view.setPlainText("Hi! Click me or type a prompt below.")
        self.reply_view.setFixedHeight(28)
        panel_layout.addWidget(self.reply_view)

        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self.prompt_input = QLineEdit()
        self.prompt_input.setPlaceholderText("Ask Doom anything…  Ctrl+Super+L")
        self.prompt_input.returnPressed.connect(self._send_prompt)
        self.prompt_input.textEdited.connect(self._on_prompt_edited)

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

        settings_action = QAction("Settings...", self)
        settings_action.triggered.connect(self._open_settings_dialog)
        menu.addAction(settings_action)

        walk_action = QAction("Toggle Walking", self)
        walk_action.setCheckable(True)
        walk_action.setChecked(self._walk_enabled)
        walk_action.triggered.connect(self.set_walk_enabled)
        menu.addAction(walk_action)

        safe_action = QAction("Safe Mode (Confirm Actions)", self)
        safe_action.setCheckable(True)
        safe_action.setChecked(self._safe_mode)
        safe_action.triggered.connect(self.set_safe_mode)
        menu.addAction(safe_action)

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

    @staticmethod
    def _load_clean_history() -> list[dict]:
        """Load recent chat history without trailing unanswered user prompts from failed runs."""
        msgs = db_load_recent_chat(limit=16)
        while msgs and msgs[-1].get("role") == "user":
            msgs.pop()
        return msgs

    def _restore_or_position(self) -> None:
        """Restore saved window position if valid on screen, else dock at bottom-right."""
        sx = db_get_pref("pos_x", "")
        sy = db_get_pref("pos_y", "")
        if sx.lstrip("-").isdigit() and sy.lstrip("-").isdigit():
            cx, cy = self._clamp_to_screen(int(sx), int(sy))
            self.move(cx, cy)
        else:
            self._position_bottom_right()

    def _position_bottom_right(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        x = geo.right() - self.width() - 32
        y = geo.bottom() - self.height() - 12
        self.move(x, y)

    def _save_ui_prefs(self) -> None:
        db_set_pref("pos_x", str(self.x()))
        db_set_pref("pos_y", str(self.y()))
        db_set_pref("chat_width", str(self._chat_width))
        if self._user_reply_height is not None:
            db_set_pref("reply_height", str(self._user_reply_height))
        db_set_pref("walk_enabled", "1" if self._walk_enabled else "0")
        db_set_pref("safe_mode", "1" if self._safe_mode else "0")

    def paintEvent(self, event) -> None:  # noqa: N802
        """Clear the translucent backing store to avoid black-shadow artifacts when resizing."""
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(event.rect(), Qt.GlobalColor.transparent)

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
        db_set_pref("walk_enabled", "1" if enabled else "0")
        if not enabled:
            self._walk_step_timer.stop()
            if self.character.state == "walking":
                self.character.set_state("idle")

    def set_safe_mode(self, enabled: bool) -> None:
        self._safe_mode = enabled
        db_set_pref("safe_mode", "1" if enabled else "0")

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
        """Resize the reply box to fit its text cleanly, respecting manual mouse resizing."""
        doc = self.reply_view.document()
        width = max(210, self._chat_width - 26)
        doc.setTextWidth(width)
        if self._user_reply_height is not None:
            h = self._user_reply_height
        else:
            h = max(26, min(200, int(doc.size().height()) + 6))
        self.reply_view.setFixedHeight(h)
        old_bottom = self.y() + self.height()
        self.adjustSize()
        nx, ny = self._clamp_to_screen(self.x(), old_bottom - self.height())
        self.move(nx, ny)

    def _detect_resize_edge(self, local_pos: QPoint) -> str | None:
        """Detect if the mouse is on a resizable border of chat_panel."""
        m = 12
        w = self.chat_panel.width()
        left = local_pos.x() <= m
        right = local_pos.x() >= w - m
        top = local_pos.y() <= m
        if top and left:
            return "top-left"
        if top and right:
            return "top-right"
        if top:
            return "top"
        if left:
            return "left"
        if right:
            return "right"
        return None

    def _apply_resize_drag(self, global_pos: QPoint) -> None:
        """Resize chat_panel 1:1 with the mouse cursor while keeping the opposite edge anchored."""
        if not self._resize_edge:
            return
        dx = global_pos.x() - self._resize_start_pos.x()
        dy = global_pos.y() - self._resize_start_pos.y()

        new_w = self._resize_start_w
        new_h = self._resize_start_h

        if "left" in self._resize_edge:
            new_w = self._resize_start_w - dx
        elif "right" in self._resize_edge:
            new_w = self._resize_start_w + dx

        if "top" in self._resize_edge:
            new_h = self._resize_start_h - dy

        new_w = max(240, min(680, new_w))
        new_h = max(28, min(460, new_h))
        if new_w == self._chat_width and new_h == self._user_reply_height:
            return

        self._chat_width = new_w
        self._user_reply_height = new_h

        self.chat_panel.setFixedWidth(self._chat_width)
        self.reply_view.setFixedHeight(self._user_reply_height)
        if self.layout() is not None:
            self.layout().activate()
        sh = self.sizeHint()

        dw = sh.width() - self._resize_start_geo.width()
        nx = self._resize_start_geo.x() - (dw if "left" in self._resize_edge else 0)
        ny = (self._resize_start_geo.y() + self._resize_start_geo.height()) - sh.height()
        self.setGeometry(nx, ny, sh.width(), sh.height())
        self.update()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.chat_panel:
            etype = event.type()
            if etype == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                edge = self._detect_resize_edge(event.position().toPoint())
                if edge:
                    self._resize_edge = edge
                    self._resize_start_pos = event.globalPosition().toPoint()
                    self._resize_start_w = self._chat_width
                    self._resize_start_h = self.reply_view.height()
                    self._resize_start_geo = self.geometry()
                    return True
            elif etype == QEvent.Type.MouseMove:
                if self._resize_edge and (event.buttons() & Qt.MouseButton.LeftButton):
                    self._apply_resize_drag(event.globalPosition().toPoint())
                    return True
                edge = self._detect_resize_edge(event.position().toPoint())
                cursor_map = {
                    "top": Qt.CursorShape.SizeVerCursor,
                    "left": Qt.CursorShape.SizeHorCursor,
                    "right": Qt.CursorShape.SizeHorCursor,
                    "top-left": Qt.CursorShape.SizeFDiagCursor,
                    "top-right": Qt.CursorShape.SizeBDiagCursor,
                }
                if edge:
                    self.chat_panel.setCursor(cursor_map[edge])
                else:
                    self.chat_panel.unsetCursor()
            elif etype == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                if self._resize_edge:
                    self._resize_edge = None
                    nx, ny = self._clamp_to_screen(self.x(), self.y())
                    self.move(nx, ny)
                    self._save_ui_prefs()
                    return True
            elif etype == QEvent.Type.Leave and not self._resize_edge:
                self.chat_panel.unsetCursor()
        return super().eventFilter(obj, event)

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

    def _close_chat_if_open(self) -> None:
        if self._chat_open:
            self._toggle_chat(False)

    def _run_quick_prompt(self, prompt: str) -> None:
        if not self._chat_open:
            self._toggle_chat(True)
        self.prompt_input.setText(prompt)
        self._send_prompt()

    def _on_prompt_edited(self, text: str) -> None:
        if self.worker is not None:
            return
        if text and self.character.state == "idle":
            self.character.set_state("curious")
        elif not text and self.character.state == "curious":
            self.character.set_state("idle")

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
        if self.worker is None and self.character.state in (
            "happy",
            "excited",
            "talking",
            "error",
            "waving",
        ):
            self.character.set_state("idle")

    def _open_memory_dialog(self) -> None:
        MemoryDialog(self).exec()

    def _select_character(self, character_id: str) -> None:
        if not self.character.set_character(character_id):
            return
        self.character_id = character_id
        db_set_pref("character_id", character_id)
        self._show_temporary_bubble(
            get_character(character_id).greeting,
            state="waving",
            duration_ms=5500,
        )

    def _open_settings_dialog(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec() != SettingsDialog.DialogCode.Accepted:
            return
        self.settings = replace(
            self.settings,
            model=db_get_pref("model", self.settings.model) or self.settings.model,
            base_url=db_get_pref("base_url", self.settings.base_url) or self.settings.base_url,
        )
        os.environ["DOOM_INPUT_BACKEND"] = db_get_pref("input_backend", "auto")
        self._reduce_motion = db_get_pref("reduce_motion", "0") == "1"
        self.character.set_reduced_motion(self._reduce_motion)
        if self._reduce_motion:
            self.set_walk_enabled(False)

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
        self._show_temporary_bubble(
            get_character(self.character_id).greeting,
            state="waving",
            duration_ms=5500,
        )

    def _check_reminders(self) -> None:
        due = db_pop_due_reminders()
        for r in due:
            msg = f"Reminder: {r['message']}"
            send_notification("Doom Reminder", r["message"])
            self._show_temporary_bubble(msg, state="happy", duration_ms=9000)

    def _on_long_idle(self) -> None:
        if self.worker is None and not self._dragging and self.isVisible() and not self._chat_open:
            if self.character.state == "idle":
                self.character.set_state("sleeping")
        self._inactivity_timer.start(90000)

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
                self._save_ui_prefs()
            if was_click and self.character.geometry().contains(event.position().toPoint()):
                self._toggle_chat()
            event.accept()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self._dragging = False
        super().focusOutEvent(event)

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = self._build_context_menu()
        menu.exec(global_pos)

    def _build_context_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setStyleSheet(_MENU_STYLE)
        chat_act = menu.addAction("Hide Chat" if self._chat_open else "Ask / Chat")
        chat_act.triggered.connect(lambda: self._toggle_chat())

        clear_act = menu.addAction("Clear Chat")
        clear_act.triggered.connect(self._clear_chat)

        character_menu = menu.addMenu("Character")
        for profile in CHARACTERS:
            character_action = character_menu.addAction(profile.name)
            character_action.setCheckable(True)
            character_action.setChecked(profile.id == self.character_id)
            character_action.triggered.connect(
                lambda checked=False, selected_id=profile.id: self._select_character(selected_id)
            )

        menu.addSeparator()
        screen_act = menu.addAction("Screen summary")
        screen_act.setEnabled(self.worker is None)
        screen_act.triggered.connect(
            lambda: self._run_quick_prompt("Give me a concise overview of what is currently on my screen.")
        )
        ideas_act = menu.addAction("Ideas")
        ideas_act.setEnabled(self.worker is None)
        ideas_act.triggered.connect(
            lambda: self._run_quick_prompt("Give me one useful, practical suggestion for what you can help me with.")
        )
        mem_act = menu.addAction("Memory & Notes...")
        mem_act.triggered.connect(self._open_memory_dialog)
        settings_act = menu.addAction("Settings...")
        settings_act.triggered.connect(self._open_settings_dialog)

        menu.addSeparator()
        walk_act = menu.addAction("Disable Walking" if self._walk_enabled else "Enable Walking")
        walk_act.triggered.connect(lambda: self.set_walk_enabled(not self._walk_enabled))

        safe_act = menu.addAction("Disable Safe Mode" if self._safe_mode else "Enable Safe Mode")
        safe_act.triggered.connect(lambda: self.set_safe_mode(not self._safe_mode))

        hide_act = menu.addAction("Hide to Tray")
        hide_act.triggered.connect(self.toggle_visibility)

        menu.addSeparator()
        quit_act = menu.addAction("Quit Doom")
        quit_act.triggered.connect(self._quit_app)
        return menu

    def _quit_app(self) -> None:
        """Stop timers/workers cleanly and exit the application."""
        self._save_ui_prefs()
        self._walk_step_timer.stop()
        self._behavior_timer.stop()
        self._idle_reset_timer.stop()
        self._bubble_autohide_timer.stop()
        self._reminder_timer.stop()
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
        self.character.set_state("thinking")
        self._pending_user_text = text
        self.reply_view.setPlainText("Thinking...")
        self._fit_reply_height()
        self._idle_reset_timer.stop()
        self._bubble_autohide_timer.stop()
        self._inactivity_timer.start(90000)

        active_settings = replace(self.settings, auto_approve=not self._safe_mode)
        self.worker = AIWorker(
            active_settings,
            self.registry,
            self.history,
            text,
            self,
            character_id=self.character_id,
        )
        self.worker.state_changed.connect(self.character.set_state)
        self.worker.status_update.connect(self._on_status_update)
        self.worker.stream_started.connect(self._on_stream_started)
        self.worker.partial_reply.connect(self._on_partial_reply)
        self.worker.confirm_requested.connect(self._on_confirm_requested)
        self.worker.finished_reply.connect(self._on_finished_reply)
        self.worker.error_occurred.connect(self._on_error)
        self.worker.start()

    def _on_status_update(self, status: str) -> None:
        self.reply_view.setPlainText(status)
        if self._chat_open:
            self._fit_reply_height()

    def _on_partial_reply(self, partial: str) -> None:
        if not partial:
            return
        cursor = self.reply_view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(partial)
        self.reply_view.setTextCursor(cursor)
        sb = self.reply_view.verticalScrollBar()
        sb.setValue(sb.maximum())
        if self._chat_open and self._user_reply_height is None:
            self._fit_reply_height()

    def _on_stream_started(self) -> None:
        self.reply_view.clear()
        if self._chat_open and self._user_reply_height is None:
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
        if self._pending_user_text:
            db_append_chat("user", self._pending_user_text)
            self._pending_user_text = ""
        db_append_chat("assistant", reply)
        self.reply_view.setMarkdown(reply)
        self._cleanup_worker()
        if reply.strip() != "Stopped.":
            self.character.set_state("excited")
        self._fit_reply_height()
        self._idle_reset_timer.start(3200)
        if not self.isVisible():
            send_notification("Doom", reply[:160])

    def _on_error(self, message: str) -> None:
        self._pending_user_text = ""
        self.reply_view.setPlainText(f"Error: {message}")
        self._cleanup_worker()
        self._fit_reply_height()
        self._idle_reset_timer.start(4000)
        if not self.isVisible():
            send_notification("Doom Error", message[:160])
