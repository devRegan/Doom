"""Safe file listing, reading, searching, and writing tools."""

from __future__ import annotations

import csv
import fnmatch
import html
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from src.ai.tools_registry import RiskLevel, ToolRegistry
from src.config import PROTECTED_FILES, load_settings, path_is_within_allowed_dirs


def _is_allowed(path: Path) -> bool:
    settings = load_settings()
    return path_is_within_allowed_dirs(path, settings.allowed_dirs)


def _contains_protected_file(path: Path) -> bool:
    return any(
        path == protected or path in protected.parents
        for protected in PROTECTED_FILES
    )


_SKIP_SEARCH_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".cache",
}
_SEARCH_TIME_LIMIT_SECONDS = 8.0


def _walk_files(
    root: Path,
    *,
    include_hidden: bool,
    started_at: float,
    walk_errors: list[OSError],
):
    """Yield files while pruning generated trees and bounding recursive search time."""
    def on_error(error: OSError) -> None:
        walk_errors.append(error)

    for current, dirnames, filenames in os.walk(
        root,
        topdown=True,
        followlinks=False,
        onerror=on_error,
    ):
        if time.monotonic() - started_at >= _SEARCH_TIME_LIMIT_SECONDS:
            return
        dirnames[:] = [
            name
            for name in dirnames
            if name not in _SKIP_SEARCH_DIRS and (include_hidden or not name.startswith("."))
        ]
        base = Path(current)
        for name in filenames:
            if time.monotonic() - started_at >= _SEARCH_TIME_LIMIT_SECONDS:
                return
            if not include_hidden and name.startswith("."):
                continue
            yield base / name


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


def write_docx_file(path: str, content: str, title: str = "", open_after: bool = False) -> str:
    """Create or overwrite a formatted Word (.docx) document with headings, bullets, and paragraphs."""
    import docx  # type: ignore

    target = Path(path).expanduser()
    if target.suffix.lower() != ".docx":
        target = target.with_suffix(".docx")
    target = target.resolve()

    if target in PROTECTED_FILES:
        return f"BLOCKED: {target.name} is a protected file and cannot be modified."
    if not _is_allowed(target):
        return f"Access denied: {target} is outside ALLOWED_DIRS."

    doc = docx.Document()
    if title.strip():
        doc.add_heading(title.strip(), level=0)

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("### "):
            doc.add_heading(line[4:].strip(), level=3)
        elif line.startswith("## "):
            doc.add_heading(line[3:].strip(), level=2)
        elif line.startswith("# "):
            doc.add_heading(line[2:].strip(), level=1)
        elif line.startswith(("- ", "* ")):
            doc.add_paragraph(line[2:].strip(), style="List Bullet")
        else:
            doc.add_paragraph(line)

    target.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(target))
    msg = f"Saved Word document to {target}."
    if open_after and shutil.which("xdg-open"):
        subprocess.Popen(
            ["xdg-open", str(target)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        msg += " Opened in default document app."
    return msg


def write_pdf_file(path: str, content: str, title: str = "", open_after: bool = False) -> str:
    """Create a paginated PDF from simple Markdown headings, paragraphs, and bullet lists."""
    from PySide6.QtGui import QPdfWriter, QTextDocument

    target = Path(path).expanduser()
    if target.suffix.lower() != ".pdf":
        target = target.with_suffix(".pdf")
    target = target.resolve()
    if target in PROTECTED_FILES:
        return f"BLOCKED: {target.name} is a protected file and cannot be modified."
    if not _is_allowed(target):
        return f"Access denied: {target} is outside ALLOWED_DIRS."
    if len(content) > 200000:
        return "PDF content is limited to 200,000 characters."

    blocks: list[str] = []
    in_list = False
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if line.startswith(("- ", "* ")):
            if not in_list:
                blocks.append("<ul>")
                in_list = True
            blocks.append(f"<li>{html.escape(line[2:])}</li>")
            continue
        if in_list:
            blocks.append("</ul>")
            in_list = False
        if line.startswith("### "):
            blocks.append(f"<h3>{html.escape(line[4:])}</h3>")
        elif line.startswith("## "):
            blocks.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("# "):
            blocks.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line:
            blocks.append(f"<p>{html.escape(line)}</p>")
    if in_list:
        blocks.append("</ul>")
    if title.strip():
        blocks.insert(0, f"<h1>{html.escape(title.strip())}</h1>")

    target.parent.mkdir(parents=True, exist_ok=True)
    writer = QPdfWriter(str(target))
    writer.setTitle(title.strip() or target.stem)
    document = QTextDocument()
    document.setHtml(
        "<html><head><style>"
        "body { font-family: sans-serif; font-size: 11pt; color: #1e293b; }"
        "h1, h2, h3 { color: #1d4ed8; }"
        "li { margin-bottom: 4px; }"
        "</style></head><body>"
        + "\n".join(blocks)
        + "</body></html>"
    )
    try:
        document.print_(writer)
    except (OSError, RuntimeError) as exc:
        return f"Could not create PDF: {exc}"
    if not target.is_file() or target.stat().st_size == 0:
        return f"PDF writer did not produce a file at {target}."

    message = f"Created PDF document at {target}."
    if open_after and shutil.which("xdg-open"):
        subprocess.Popen(
            ["xdg-open", str(target)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        message += " Opened in the default PDF application."
    return message


def search_files(directory: str = ".", pattern: str = "*", text_query: str = "") -> str:
    """Search filenames and optional text without crawling generated/cache directories."""
    target = Path(directory).expanduser().resolve()
    if not _is_allowed(target):
        return f"Access denied: {target} is outside ALLOWED_DIRS."
    if not target.is_dir():
        return f"Not a directory: {target}"

    matches: list[str] = []
    started_at = time.monotonic()
    timed_out = False
    walk_errors: list[OSError] = []
    allowed_dirs = load_settings().allowed_dirs
    for p in _walk_files(
        target,
        include_hidden=True,
        started_at=started_at,
        walk_errors=walk_errors,
    ):
        if time.monotonic() - started_at >= _SEARCH_TIME_LIMIT_SECONDS:
            timed_out = True
            break
        relative = p.relative_to(target).as_posix()
        if not (fnmatch.fnmatch(p.name, pattern or "*") or fnmatch.fnmatch(relative, pattern or "*")):
            continue
        if (
            not p.is_file()
            or p.resolve() in PROTECTED_FILES
            or not path_is_within_allowed_dirs(p, allowed_dirs)
        ):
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
    timed_out = timed_out or time.monotonic() - started_at >= _SEARCH_TIME_LIMIT_SECONDS
    result = "\n".join(matches) if matches else "No matching files found."
    if timed_out:
        result += "\nSearch stopped at the 8-second limit; these are partial results."
    if walk_errors:
        result += f"\nSkipped {len(walk_errors)} unreadable directories."
    return result


def find_files(
    query: str,
    directory: str = "~",
    limit: int = 30,
    include_hidden: bool = False,
) -> str:
    """Find files or folders by name in a user-approved directory tree."""
    needle = query.strip().casefold()
    if not needle:
        return "Please provide a filename or search term."
    target = Path(directory).expanduser().resolve()
    if not _is_allowed(target):
        return f"Access denied: {target} is outside ALLOWED_DIRS."
    if not target.is_dir():
        return f"Not a directory: {target}"

    limit = max(1, min(100, int(limit)))
    started_at = time.monotonic()
    matches: list[str] = []
    walk_errors: list[OSError] = []
    allowed_dirs = load_settings().allowed_dirs
    for p in _walk_files(
        target,
        include_hidden=include_hidden,
        started_at=started_at,
        walk_errors=walk_errors,
    ):
        if not path_is_within_allowed_dirs(p, allowed_dirs):
            continue
        if needle in p.name.casefold():
            matches.append(str(p))
            if len(matches) >= limit:
                break
    timed_out = time.monotonic() - started_at >= _SEARCH_TIME_LIMIT_SECONDS
    if not matches:
        if timed_out:
            return "No matches found before the 8-second search limit; try a narrower folder or include_hidden."
        return f"No files or folders named like '{query}' were found."
    result = "\n".join(matches)
    if len(matches) >= limit:
        result += f"\nStopped after {limit} results."
    elif timed_out:
        result += "\nSearch stopped at the 8-second limit; these are partial results."
    if walk_errors:
        result += f"\nSkipped {len(walk_errors)} unreadable directories."
    return result


def move_path(source: str, destination: str) -> str:
    """Move or rename a file or folder safely inside allowed directories."""
    src = Path(source).expanduser().resolve()
    dst = Path(destination).expanduser().resolve()
    if _contains_protected_file(src):
        return "BLOCKED: The source contains a protected configuration file."
    if not _is_allowed(src) or not _is_allowed(dst):
        return "Access denied: source or destination is outside ALLOWED_DIRS."
    if not src.exists():
        return f"Source not found: {src}"

    if dst.is_dir():
        final_dst = dst / src.name
    else:
        final_dst = dst

    if _contains_protected_file(final_dst):
        return "BLOCKED: The destination is a protected configuration path."
    if final_dst == src:
        return "Source and destination are the same; nothing was moved."
    if src.is_dir() and src in final_dst.parents:
        return "Cannot move a directory into itself."
    if final_dst.exists():
        return f"Destination already exists; nothing was overwritten: {final_dst}"

    final_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(final_dst))
    return f"Moved '{src}' to '{final_dst}'."


def copy_path(source: str, destination: str) -> str:
    """Copy a file or directory inside allowed roots without overwriting existing data."""
    src = Path(source).expanduser().resolve()
    dst = Path(destination).expanduser().resolve()
    if _contains_protected_file(src):
        return "BLOCKED: The source contains a protected configuration file."
    if not _is_allowed(src) or not _is_allowed(dst):
        return "Access denied: source or destination is outside ALLOWED_DIRS."
    if not src.exists():
        return f"Source not found: {src}"

    final_dst = dst / src.name if dst.is_dir() else dst
    if _contains_protected_file(final_dst):
        return "BLOCKED: The destination is a protected configuration path."
    if final_dst.exists():
        return f"Destination already exists; nothing was overwritten: {final_dst}"
    if src.is_dir() and (final_dst == src or src in final_dst.parents):
        return "Cannot copy a directory into itself."
    final_dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, final_dst)
    else:
        shutil.copy2(src, final_dst)
    return f"Copied '{src}' to '{final_dst}'."


def create_directory(path: str) -> str:
    """Create a directory inside an allowed root."""
    target = Path(path).expanduser().resolve()
    if not _is_allowed(target):
        return f"Access denied: {target} is outside ALLOWED_DIRS."
    if target.exists():
        return f"Path already exists: {target}"
    target.mkdir(parents=True)
    return f"Created directory: {target}"


def trash_path(path: str) -> str:
    """Move a file or folder to the desktop trash rather than permanently deleting it."""
    target = Path(path).expanduser().resolve()
    if _contains_protected_file(target):
        return "BLOCKED: This path contains a protected configuration file."
    if not _is_allowed(target):
        return f"Access denied: {target} is outside ALLOWED_DIRS."
    if not target.exists():
        return f"Path not found: {target}"
    gio = shutil.which("gio")
    if not gio:
        return "gio is unavailable; no file was deleted."
    try:
        result = subprocess.run(
            [gio, "trash", str(target)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"Could not move {target} to trash: {exc}"
    if result.returncode != 0:
        return f"Could not move {target} to trash: {result.stderr.strip()}"
    return f"Moved '{target}' to the desktop trash."


def create_csv_file(
    path: str,
    rows: list[list[Any]],
    headers: list[str] | None = None,
    open_after: bool = True,
) -> str:
    """Create a spreadsheet-compatible CSV file and optionally open it in the default app."""
    target = Path(path).expanduser()
    if target.suffix.lower() != ".csv":
        target = target.with_suffix(".csv")
    target = target.resolve()
    if target in PROTECTED_FILES:
        return f"BLOCKED: {target.name} is protected and cannot be modified."
    if not _is_allowed(target):
        return f"Access denied: {target} is outside ALLOWED_DIRS."
    if len(rows) > 10000:
        return "CSV creation is limited to 10,000 rows."

    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            if headers:
                writer.writerow(headers)
            writer.writerows(rows)
    except OSError as exc:
        return f"Could not create CSV file: {exc}"

    message = f"Created spreadsheet-compatible CSV with {len(rows)} data rows at {target}."
    if open_after and shutil.which("xdg-open"):
        subprocess.Popen(
            ["xdg-open", str(target)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        message += " Opened in the default spreadsheet application."
    return message


def open_file(path: str) -> str:
    """Open an existing allowed file with its desktop default application."""
    target = Path(path).expanduser().resolve()
    if not _is_allowed(target):
        return f"Access denied: {target} is outside ALLOWED_DIRS."
    if not target.is_file():
        return f"File not found: {target}"
    opener = shutil.which("xdg-open")
    if not opener:
        return "xdg-open is not installed."
    try:
        subprocess.Popen(
            [opener, str(target)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        return f"Could not open {target}: {exc}"
    return f"Opened {target} in its default application."


def register_file_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="find_files",
        description=(
            "Find files and folders by name inside an allowed directory (default: the user's home). "
            "Search skips generated/cache folders and stops after 8 seconds."
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Filename or partial name to find"},
                "directory": {"type": "string", "description": "Search root, default '~'; must be within ALLOWED_DIRS"},
                "limit": {"type": "integer", "description": "Maximum results (1-100, default 30)"},
                "include_hidden": {"type": "boolean", "description": "Search hidden files and folders (default false)"},
            },
            "required": ["query"],
        },
        func=find_files,
        risk=RiskLevel.CONFIRM,
    )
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
        risk=RiskLevel.CONFIRM,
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
        risk=RiskLevel.CONFIRM,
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
        risk=RiskLevel.CONFIRM,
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
    registry.register(
        name="write_docx_file",
        description="Create or overwrite a formatted Microsoft Word (.docx) document with optional title, headings, and bullet lists.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Target .docx file path"},
                "content": {"type": "string", "description": "Document body (supports # headings and - bullets)"},
                "title": {"type": "string", "description": "Optional document title"},
                "open_after": {"type": "boolean", "description": "Whether to open the .docx file afterward"},
            },
            "required": ["path", "content"],
        },
        func=write_docx_file,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="write_pdf_file",
        description="Create a formatted PDF using simple Markdown headings and bullets (asks confirmation).",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Target .pdf path"},
                "content": {"type": "string", "description": "Text with optional # headings and - bullets"},
                "title": {"type": "string", "description": "Optional document title"},
                "open_after": {"type": "boolean", "description": "Open the result in the default PDF app"},
            },
            "required": ["path", "content"],
        },
        func=write_pdf_file,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="move_path",
        description="Move or rename a file or folder from source to destination (asks confirmation).",
        parameters={
            "type": "object",
            "properties": {
                "source": {"type": "string", "description": "Existing file or folder path"},
                "destination": {"type": "string", "description": "Target folder or new file/folder path"},
            },
            "required": ["source", "destination"],
        },
        func=move_path,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="copy_path",
        description="Copy a file or folder within ALLOWED_DIRS without overwriting existing files (asks confirmation).",
        parameters={
            "type": "object",
            "properties": {
                "source": {"type": "string", "description": "Existing file or folder"},
                "destination": {"type": "string", "description": "Target folder or new path"},
            },
            "required": ["source", "destination"],
        },
        func=copy_path,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="create_directory",
        description="Create a new folder inside ALLOWED_DIRS (asks confirmation).",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string", "description": "New folder path"}},
            "required": ["path"],
        },
        func=create_directory,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="trash_path",
        description="Move a file or folder to the desktop trash (recoverable; asks confirmation).",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string", "description": "File or folder to move to trash"}},
            "required": ["path"],
        },
        func=trash_path,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="create_csv_file",
        description="Create a spreadsheet-compatible CSV with optional headers and open it in the default app.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Output path ending in .csv"},
                "headers": {"type": "array", "items": {"type": "string"}, "description": "Optional column headers"},
                "rows": {
                    "type": "array",
                    "items": {"type": "array", "items": {"type": "string"}},
                    "description": "Rows of spreadsheet values",
                },
                "open_after": {"type": "boolean", "description": "Open the result in the default spreadsheet app"},
            },
            "required": ["path", "rows"],
        },
        func=create_csv_file,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="open_file",
        description="Open an allowed file in its desktop default application.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string", "description": "File path to open"}},
            "required": ["path"],
        },
        func=open_file,
        risk=RiskLevel.SAFE,
    )
