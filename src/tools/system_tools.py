"""System, time, notification, and terminal command tools."""

from __future__ import annotations

import datetime
import getpass
import os
import platform
import re
import shutil
import signal
import subprocess
from pathlib import Path

try:
    import resource
except ImportError:
    resource = None

from src.ai.database import DB_PATH
from src.ai.tools_registry import RiskLevel, ToolRegistry
from src.config import LOGS_DIR, load_settings

# Patterns for obviously destructive shell commands that are always blocked.
_BLOCKED_PATTERNS = [
    re.compile(r"\brm\b[^;&|\n]*\s/(?:\s|$|\*)"),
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


def get_system_status() -> str:
    """Summarize current-user system memory, home-disk capacity, battery, and desktop session."""
    memory: dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            key, separator, value = line.partition(":")
            if separator and key in ("MemTotal", "MemAvailable"):
                memory[key] = int(value.strip().split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        memory = {}

    if "MemTotal" in memory and "MemAvailable" in memory:
        used = memory["MemTotal"] - memory["MemAvailable"]
        memory_status = (
            f"{used / (1024 ** 3):.1f} / {memory['MemTotal'] / (1024 ** 3):.1f} GiB used "
            f"({used / memory['MemTotal'] * 100:.0f}%)"
        )
    else:
        memory_status = "unavailable"

    try:
        disk = shutil.disk_usage(Path.home())
        disk_status = (
            f"{disk.free / (1024 ** 3):.1f} GiB free of {disk.total / (1024 ** 3):.1f} GiB"
        )
    except OSError:
        disk_status = "unavailable"

    battery_status = "not detected"
    power_root = Path("/sys/class/power_supply")
    if power_root.is_dir():
        for supply in power_root.glob("*"):
            try:
                if (supply / "type").read_text(encoding="ascii").strip() != "Battery":
                    continue
                capacity = (supply / "capacity").read_text(encoding="ascii").strip()
                state_path = supply / "status"
                state = state_path.read_text(encoding="ascii").strip() if state_path.is_file() else "unknown"
                battery_status = f"{capacity}% ({state})"
                break
            except (OSError, ValueError):
                continue

    return (
        f"System memory: {memory_status}\n"
        f"Home filesystem: {disk_status}\n"
        f"Battery: {battery_status}\n"
        f"Desktop session: {os.getenv('XDG_SESSION_TYPE', 'unknown')} "
        f"({os.getenv('XDG_CURRENT_DESKTOP', 'unknown')})"
    )


def get_resource_usage() -> str:
    """Report Doom's current process RSS and local database/log storage footprint."""
    current_rss: str
    try:
        resident_pages = int(Path("/proc/self/statm").read_text(encoding="ascii").split()[1])
        page_size = int(os.sysconf("SC_PAGE_SIZE"))
        current_rss = f"{resident_pages * page_size / (1024 * 1024):.1f} MiB"
    except (OSError, ValueError, IndexError):
        current_rss = "unavailable"

    peak_rss = (
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        if resource is not None
        else None
    )
    peak_rss_text = f"{peak_rss:.1f} MiB" if peak_rss is not None else "unavailable"
    persistent_sizes = {"SQLite data": 0, "action logs": 0}
    for path in (DB_PATH, Path(f"{DB_PATH}-wal"), Path(f"{DB_PATH}-shm")):
        try:
            persistent_sizes["SQLite data"] += path.stat().st_size
        except FileNotFoundError:
            continue
    if LOGS_DIR.exists():
        for path in LOGS_DIR.glob("actions.log*"):
            try:
                persistent_sizes["action logs"] += path.stat().st_size
            except FileNotFoundError:
                continue
    return (
        f"Doom process RSS: {current_rss}\n"
        f"Peak process RSS: {peak_rss_text}\n"
        f"SQLite data (database + WAL): {persistent_sizes['SQLite data'] / (1024 * 1024):.2f} MiB\n"
        f"Action logs: {persistent_sizes['action logs'] / (1024 * 1024):.2f} MiB\n"
        "RSS measures this process only; it does not include GPU memory or system file cache."
    )


def get_permission_status() -> str:
    """Explain Doom's current user-level file and desktop-input access."""
    settings = load_settings()
    user = getpass.getuser()
    allowed_roots = "\n".join(f"- {directory}" for directory in settings.allowed_dirs)
    if os.name == "nt":
        return (
            f"Running as: {user}\n"
            f"File access roots:\n{allowed_roots}\n"
            "Desktop input and Linux system-settings tools are not available in the Windows build."
        )
    euid = os.geteuid()
    ydotool_installed = shutil.which("ydotool") is not None
    ydotoold_installed = shutil.which("ydotoold") is not None
    uinput_writable = os.access("/dev/uinput", os.W_OK)
    ydotoold_running: bool | None = False
    try:
        for process_dir in Path("/proc").iterdir():
            if process_dir.name.isdigit():
                try:
                    if (process_dir / "comm").read_text(encoding="utf-8").strip() == "ydotoold":
                        ydotoold_running = True
                        break
                except OSError:
                    continue
    except OSError:
        ydotoold_running = None
    from src.tools.input_tools import mouse_backend_name, ydotool_absolute_supported

    mouse_backend = mouse_backend_name()
    ydotool_absolute = ydotool_absolute_supported()
    ydotoold_status = "unknown" if ydotoold_running is None else ("yes" if ydotoold_running else "no")
    return (
        f"Running as: {user} (effective UID {euid})\n"
        f"Elevated/root: {'yes' if euid == 0 else 'no'}\n"
        f"File access roots:\n{allowed_roots}\n"
        f"ydotool installed: {'yes' if ydotool_installed else 'no'}\n"
        f"ydotoold installed: {'yes' if ydotoold_installed else 'no'}\n"
        f"ydotoold running: {ydotoold_status}\n"
        f"ydotoold absolute pointer support: {'yes' if ydotool_absolute else 'no'}\n"
        f"Selected mouse backend: {mouse_backend}\n"
        f"/dev/uinput writable by Doom: {'yes' if uinput_writable else 'no'}\n"
        "Doom cannot bypass operating-system permissions or access root-owned resources "
        "without a separately authorized administrative operation.\n"
        + (
            "For accurate Wayland cursor positioning, ydotoold needs to be started with --touch-on (-T); "
            "restarting its service may be required."
            if ydotool_installed and ydotoold_running and not ydotool_absolute
            else ""
        )
    )


def _system_settings_modules() -> tuple[list[tuple[str, str]], str]:
    """Return installed KDE settings modules and a diagnostic if discovery fails."""
    executable = shutil.which("systemsettings")
    if not executable:
        return [], "KDE System Settings is not installed."
    try:
        result = subprocess.run(
            [executable, "--list"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [], f"Could not list KDE settings modules: {exc}"
    if result.returncode != 0:
        return [], result.stderr.strip() or "KDE System Settings module discovery failed."

    modules: list[tuple[str, str]] = []
    for line in result.stdout.splitlines():
        match = re.match(r"^\s*([A-Za-z0-9_.-]+)\s+-\s+(.+?)\s*$", line)
        if match:
            modules.append((match.group(1), match.group(2)))
    return modules, ""


def search_system_settings(query: str, limit: int = 12) -> str:
    """Search installed KDE System Settings pages without changing settings."""
    needle = query.strip().casefold()
    if not needle:
        return "Please provide a setting or topic to search for."
    modules, error = _system_settings_modules()
    if error:
        return error
    matches = [
        (module, title)
        for module, title in modules
        if needle in module.casefold() or needle in title.casefold()
    ]
    if not matches:
        return f"No installed KDE settings pages matched '{query}'."
    count = max(1, min(30, int(limit)))
    return "\n".join(f"{module}: {title}" for module, title in matches[:count])


def open_system_settings(module_or_query: str = "") -> str:
    """Open KDE System Settings or one verified settings module."""
    executable = shutil.which("systemsettings")
    if not executable:
        return "KDE System Settings is not installed."
    query = module_or_query.strip()
    args = [executable]
    if query:
        modules, error = _system_settings_modules()
        if error:
            return error
        exact = [(module, title) for module, title in modules if module.casefold() == query.casefold()]
        matches = exact or [
            (module, title)
            for module, title in modules
            if query.casefold() in module.casefold() or query.casefold() in title.casefold()
        ]
        if not matches:
            return f"No installed KDE settings page matched '{query}'."
        if len(matches) > 1 and not exact:
            choices = "\n".join(f"{module}: {title}" for module, title in matches[:8])
            return f"That setting search is ambiguous. Choose a module:\n{choices}"
        args.append(matches[0][0])
    try:
        subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return f"Opened KDE System Settings{f' ({query})' if query else ''}."
    except OSError as exc:
        return f"Could not open KDE System Settings: {exc}"


def set_gsettings_setting(schema: str, key: str, value: str) -> str:
    """Set a current-user GSettings value after checking the schema and key exist."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", schema) or not re.fullmatch(r"[A-Za-z0-9_-]+", key):
        return "Invalid GSettings schema or key."
    executable = shutil.which("gsettings")
    if not executable:
        return "gsettings is not installed."
    if not value.strip():
        return "A non-empty GSettings value is required."
    try:
        previous = subprocess.run(
            [executable, "get", schema, key],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout.strip()
        subprocess.run(
            [executable, "range", schema, key],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        subprocess.run(
            [executable, "set", schema, key, value],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        current = subprocess.run(
            [executable, "get", schema, key],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout.strip()
        return f"Updated user setting {schema} / {key}: {previous} -> {current}."
    except subprocess.CalledProcessError as exc:
        details = (exc.stderr or exc.stdout or str(exc)).strip()
        return f"GSettings update failed: {details}"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"GSettings update failed: {exc}"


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


def run_command_in_terminal(command: str) -> str:
    """Launch a command in a visible terminal without relying on desktop typing."""
    if not command.strip():
        return "Command failed: A command is required."
    if "\0" in command:
        return "Command failed: The command contains an invalid null character."
    for pat in _BLOCKED_PATTERNS:
        if pat.search(command):
            return "BLOCKED: This command matches a destructive pattern and cannot be run."

    terminal_command = (
        f"{command}\n"
        "command_status=$?\n"
        "printf '\\nCommand exited with status %s. Starting an interactive shell.\\n' \"$command_status\"\n"
        "exec bash -i"
    )
    launchers = (
        ("konsole", ["-e", "bash", "-lc", terminal_command]),
        ("kitty", ["bash", "-lc", terminal_command]),
        ("alacritty", ["-e", "bash", "-lc", terminal_command]),
        ("gnome-terminal", ["--wait", "--", "bash", "-lc", terminal_command]),
    )
    for terminal, args in launchers:
        executable = shutil.which(terminal)
        if not executable:
            continue
        try:
            subprocess.Popen(
                [executable, *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return (
                f"Launched the command in {terminal}. Check that terminal for its output and completion; "
                "the command may still be running."
            )
        except OSError as exc:
            return f"Command failed: Could not launch {terminal}: {exc}"
    return "Command failed: No supported terminal emulator was found."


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
        name="get_system_status",
        description="Report system memory, home-disk space, battery, and desktop session status.",
        parameters={"type": "object", "properties": {}, "required": []},
        func=get_system_status,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="get_resource_usage",
        description="Report Doom's process memory use and local database/log disk size.",
        parameters={"type": "object", "properties": {}, "required": []},
        func=get_resource_usage,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="get_permission_status",
        description="Explain Doom's current user-level file, privilege, and desktop-input access.",
        parameters={"type": "object", "properties": {}, "required": []},
        func=get_permission_status,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="search_system_settings",
        description="Search installed KDE System Settings pages by setting name or topic.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Setting topic such as mouse, display, theme, or network"},
                "limit": {"type": "integer", "description": "Maximum results (1-30, default 12)"},
            },
            "required": ["query"],
        },
        func=search_system_settings,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="open_system_settings",
        description="Open KDE System Settings, optionally directly to a verified module ID or unique search result.",
        parameters={
            "type": "object",
            "properties": {
                "module_or_query": {"type": "string", "description": "Optional exact module ID or unique settings topic"},
            },
            "required": [],
        },
        func=open_system_settings,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="set_gsettings_setting",
        description="Change one validated current-user GSettings key. Requires confirmation; does not grant admin access.",
        parameters={
            "type": "object",
            "properties": {
                "schema": {"type": "string", "description": "GSettings schema name"},
                "key": {"type": "string", "description": "Setting key within the schema"},
                "value": {"type": "string", "description": "GSettings-typed value, e.g. true, 25, or 'prefer-dark'"},
            },
            "required": ["schema", "key", "value"],
        },
        func=set_gsettings_setting,
        risk=RiskLevel.CONFIRM,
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
        description=(
            "Run a non-interactive, non-sudo shell command as the logged-in user; "
            "this runs separately from visible terminal windows, and Safe Mode asks for confirmation."
        ),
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
    registry.register(
        name="run_command_in_terminal",
        description=(
            "After confirmation, launch a command in a visible terminal emulator. "
            "Use this for commands the user wants to see or that need interaction, including sudo; "
            "the user enters any password directly in the terminal. This tool reports launch only, not completion."
        ),
        parameters={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "The shell command to run visibly in a terminal"},
            },
            "required": ["command"],
        },
        func=run_command_in_terminal,
        risk=RiskLevel.CONFIRM,
    )
