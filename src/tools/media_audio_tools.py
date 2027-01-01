"""System audio volume (PipeWire wpctl) and MPRIS media playback (qdbus6) tools."""

from __future__ import annotations

import shutil
import subprocess

from src.ai.tools_registry import RiskLevel, ToolRegistry


def set_volume(action: str = "get", level: int | None = None) -> str:
    """Control system speaker volume or mute via PipeWire wpctl.

    action: 'get', 'set', 'up', 'down', 'mute', 'unmute', 'toggle_mute'
    """
    act = action.strip().lower()
    if act not in {"get", "set", "up", "down", "mute", "unmute", "toggle_mute"}:
        return f"Unknown volume action '{action}'. Use: get, set, up, down, mute, unmute, toggle_mute."
    if act == "set" and level is None:
        return "A percentage is required when setting the volume."
    if act in {"up", "down"} and level is not None and not 1 <= int(level) <= 100:
        return "Volume adjustment steps must be between 1 and 100 percent."
    if not shutil.which("wpctl"):
        return "wpctl is not installed."

    sink = "@DEFAULT_AUDIO_SINK@"
    try:
        if act == "set" and level is not None:
            pct = max(0, min(150, int(level)))
            subprocess.run(["wpctl", "set-volume", sink, f"{pct}%"], check=True, timeout=5)
        elif act == "up":
            step = int(level) if level is not None else 10
            subprocess.run(["wpctl", "set-volume", "-l", "1.0", sink, f"{step}%+"], check=True, timeout=5)
        elif act == "down":
            step = int(level) if level is not None else 10
            subprocess.run(["wpctl", "set-volume", sink, f"{step}%-"], check=True, timeout=5)
        elif act == "mute":
            subprocess.run(["wpctl", "set-mute", sink, "1"], check=True, timeout=5)
        elif act == "unmute":
            subprocess.run(["wpctl", "set-mute", sink, "0"], check=True, timeout=5)
        elif act == "toggle_mute":
            subprocess.run(["wpctl", "set-mute", sink, "toggle"], check=True, timeout=5)

        out = subprocess.run(
            ["wpctl", "get-volume", sink],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        return out.stdout.strip() or "Volume updated."
    except Exception as exc:
        return f"Volume control failed: {exc}"


def media_control(action: str = "play_pause") -> str:
    """Control active media players (Chrome, Firefox, Spotify, VLC) via KDE qdbus6 MPRIS."""
    if not shutil.which("qdbus6"):
        return "qdbus6 is not available."

    method_map = {
        "play_pause": "PlayPause",
        "pause": "Pause",
        "play": "Play",
        "next": "Next",
        "skip": "Next",
        "previous": "Previous",
        "prev": "Previous",
        "stop": "Stop",
    }
    method = method_map.get(action.strip().lower())
    if not method:
        return f"Unknown media action '{action}'. Use: play_pause, play, pause, next, previous, stop."

    try:
        listing = subprocess.run(["qdbus6"], capture_output=True, text=True, timeout=5)
        players = [
            line.strip()
            for line in listing.stdout.splitlines()
            if line.strip().startswith("org.mpris.MediaPlayer2.")
        ]
        if not players:
            return "No active media player found on MPRIS."

        results = []
        for player in players:
            res = subprocess.run(
                ["qdbus6", player, "/org/mpris/MediaPlayer2", f"org.mpris.MediaPlayer2.Player.{method}"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0:
                results.append(player.replace("org.mpris.MediaPlayer2.", ""))
        return f"Sent {method} to: {', '.join(results)}" if results else "Could not control media player."
    except Exception as exc:
        return f"Media control failed: {exc}"


def register_media_audio_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="set_volume",
        description="Get, set, raise, lower, or mute system audio volume.",
        parameters={
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "One of: get, set, up, down, mute, unmute, toggle_mute",
                },
                "level": {
                    "type": "integer",
                    "description": "Percentage (0-100 for set, or step amount for up/down)",
                },
            },
            "required": ["action"],
        },
        func=set_volume,
        risk=RiskLevel.SAFE,
    )
    registry.register(
        name="media_control",
        description="Play, pause, skip (next), previous, or stop media playback in Chrome, Firefox, Spotify, etc.",
        parameters={
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "One of: play_pause, play, pause, next, previous, stop",
                },
            },
            "required": ["action"],
        },
        func=media_control,
        risk=RiskLevel.SAFE,
    )
