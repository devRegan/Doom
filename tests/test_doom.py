"""Full test suite for Doom: safety rules, memory, registry, AI worker, and UI."""

from __future__ import annotations

import datetime
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton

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
    db_snooze_reminder,
    init_db,
)
from src.ai.memory import (
    cancel_reminder,
    delete_note,
    delete_workflow,
    forget_fact,
    list_reminders,
    list_workflows,
    recall_memories,
    remember_fact,
    save_note,
    search_chat_history,
    search_notes,
    save_workflow,
    set_reminder,
    snooze_reminder,
    run_workflow,
)
from src.ai.tools_registry import RiskLevel
from src.characters import CHARACTERS
from src.config import PROJECT_ROOT, Settings, load_settings
from src.tools import build_default_registry
from src.tools.app_tools import (
    close_app,
    compose_message,
    open_app,
    open_url,
    search_installed_apps,
)
from src.tools.desktop_tools import create_drawing, create_svg_drawing
from src.tools.file_tools import (
    _is_allowed,
    copy_path,
    create_csv_file,
    create_directory,
    find_files,
    move_path,
    open_file,
    read_file_content,
    search_files,
    trash_path,
    write_code_file,
    write_docx_file,
    write_pdf_file,
)
from src.tools.input_tools import click_screen, drag_screen, move_cursor, scroll_screen
from src.tools.media_audio_tools import set_volume
from src.tools.system_tools import (
    get_current_time,
    get_permission_status,
    get_resource_usage,
    get_system_info,
    get_system_status,
    open_system_settings,
    run_command_in_terminal,
    run_terminal_command,
    search_system_settings,
    set_gsettings_setting,
)
from src.ui.character_widget import (
    CHARACTER_PART_IDS,
    MOTION_PROFILES,
    VALID_STATES,
    CharacterWidget,
)
from src.ui.companion_window import CompanionWindow
from src.ui.memory_dialog import MemoryDialog
from src.ui.settings_dialog import SettingsDialog


class DoomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_registry_has_all_core_tools(self) -> None:
        reg = build_default_registry()
        expected = [
            "get_current_time",
            "get_system_info",
            "get_system_status",
            "get_permission_status",
            "get_resource_usage",
            "search_system_settings",
            "open_system_settings",
            "set_gsettings_setting",
            "run_terminal_command",
            "run_command_in_terminal",
            "search_installed_apps",
            "open_app",
            "close_app",
            "open_url",
            "open_tabs",
            "web_search",
            "play_youtube",
            "compose_message",
            "list_files",
            "find_files",
            "search_files",
            "read_file_content",
            "write_code_file",
            "write_docx_file",
            "write_pdf_file",
            "create_csv_file",
            "open_file",
            "create_directory",
            "copy_path",
            "trash_path",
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
            "create_svg_drawing",
            "remember_fact",
            "recall_memories",
            "forget_fact",
            "save_note",
            "search_notes",
            "delete_note",
            "search_chat_history",
            "set_reminder",
            "snooze_reminder",
            "list_reminders",
            "cancel_reminder",
            "save_workflow",
            "list_workflows",
            "run_workflow",
            "delete_workflow",
        ]
        for name in expected:
            self.assertIsNotNone(reg.get(name), f"Missing tool: {name}")
        self.assertEqual(reg.get("get_current_time").risk, RiskLevel.SAFE)
        self.assertEqual(reg.get("get_permission_status").risk, RiskLevel.SAFE)
        self.assertEqual(reg.get("run_terminal_command").risk, RiskLevel.CONFIRM)
        self.assertEqual(reg.get("run_command_in_terminal").risk, RiskLevel.CONFIRM)
        self.assertEqual(reg.get("compose_message").risk, RiskLevel.CONFIRM)
        self.assertEqual(reg.get("set_gsettings_setting").risk, RiskLevel.CONFIRM)
        self.assertEqual(reg.get("run_workflow").risk, RiskLevel.CONFIRM)
        protected_file_tools = (
            "list_files",
            "search_files",
            "read_file_content",
            "write_code_file",
            "write_docx_file",
            "write_pdf_file",
            "create_csv_file",
            "create_directory",
            "copy_path",
            "trash_path",
            "move_path",
            "create_drawing",
            "create_svg_drawing",
        )
        for name in protected_file_tools:
            self.assertEqual(reg.get(name).risk, RiskLevel.CONFIRM)
        self.assertEqual(len(reg.schemas()), len(expected) + 1)  # + send_notification

    def test_protected_files_cannot_be_modified(self) -> None:
        res = write_code_file(".env", "API_KEY=hacked", open_in_vscode=False)
        self.assertIn("BLOCKED", res)
        read_res = read_file_content(".env")
        self.assertIn("BLOCKED", read_res)
        search_res = search_files(".", "*", "API_KEY")
        self.assertNotIn(str((PROJECT_ROOT / ".env").resolve()), search_res.splitlines())

    def test_destructive_terminal_commands_blocked(self) -> None:
        from unittest.mock import patch

        self.assertIn("BLOCKED", run_terminal_command("rm -rf /"))
        with patch("src.tools.system_tools.subprocess.Popen") as popen_mock:
            self.assertIn("BLOCKED", run_terminal_command("rm -r -f /"))
            self.assertIn("BLOCKED", run_command_in_terminal("rm --recursive --force /"))
            popen_mock.assert_not_called()
        self.assertIn("sudo", run_terminal_command("sudo pacman -Syu").lower())
        self.assertIn("BLOCKED", run_command_in_terminal("reboot"))
        self.assertIn("BLOCKED", run_terminal_command("ydotool click 0x40"))
        self.assertIn("BLOCKED", run_terminal_command("ydotool mousedown 0x40"))
        self.assertIn("BLOCKED", run_terminal_command("python3 -c 'import pyautogui; pyautogui.mouseDown()'"))

    def test_run_command_in_terminal_launches_command_directly(self) -> None:
        from unittest.mock import patch

        command = "sudo pacman -Syu"
        with (
            patch(
                "src.tools.system_tools.shutil.which",
                side_effect=lambda name: "/usr/bin/konsole" if name == "konsole" else None,
            ),
            patch("src.tools.system_tools.subprocess.Popen") as popen,
        ):
            result = run_command_in_terminal(command)

        self.assertIn("Launched the command in konsole", result)
        self.assertIn("may still be running", result)
        args = popen.call_args.args[0]
        self.assertEqual(args[:4], ["/usr/bin/konsole", "-e", "bash", "-lc"])
        self.assertIn(command, args[4])
        self.assertIn("exec bash -i", args[4])
        self.assertNotIn("--hold", args)
        self.assertTrue(popen.call_args.kwargs["start_new_session"])

    def test_system_info_and_time(self) -> None:
        self.assertTrue(get_current_time())
        self.assertIn("Python:", get_system_info())
        status = get_system_status()
        self.assertIn("System memory:", status)
        self.assertIn("Home filesystem:", status)
        self.assertIn("Desktop session:", status)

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

    def test_prompt_memory_is_bounded_for_large_stored_facts(self) -> None:
        from unittest.mock import patch
        from src.ai.memory import format_memories_for_prompt

        large_memories = [{"key": f"key-{idx}", "value": "x" * 600} for idx in range(100)]
        with (
            patch("src.ai.memory.db_load_prompt_memories", return_value=large_memories),
            patch("src.ai.memory.db_search_notes", return_value=[]),
        ):
            prompt_memory = format_memories_for_prompt()
        self.assertLessEqual(len(prompt_memory), 5002)

    def test_saved_workflow_requires_explicit_run_and_keeps_normal_guards(self) -> None:
        self.assertIn("Saved workflow", save_workflow("_test_open_editor", "Find and open my code editor."))
        self.assertIn("_test_open_editor", list_workflows())
        loaded = run_workflow("_test_open_editor")
        self.assertIn("explicitly selected", loaded)
        self.assertIn("normal confirmations", loaded)
        self.assertIn("requires confirmation", build_default_registry().get("run_workflow").description)
        self.assertIn("Deleted workflow", delete_workflow("_test_open_editor"))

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
            recurring_id = db_add_reminder(
                "Take a break",
                "2025-12-31T23:00:00+00:00",
                repeat_minutes=30,
                db_path=db_file,
            )
            recurring = db_pop_due_reminders("2026-01-01T00:00:00+00:00", db_path=db_file)
            self.assertEqual([row["id"] for row in recurring], [recurring_id])
            active = db_list_reminders(db_path=db_file)
            self.assertEqual(active[0]["repeat_minutes"], 30)
            self.assertGreater(
                datetime.datetime.fromisoformat(active[0]["due_at"]),
                datetime.datetime.fromisoformat("2026-01-01T00:00:00+00:00"),
            )
            self.assertTrue(db_snooze_reminder(recurring_id, 5, db_path=db_file))
            snoozed = db_list_reminders(db_path=db_file)[0]["due_at"]
            self.assertGreater(
                datetime.datetime.fromisoformat(snoozed),
                datetime.datetime.fromisoformat("2026-01-01T00:00:00+00:00"),
            )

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
        repeat_res = set_reminder(10, "_test_repeating_reminder", repeat_minutes=60)
        self.assertIn("Repeats every 60 minutes", repeat_res)
        repeat_id = int(repeat_res.split("#")[1].split(" ")[0])
        self.assertIn("every 60 min", list_reminders())
        self.assertIn("Snoozed reminder", snooze_reminder(repeat_id, 5))
        self.assertIn("Cancelled reminder", cancel_reminder(repeat_id))

    def test_search_files_finds_main(self) -> None:
        res = search_files(".", "*.py", "CompanionWindow")
        self.assertIn("main.py", res)

    def test_system_prompt_uses_doom_name(self) -> None:
        prompt = build_system_prompt()
        self.assertIn("You are Doom,", prompt)
        self.assertNotIn("Byte", prompt)
        self.assertIn("modifiers: ['ctrl']", prompt)
        self.assertIn("Never use `type_text` or `press_shortcut` to enter or execute shell commands", prompt)
        self.assertIn("only an `Exit code 0` result confirms success", prompt)
        self.assertIn("Use `run_command_in_terminal`", prompt)

    def test_system_prompt_uses_selected_character_personality(self) -> None:
        jellyfish_prompt = build_system_prompt("jellyfish")
        owl_prompt = build_system_prompt("owl_scholar")

        self.assertIn("Current character: Jellyfish.", jellyfish_prompt)
        self.assertIn("gentle, dreamy jellyfish", jellyfish_prompt)
        self.assertIn("Current character: Owl Scholar.", owl_prompt)
        self.assertIn("thoughtful owl scholar", owl_prompt)
        self.assertNotEqual(jellyfish_prompt, owl_prompt)
        self.assertIn("never changes your capabilities", jellyfish_prompt)

    def test_load_settings_includes_project_root(self) -> None:
        settings = load_settings()
        self.assertIn(PROJECT_ROOT.resolve(), settings.allowed_dirs)
        self.assertIn(Path.home().resolve(), settings.allowed_dirs)

    def test_local_model_endpoint_needs_no_remote_api_key(self) -> None:
        local = Settings(api_key="", base_url="http://localhost:11434/v1", model="local", allowed_dirs=[])
        remote = Settings(api_key="", base_url="https://api.example.com/v1", model="remote", allowed_dirs=[])
        self.assertTrue(local.is_configured)
        self.assertFalse(remote.is_configured)

    def test_settings_dialog_saves_preferences_without_showing_api_key(self) -> None:
        from unittest.mock import patch

        settings = Settings(
            api_key="not-displayable-secret",
            base_url="https://api.example.com/v1",
            model="test-model",
            allowed_dirs=[PROJECT_ROOT],
        )
        with (
            patch(
                "src.ui.settings_dialog.db_get_pref",
                side_effect=lambda *args: args[-1] if len(args) > 1 else "",
            ),
            patch("src.ui.settings_dialog.db_set_pref") as save_pref,
        ):
            dialog = SettingsDialog(settings)
            self.assertEqual(
                [dialog.tabs.tabText(index) for index in range(dialog.tabs.count())],
                ["Companion", "Appearance", "AI + Input"],
            )
            self.assertEqual(dialog.model_field.text(), "test-model")
            self.assertEqual(dialog.theme_combo.currentData(), "light")
            self.assertEqual(dialog.character_combo.currentData(), "doom_robot")
            self.assertEqual(dialog.api_key_field.echoMode(), QLineEdit.EchoMode.Password)
            self.assertEqual(dialog.provider_combo.currentData(), "custom")
            dialog.model_field.setText("local-model")
            dialog.base_url_field.setText("http://localhost:11434/v1")
            dialog.theme_combo.setCurrentIndex(1)
            dialog.walk_enabled.setChecked(False)
            dialog.safe_mode.setChecked(False)
            dialog._save()
            self.assertEqual(dialog.result(), SettingsDialog.DialogCode.Accepted)
        saved_values = [call.args[1] for call in save_pref.call_args_list]
        saved_preferences = {
            call.args[0]: call.args[1] for call in save_pref.call_args_list
        }
        self.assertNotIn("not-displayable-secret", saved_values)
        self.assertEqual(saved_values[:2], ["local-model", "http://localhost:11434/v1"])
        self.assertEqual(saved_preferences["chat_theme"], "dark")
        self.assertEqual(saved_preferences["walk_enabled"], "0")
        self.assertEqual(saved_preferences["safe_mode"], "0")

        action_dialog = SettingsDialog(settings)
        action_dialog.open_chat_button.click()
        self.assertEqual(action_dialog.pending_action, "open_chat")
        self.assertEqual(action_dialog.result(), SettingsDialog.DialogCode.Accepted)

    def test_provider_profiles_select_gemini_and_groq_endpoints(self) -> None:
        from unittest.mock import patch

        settings = Settings(
            api_key="",
            base_url="https://example.com/v1",
            model="custom-model",
            allowed_dirs=[],
        )
        with patch(
            "src.ui.settings_dialog.db_get_pref",
            side_effect=lambda *args: args[-1] if len(args) > 1 else "",
        ):
            dialog = SettingsDialog(settings)
            dialog.provider_combo.setCurrentIndex(dialog.provider_combo.findData("gemini"))
            self.assertIn("googleapis.com", dialog.base_url_field.text())
            self.assertEqual(dialog.model_field.text(), "gemini-3.5-flash-lite")
            dialog.provider_combo.setCurrentIndex(dialog.provider_combo.findData("groq"))
            self.assertEqual(dialog.base_url_field.text(), "https://api.groq.com/openai/v1")
            self.assertEqual(dialog.model_field.text(), "llama-3.3-70b-versatile")

    def test_provider_key_lookup_does_not_reuse_another_providers_saved_key(self) -> None:
        from unittest.mock import patch

        from src.ui.companion_window import _load_provider_api_key

        def saved_key(provider: str) -> str:
            return {"groq": "groq-only-secret"}.get(provider, "")

        with patch("src.ui.companion_window.get_api_key", side_effect=saved_key):
            self.assertEqual(_load_provider_api_key("gemini", ""), ("", ""))
            self.assertEqual(
                _load_provider_api_key("groq", "environment-secret"),
                ("groq-only-secret", ""),
            )

    def test_credentials_use_provider_scoped_system_keyring(self) -> None:
        from unittest.mock import MagicMock, patch

        from src.credentials import delete_api_key, get_api_key, save_api_key

        keyring = MagicMock()
        keyring.get_keyring.return_value.priority = 5
        keyring.get_password.return_value = "saved-secret"
        with patch("src.credentials._get_keyring", return_value=keyring):
            save_api_key("groq", " saved-secret ")
            self.assertEqual(get_api_key("groq"), "saved-secret")
            delete_api_key("groq")
        keyring.set_password.assert_called_once_with("Doom", "groq", "saved-secret")
        keyring.delete_password.assert_called_once_with("Doom", "groq")

    def test_load_settings_adds_extra_allowed_roots(self) -> None:
        from unittest.mock import patch

        with patch.dict(os.environ, {"ALLOWED_DIRS": "/tmp", "AUTO_APPROVE": "false"}):
            settings = load_settings()
        self.assertIn(Path.home().resolve(), settings.allowed_dirs)
        self.assertIn(Path("/tmp").resolve(), settings.allowed_dirs)
        self.assertIn(PROJECT_ROOT.resolve(), settings.allowed_dirs)
        self.assertFalse(settings.auto_approve)

    def test_file_scope_includes_home_and_is_independent_of_auto_approve(self) -> None:
        from unittest.mock import patch

        settings = Settings(
            api_key="test",
            base_url="http://localhost",
            model="test",
            allowed_dirs=[Path.home(), PROJECT_ROOT],
            auto_approve=True,
        )
        with patch("src.tools.file_tools.load_settings", return_value=settings):
            self.assertTrue(_is_allowed(Path.home() / "Documents"))
            self.assertFalse(_is_allowed(Path("/etc")))

    def test_permission_status_reports_user_scope_and_input_prerequisites(self) -> None:
        from unittest.mock import patch

        settings = Settings(
            api_key="test",
            base_url="http://localhost",
            model="test",
            allowed_dirs=[Path.home(), PROJECT_ROOT],
        )
        with (
            patch("src.tools.system_tools.load_settings", return_value=settings),
            patch("src.tools.system_tools.getpass.getuser", return_value="tester"),
            patch("src.tools.system_tools.os.geteuid", return_value=1000),
            patch("src.tools.system_tools.shutil.which", return_value="/usr/bin/ydotool"),
            patch("src.tools.system_tools.os.access", return_value=True),
        ):
            status = get_permission_status()

        self.assertIn("Running as: tester (effective UID 1000)", status)
        self.assertIn("Elevated/root: no", status)
        self.assertIn("File access roots:", status)
        self.assertIn("ydotool installed: yes", status)
        self.assertIn("ydotoold installed: yes", status)
        self.assertIn("ydotoold absolute pointer support:", status)
        self.assertIn("/dev/uinput writable by Doom: yes", status)
        self.assertIn("Selected mouse backend:", status)

    def test_resource_usage_reports_memory_and_storage(self) -> None:
        usage = get_resource_usage()
        self.assertIn("Doom process RSS:", usage)
        self.assertIn("SQLite data", usage)

    def test_worker_execute_tool_catches_errors(self) -> None:
        settings = Settings(api_key="test", base_url="http://localhost", model="test", allowed_dirs=[PROJECT_ROOT])
        worker = AIWorker(settings, build_default_registry(), [], "hi")
        self.assertLessEqual(settings.max_tool_rounds, 16)
        self.assertTrue(worker._is_failed_result("Exit code 1:\nerror"))
        self.assertFalse(worker._is_failed_result("Exit code 0:\nok"))
        self.assertTrue(worker._is_failed_result("This command requires sudo. Please run it yourself."))
        self.assertTrue(worker._is_failed_result("Failed to type text: input backend failed"))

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

    def test_temporary_screenshot_is_removed_after_attachment(self) -> None:
        import tempfile
        from src.config import LOGS_DIR

        settings = Settings(api_key="test", base_url="http://localhost", model="test", allowed_dirs=[PROJECT_ROOT])
        worker = AIWorker(settings, build_default_registry(), [], "hi")
        with tempfile.NamedTemporaryFile(prefix="doom-screen-test-", suffix=".png", dir=LOGS_DIR, delete=False) as handle:
            image_path = Path(handle.name)
        try:
            self.assertTrue(QImage(100, 80, QImage.Format.Format_RGB32).save(str(image_path), "PNG"))
            attached = worker._maybe_attach_screenshot(f"[SCREENSHOT_PATH:{image_path}]")
            self.assertEqual(len(attached), 1)
            self.assertFalse(image_path.exists())
        finally:
            image_path.unlink(missing_ok=True)

    def test_app_tools_handle_empty_input(self) -> None:
        self.assertIn("empty", open_app("   ").lower())
        self.assertIn("empty", close_app("").lower())

    def test_installed_app_search_and_launch(self) -> None:
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp) / "applications"
            app_dir.mkdir()
            (app_dir / "test-writer.desktop").write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Test Writer\n"
                "GenericName=Document editor\n"
                "Exec=test-writer %U\n"
                "Terminal=false\n",
                encoding="utf-8",
            )
            with (
                patch.dict(os.environ, {"XDG_DATA_HOME": tmp, "XDG_DATA_DIRS": ""}),
                patch(
                    "src.tools.app_tools.shutil.which",
                    side_effect=lambda name: "/usr/bin/gtk-launch" if name == "gtk-launch" else None,
                ),
                patch("src.tools.app_tools.subprocess.Popen") as popen_mock,
            ):
                self.assertIn("Test Writer", search_installed_apps("document"))
                self.assertIn("Launched Test Writer", open_app("Test Writer"))
            self.assertEqual(popen_mock.call_args.args[0], ["/usr/bin/gtk-launch", "test-writer"])

    def test_message_tool_opens_a_draft_but_never_sends(self) -> None:
        from unittest.mock import patch

        with (
            patch("src.tools.app_tools.shutil.which", return_value="/usr/bin/xdg-open"),
            patch("src.tools.app_tools.subprocess.Popen") as popen_mock,
        ):
            result = compose_message("whatsapp", "+1 (555) 123-4567", "Hello there")
        self.assertIn("draft", result)
        self.assertIn("send it yourself", result)
        self.assertIn("15551234567", popen_mock.call_args.args[0][1])
        self.assertIn("Hello%20there", popen_mock.call_args.args[0][1])
        self.assertIn("7–15 digits", compose_message("whatsapp", "not a phone", "hello"))

    def test_kde_settings_search_and_safe_user_preference_change(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        module_output = "kcm_mouse - Configure mouse behavior\nkcm_fonts - Configure fonts\n"
        with (
            patch("src.tools.system_tools.shutil.which", return_value="/usr/bin/systemsettings"),
            patch(
                "src.tools.system_tools.subprocess.run",
                return_value=SimpleNamespace(returncode=0, stdout=module_output, stderr=""),
            ),
            patch("src.tools.system_tools.subprocess.Popen") as popen_mock,
        ):
            self.assertIn("kcm_mouse", search_system_settings("mouse"))
            self.assertIn("Opened KDE System Settings", open_system_settings("kcm_mouse"))
        self.assertEqual(popen_mock.call_args.args[0], ["/usr/bin/systemsettings", "kcm_mouse"])

        responses = [
            SimpleNamespace(returncode=0, stdout="false\n", stderr=""),
            SimpleNamespace(returncode=0, stdout="type b\n", stderr=""),
            SimpleNamespace(returncode=0, stdout="", stderr=""),
            SimpleNamespace(returncode=0, stdout="true\n", stderr=""),
        ]
        with (
            patch("src.tools.system_tools.shutil.which", return_value="/usr/bin/gsettings"),
            patch("src.tools.system_tools.subprocess.run", side_effect=responses) as run_mock,
        ):
            changed = set_gsettings_setting("org.example.desktop", "enabled", "true")
        self.assertIn("false -> true", changed)
        self.assertEqual(run_mock.call_args_list[2].args[0][-3:], ["org.example.desktop", "enabled", "true"])

    def test_os_cursor_and_click_tools(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        with (
            patch("src.tools.input_tools.shutil.which", return_value="/usr/bin/ydotool"),
            patch("src.tools.input_tools._selected_xtest_backend", return_value=None),
            patch("src.tools.input_tools._screen_size", return_value=(1920, 1080)),
            patch("src.tools.input_tools._ydotool_has_abs", return_value=True),
            patch("src.tools.input_tools.time.sleep"),
            patch("src.tools.input_tools.subprocess.run", return_value=SimpleNamespace(returncode=0, stderr="")) as run_mock,
        ):
            self.assertIn("Moved cursor to (500, 500) -> (960px, 540px)", move_cursor(500, 500))
            self.assertIn("Clicked left button at (235, 275)", click_screen(235, 275))
            # Verify click_screen sends full click 0xC0 (down+up), never 0x40 alone
            last_cmd = run_mock.call_args[0][0]
            self.assertEqual(last_cmd, ["ydotool", "click", "0xC0"])
            self.assertIn("Double-clicked right button", click_screen(10, 20, button="right", double=True))
            self.assertIn("Unsupported button", click_screen(10, 20, button="invalid"))
            self.assertIn("with ctrl", click_screen(200, 300, modifiers=["ctrl"]))
            modifier_commands = [call.args[0] for call in run_mock.call_args_list[-4:]]
            self.assertEqual(modifier_commands[1], ["ydotool", "key", "29:1"])
            self.assertEqual(modifier_commands[2], ["ydotool", "click", "0xC0"])
            self.assertEqual(modifier_commands[3], ["ydotool", "key", "29:0"])
            self.assertIn("Both x and y", scroll_screen(1, x=10))
            self.assertIn("Scrolled down by 5", scroll_screen(-5))
            drag_res = drag_screen(100, 100, 500, 500)
            self.assertIn("Dragged from (100, 100) to (500, 500)", drag_res)
            # Verify drag_screen always releases left button (0x80) at the end
            self.assertEqual(run_mock.call_args[0][0], ["ydotool", "click", "0x80"])

    def test_scroll_steps_use_smooth_60hz_cadence(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import Mock, call, patch

        with (
            patch("src.tools.input_tools.shutil.which", return_value="/usr/bin/ydotool"),
            patch("src.tools.input_tools._selected_xtest_backend", return_value=None),
            patch("src.tools.input_tools.subprocess.run", return_value=SimpleNamespace(returncode=0, stderr="")) as run_mock,
            patch("src.tools.input_tools.time.sleep") as sleep_mock,
        ):
            self.assertIn("Scrolled down by 3", scroll_screen(-3))

        self.assertEqual(run_mock.call_count, 3)
        self.assertEqual(
            [item.args[0] for item in run_mock.call_args_list],
            [["ydotool", "mousemove", "-w", "--", "0", "-1"]] * 3,
        )
        sleep_mock.assert_has_calls([call(1 / 60)] * 3)

        xtest_backend = Mock()
        xtest_backend.button.return_value = True
        with (
            patch("src.tools.input_tools._selected_xtest_backend", return_value=xtest_backend),
            patch("src.tools.input_tools.time.sleep") as sleep_mock,
        ):
            self.assertIn("Scrolled up by 2", scroll_screen(2))
        sleep_mock.assert_has_calls([call(1 / 60)] * 2)

    def test_drag_reports_movement_failure_and_releases_button(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        responses = [
            SimpleNamespace(returncode=0, stderr=""),
            SimpleNamespace(returncode=0, stderr=""),
            SimpleNamespace(returncode=1, stderr="device unavailable"),
            SimpleNamespace(returncode=0, stderr=""),
        ]
        with (
            patch("src.tools.input_tools.shutil.which", return_value="/usr/bin/ydotool"),
            patch("src.tools.input_tools._selected_xtest_backend", return_value=None),
            patch("src.tools.input_tools._screen_size", return_value=(1920, 1080)),
            patch("src.tools.input_tools._ydotool_has_abs", return_value=True),
            patch("src.tools.input_tools.time.sleep"),
            patch("src.tools.input_tools.subprocess.run", side_effect=responses) as run_mock,
        ):
            result = drag_screen(100, 100, 900, 900)

        self.assertIn("drag movement failed at step 1", result)
        self.assertIn("device unavailable", result)
        self.assertEqual(run_mock.call_args_list[-1].args[0], ["ydotool", "click", "0x80"])

    def test_click_releases_modifier_when_click_fails(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        responses = [
            SimpleNamespace(returncode=0, stderr=""),
            SimpleNamespace(returncode=0, stderr=""),
            SimpleNamespace(returncode=1, stderr="click failed"),
            SimpleNamespace(returncode=0, stderr=""),
        ]
        with (
            patch("src.tools.input_tools.shutil.which", return_value="/usr/bin/ydotool"),
            patch("src.tools.input_tools._selected_xtest_backend", return_value=None),
            patch("src.tools.input_tools._screen_size", return_value=(1920, 1080)),
            patch("src.tools.input_tools._ydotool_has_abs", return_value=True),
            patch("src.tools.input_tools.subprocess.run", side_effect=responses) as run_mock,
        ):
            result = click_screen(200, 300, modifiers=["ctrl"])

        self.assertIn("ydotool click failed: click failed", result)
        self.assertEqual(run_mock.call_args_list[-1].args[0], ["ydotool", "key", "29:0"])

    def test_move_cursor_reports_failed_relative_homing(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        with (
            patch("src.tools.input_tools.shutil.which", return_value="/usr/bin/ydotool"),
            patch("src.tools.input_tools._selected_xtest_backend", return_value=None),
            patch("src.tools.input_tools._screen_size", return_value=(1920, 1080)),
            patch("src.tools.input_tools._ydotool_has_abs", return_value=False),
            patch(
                "src.tools.input_tools.subprocess.run",
                return_value=SimpleNamespace(returncode=1, stderr="homing failed"),
            ),
        ):
            self.assertIn("ydotool mousemove failed: homing failed", move_cursor(500, 500))

    def test_wayland_automatic_input_uses_ydotool_not_xwayland_xtest(self) -> None:
        from unittest.mock import patch
        from src.tools.input_tools import _selected_xtest_backend

        fake_xtest = object()
        with (
            patch.dict(os.environ, {"XDG_SESSION_TYPE": "wayland", "DOOM_INPUT_BACKEND": "auto"}),
            patch("src.tools.input_tools._get_xtest_backend", return_value=fake_xtest) as get_backend,
        ):
            self.assertIsNone(_selected_xtest_backend())
            get_backend.assert_not_called()
        with (
            patch.dict(os.environ, {"XDG_SESSION_TYPE": "x11", "DOOM_INPUT_BACKEND": "auto"}),
            patch("src.tools.input_tools._get_xtest_backend", return_value=fake_xtest),
        ):
            self.assertIs(_selected_xtest_backend(), fake_xtest)

    def test_move_path_moves_file_and_blocks_protected(self) -> None:
        import tempfile
        from unittest.mock import patch

        self.assertIn("BLOCKED", move_path(".env", "/tmp/evil.env"))
        with tempfile.TemporaryDirectory() as tmp:
            src_file = Path(tmp) / "a.txt"
            dest_dir = Path(tmp) / "folder"
            dest_dir.mkdir()
            src_file.write_text("hello", encoding="utf-8")
            settings = Settings(
                api_key="test",
                base_url="http://localhost",
                model="test",
                allowed_dirs=[PROJECT_ROOT, Path(tmp)],
            )
            with patch("src.tools.file_tools.load_settings", return_value=settings):
                res = move_path(str(src_file), str(dest_dir))
            self.assertIn("Moved", res)
            self.assertFalse(src_file.exists())
            self.assertTrue((dest_dir / "a.txt").is_file())

    def test_file_moves_do_not_overwrite_or_bypass_protected_files(self) -> None:
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.txt"
            destination = root / "destination.txt"
            source.write_text("source data", encoding="utf-8")
            destination.write_text("keep this data", encoding="utf-8")

            protected_dir = root / "private"
            protected_dir.mkdir()
            protected_file = protected_dir / ".env"
            protected_file.write_text("PRIVATE=value", encoding="utf-8")
            settings = Settings(
                api_key="test",
                base_url="http://localhost",
                model="test",
                allowed_dirs=[root],
            )
            with (
                patch("src.tools.file_tools.load_settings", return_value=settings),
                patch("src.tools.file_tools.PROTECTED_FILES", {protected_file}),
            ):
                self.assertIn("already exists", move_path(str(source), str(destination)))
                self.assertEqual(source.read_text(encoding="utf-8"), "source data")
                self.assertEqual(destination.read_text(encoding="utf-8"), "keep this data")
                self.assertIn("BLOCKED", move_path(str(protected_dir), str(root / "moved")))
                self.assertIn("BLOCKED", copy_path(str(protected_dir), str(root / "copied")))
                self.assertIn("BLOCKED", trash_path(str(protected_dir)))
                self.assertTrue(protected_file.is_file())

    def test_file_finder_is_bounded_to_authorized_roots(self) -> None:
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Documents").mkdir()
            report = root / "Documents" / "quarterly-report.txt"
            report.write_text("private report", encoding="utf-8")
            (root / ".hidden").mkdir()
            (root / ".hidden" / "hidden-report.txt").write_text("hidden", encoding="utf-8")
            try:
                (root / "external-passwd").symlink_to("/etc/passwd")
            except OSError:
                pass

            settings = Settings(
                api_key="test",
                base_url="http://localhost",
                model="test",
                allowed_dirs=[root],
            )
            with patch("src.tools.file_tools.load_settings", return_value=settings):
                self.assertIn(str(report), find_files("quarterly", tmp))
                self.assertIn("No files", find_files("hidden-report", tmp))
                self.assertIn(str(root / ".hidden" / "hidden-report.txt"), find_files("hidden-report", tmp, include_hidden=True))
                if (root / "external-passwd").is_symlink():
                    self.assertNotIn("external-passwd", find_files("passwd", tmp, include_hidden=True))

    def test_user_file_actions_and_spreadsheet_creation(self) -> None:
        import csv
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.txt"
            source.write_text("hello", encoding="utf-8")
            destination = root / "copies"
            destination.mkdir()
            csv_path = root / "budget.csv"
            settings = Settings(
                api_key="test",
                base_url="http://localhost",
                model="test",
                allowed_dirs=[root],
            )
            with patch("src.tools.file_tools.load_settings", return_value=settings):
                self.assertIn("Created directory", create_directory(str(root / "new-folder")))
                self.assertIn("Copied", copy_path(str(source), str(destination)))
                self.assertIn("already exists", copy_path(str(source), str(destination)))
                self.assertIn(
                    "Created spreadsheet-compatible CSV",
                    create_csv_file(str(csv_path), [["Rent", "1200"], ["Food", "250"]], ["Category", "Amount"], False),
                )
                with (
                    patch("src.tools.file_tools.shutil.which", return_value="/usr/bin/gio"),
                    patch(
                        "src.tools.file_tools.subprocess.run",
                        return_value=SimpleNamespace(returncode=0, stderr=""),
                    ) as run_mock,
                ):
                    self.assertIn("desktop trash", trash_path(str(source)))
                self.assertEqual(run_mock.call_args.args[0][:2], ["/usr/bin/gio", "trash"])
                with (
                    patch("src.tools.file_tools.shutil.which", return_value="/usr/bin/xdg-open"),
                    patch("src.tools.file_tools.subprocess.Popen") as popen_mock,
                ):
                    self.assertIn("Opened", open_file(str(source)))
                self.assertEqual(popen_mock.call_args.args[0][0], "/usr/bin/xdg-open")
            with csv_path.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.reader(handle))
            self.assertEqual(rows, [["Category", "Amount"], ["Rent", "1200"], ["Food", "250"]])

    def test_open_url_uses_system_default_browser_unless_specified(self) -> None:
        from unittest.mock import patch

        with patch("src.tools.app_tools.subprocess.Popen") as popen_mock:
            res = open_url("https://example.com")
            self.assertIn("xdg-open", res)
            self.assertEqual(popen_mock.call_args[0][0][0], "xdg-open")

    def test_volume_tool_rejects_unknown_or_incomplete_actions(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        with (
            patch("src.tools.media_audio_tools.shutil.which", return_value="/usr/bin/wpctl"),
            patch("src.tools.media_audio_tools.subprocess.run") as run_mock,
        ):
            self.assertIn("Unknown volume action", set_volume("unexpected"))
            self.assertIn("percentage is required", set_volume("set"))
            self.assertIn("between 1 and 100", set_volume("up", -10))
            run_mock.assert_not_called()

        with (
            patch("src.tools.media_audio_tools.shutil.which", return_value="/usr/bin/wpctl"),
            patch(
                "src.tools.media_audio_tools.subprocess.run",
                side_effect=[None, SimpleNamespace(stdout="Volume: 0.70")],
            ) as run_mock,
        ):
            self.assertEqual(set_volume("set", 70), "Volume: 0.70")
            self.assertEqual(
                run_mock.call_args_list[0].args[0],
                ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "70%"],
            )

    def test_write_docx_file_and_create_drawing(self) -> None:
        import tempfile
        import docx

        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "note.docx"
            from unittest.mock import patch

            settings = Settings(
                api_key="test",
                base_url="http://localhost",
                model="test",
                allowed_dirs=[PROJECT_ROOT, Path(tmp)],
            )
            with patch("src.tools.file_tools.load_settings", return_value=settings):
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

            pdf_path = Path(tmp) / "report.pdf"
            with patch("src.tools.file_tools.load_settings", return_value=settings):
                pdf_result = write_pdf_file(
                    str(pdf_path),
                    "# Heading\nA PDF paragraph.\n- First item",
                    title="Test PDF",
                    open_after=False,
                )
            self.assertIn("Created PDF document", pdf_result)
            self.assertTrue(pdf_path.read_bytes().startswith(b"%PDF-"))

            png_path = Path(tmp) / "art.png"
            svg_path = Path(tmp) / "art.svg"
            with patch("src.tools.desktop_tools.load_settings", return_value=settings):
                denied = create_drawing(
                    str(Path(tmp).parent / "outside.png"),
                    [],
                    open_after=False,
                )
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
                svg_res = create_svg_drawing(
                    str(svg_path),
                    [
                        {"type": "star", "x": 100, "y": 100, "size": 30, "fill": "#38BDF8"},
                        {"type": "text", "x": 120, "y": 120, "text": "<safe & editable>"},
                    ],
                    open_after=False,
                )
            self.assertIn("Access denied", denied)
            self.assertIn("Saved drawing", draw_res)
            self.assertIn("Saved editable SVG", svg_res)
            self.assertTrue(png_path.is_file())
            self.assertFalse(QImage(str(png_path)).isNull())
            import xml.etree.ElementTree as ET

            svg_root = ET.parse(svg_path).getroot()
            self.assertEqual(svg_root.tag, "{http://www.w3.org/2000/svg}svg")
            self.assertIn("<safe & editable>", "".join(svg_root.itertext()))

    def test_character_widget_states(self) -> None:
        widget = CharacterWidget()
        for state in VALID_STATES:
            widget.set_state(state)
            self.assertEqual(widget.state, state)
        widget.set_state("nonexistent")
        self.assertEqual(widget.state, "idle")

    def test_native_character_artwork_and_part_animations(self) -> None:
        widget = CharacterWidget()
        custom_characters = [profile for profile in CHARACTERS if profile.asset_folder]
        self.assertEqual(len(custom_characters), 10)
        self.assertEqual(len(set(MOTION_PROFILES.values())), len(custom_characters))

        try:
            for profile in custom_characters:
                with self.subTest(character=profile.id):
                    asset_dir = PROJECT_ROOT / "assets" / "characters" / profile.asset_folder
                    self.assertTrue((asset_dir / "artwork.svg").is_file())
                    self.assertFalse((asset_dir / "code.html").exists())
                    self.assertTrue(widget.set_character(profile.id))
                    self.assertIsNotNone(widget._character_scene)
                    self.assertIsNotNone(widget._parts_renderer)
                    self.assertTrue(widget._parts_renderer.isValid())
                    self.assertEqual(
                        set(widget._part_items),
                        set(CHARACTER_PART_IDS[profile.id]),
                    )

                    widget.set_state("idle")
                    widget.set_state("walking")
                    widget._update_character_pose(0.37)
                    first_pose = {
                        role: item.rotation()
                        for role, item in widget._part_items.items()
                    }
                    widget._update_character_pose(0.91)
                    self.assertTrue(
                        any(
                            abs(item.rotation() - first_pose[role]) > 0.5
                            for role, item in widget._part_items.items()
                        )
                    )
                    self.assertFalse(widget.grab().isNull())

            widget.set_state("waving")
            self.assertEqual(widget._active_expression, "happy")
            self.assertLess(widget._part_items["arm_right"].rotation(), 0)
            widget.set_state("sleeping")
            self.assertEqual(widget._active_expression, "sleep")
            widget.set_reduced_motion(True)
            self.assertTrue(all(item.rotation() == 0 for item in widget._part_items.values()))
            self.assertEqual(widget._character_body_pose(3.0), (0.0, 0.0, 1.0))
            self.assertTrue(widget.set_character("doom_robot"))
            self.assertIsNone(widget._character_scene)
        finally:
            widget.close()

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
        streamed_parts: list[str] = []
        stream_started: list[bool] = []
        worker.partial_reply.connect(streamed_parts.append)
        worker.stream_started.connect(lambda: stream_started.append(True))
        text, tcs = worker._stream_completion(mock_client, [], [])
        self.assertEqual(text, "Hello Doom!")
        self.assertEqual("".join(streamed_parts), text)
        self.assertEqual(len(stream_started), 1)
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

    def test_stopping_worker_closes_active_stream(self) -> None:
        import threading
        from unittest.mock import MagicMock, patch

        class BlockingStream:
            def __init__(self) -> None:
                self.started = threading.Event()
                self.released = threading.Event()
                self.closed = False

            def __iter__(self):
                return self

            def __next__(self):
                self.started.set()
                self.released.wait()
                if self.closed:
                    raise RuntimeError("response stream closed")
                return None

            def close(self) -> None:
                self.closed = True
                self.released.set()

        settings = Settings(api_key="test", base_url="http://localhost", model="test", allowed_dirs=[PROJECT_ROOT])
        worker = AIWorker(settings, build_default_registry(), [], "hi")
        stream = BlockingStream()
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = stream
        replies: list[str] = []
        errors: list[str] = []
        completed = threading.Event()
        worker.finished_reply.connect(lambda reply: (replies.append(reply), completed.set()))
        worker.error_occurred.connect(errors.append)
        worker_thread = threading.Thread(target=worker.run)

        with patch("src.ai.client.OpenAI", return_value=mock_client):
            worker_thread.start()
            self.assertTrue(stream.started.wait(1))
            worker.stop()
            worker_thread.join(1)
        QApplication.processEvents()
        self.assertTrue(completed.wait(1))

        self.assertFalse(worker_thread.is_alive())
        self.assertTrue(stream.closed)
        self.assertEqual(replies, ["Stopped."])
        self.assertEqual(errors, [])

    def test_companion_window_ui_branding_and_chat(self) -> None:
        from unittest.mock import patch

        settings = Settings(api_key="test", base_url="http://localhost", model="test", allowed_dirs=[PROJECT_ROOT])
        with (
            patch("src.ui.companion_window.db_get_pref", return_value=""),
            patch("src.ui.companion_window.db_set_pref") as set_pref,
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
                self.assertIn("curious", VALID_STATES)
                self.assertIn("excited", VALID_STATES)
                self.assertEqual(win._focus_chat_shortcut.key().toString(), "Meta+Ctrl+L")
                self.assertEqual(win._close_chat_shortcut.key().toString(), "Esc")
                self.assertFalse(win.findChildren(QPushButton, "quickAction"))
                menu = win._build_context_menu()
                menu_items = [action.text() for action in menu.actions()]
                self.assertEqual(menu_items, ["Safe Mode", "Settings...", "Quit Doom"])
                safe_action = menu.actions()[0]
                self.assertTrue(safe_action.isCheckable())
                safe_action.trigger()
                self.assertTrue(win._safe_mode)
                menu.close()

                win._set_chat_theme("dark")
                self.assertIn("#ffe000", win.chat_panel.styleSheet().lower())
                set_pref.assert_any_call("chat_theme", "dark")
                win._set_chat_theme("light")
                self.assertIn("#ff351f", win.chat_panel.styleSheet().lower())
                set_pref.assert_any_call("chat_theme", "light")

                with patch.object(win, "_show_temporary_bubble"):
                    win._select_character("owl_scholar")
                self.assertEqual(win.character_id, "owl_scholar")
                self.assertEqual(win.character.character_id, "owl_scholar")
                with patch.object(win, "_send_prompt") as send_mock:
                    win._run_quick_prompt("screen check")
                    send_mock.assert_called_once_with()
                    self.assertEqual(win.prompt_input.text(), "screen check")
                win._on_prompt_edited("hello")
                self.assertEqual(win.character.state, "curious")
                win._on_prompt_edited("")
                self.assertEqual(win.character.state, "idle")
                cx, cy = win._clamp_to_screen(-5000, -5000)
                self.assertGreaterEqual(cx, 0)
                self.assertGreaterEqual(cy, 0)
                win._toggle_chat(True)
                self.assertTrue(win._chat_open)
                self.assertGreaterEqual(win.reply_view.height(), 250)

                win._on_stream_started()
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
