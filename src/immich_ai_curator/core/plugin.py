from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BasePlugin(ABC):
    name: str = "base"

    async def initialize(self) -> None:
        """Initialize plugin state."""

    @abstractmethod
    async def analyze(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Analyze payload and return structured output."""

    async def shutdown(self) -> None:
        """Clean up plugin state."""


class PluginRegistry:
    def __init__(self) -> None:
        self._plugins: dict[str, BasePlugin] = {}

    def register(self, plugin: BasePlugin) -> None:
        self._plugins[plugin.name] = plugin

    def get(self, name: str) -> BasePlugin | None:
        return self._plugins.get(name)

    def list(self) -> list[BasePlugin]:
        return list(self._plugins.values())
