from __future__ import annotations

import hashlib
from collections import defaultdict
from typing import Any

from immich_ai_curator.adapters.immich.client import ImmichClient
from immich_ai_curator.adapters.immich.exceptions import ImmichNotFoundError
from immich_ai_curator.services.storage import StorageProvider


class DuplicateDiscoveryService:
    """Enumerate original media once and group assets by SHA-256 content hash."""

    def __init__(self, client: ImmichClient, storage: StorageProvider, page_size: int = 100) -> None:
        if page_size < 1:
            raise ValueError("page_size must be positive")
        self.client = client
        self.storage = storage
        self.page_size = page_size

    async def discover(self) -> dict[str, Any]:
        hashes: dict[str, list[str]] = defaultdict(list)
        unavailable_assets: list[str] = []
        page = 1
        assets_seen = 0

        while True:
            assets = await self.client.alist_assets(page=page, size=self.page_size)
            if not assets:
                break
            for asset in assets:
                asset_id = asset.get("id") if isinstance(asset, dict) else None
                if not isinstance(asset_id, str) or not asset_id:
                    continue
                assets_seen += 1
                try:
                    original = await self.client.aget_original(asset_id)
                except ImmichNotFoundError:
                    unavailable_assets.append(asset_id)
                    continue
                digest = hashlib.sha256(original).hexdigest()
                self.storage.store_content_hash(asset_id, digest)
                hashes[digest].append(asset_id)
            if len(assets) < self.page_size:
                break
            page += 1

        groups = [
            {"sha256": digest, "asset_ids": asset_ids, "size": len(asset_ids)}
            for digest, asset_ids in hashes.items()
            if len(asset_ids) > 1
        ]
        for group in groups:
            for asset_id in group["asset_ids"]:
                self.storage.store_evidence(
                    asset_id,
                    {
                        "kind": "exact_duplicate",
                        "sha256": group["sha256"],
                        "group_size": group["size"],
                        "asset_ids": group["asset_ids"],
                    },
                )

        return {
            "assets_seen": assets_seen,
            "unavailable_assets": unavailable_assets,
            "duplicate_groups": groups,
        }
