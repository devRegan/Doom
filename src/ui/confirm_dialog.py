"""Confirmation dialog for medium/high-risk Doom actions."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)


class ConfirmActionDialog(QDialog):
    """Modal confirmation dialog that defaults to No."""

    def __init__(self, tool_name: str, summary: str, details: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Confirm Doom Action")
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setMinimumWidth(420)
        self.setStyleSheet(
            """
            QDialog {
                background-color: #0F172A;
                color: #E2E8F0;
                border: 1px solid #334155;
                border-radius: 10px;
            }
            QLabel#title {
                font-size: 14px;
                font-weight: bold;
                color: #F8FAFC;
            }
            QTextEdit {
                background-color: #1E293B;
                color: #CBD5E1;
                border: 1px solid #334155;
                border-radius: 6px;
                font-family: monospace;
                font-size: 12px;
                padding: 6px;
            }
            QPushButton {
                padding: 7px 16px;
                border-radius: 6px;
                font-weight: 600;
            }
            QPushButton#noBtn {
                background-color: #334155;
                color: #F8FAFC;
            }
            QPushButton#noBtn:hover {
                background-color: #475569;
            }
            QPushButton#yesBtn {
                background-color: #2563EB;
                color: #FFFFFF;
            }
            QPushButton#yesBtn:hover {
                background-color: #1D4ED8;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        title_lbl = QLabel(f"Allow action: {tool_name}?")
        title_lbl.setObjectName("title")
        layout.addWidget(title_lbl)

        summary_lbl = QLabel(summary)
        summary_lbl.setWordWrap(True)
        layout.addWidget(summary_lbl)

        details_box = QTextEdit()
        details_box.setReadOnly(True)
        details_box.setPlainText(details)
        details_box.setMaximumHeight(140)
        layout.addWidget(details_box)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        no_btn = QPushButton("No (Cancel)")
        no_btn.setObjectName("noBtn")
        no_btn.setDefault(True)
        no_btn.setAutoDefault(True)
        no_btn.clicked.connect(self.reject)

        yes_btn = QPushButton("Yes, Run")
        yes_btn.setObjectName("yesBtn")
        yes_btn.clicked.connect(self.accept)

        btn_row.addWidget(no_btn)
        btn_row.addWidget(yes_btn)
        layout.addLayout(btn_row)
