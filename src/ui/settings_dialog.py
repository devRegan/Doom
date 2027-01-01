"""Application and desktop-interaction preferences."""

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
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from src.ai.database import db_get_pref, db_set_pref
from src.config import Settings


class SettingsDialog(QDialog):
    """Edit provider and input preferences without exposing the API key."""

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Doom Settings")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumWidth(440)
        self.setStyleSheet(
            """
            QDialog { background: #0F172A; color: #E2E8F0; }
            QLabel { color: #CBD5E1; }
            QLineEdit, QComboBox {
                background: #1E293B; color: #F8FAFC;
                border: 1px solid #334155; border-radius: 6px; padding: 7px;
            }
            QLineEdit:focus, QComboBox:focus { border-color: #38BDF8; }
            QDialogButtonBox QPushButton {
                background: #2563EB; color: white; border: none;
                border-radius: 6px; padding: 7px 14px;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        form = QFormLayout()
        self.model_field = QLineEdit(
            db_get_pref("model", settings.model) or settings.model
        )
        self.base_url_field = QLineEdit(
            db_get_pref("base_url", settings.base_url) or settings.base_url
        )
        self.input_backend = QComboBox()
        for label, value in (
            ("Automatic (recommended)", "auto"),
            ("ydotool (Wayland)", "ydotool"),
            ("XTest (X11)", "xtest"),
        ):
            self.input_backend.addItem(label, value)
        selected_backend = db_get_pref("input_backend", os.getenv("DOOM_INPUT_BACKEND", "auto"))
        selected_index = self.input_backend.findData(selected_backend)
        self.input_backend.setCurrentIndex(max(0, selected_index))
        self.reduce_motion = QCheckBox("Reduce character motion")
        self.reduce_motion.setChecked(db_get_pref("reduce_motion", "0") == "1")

        if settings.api_key and settings.api_key != "your_google_or_openai_compatible_api_key_here":
            key_label = "Configured in .env"
        elif settings.is_configured:
            key_label = "Local endpoint; API key not required"
        else:
            key_label = "Missing from .env"
        key_status = QLabel(key_label)
        key_status.setToolTip("The API key is never displayed or stored by this dialog.")
        form.addRow("AI model", self.model_field)
        form.addRow("OpenAI-compatible API URL", self.base_url_field)
        form.addRow("API key", key_status)
        form.addRow("Mouse input backend", self.input_backend)
        layout.addLayout(form)
        layout.addWidget(self.reduce_motion)
        layout.addWidget(
            QLabel(
                "API keys remain in the local .env file. Changing the input backend takes effect immediately."
            )
        )
        self.error_label = QLabel()
        self.error_label.setStyleSheet("color: #FCA5A5;")
        layout.addWidget(self.error_label)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def _save(self) -> None:
        model = self.model_field.text().strip()
        base_url = self.base_url_field.text().strip()
        parsed = urlsplit(base_url)
        if not model:
            self.error_label.setText("The model name cannot be empty.")
            self.model_field.setFocus()
            return
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            self.error_label.setText("Enter a valid http:// or https:// API URL.")
            self.base_url_field.setFocus()
            return

        db_set_pref("model", model)
        db_set_pref("base_url", base_url)
        db_set_pref("input_backend", str(self.input_backend.currentData()))
        db_set_pref("reduce_motion", "1" if self.reduce_motion.isChecked() else "0")
        self.accept()
