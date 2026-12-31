"""Desktop, app, file, media, memory, and system tools for Doom."""

from src.ai.memory import register_memory_tools
from src.ai.tools_registry import ToolRegistry
from src.tools.app_tools import register_app_tools
from src.tools.desktop_tools import register_desktop_tools
from src.tools.file_tools import register_file_tools
from src.tools.input_tools import register_input_tools
from src.tools.media_audio_tools import register_media_audio_tools
from src.tools.system_tools import register_system_tools


def build_default_registry() -> ToolRegistry:
    """Create and populate the default tool registry."""
    registry = ToolRegistry()
    register_system_tools(registry)
    register_app_tools(registry)
    register_file_tools(registry)
    register_input_tools(registry)
    register_media_audio_tools(registry)
    register_desktop_tools(registry)
    register_memory_tools(registry)
    return registry
