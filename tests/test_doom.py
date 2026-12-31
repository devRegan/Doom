"""Full test suite for Doom: safety rules, memory, registry, AI worker, and UI."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from src.ai.client import AIWorker, build_system_prompt, trim_history
from src.ai.database import (
    db_append_chat,
    db_clear_chat,
    db_load_memories,
    db_load_recent_chat,
    db_search_chat,
    init_db,
)
from src.ai.memory import (
    delete_note,
    forget_fact,
    recall_memories,
    remember_fact,
    save_note,
    search_chat_history,
    search_notes,
)
from src.ai.tools_registry import RiskLevel
from src.config import PROJECT_ROOT, Settings, load_settings
from src.tools import build_default_registry
from src.tools.file_tools import search_files, write_code_file
from src.tools.system_tools import get_current_time, get_system_info, run_terminal_command
from src.ui.character_widget import VALID_STATES, CharacterWidget
from src.ui.companion_window import CompanionWindow


class DoomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_registry_has_all_core_tools(self) -> None:
        reg = build_default_registry()
        expected = [
            "get_current_time",
            "get_system_info",
            "run_terminal_command",
            "open_app",
            "close_app",
            "open_url",
            "open_tabs",
            "web_search",
            "play_youtube",
            "list_files",
            "search_files",
            "read_file_content",
            "write_code_file",
            "type_text",
            "press_shortcut",
            "set_volume",
            "media_control",
            "inspect_screen",
            "get_clipboard",
            "set_clipboard",
            "fetch_webpage",
            "remember_fact",
            "recall_memories",
            "forget_fact",
            "save_note",
            "search_notes",
            "delete_note",
            "search_chat_history",
        ]
        for name in expected:
            self.assertIsNotNone(reg.get(name), f"Missing tool: {name}")
        self.assertEqual(reg.get("get_current_time").risk, RiskLevel.SAFE)
        self.assertEqual(reg.get("run_terminal_command").risk, RiskLevel.CONFIRM)
        self.assertEqual(len(reg.schemas()), len(expected) + 1)  # + send_notification

    def test_protected_files_cannot_be_modified(self) -> None:
        res = write_code_file(".env", "API_KEY=hacked", open_in_vscode=False)
        self.assertIn("BLOCKED", res)

    def test_destructive_terminal_commands_blocked(self) -> None:
        self.assertIn("BLOCKED", run_terminal_command("rm -rf /"))
        self.assertIn("sudo", run_terminal_command("sudo pacman -Syu").lower())

    def test_system_info_and_time(self) -> None:
        self.assertTrue(get_current_time())
        self.assertIn("Python:", get_system_info())

    def test_trim_history_drops_orphan_tool_messages(self) -> None:
        msgs = [
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]},
            {"role": "tool", "tool_call_id": "1", "content": "ok"},
            {"role": "assistant", "content": "done"},
            {"role": "user", "content": "next"},
        ]
        trimmed = trim_history(msgs, 3)
        self.assertNotEqual(trimmed[0]["role"], "tool")

    def test_memory_blocks_secrets_and_roundtrips(self) -> None:
        self.assertIn("BLOCKED", remember_fact("user_password", "1234"))
        self.assertIn("BLOCKED", remember_fact("my_api_key", "secret"))
        remember_fact("_test_pref", "chrome")
        self.assertIn("_test_pref: chrome", recall_memories())
        forget_fact("_test_pref")
        self.assertNotIn("_test_pref", recall_memories())

    def test_sqlite_notes_and_chat_history(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "test.db"
            init_db(db_file)
            db_append_chat("user", "hello doom", db_path=db_file)
            db_append_chat("assistant", "hi there", db_path=db_file)
            recent = db_load_recent_chat(db_path=db_file)
            self.assertEqual(len(recent), 2)
            self.assertEqual(recent[0]["content"], "hello doom")
            found = db_search_chat("doom", db_path=db_file)
            self.assertEqual(len(found), 1)
            db_clear_chat(db_path=db_file)
            self.assertEqual(db_load_recent_chat(db_path=db_file), [])
            self.assertEqual(db_load_memories(db_path=db_file), {})

        res = save_note("_test_note", "buy milk", "errands")
        self.assertIn("Saved note #", res)
        note_id = int(res.split("#")[1].split(":")[0])
        self.assertIn("buy milk", search_notes("_test_note"))
        self.assertIn("Deleted note", delete_note(note_id))
        self.assertIn("Please provide", search_chat_history(""))

    def test_search_files_finds_main(self) -> None:
        res = search_files(".", "*.py", "CompanionWindow")
        self.assertIn("main.py", res)

    def test_system_prompt_uses_doom_name(self) -> None:
        prompt = build_system_prompt()
        self.assertIn("You are Doom,", prompt)
        self.assertNotIn("Byte", prompt)

    def test_load_settings_includes_project_root(self) -> None:
        settings = load_settings()
        self.assertIn(PROJECT_ROOT.resolve(), settings.allowed_dirs)

    def test_worker_execute_tool_catches_errors(self) -> None:
        settings = Settings(api_key="test", base_url="http://localhost", model="test", allowed_dirs=[PROJECT_ROOT])
        worker = AIWorker(settings, build_default_registry(), [], "hi")

        def broken_tool() -> str:
            raise RuntimeError("boom")

        out = worker._execute_tool("broken_tool", broken_tool, {})
        self.assertIn("Tool 'broken_tool' error: boom", out)

    def test_character_widget_states(self) -> None:
        widget = CharacterWidget()
        for state in VALID_STATES:
            widget.set_state(state)
            self.assertEqual(widget.state, state)
        widget.set_state("nonexistent")
        self.assertEqual(widget.state, "idle")

    def test_companion_window_ui_branding_and_chat(self) -> None:
        settings = Settings(api_key="test", base_url="http://localhost", model="test", allowed_dirs=[PROJECT_ROOT])
        win = CompanionWindow(settings, build_default_registry())
        try:
            self.assertEqual(win.windowTitle(), "Doom")
            self.assertEqual(win.tray.toolTip(), "Doom")
            self.assertFalse(win._walk_step_timer.isActive())
            win._toggle_chat(True)
            self.assertTrue(win._chat_open)
            self.assertLess(win.reply_view.height(), 60)
            win._clear_chat()
            self.assertIn("Chat cleared", win.reply_view.toPlainText())
        finally:
            win._quit_app()
            win.close()


if __name__ == "__main__":
    unittest.main()
