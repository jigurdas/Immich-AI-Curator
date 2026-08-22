from __future__ import annotations

import hashlib
from typing import Any

from .base import BasePlugin


class DuplicateDetectorPlugin(BasePlugin):
    name = "duplicate_detector"

    @staticmethod
    def _digest(content: bytes) -> str:
        return hashlib.sha256(content).hexdigest()

    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        asset_id = payload.get("asset_id")
        asset_bytes = payload.get("asset_bytes")
        candidates = payload.get("duplicate_candidates", [])

        if not isinstance(asset_bytes, bytes):
            return {
                "status": "unavailable",
                "is_duplicate": False,
                "duplicate_group": None,
                "similarity_score": 0.0,
                "recommended_best": asset_id,
                "reason": "Duplicate analysis requires asset bytes and was not executed.",
            }

        digest = self._digest(asset_bytes)
        matches = [
            candidate
            for candidate in candidates
            if isinstance(candidate, dict)
            and isinstance(candidate.get("bytes"), bytes)
            and self._digest(candidate["bytes"]) == digest
        ]
        match_ids = [candidate.get("asset_id") for candidate in matches if candidate.get("asset_id")]
        return {
            "status": "complete",
            "is_duplicate": bool(match_ids),
            "duplicate_group": [asset_id, *match_ids] if match_ids else None,
            "similarity_score": 1.0 if match_ids else 0.0,
            "recommended_best": asset_id,
            "reason": "Exact content hash match found." if match_ids else "No exact content hash match found.",
        }
