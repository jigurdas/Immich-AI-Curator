from __future__ import annotations

from typing import Any

from .base import BasePlugin


class OCRPlugin(BasePlugin):
    name = "ocr"

    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "text": "",
            "language": "unknown",
            "document_category": "unknown",
            "confidence": 0.0,
        }
