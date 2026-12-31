"""Dialog to view and manage saved local Doom memories."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
)

from src.ai.memory import forget_fact, load_memories, save_memories


class MemoryDialog(QDialog):
    """Lets the user inspect and delete anything the companion remembers."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Doom Memory")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumSize(400, 300)
        self.setStyleSheet(
            """
            QDialog { background-color: #0F172A; color: #E2E8F0; }
            QListWidget {
                background-color: #1E293B;
                color: #F8FAFC;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 4px;
            }
            QPushButton {
                background-color: #334155;
                color: #F8FAFC;
                border-radius: 6px;
                padding: 6px 12px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #475569; }
            QPushButton#danger { background-color: #DC2626; }
            QPushButton#danger:hover { background-color: #B91C1C; }
            """
        )

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Saved preferences and facts (stored locally in data/memory.json):"))

        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget)

        btn_row = QHBoxLayout()
        del_btn = QPushButton("Delete Selected")
        del_btn.clicked.connect(self._delete_selected)

        clear_btn = QPushButton("Clear All")
        clear_btn.setObjectName("danger")
        clear_btn.clicked.connect(self._clear_all)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)

        btn_row.addWidget(del_btn)
        btn_row.addWidget(clear_btn)
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        self._refresh()

    def _refresh(self) -> None:
        self.list_widget.clear()
        memories = load_memories()
        if not memories:
            self.list_widget.addItem("(No memories saved yet)")
            self.list_widget.setEnabled(False)
        else:
            self.list_widget.setEnabled(True)
            for k, v in memories.items():
                self.list_widget.addItem(f"{k}: {v}")

    def _delete_selected(self) -> None:
        item = self.list_widget.currentItem()
        if not item:
            return
        key = item.text().split(":", 1)[0].strip()
        forget_fact(key)
        self._refresh()

    def _clear_all(self) -> None:
        save_memories({})
        self._refresh()
