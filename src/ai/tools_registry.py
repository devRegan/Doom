"""Tool registry with risk levels and action logging."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from enum import Enum
from logging.handlers import RotatingFileHandler
from typing import Any, Callable

from src.config import LOGS_DIR


class RiskLevel(str, Enum):
    SAFE = "safe"
    CONFIRM = "confirm"
    BLOCKED = "blocked"


@dataclass
class ToolDef:
    name: str
    description: str
    parameters: dict[str, Any]
    func: Callable[..., str]
    risk: RiskLevel = RiskLevel.SAFE


def _setup_action_logger() -> logging.Logger:
    logger = logging.getLogger("doom.actions")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        fh = RotatingFileHandler(
            LOGS_DIR / "actions.log",
            maxBytes=512 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    return logger


ACTION_LOGGER = _setup_action_logger()


class ToolRegistry:
    """Holds registered tools and generates OpenAI-compatible tool schemas."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDef] = {}

    def register(
        self,
        name: str,
        description: str,
        parameters: dict[str, Any],
        func: Callable[..., str],
        risk: RiskLevel = RiskLevel.SAFE,
    ) -> None:
        self._tools[name] = ToolDef(
            name=name,
            description=description,
            parameters=parameters,
            func=func,
            risk=risk,
        )

    def get(self, name: str) -> ToolDef | None:
        return self._tools.get(name)

    def schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in self._tools.values()
        ]

    def log_action(self, tool_name: str, args: dict[str, Any], status: str) -> None:
        safe_args = {k: v for k, v in args.items() if "key" not in k.lower() and "password" not in k.lower()}
        ACTION_LOGGER.info("%s | %s | args=%s", tool_name, status, json.dumps(safe_args, ensure_ascii=False))
