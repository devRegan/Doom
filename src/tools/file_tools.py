"""Safe file listing, reading, searching, and writing tools."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from src.ai.tools_registry import RiskLevel, ToolRegistry
from src.config import PROTECTED_FILES, load_settings


def _is_allowed(path: Path) -> bool:
    settings = load_settings()
    if settings.auto_approve:
        return True
    resolved = path.expanduser().resolve()
    return any(resolved == d or d in resolved.parents for d in settings.allowed_dirs)


def list_files(directory: str = ".") -> str:
    """List files in an allowed directory."""
    target = Path(directory).expanduser().resolve()
    if not _is_allowed(target):
        return f"Access denied: {target} is outside ALLOWED_DIRS."
    if not target.is_dir():
        return f"Not a directory: {target}"
    entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    lines = [f"{'[DIR] ' if p.is_dir() else ''}{p.name}" for p in entries[:100]]
    return "\n".join(lines) if lines else "(empty directory)"


def read_file_content(path: str) -> str:
    """Read a text file inside ALLOWED_DIRS."""
    target = Path(path).expanduser().resolve()
    if target in PROTECTED_FILES:
        return f"BLOCKED: {target.name} is a protected file and cannot be read."
    if not _is_allowed(target):
        return f"Access denied: {target} is outside ALLOWED_DIRS."
    if not target.is_file():
        return f"File not found: {target}"
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
        if len(text) > 4000:
            text = text[:4000] + "\n... [truncated]"
        return text
    except Exception as exc:
        return f"Error reading file: {exc}"


def write_code_file(path: str, content: str, open_in_vscode: bool = True) -> str:
    """Write code or text to a file (with confirmation) and optionally open in VS Code."""
    target = Path(path).expanduser().resolve()
    if target in PROTECTED_FILES:
        return f"BLOCKED: {target.name} is a protected file and cannot be modified."
    if not _is_allowed(target):
        return f"Access denied: {target} is outside ALLOWED_DIRS."

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")

    msg = f"Wrote {len(content)} characters to {target}."
    if open_in_vscode and shutil.which("code"):
        subprocess.Popen(
            ["code", str(target)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        msg += " Opened in VS Code."
    return msg


def search_files(directory: str = ".", pattern: str = "*", text_query: str = "") -> str:
    """Search for files by glob pattern and/or text content inside a directory."""
    target = Path(directory).expanduser().resolve()
    if not _is_allowed(target):
        return f"Access denied: {target} is outside ALLOWED_DIRS."
    if not target.is_dir():
        return f"Not a directory: {target}"

    matches: list[str] = []
    skip_dirs = {".git", ".venv", "node_modules", "__pycache__"}
    for p in target.rglob(pattern or "*"):
        if any(part in skip_dirs for part in p.parts):
            continue
        if not p.is_file() or p.resolve() in PROTECTED_FILES:
            continue
        if text_query:
            try:
                if p.stat().st_size > 1_000_000:
                    continue
                content = p.read_text(encoding="utf-8", errors="ignore")
                if text_query.lower() in content.lower():
                    matches.append(str(p))
            except Exception:
                continue
        else:
            matches.append(str(p))
        if len(matches) >= 40:
            break
    return "\n".join(matches) if matches else "No matching files found."


def register_file_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="list_files",
        description="List files and folders inside a directory.",
        parameters={
            "type": "object",
            "properties": {
                "directory": {"type": "string", "description": "Directory path"},
            },
            "required": ["directory"],
        },
        func=list_files,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="search_files",
        description="Search for files by filename glob pattern or text content.",
        parameters={
            "type": "object",
            "properties": {
                "directory": {"type": "string", "description": "Root directory to search"},
                "pattern": {"type": "string", "description": "Glob pattern like '*.py'"},
                "text_query": {"type": "string", "description": "Optional text to search inside files"},
            },
            "required": ["directory"],
        },
        func=search_files,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="read_file_content",
        description="Read the contents of a text file inside allowed directories.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path to read"},
            },
            "required": ["path"],
        },
        func=read_file_content,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="write_code_file",
        description="Create or overwrite a code/text file and optionally open it in VS Code (asks confirmation).",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Target file path"},
                "content": {"type": "string", "description": "File content to write"},
                "open_in_vscode": {"type": "boolean", "description": "Whether to open in VS Code"},
            },
            "required": ["path", "content"],
        },
        func=write_code_file,
        risk=RiskLevel.CONFIRM,
    )
