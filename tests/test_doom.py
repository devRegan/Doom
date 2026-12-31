"""Full test suite for Doom: safety rules, memory, registry, AI worker, and UI."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from src.ai.client import (
    AIWorker,
    build_system_prompt,
    sanitize_history,
    strip_image_messages,
    trim_history,
)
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
from src.tools.app_tools import close_app, open_app, open_url
from src.tools.desktop_tools import create_drawing
from src.tools.file_tools import read_file_content, search_files, write_code_file, write_docx_file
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
            "write_docx_file",
            "type_text",
            "press_shortcut",
            "set_volume",
            "media_control",
            "inspect_screen",
            "get_clipboard",
            "set_clipboard",
            "fetch_webpage",
            "create_drawing",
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
        read_res = read_file_content(".env")
        self.assertIn("BLOCKED", read_res)
        search_res = search_files(".", "*", "API_KEY")
        self.assertNotIn(str((PROJECT_ROOT / ".env").resolve()), search_res.splitlines())

    def test_destructive_terminal_commands_blocked(self) -> None:
        self.assertIn("BLOCKED", run_terminal_command("rm -rf /"))
        self.assertIn("sudo", run_terminal_command("sudo pacman -Syu").lower())
        self.assertIn("BLOCKED", run_terminal_command("ydotool click 0x40"))
        self.assertIn("BLOCKED", run_terminal_command("ydotool mousedown 0x40"))
        self.assertIn("BLOCKED", run_terminal_command("python3 -c 'import pyautogui; pyautogui.mouseDown()'"))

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
        self.assertLessEqual(settings.max_tool_rounds, 8)
        self.assertTrue(worker._is_failed_result("Exit code 1:\nerror"))
        self.assertFalse(worker._is_failed_result("Exit code 0:\nok"))

        def broken_tool() -> str:
            raise RuntimeError("boom")

        out = worker._execute_tool("broken_tool", broken_tool, {})
        self.assertIn("Tool 'broken_tool' error: boom", out)

    def test_strip_image_messages_removes_screenshots(self) -> None:
        msgs = [
            {"role": "user", "content": "check screen"},
            {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,abc"}}]},
            {"role": "assistant", "content": "done"},
        ]
        cleaned = strip_image_messages(msgs)
        self.assertEqual(len(cleaned), 2)
        self.assertEqual(cleaned[0]["content"], "check screen")

    def test_sanitize_history_drops_incomplete_tool_calls(self) -> None:
        incomplete = [
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1"}, {"id": "c2"}]},
            {"role": "tool", "tool_call_id": "c1", "content": "partial"},
        ]
        self.assertEqual(sanitize_history(incomplete), [{"role": "user", "content": "hi"}])

        complete = [
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": None, "tool_calls": [{"id": "c1"}]},
            {"role": "tool", "tool_call_id": "c1", "content": "ok"},
        ]
        sanitized = sanitize_history(complete)
        self.assertEqual(len(sanitized), 3)
        self.assertEqual(sanitized[1]["content"], "")

    def test_maybe_attach_screenshot_downscales_large_image(self) -> None:
        import tempfile

        settings = Settings(api_key="test", base_url="http://localhost", model="test", allowed_dirs=[PROJECT_ROOT])
        worker = AIWorker(settings, build_default_registry(), [], "hi")
        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "wide.png"
            QImage(2000, 1000, QImage.Format.Format_RGB32).save(str(img_path), "PNG")
            attached = worker._maybe_attach_screenshot(f"ok [SCREENSHOT_PATH:{img_path}]")
            self.assertEqual(len(attached), 1)
            url = attached[0]["content"][1]["image_url"]["url"]
            self.assertTrue(url.startswith("data:image/jpeg;base64,"))

    def test_app_tools_handle_empty_input(self) -> None:
        self.assertIn("empty", open_app("   ").lower())
        self.assertIn("empty", close_app("").lower())

    def test_open_url_uses_system_default_browser_unless_specified(self) -> None:
        from unittest.mock import patch

        with patch("src.tools.app_tools.subprocess.Popen") as popen_mock:
            res = open_url("https://example.com")
            self.assertIn("xdg-open", res)
            self.assertEqual(popen_mock.call_args[0][0][0], "xdg-open")

    def test_write_docx_file_and_create_drawing(self) -> None:
        import tempfile
        import docx

        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "note.docx"
            res = write_docx_file(
                str(docx_path),
                "# Section\n- Point A\nHello world.",
                title="Test Doc",
                open_after=False,
            )
            self.assertIn("Saved Word document", res)
            loaded = docx.Document(str(docx_path))
            texts = [p.text for p in loaded.paragraphs]
            self.assertIn("Test Doc", texts)
            self.assertIn("Point A", texts)
            self.assertIn("Hello world.", texts)

            png_path = Path(tmp) / "art.png"
            draw_res = create_drawing(
                str(png_path),
                [
                    {"type": "circle", "x": 200, "y": 200, "r": 50, "color": "#2563EB", "fill": "#93C5FD"},
                    {"type": "star", "x": 400, "y": 200, "r": 40, "color": "#F59E0B", "fill": "#FDE68A"},
                    {"type": "heart", "x": 600, "y": 200, "size": 50, "color": "#DC2626", "fill": "#FCA5A5"},
                    {"type": "text", "x": 320, "y": 350, "text": "Doom", "color": "#0F172A"},
                ],
                open_after=False,
            )
            self.assertIn("Saved drawing", draw_res)
            self.assertTrue(png_path.is_file())
            self.assertFalse(QImage(str(png_path)).isNull())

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
            cx, cy = win._clamp_to_screen(-5000, -5000)
            self.assertGreaterEqual(cx, 0)
            self.assertGreaterEqual(cy, 0)
            win._toggle_chat(True)
            self.assertTrue(win._chat_open)
            self.assertLess(win.reply_view.height(), 60)

            # Simulate mouse-drag resize from top-right edge
            win._resize_edge = "top-right"
            win._resize_start_pos = win.pos()
            win._resize_start_w = win._chat_width
            win._resize_start_h = win.reply_view.height()
            win._resize_start_geo = win.geometry()
            from PySide6.QtCore import QPoint

            win._apply_resize_drag(win.pos() + QPoint(40, -60))
            self.assertGreater(win.chat_panel.width(), 308)
            self.assertGreater(win.reply_view.height(), 60)
            win._resize_edge = None

            win._clear_chat()
            self.assertIn("Chat cleared", win.reply_view.toPlainText())
        finally:
            win._quit_app()
            win.close()

    def test_character_widget_paints_all_states(self) -> None:
        widget = CharacterWidget()
        for state in VALID_STATES:
            widget.set_state(state)
            pm = widget.grab()
            self.assertFalse(pm.isNull())


if __name__ == "__main__":
    unittest.main()
