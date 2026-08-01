from __future__ import annotations

from typing import Any

from .base import BasePlugin


class SmartAlbumPlugin(BasePlugin):
    name = "smart_album"

    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "albums": ["General Review"],
            "virtual": True,
        }
