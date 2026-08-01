from __future__ import annotations

from typing import Any

from .base import BasePlugin


class VLMPlugin(BasePlugin):
    name = "vlm"

    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "scene": "indoor",
            "objects": ["computer", "desk"],
            "people_count": 0,
            "document_detection": False,
            "screenshot_detection": False,
            "handwritten_notes": False,
            "receipt_detection": False,
            "qr_code": False,
            "meme": False,
            "whiteboard": False,
            "book_page": False,
            "pcb": False,
            "electronics": True,
            "pets": False,
            "vehicles": False,
            "food": False,
            "nature": False,
            "buildings": False,
            "indoor_outdoor": "indoor",
            "confidence": 0.72,
        }
