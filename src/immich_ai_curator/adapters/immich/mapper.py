from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from immich_ai_curator.adapters.immich.models import ImmichAssetDTO


@dataclass(slots=True)
class DomainAsset:
    id: str
    original_file_name: str
    asset_type: str
    favorite: bool = False
    mime_type: str | None = None
    thumb_hash: str | None = None
    is_live: bool = False


def map_immich_asset(payload: dict[str, Any]) -> DomainAsset:
    dto = ImmichAssetDTO.from_payload(payload)
    return DomainAsset(
        id=dto.id,
        original_file_name=dto.original_file_name,
        asset_type=dto.asset_type,
        favorite=dto.favorite,
        mime_type=dto.mime_type,
        thumb_hash=dto.thumb_hash,
        is_live=dto.is_live,
    )
