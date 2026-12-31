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
    db_add_reminder,
    db_append_chat,
    db_cancel_reminder,
    db_clear_chat,
    db_get_pref,
    db_list_reminders,
    db_load_memories,
    db_load_recent_chat,
    db_pop_due_reminders,
    db_search_chat,
    db_set_pref,
    init_db,
)
from src.ai.memory import (
    cancel_reminder,
    delete_note,
    forget_fact,
    list_reminders,
    recall_memories,
    remember_fact,
    save_note,
    search_chat_history,
    search_notes,
    set_reminder,
)
from src.ai.tools_registry import RiskLevel
from src.config import PROJECT_ROOT, Settings, load_settings
from src.tools import build_default_registry
from src.tools.app_tools import close_app, open_app, open_url
from src.tools.desktop_tools import create_drawing
from src.tools.file_tools import move_path, read_file_content, search_files, write_code_file, write_docx_file
from src.tools.input_tools import click_screen, drag_screen, move_cursor, scroll_screen
from src.tools.system_tools import get_current_time, get_system_info, run_terminal_command
from src.ui.character_widget import VALID_STATES, CharacterWidget
from src.ui.companion_window import CompanionWindow
from src.ui.memory_dialog import MemoryDialog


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
            "move_path",
            "type_text",
            "press_shortcut",
            "move_cursor",
            "click_screen",
            "scroll_screen",
            "drag_screen",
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
            "set_reminder",
            "list_reminders",
            "cancel_reminder",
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

            # UI preferences and reminders
            db_set_pref("chat_width", "420", db_path=db_file)
            self.assertEqual(db_get_pref("chat_width", db_path=db_file), "420")
            rid = db_add_reminder("Stand up", "2000-01-01T00:00:00+00:00", db_path=db_file)
            self.assertEqual(len(db_list_reminders(db_path=db_file)), 1)
            due = db_pop_due_reminders("2026-01-01T00:00:00+00:00", db_path=db_file)
            self.assertEqual(len(due), 1)
            self.assertEqual(due[0]["id"], rid)
            self.assertEqual(db_list_reminders(db_path=db_file), [])
            rid2 = db_add_reminder("Drink water", "2099-01-01T00:00:00+00:00", db_path=db_file)
            self.assertTrue(db_cancel_reminder(rid2, db_path=db_file))

        res = save_note("_test_note", "buy milk", "errands")
        self.assertIn("Saved note #", res)
        note_id = int(res.split("#")[1].split(":")[0])
        self.assertIn("buy milk", search_notes("_test_note"))
        self.assertIn("Deleted note", delete_note(note_id))
        self.assertIn("Please provide", search_chat_history(""))

        rem_res = set_reminder(10, "_test_reminder")
        self.assertIn("Reminder #", rem_res)
        rem_id = int(rem_res.split("#")[1].split(" ")[0])
        self.assertIn("_test_reminder", list_reminders())
        self.assertIn("Cancelled reminder", cancel_reminder(rem_id))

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
        self.assertLessEqual(settings.max_tool_rounds, 16)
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

    def test_os_cursor_and_click_tools(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        with (
            patch("src.tools.input_tools.shutil.which", return_value="/usr/bin/ydotool"),
            patch("src.tools.input_tools._screen_size", return_value=(1920, 1080)),
            patch("src.tools.input_tools.subprocess.run", return_value=SimpleNamespace(returncode=0, stderr="")) as run_mock,
        ):
            self.assertIn("Moved cursor to (500, 500) -> (960px, 540px)", move_cursor(500, 500))
            self.assertIn("Clicked left button at (235, 275)", click_screen(235, 275))
            # Verify click_screen sends full click 0xC0 (down+up), never 0x40 alone
            last_cmd = run_mock.call_args[0][0]
            self.assertEqual(last_cmd, ["ydotool", "click", "0xC0"])
            self.assertIn("Double-clicked right button", click_screen(10, 20, button="right", double=True))
            self.assertIn("Unsupported button", click_screen(10, 20, button="invalid"))
            self.assertIn("Scrolled down by 5", scroll_screen(-5))
            drag_res = drag_screen(100, 100, 500, 500)
            self.assertIn("Dragged from (100, 100) to (500, 500)", drag_res)
            # Verify drag_screen always releases left button (0x80) at the end
            self.assertEqual(run_mock.call_args[0][0], ["ydotool", "click", "0x80"])

    def test_move_path_moves_file_and_blocks_protected(self) -> None:
        import tempfile

        self.assertIn("BLOCKED", move_path(".env", "/tmp/evil.env"))
        with tempfile.TemporaryDirectory() as tmp:
            src_file = Path(tmp) / "a.txt"
            dest_dir = Path(tmp) / "folder"
            dest_dir.mkdir()
            src_file.write_text("hello", encoding="utf-8")
            res = move_path(str(src_file), str(dest_dir))
            self.assertIn("Moved", res)
            self.assertFalse(src_file.exists())
            self.assertTrue((dest_dir / "a.txt").is_file())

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

    def test_stream_completion_accumulates_text_and_tool_calls(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        chunks = [
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Hello ", tool_calls=None))]),
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Doom!", tool_calls=None))]),
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        delta=SimpleNamespace(
                            content=None,
                            tool_calls=[
                                SimpleNamespace(
                                    index=0,
                                    id="tc_1",
                                    function=SimpleNamespace(name="get_current", arguments='{"a":'),
                                )
                            ],
                        )
                    )
                ]
            ),
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        delta=SimpleNamespace(
                            content=None,
                            tool_calls=[
                                SimpleNamespace(
                                    index=0,
                                    id=None,
                                    function=SimpleNamespace(name="_time", arguments="1}"),
                                )
                            ],
                        )
                    )
                ]
            ),
        ]
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = iter(chunks)

        settings = Settings(api_key="test", base_url="http://localhost", model="test", allowed_dirs=[PROJECT_ROOT])
        worker = AIWorker(settings, build_default_registry(), [], "hi")
        text, tcs = worker._stream_completion(mock_client, [], [])
        self.assertEqual(text, "Hello Doom!")
        self.assertEqual(len(tcs), 1)
        self.assertEqual(tcs[0]["function"]["name"], "get_current_time")
        self.assertEqual(tcs[0]["function"]["arguments"], '{"a":1}')

        # Gemini-style chunks where index=None and each parallel tool call has a distinct id
        gemini_chunks = [
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        delta=SimpleNamespace(
                            content=None,
                            tool_calls=[
                                SimpleNamespace(
                                    index=None,
                                    id="call_1",
                                    extra_content={"google": {"thought_signature": "sig1"}},
                                    function=SimpleNamespace(name="open_app", arguments='{"app_name":"firefox"}'),
                                ),
                                SimpleNamespace(
                                    index=None,
                                    id="call_2",
                                    extra_content={"google": {"thought_signature": "sig2"}},
                                    function=SimpleNamespace(name="open_url", arguments='{"url":"https://example.com"}'),
                                ),
                            ],
                        )
                    )
                ]
            )
        ]
        mock_client.chat.completions.create.return_value = iter(gemini_chunks)
        _, g_tcs = worker._stream_completion(mock_client, [], [])
        self.assertEqual(len(g_tcs), 2)
        self.assertEqual(g_tcs[0]["function"]["name"], "open_app")
        self.assertEqual(g_tcs[1]["function"]["name"], "open_url")
        self.assertEqual(g_tcs[0]["extra_content"]["google"]["thought_signature"], "sig1")

    def test_companion_window_ui_branding_and_chat(self) -> None:
        from unittest.mock import patch

        settings = Settings(api_key="test", base_url="http://localhost", model="test", allowed_dirs=[PROJECT_ROOT])
        with (
            patch("src.ui.companion_window.db_get_pref", return_value=""),
            patch("src.ui.companion_window.db_set_pref"),
            patch("src.ui.companion_window.db_load_recent_chat", return_value=[]),
            patch("src.ui.companion_window.db_clear_chat"),
            patch("src.ui.companion_window.db_pop_due_reminders", return_value=[]),
        ):
            win = CompanionWindow(settings, build_default_registry())
            try:
                self.assertEqual(win.windowTitle(), "Doom")
                self.assertEqual(win.tray.toolTip(), "Doom")
                self.assertFalse(win._walk_step_timer.isActive())
                self.assertIn("sleeping", VALID_STATES)
                cx, cy = win._clamp_to_screen(-5000, -5000)
                self.assertGreaterEqual(cx, 0)
                self.assertGreaterEqual(cy, 0)
                win._toggle_chat(True)
                self.assertTrue(win._chat_open)
                self.assertLess(win.reply_view.height(), 60)

                win._on_partial_reply("Streaming response...")
                self.assertEqual(win.reply_view.toPlainText(), "Streaming response...")

                win.set_safe_mode(True)
                self.assertTrue(win._safe_mode)
                win.set_safe_mode(False)
                self.assertFalse(win._safe_mode)

                # Simulate mouse-drag resize from top-right edge
                win._resize_edge = "top-right"
                win._resize_start_pos = win.pos()
                win._resize_start_w = win._chat_width
                win._resize_start_h = win.reply_view.height()
                win._resize_start_geo = win.geometry()
                from PySide6.QtCore import QPoint

                win._apply_resize_drag(win.pos() + QPoint(40, -60))
                self.assertGreater(win.chat_panel.width(), 316)
                self.assertGreater(win.reply_view.height(), 60)
                win._resize_edge = None

                win._clear_chat()
                self.assertIn("Chat cleared", win.reply_view.toPlainText())
            finally:
                win._quit_app()
                win.close()

    def test_memory_dialog_has_three_tabs(self) -> None:
        dlg = MemoryDialog()
        try:
            self.assertEqual(dlg.tabs.count(), 3)
            self.assertEqual(dlg.tabs.tabText(0), "Memories")
            self.assertEqual(dlg.tabs.tabText(1), "Notes")
            self.assertEqual(dlg.tabs.tabText(2), "Reminders")
        finally:
            dlg.close()

    def test_character_widget_paints_all_states(self) -> None:
        widget = CharacterWidget()
        for state in VALID_STATES:
            widget.set_state(state)
            pm = widget.grab()
            self.assertFalse(pm.isNull())


if __name__ == "__main__":
    unittest.main()
