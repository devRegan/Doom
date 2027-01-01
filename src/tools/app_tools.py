"""App launching, web browsing, and YouTube playback tools."""

from __future__ import annotations

import configparser
import os
import re
import shlex
import shutil
import subprocess
import urllib.parse
from pathlib import Path

from src.ai.tools_registry import RiskLevel, ToolRegistry

# Friendly aliases for common Linux / KDE apps
_APP_ALIASES = {
    "firefox": ["firefox"],
    "chrome": ["google-chrome-stable", "google-chrome", "chromium"],
    "google chrome": ["google-chrome-stable", "google-chrome", "chromium"],
    "chromium": ["chromium", "google-chrome-stable"],
    "brave": ["brave", "brave-browser"],
    "browser": ["firefox", "google-chrome-stable", "chromium"],
    "vscode": ["code"],
    "vs code": ["code"],
    "code": ["code"],
    "terminal": ["konsole", "kitty", "alacritty", "gnome-terminal"],
    "konsole": ["konsole"],
    "files": ["dolphin"],
    "dolphin": ["dolphin"],
    "settings": ["systemsettings"],
    "calculator": ["kcalc"],
}


def _desktop_entries() -> list[dict[str, str]]:
    """Read launchable desktop entries from the user's XDG application paths."""
    data_home = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share"))
    data_dirs = os.getenv("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
    roots = [data_home / "applications"]
    roots.extend(Path(p) / "applications" for p in data_dirs if p)
    entries: list[dict[str, str]] = []
    seen: set[str] = set()

    for root in roots:
        if not root.is_dir():
            continue
        try:
            paths = sorted(root.glob("*.desktop"))
        except OSError:
            continue
        for path in paths:
            desktop_id = path.stem
            if desktop_id in seen:
                continue
            seen.add(desktop_id)
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                parser.read(path, encoding="utf-8")
                section = parser["Desktop Entry"]
                if section.get("Type", "Application") != "Application":
                    continue
                if section.getboolean("Hidden", fallback=False) or section.getboolean("NoDisplay", fallback=False):
                    continue
                name = section.get("Name", "").strip()
                if not name:
                    continue
                entries.append(
                    {
                        "id": desktop_id,
                        "name": name,
                        "generic": section.get("GenericName", ""),
                        "comment": section.get("Comment", ""),
                        "keywords": section.get("Keywords", ""),
                        "exec": section.get("Exec", ""),
                        "try_exec": section.get("TryExec", ""),
                    }
                )
            except (KeyError, OSError, configparser.Error, ValueError):
                continue
    return entries


def search_installed_apps(query: str, limit: int = 12) -> str:
    """Search installed graphical applications by name, description, or desktop ID."""
    needle = query.strip().casefold()
    if not needle:
        return "Please provide an application name or search term."
    limit = max(1, min(30, int(limit)))
    entries = _desktop_entries()
    ranked: list[tuple[int, dict[str, str]]] = []
    for entry in entries:
        haystack = " ".join(
            entry[field] for field in ("name", "generic", "comment", "keywords", "id")
        ).casefold()
        if needle == entry["name"].casefold() or needle == entry["id"].casefold():
            score = 0
        elif entry["name"].casefold().startswith(needle):
            score = 1
        elif needle in haystack:
            score = 2
        else:
            continue
        ranked.append((score, entry))
    ranked.sort(key=lambda pair: (pair[0], pair[1]["name"].casefold()))
    if not ranked:
        return f"No installed graphical applications matched '{query}'."
    return "\n".join(
        f"{entry['name']} [{entry['id']}]: {entry['comment'] or entry['generic'] or 'Installed application'}"
        for _, entry in ranked[:limit]
    )


def _launch_desktop_entry(entry: dict[str, str]) -> str:
    """Launch a desktop file through the desktop's application registry."""
    desktop_id = entry["id"]
    launcher = shutil.which("gtk-launch")
    if launcher:
        subprocess.Popen(
            [launcher, desktop_id],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return f"Launched {entry['name']}."

    exec_line = entry["exec"].strip()
    if not exec_line:
        return f"No launch command is available for {entry['name']}."
    try:
        argv = shlex.split(exec_line)
    except ValueError as exc:
        return f"Could not parse the desktop launch entry for {entry['name']}: {exc}"
    cleaned: list[str] = []
    for arg in argv:
        value = re.sub(r"%[fFuUdDnNickvm]", "", arg)
        if value:
            cleaned.append(value)
    if not cleaned:
        return f"No launch command is available for {entry['name']}."
    if entry["try_exec"] and not shutil.which(entry["try_exec"]):
        return f"The required executable for {entry['name']} is not installed."
    subprocess.Popen(
        cleaned,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return f"Launched {entry['name']}."


def open_app(app_name: str) -> str:
    """Launch a desktop application by name."""
    raw = app_name.strip().lower()
    if not raw:
        return "Application name cannot be empty."
    normalized = raw.replace("-", " ").replace("_", " ")
    candidates = _APP_ALIASES.get(raw) or _APP_ALIASES.get(normalized) or [raw]
    for exe in candidates:
        if shutil.which(exe):
            subprocess.Popen(
                [exe],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return f"Launched {exe}."
    needle = raw.casefold()
    matching = [
        entry for entry in _desktop_entries()
        if needle in (entry["name"] + " " + entry["generic"] + " " + entry["id"]).casefold()
    ]
    if matching:
        matching.sort(key=lambda entry: (entry["name"].casefold() != needle, entry["name"].casefold()))
        return _launch_desktop_entry(matching[0])
    return f"Could not find executable for '{app_name}'."


def close_app(app_name: str) -> str:
    """Close a running application gracefully by process name."""
    raw = app_name.strip().lower()
    if not raw:
        return "Application name cannot be empty."
    normalized = raw.replace("-", " ").replace("_", " ")
    candidates = _APP_ALIASES.get(raw) or _APP_ALIASES.get(normalized) or [raw]
    for target in candidates:
        try:
            res = subprocess.run(["pkill", "-TERM", "-x", target], capture_output=True, text=True, timeout=5)
            if res.returncode == 0:
                return f"Sent close signal to {target}."
        except Exception as exc:
            return f"Failed to close '{target}': {exc}"
    return f"No running process named '{candidates[0]}' found."


def _get_default_browser_exe() -> str | None:
    """Detect the system default web browser executable via xdg-settings."""
    try:
        res = subprocess.run(
            ["xdg-settings", "get", "default-web-browser"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=3,
        )
        desktop = res.stdout.strip().lower()
        if desktop:
            stem = desktop.removesuffix(".desktop")
            for key, exes in _APP_ALIASES.items():
                if key in stem:
                    for exe in exes:
                        if shutil.which(exe):
                            return exe
            if shutil.which(stem):
                return stem
    except Exception:
        pass
    return None


def open_url(url: str, browser: str = "") -> str:
    """Open a URL in the specified browser, or the system default browser."""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    chosen = "xdg-open"
    if browser:
        b_norm = browser.strip().lower().replace("-", " ").replace("_", " ")
        for exe in _APP_ALIASES.get(b_norm, [browser.strip().lower()]):
            if shutil.which(exe):
                chosen = exe
                break
    subprocess.Popen(
        [chosen, url],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return f"Opened {url} in {chosen}."


def web_search(query: str, browser: str = "") -> str:
    """Open a web search in the system default browser (or specified browser)."""
    encoded = urllib.parse.quote_plus(query)
    url = f"https://duckduckgo.com/?q={encoded}"
    return open_url(url, browser=browser)


def play_youtube(query: str, browser: str = "") -> str:
    """Search and play a song or video on YouTube using yt-dlp."""
    try:
        import yt_dlp  # type: ignore

        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "default_search": "ytsearch1",
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(f"ytsearch1:{query}", download=False)
            entries = (info or {}).get("entries") or []
            if entries:
                vid = entries[0].get("id")
                title = entries[0].get("title", query)
                if vid:
                    res = open_url(f"https://www.youtube.com/watch?v={vid}", browser=browser)
                    return f"Playing '{title}' — {res}"
    except Exception:
        pass

    encoded = urllib.parse.quote_plus(query)
    return open_url(f"https://www.youtube.com/results?search_query={encoded}", browser=browser)


def compose_message(platform: str, recipient: str, message: str, subject: str = "") -> str:
    """Open a prefilled message draft; sending remains an explicit user action."""
    target = platform.strip().lower()
    recipient = recipient.strip()
    body = message.strip()
    if not recipient or not body:
        return "A recipient and message are required."

    if target in ("email", "mail"):
        query = urllib.parse.urlencode({"subject": subject.strip(), "body": body})
        url = f"mailto:{urllib.parse.quote(recipient, safe='@.+-')}?{query}"
    elif target in ("whatsapp", "whats app"):
        if not re.fullmatch(r"[+()\-\s\d]+", recipient):
            return "For WhatsApp, provide a phone number with country code (7–15 digits)."
        phone = "".join(char for char in recipient if char.isdigit())
        if not phone or len(phone) < 7 or len(phone) > 15:
            return "For WhatsApp, provide a phone number with country code (7–15 digits)."
        url = f"https://wa.me/{phone}?text={urllib.parse.quote(body)}"
    elif target in ("telegram", "telegram username"):
        username = recipient.removeprefix("@")
        if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
            return "For Telegram, provide a 5–32 character username using letters, numbers, or underscores."
        url = f"https://t.me/{username}?text={urllib.parse.quote(body)}"
    else:
        return "Supported draft targets are email, WhatsApp, and Telegram."

    opener = shutil.which("xdg-open")
    if not opener:
        return "xdg-open is not installed; the message draft was not opened."
    subprocess.Popen(
        [opener, url],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return f"Opened a {target} draft for {recipient}. Review it and send it yourself; Doom did not send it."


def open_tabs(browser: str = "", count: int = 1, urls: list[str] | None = None) -> str:
    """Open one or more new tabs in the requested or system default browser."""
    chosen: str | None = None
    if browser.strip():
        b_norm = browser.strip().lower().replace("-", " ").replace("_", " ")
        for exe in _APP_ALIASES.get(b_norm, [browser.strip().lower()]):
            if shutil.which(exe):
                chosen = exe
                break
        if not chosen:
            return f"Could not find browser '{browser}'."
    else:
        chosen = _get_default_browser_exe()

    if not chosen:
        if urls:
            for u in urls:
                open_url(u)
            return f"Opened {len(urls)} tab(s) in system default browser."
        return "Could not detect system default browser."

    targets = list(urls) if urls else ["about:newtab" if "firefox" in chosen else "about:blank"] * max(1, count)
    for target in targets:
        if target not in ("about:newtab", "about:blank") and not target.startswith(("http://", "https://")):
            target = "https://" + target
        args = [chosen, "--new-tab", target] if "firefox" in chosen else [chosen, target]
        subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    return f"Opened {len(targets)} tab(s) in {chosen}."


def register_app_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="search_installed_apps",
        description="Find installed graphical apps by name, description, category, or desktop entry ID.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Application or capability to search for"},
                "limit": {"type": "integer", "description": "Maximum results (1-30, default 12)"},
            },
            "required": ["query"],
        },
        func=search_installed_apps,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="open_app",
        description="Open a desktop application (e.g. firefox, code, konsole, dolphin).",
        parameters={
            "type": "object",
            "properties": {
                "app_name": {"type": "string", "description": "Application name to open"},
            },
            "required": ["app_name"],
        },
        func=open_app,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="close_app",
        description="Close a running application by name (asks confirmation first).",
        parameters={
            "type": "object",
            "properties": {
                "app_name": {"type": "string", "description": "Application name to close"},
            },
            "required": ["app_name"],
        },
        func=close_app,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="open_url",
        description="Open a website URL in the system default browser (or a specific browser if requested).",
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Website URL"},
                "browser": {"type": "string", "description": "Optional specific browser (leave empty for system default)"},
            },
            "required": ["url"],
        },
        func=open_url,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="web_search",
        description="Search the web in the system default browser (or a specific browser if requested).",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "browser": {"type": "string", "description": "Optional specific browser (leave empty for system default)"},
            },
            "required": ["query"],
        },
        func=web_search,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="play_youtube",
        description="Search and play a song or video on YouTube in the system default browser (or specified browser).",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Song or video name"},
                "browser": {"type": "string", "description": "Optional specific browser (leave empty for system default)"},
            },
            "required": ["query"],
        },
        func=play_youtube,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="compose_message",
        description=(
            "Open a prefilled email, WhatsApp, or Telegram draft for the user to review and send manually. "
            "This tool never sends the message."
        ),
        parameters={
            "type": "object",
            "properties": {
                "platform": {"type": "string", "enum": ["email", "whatsapp", "telegram"]},
                "recipient": {"type": "string", "description": "Email address, international phone number, or Telegram username"},
                "message": {"type": "string", "description": "Draft message body"},
                "subject": {"type": "string", "description": "Optional email subject"},
            },
            "required": ["platform", "recipient", "message"],
        },
        func=compose_message,
        risk=RiskLevel.CONFIRM,
    )
    registry.register(
        name="open_tabs",
        description="Open one or more new tabs in the system default browser (or a specific browser if requested).",
        parameters={
            "type": "object",
            "properties": {
                "browser": {"type": "string", "description": "Optional browser name (leave empty for system default)"},
                "count": {"type": "integer", "description": "Number of blank tabs to open (if urls not given)"},
                "urls": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of URLs to open in new tabs",
                },
            },
            "required": [],
        },
        func=open_tabs,
        risk=RiskLevel.SAFE,
    )
