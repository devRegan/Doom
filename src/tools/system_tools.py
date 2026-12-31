"""System, time, notification, and terminal command tools."""

from __future__ import annotations

import datetime
import os
import platform
import re
import signal
import subprocess

from src.ai.tools_registry import RiskLevel, ToolRegistry

# Patterns for obviously destructive shell commands that are always blocked.
_BLOCKED_PATTERNS = [
    re.compile(r"\brm\s+-[^\s]*r[^\s]*f[^\s]*\s+/(\s|$|\*)"),
    re.compile(r"\brm\s+-rf\s+~"),
    re.compile(r"\bmkfs\b"),
    re.compile(r"\bdd\s+if="),
    re.compile(r":\(\)\s*\{\s*:\|\:&\s*\};:"),
    re.compile(r">\s*/dev/sd[a-z]"),
    re.compile(r"\bshutdown\b|\breboot\b|\bpoweroff\b"),
    re.compile(r"\bydotool\s+(mousedown|click\s+0x40|mousemove)\b"),
    re.compile(r"\bpyautogui\.(mouseDown|click|moveTo)\b"),
]


def get_current_time() -> str:
    """Return the current local date and time."""
    now = datetime.datetime.now().astimezone()
    return now.strftime("%Y-%m-%d %H:%M:%S %Z")


def get_system_info() -> str:
    """Return basic OS and hardware info."""
    return (
        f"OS: {platform.system()} {platform.release()} | "
        f"Machine: {platform.machine()} | "
        f"Python: {platform.python_version()}"
    )


def send_notification(title: str, message: str) -> str:
    """Send a desktop notification via notify-send."""
    try:
        subprocess.run(["notify-send", title, message], check=False, timeout=5)
        return f"Notification sent: {title}"
    except Exception as exc:
        return f"Failed to send notification: {exc}"


def run_terminal_command(command: str) -> str:
    """Run a non-destructive shell command with timeout and output limit."""
    for pat in _BLOCKED_PATTERNS:
        if pat.search(command):
            return "BLOCKED: This command matches a destructive pattern and cannot be run."

    if "sudo " in command or command.strip().startswith("sudo"):
        return (
            "This command requires sudo. For your safety, please run it in your own terminal "
            "(for example, konsole or your VS Code terminal)."
        )

    proc: subprocess.Popen[str] | None = None
    try:
        proc = subprocess.Popen(
            ["bash", "-lc", command],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        stdout, stderr = proc.communicate(timeout=15)
        out = (stdout or "") + (("\n[stderr]\n" + stderr) if stderr else "")
        out = out.strip() or "(no output)"
        if len(out) > 3000:
            out = out[:3000] + "\n... [output truncated]"
        return f"Exit code {proc.returncode}:\n{out}"
    except subprocess.TimeoutExpired:
        if proc is not None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=2)
        return "Command timed out after 15 seconds and its process group was terminated."
    except Exception as exc:
        return f"Command failed: {exc}"


def register_system_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="get_current_time",
        description="Get the current local date and time.",
        parameters={"type": "object", "properties": {}, "required": []},
        func=get_current_time,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="get_system_info",
        description="Get basic Linux OS and Python version information.",
        parameters={"type": "object", "properties": {}, "required": []},
        func=get_system_info,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="send_notification",
        description="Show a desktop notification on KDE Plasma.",
        parameters={
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Notification title"},
                "message": {"type": "string", "description": "Notification body"},
            },
            "required": ["title", "message"],
        },
        func=send_notification,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="run_terminal_command",
        description="Run a terminal bash command on the PC (always asks user confirmation first).",
        parameters={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "The bash command to run"},
            },
            "required": ["command"],
        },
        func=run_terminal_command,
        risk=RiskLevel.CONFIRM,
    )
