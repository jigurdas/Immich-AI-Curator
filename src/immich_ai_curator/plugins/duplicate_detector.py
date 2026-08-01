from __future__ import annotations

from typing import Any

from .base import BasePlugin


class DuplicateDetectorPlugin(BasePlugin):
    name = "duplicate_detector"

    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "is_duplicate": False,
            "duplicate_group": None,
            "similarity_score": 0.0,
            "recommended_best": payload.get("asset_id"),
            "reason": "No duplicate detected in this sample run.",
        }
