from __future__ import annotations

from typing import Any

from immich_ai_curator.adapters.immich.client import ImmichClient
from immich_ai_curator.adapters.immich.mapper import map_immich_asset
from immich_ai_curator.config import load_config
from immich_ai_curator.services.asset_provider import AssetProvider


class ImmichAssetProvider(AssetProvider):
    def __init__(self, settings=None) -> None:
        self.settings = settings or load_config()
        self.client = ImmichClient(
            base_url=self.settings.immich.api_base_url,
            api_key=self.settings.immich.api_key,
        )

    @staticmethod
    def _to_dict(payload: dict[str, Any]) -> dict[str, Any]:
        domain_asset = map_immich_asset(payload)
        return {
            "id": domain_asset.id,
            "originalFileName": domain_asset.original_file_name,
            "type": domain_asset.asset_type,
            "isFavorite": domain_asset.favorite,
            "mimeType": domain_asset.mime_type,
            "thumbhash": domain_asset.thumb_hash,
            "isLive": domain_asset.is_live,
        }

    def fetch_asset(self, asset_id: str) -> dict[str, Any]:
        return self._to_dict(self.client.get_asset(asset_id))

    async def fetch_asset_async(self, asset_id: str) -> dict[str, Any]:
        return self._to_dict(await self.client.aget_asset(asset_id))

    async def fetch_thumbnail(self, asset_id: str) -> bytes:
        return await self.client.aget_thumbnail(asset_id)
