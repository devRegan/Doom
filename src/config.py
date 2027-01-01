"""Configuration loader for Doom."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = PROJECT_ROOT / "assets"
LOGS_DIR = PROJECT_ROOT / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

# Files that Doom must never modify or delete.
PROTECTED_FILES = {
    (PROJECT_ROOT / ".env").resolve(),
}

load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    api_key: str
    base_url: str
    model: str
    allowed_dirs: list[Path]
    auto_approve: bool = False
    max_tool_rounds: int = 16
    max_history_messages: int = 28

    @property
    def is_configured(self) -> bool:
        key_is_configured = bool(
            self.api_key
            and self.api_key != "your_google_or_openai_compatible_api_key_here"
        )
        if key_is_configured:
            return True
        try:
            host = urlsplit(self.base_url).hostname
        except ValueError:
            return False
        return host in ("localhost", "127.0.0.1", "::1")


def path_is_within_allowed_dirs(path: Path, allowed_dirs: list[Path]) -> bool:
    """Return whether a resolved path is inside one of the configured roots."""
    resolved = path.expanduser().resolve()
    return any(
        resolved == directory or directory in resolved.parents
        for directory in allowed_dirs
    )


def load_settings() -> Settings:
    """Load settings from .env / environment without exposing secrets."""
    raw_dirs = os.getenv("ALLOWED_DIRS", "")
    allowed = [Path.home().resolve()]
    allowed.extend(
        Path(p.strip()).expanduser().resolve()
        for p in raw_dirs.split(",")
        if p.strip()
    )
    if PROJECT_ROOT.resolve() not in allowed:
        allowed.insert(0, PROJECT_ROOT.resolve())

    try:
        max_rounds = max(1, min(30, int(os.getenv("MAX_TOOL_ROUNDS", "16"))))
    except ValueError:
        max_rounds = 16

    return Settings(
        api_key=os.getenv("API_KEY", "").strip(),
        base_url=os.getenv("BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/").strip(),
        model=os.getenv("MODEL", "gemini-3.5-flash-lite").strip(),
        allowed_dirs=allowed,
        auto_approve=os.getenv("AUTO_APPROVE", "false").strip().lower() in ("1", "true", "yes", "on"),
        max_tool_rounds=max_rounds,
    )
