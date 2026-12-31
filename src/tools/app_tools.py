"""App launching, web browsing, and YouTube playback tools."""

from __future__ import annotations

import shutil
import subprocess
import urllib.parse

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
