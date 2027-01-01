"""Dialog to view and manage saved local Doom memories, notes, and reminders."""

from __future__ import annotations

import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.ai.database import (
    db_cancel_reminder,
    db_delete_note,
    db_list_reminders,
    db_search_notes,
)
from src.ai.memory import forget_fact, load_memories, save_memories


class MemoryDialog(QDialog):
    """Lets the user inspect and manage memories, notes, and reminders stored in data/doom.db."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Doom Data & Memory")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumSize(450, 360)
        self.setStyleSheet(
            """
            QDialog {
                background-color: #0F172A;
                color: #E2E8F0;
            }
            QLabel {
                color: #94A3B8;
                font-family: "Noto Sans";
                font-size: 12px;
            }
            QTabWidget::pane {
                border: 1px solid #1E293B;
                border-radius: 10px;
                background-color: #0F172A;
                padding: 6px;
            }
            QTabBar::tab {
                background-color: #1E293B;
                color: #94A3B8;
                padding: 7px 16px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                margin-right: 4px;
                font-weight: 600;
            }
            QTabBar::tab:selected {
                background-color: #2563EB;
                color: #FFFFFF;
            }
            QListWidget {
                background-color: #1E293B;
                color: #F8FAFC;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 6px;
                font-family: "Noto Sans";
                font-size: 12px;
            }
            QListWidget::item {
                padding: 5px 6px;
                border-radius: 5px;
            }
            QListWidget::item:selected {
                background-color: #2563EB;
                color: #FFFFFF;
            }
            QPushButton {
                background-color: #334155;
                color: #F8FAFC;
                border: none;
                border-radius: 7px;
                padding: 7px 14px;
                font-family: "Noto Sans";
                font-weight: 600;
            }
            QPushButton:hover { background-color: #475569; }
            QPushButton#danger { background-color: #991B1B; }
            QPushButton#danger:hover { background-color: #DC2626; }
            """
        )

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(QLabel("Local data stored in data/doom.db:"))

        self.tabs = QTabWidget()

        # Tab 1: Memories
        mem_tab = QWidget()
        mem_layout = QVBoxLayout(mem_tab)
        self.mem_list = QListWidget()
        mem_layout.addWidget(self.mem_list)
        mem_btns = QHBoxLayout()
        del_mem = QPushButton("Delete Selected")
        del_mem.clicked.connect(self._delete_selected_memory)
        clr_mem = QPushButton("Clear All")
        clr_mem.setObjectName("danger")
        clr_mem.clicked.connect(self._clear_all_memories)
        mem_btns.addWidget(del_mem)
        mem_btns.addWidget(clr_mem)
        mem_btns.addStretch()
        mem_layout.addLayout(mem_btns)
        self.tabs.addTab(mem_tab, "Memories")

        # Tab 2: Notes
        notes_tab = QWidget()
        notes_layout = QVBoxLayout(notes_tab)
        self.notes_list = QListWidget()
        notes_layout.addWidget(self.notes_list)
        note_btns = QHBoxLayout()
        del_note = QPushButton("Delete Note")
        del_note.clicked.connect(self._delete_selected_note)
        note_btns.addWidget(del_note)
        note_btns.addStretch()
        notes_layout.addLayout(note_btns)
        self.tabs.addTab(notes_tab, "Notes")

        # Tab 3: Reminders
        rem_tab = QWidget()
        rem_layout = QVBoxLayout(rem_tab)
        self.rem_list = QListWidget()
        rem_layout.addWidget(self.rem_list)
        rem_btns = QHBoxLayout()
        del_rem = QPushButton("Cancel Reminder")
        del_rem.clicked.connect(self._cancel_selected_reminder)
        rem_btns.addWidget(del_rem)
        rem_btns.addStretch()
        rem_layout.addLayout(rem_btns)
        self.tabs.addTab(rem_tab, "Reminders")

        layout.addWidget(self.tabs)

        footer = QHBoxLayout()
        footer.addStretch()
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

        self._refresh()

    def _refresh(self) -> None:
        self.mem_list.clear()
        memories = load_memories()
        if not memories:
            self.mem_list.addItem("(No memories saved yet)")
            self.mem_list.setEnabled(False)
        else:
            self.mem_list.setEnabled(True)
            for k, v in memories.items():
                item = QListWidgetItem(f"{k}: {v}")
                item.setData(Qt.ItemDataRole.UserRole, k)
                self.mem_list.addItem(item)

        self.notes_list.clear()
        notes = db_search_notes(limit=50)
        if not notes:
            self.notes_list.addItem("(No notes saved yet)")
            self.notes_list.setEnabled(False)
        else:
            self.notes_list.setEnabled(True)
            for n in notes:
                tag = f" [{n['tags']}]" if n.get("tags") else ""
                item = QListWidgetItem(f"#{n['id']} {n['title']}{tag} — {n['content']}")
                item.setData(Qt.ItemDataRole.UserRole, n["id"])
                self.notes_list.addItem(item)

        self.rem_list.clear()
        rems = db_list_reminders(include_fired=False)
        if not rems:
            self.rem_list.addItem("(No active reminders)")
            self.rem_list.setEnabled(False)
        else:
            self.rem_list.setEnabled(True)
            for r in rems:
                try:
                    dt = datetime.datetime.fromisoformat(r["due_at"]).astimezone().strftime("%Y-%m-%d %H:%M")
                except Exception:
                    dt = r["due_at"]
                repeat = float(r.get("repeat_minutes") or 0)
                repeat_note = f" (every {repeat:g} min)" if repeat else ""
                item = QListWidgetItem(f"#{r['id']} [{dt}]{repeat_note} {r['message']}")
                item.setData(Qt.ItemDataRole.UserRole, r["id"])
                self.rem_list.addItem(item)

    def _delete_selected_memory(self) -> None:
        item = self.mem_list.currentItem()
        if not item:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        if key:
            forget_fact(str(key))
            self._refresh()

    def _clear_all_memories(self) -> None:
        save_memories({})
        self._refresh()

    def _delete_selected_note(self) -> None:
        item = self.notes_list.currentItem()
        if not item:
            return
        nid = item.data(Qt.ItemDataRole.UserRole)
        if nid is not None:
            db_delete_note(int(nid))
            self._refresh()

    def _cancel_selected_reminder(self) -> None:
        item = self.rem_list.currentItem()
        if not item:
            return
        rid = item.data(Qt.ItemDataRole.UserRole)
        if rid is not None:
            db_cancel_reminder(int(rid))
            self._refresh()
