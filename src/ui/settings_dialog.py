"""Application, companion, and desktop-interaction preferences."""

from __future__ import annotations

import os
from urllib.parse import urlsplit

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.ai.database import db_get_pref, db_set_pref
from src.characters import CHARACTERS, DOOM_ROBOT_ID
from src.config import Settings


class SettingsDialog(QDialog):
    """Edit Doom preferences and access companion actions without cluttering its menu."""

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Doom Settings")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumSize(640, 570)
        self.resize(680, 610)
        self.pending_action: str | None = None
        self.setStyleSheet(
            """
            QDialog {
                background: #111111;
                color: #F4F1EA;
                font-family: "Noto Sans";
            }
            QLabel { color: #D7D4CD; }
            QLabel#dialogTitle {
                color: #FFFFFF;
                font-size: 21px;
                font-weight: 700;
            }
            QLabel#dialogSubtitle, QLabel#helpText {
                color: #99968F;
                font-size: 11px;
            }
            QTabWidget::pane {
                background: #171717;
                border: 1px solid #383838;
                border-radius: 6px;
                top: -1px;
            }
            QTabBar::tab {
                background: #1C1C1C;
                color: #B8B5AE;
                border: 1px solid #343434;
                border-bottom: none;
                padding: 9px 18px;
                margin-right: 4px;
            }
            QTabBar::tab:selected {
                background: #171717;
                color: #FFE000;
                border-top: 2px solid #FFE000;
            }
            QGroupBox {
                background: #1B1B1B;
                border: 1px solid #383838;
                border-radius: 6px;
                margin-top: 13px;
                padding: 14px 12px 10px;
                font-size: 12px;
                font-weight: 700;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
                color: #F4F1EA;
            }
            QLineEdit, QComboBox {
                background: #111111;
                color: #F4F1EA;
                border: 1px solid #414141;
                border-radius: 4px;
                padding: 8px 9px;
                min-height: 18px;
            }
            QLineEdit:focus, QComboBox:focus { border-color: #FFE000; }
            QComboBox::drop-down { border: none; width: 24px; }
            QComboBox QAbstractItemView {
                background: #1B1B1B;
                color: #F4F1EA;
                selection-background-color: #383838;
                selection-color: #FFE000;
                border: 1px solid #414141;
            }
            QCheckBox { spacing: 9px; color: #E7E4DD; }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border: 1px solid #666666;
                border-radius: 3px;
                background: #111111;
            }
            QCheckBox::indicator:checked {
                background: #FFE000;
                border-color: #FFE000;
            }
            QPushButton {
                background: #242424;
                color: #F4F1EA;
                border: 1px solid #414141;
                border-radius: 4px;
                padding: 8px 11px;
                min-height: 18px;
                text-align: left;
            }
            QPushButton:hover {
                border-color: #FFE000;
                color: #FFE000;
            }
            QPushButton#saveButton {
                background: #FFE000;
                color: #111111;
                border: none;
                font-weight: 700;
                padding: 8px 20px;
            }
            QPushButton#saveButton:hover { background: #F2D500; }
            QPushButton#cancelButton {
                background: transparent;
                border-color: #414141;
            }
            QDialogButtonBox { border-top: 1px solid #343434; }
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(12)

        header = QVBoxLayout()
        header.setSpacing(3)
        title = QLabel("Settings")
        title.setObjectName("dialogTitle")
        subtitle = QLabel("Personalize Doom and manage your companion tools.")
        subtitle.setObjectName("dialogSubtitle")
        header.addWidget(title)
        header.addWidget(subtitle)
        layout.addLayout(header)

        self.tabs = QTabWidget()
        self._build_companion_tab()
        self._build_appearance_tab()
        self._build_connection_tab(settings)
        layout.addWidget(self.tabs, stretch=1)

        self.error_label = QLabel()
        self.error_label.setStyleSheet("color: #FF8A7A;")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("saveButton")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setObjectName("cancelButton")
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def _build_companion_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        actions_group = QGroupBox("Quick actions")
        actions_grid = QGridLayout(actions_group)
        actions_grid.setContentsMargins(10, 14, 10, 8)
        actions_grid.setHorizontalSpacing(8)
        actions_grid.setVerticalSpacing(8)
        self.open_chat_button = QPushButton("Open chat")
        self.open_chat_button.clicked.connect(lambda: self._request_action("open_chat"))
        self.screen_summary_button = QPushButton("Screen summary")
        self.screen_summary_button.clicked.connect(lambda: self._request_action("screen_summary"))
        self.ideas_button = QPushButton("Ideas")
        self.ideas_button.clicked.connect(lambda: self._request_action("ideas"))
        memory_button = QPushButton("Memory and Notes")
        memory_button.clicked.connect(lambda: self._request_action("memory"))
        clear_chat_button = QPushButton("Clear chat")
        clear_chat_button.clicked.connect(lambda: self._request_action("clear_chat"))
        hide_button = QPushButton("Hide to tray")
        hide_button.clicked.connect(lambda: self._request_action("hide"))
        for index, button in enumerate(
            (
                self.open_chat_button,
                self.screen_summary_button,
                self.ideas_button,
                memory_button,
                clear_chat_button,
                hide_button,
            )
        ):
            actions_grid.addWidget(button, index // 2, index % 2)
        layout.addWidget(actions_group)
        layout.addStretch(1)
        self.tabs.addTab(page, "Companion")

    def _build_appearance_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        appearance_group = QGroupBox("Appearance")
        appearance_group.setMinimumHeight(210)
        appearance_layout = QVBoxLayout(appearance_group)
        appearance_layout.setContentsMargins(16, 18, 16, 14)
        appearance_layout.setSpacing(12)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Swiss Grid — Light", "light")
        self.theme_combo.addItem("Swiss Noir — Dark", "dark")
        selected_theme = db_get_pref("chat_theme", "light") or "light"
        theme_index = self.theme_combo.findData(selected_theme)
        self.theme_combo.setCurrentIndex(max(0, theme_index))

        self.character_combo = QComboBox()
        for profile in CHARACTERS:
            self.character_combo.addItem(profile.name, profile.id)
        selected_character = db_get_pref("character_id", DOOM_ROBOT_ID) or DOOM_ROBOT_ID
        character_index = self.character_combo.findData(selected_character)
        self.character_combo.setCurrentIndex(max(0, character_index))

        self.walk_enabled = QCheckBox("Let Doom walk across the screen")
        self.walk_enabled.setChecked(db_get_pref("walk_enabled", "1") == "1")
        self.reduce_motion = QCheckBox("Reduce character motion")
        self.reduce_motion.setChecked(db_get_pref("reduce_motion", "0") == "1")
        self.walk_enabled.setEnabled(not self.reduce_motion.isChecked())
        self.reduce_motion.toggled.connect(self._update_motion_controls)

        for label_text, combo in (
            ("Chat theme", self.theme_combo),
            ("Companion", self.character_combo),
        ):
            row = QHBoxLayout()
            row.setSpacing(12)
            label = QLabel(label_text)
            label.setFixedWidth(92)
            row.addWidget(label)
            row.addWidget(combo, stretch=1)
            appearance_layout.addLayout(row)
        appearance_layout.addWidget(self.walk_enabled)
        appearance_layout.addWidget(self.reduce_motion)
        layout.addWidget(appearance_group)
        layout.addStretch(1)
        self.tabs.addTab(page, "Appearance")

    def _update_motion_controls(self, reduce_motion: bool) -> None:
        self.walk_enabled.setEnabled(not reduce_motion)
        if reduce_motion:
            self.walk_enabled.setChecked(False)

    def _build_connection_tab(self, settings: Settings) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        connection_group = QGroupBox("AI connection")
        form = QFormLayout(connection_group)
        form.setContentsMargins(12, 16, 12, 10)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(20)

        self.model_field = QLineEdit(
            db_get_pref("model", settings.model) or settings.model
        )
        self.base_url_field = QLineEdit(
            db_get_pref("base_url", settings.base_url) or settings.base_url
        )
        form.addRow("Model", self.model_field)
        form.addRow("API URL", self.base_url_field)

        if settings.api_key and settings.api_key != "your_google_or_openai_compatible_api_key_here":
            key_label = "Configured in .env"
        elif settings.is_configured:
            key_label = "Local endpoint; API key not required"
        else:
            key_label = "Missing from .env"
        key_status = QLabel(key_label)
        key_status.setToolTip("The API key is never displayed or stored by this dialog.")
        form.addRow("API key", key_status)

        self.input_backend = QComboBox()
        for label, value in (
            ("Automatic (recommended)", "auto"),
            ("ydotool (Wayland)", "ydotool"),
            ("XTest (X11)", "xtest"),
        ):
            self.input_backend.addItem(label, value)
        selected_backend = db_get_pref("input_backend", os.getenv("DOOM_INPUT_BACKEND", "auto"))
        self.input_backend.setCurrentIndex(max(0, self.input_backend.findData(selected_backend)))
        form.addRow("Mouse input", self.input_backend)
        layout.addWidget(connection_group)

        note = QLabel(
            "API keys stay in the local .env file. Connection and input changes apply when you save."
        )
        note.setObjectName("helpText")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        self.tabs.addTab(page, "AI + Input")

    def _request_action(self, action: str) -> None:
        self._save()
        if self.result() == QDialog.DialogCode.Accepted:
            self.pending_action = action

    def _save(self) -> None:
        model = self.model_field.text().strip()
        base_url = self.base_url_field.text().strip()
        parsed = urlsplit(base_url)
        if not model:
            self.error_label.setText("The model name cannot be empty.")
            self.tabs.setCurrentIndex(2)
            self.model_field.setFocus()
            return
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            self.error_label.setText("Enter a valid http:// or https:// API URL.")
            self.tabs.setCurrentIndex(2)
            self.base_url_field.setFocus()
            return

        db_set_pref("model", model)
        db_set_pref("base_url", base_url)
        db_set_pref("input_backend", str(self.input_backend.currentData()))
        db_set_pref("reduce_motion", "1" if self.reduce_motion.isChecked() else "0")
        db_set_pref("chat_theme", str(self.theme_combo.currentData()))
        db_set_pref("character_id", str(self.character_combo.currentData()))
        db_set_pref(
            "walk_enabled",
            "1" if self.walk_enabled.isChecked() and not self.reduce_motion.isChecked() else "0",
        )
        self.accept()
