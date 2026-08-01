from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class ImmichAssetDTO:
    id: str
    original_file_name: str
    asset_type: str
    favorite: bool = False
    mime_type: str | None = None
    thumb_hash: str | None = None
    is_live: bool = False

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "ImmichAssetDTO":
        return cls(
            id=str(payload.get("id", "")),
            original_file_name=str(payload.get("originalFileName", "")),
            asset_type=str(payload.get("type", "IMAGE")),
            favorite=bool(payload.get("isFavorite", False)),
            mime_type=payload.get("mimeType"),
            thumb_hash=payload.get("thumbhash"),
            is_live=bool(payload.get("isLive", False)),
        )
