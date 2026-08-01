from __future__ import annotations

from typing import Any

from .base import BasePlugin


class DeleteRecommendationPlugin(BasePlugin):
    name = "delete_recommendation"

    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "delete_probability": 0.0,
            "candidate_for_deletion": False,
            "reasons": [],
        }
