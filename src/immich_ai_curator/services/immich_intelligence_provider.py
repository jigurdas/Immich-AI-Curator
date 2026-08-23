from __future__ import annotations

from immich_ai_curator.adapters.immich.intelligence_v3 import ImmichV3IntelligenceAdapter
from immich_ai_curator.services.intelligence import (
    ImmichAlbumContext,
    ImmichAssetContext,
    ImmichDuplicateGroup,
    ImmichFaceContext,
    ImmichPeoplePage,
    ImmichPersonAssetSearchPage,
    ImmichPersonMatch,
    ImmichSmartSearchPage,
    ImmichStackContext,
    IntelligenceCapabilities,
    IntelligenceProvider,
    IntelligenceSignal,
)


class ImmichIntelligenceProvider(IntelligenceProvider):
    """Curator-facing provider that isolates the concrete Immich v3 adapter."""

    def __init__(self, settings, adapter: IntelligenceProvider | None = None) -> None:
        self.settings = settings
        if adapter is None:
            immich = settings.immich
            adapter = ImmichV3IntelligenceAdapter(
                immich.api_base_url,
                immich.api_key,
                timeout_seconds=getattr(immich, "intelligence_timeout_seconds", 15.0),
                max_response_bytes=getattr(immich, "intelligence_max_response_bytes", 1_000_000),
            )
        self.adapter = adapter

    async def get_capabilities(self) -> IntelligenceCapabilities:
        return await self.adapter.get_capabilities()

    async def get_duplicate_groups(self) -> IntelligenceSignal[tuple[ImmichDuplicateGroup, ...]]:
        return await self.adapter.get_duplicate_groups()

    async def get_asset_context(self, asset_id: str) -> IntelligenceSignal[ImmichAssetContext]:
        return await self.adapter.get_asset_context(asset_id)

    async def get_asset_faces(self, asset_id: str) -> IntelligenceSignal[tuple[ImmichFaceContext, ...]]:
        return await self.adapter.get_asset_faces(asset_id)

    async def list_people(self, page: int = 1, size: int = 100) -> IntelligenceSignal[ImmichPeoplePage]:
        return await self.adapter.list_people(page=page, size=size)

    async def search_people(self, name: str) -> IntelligenceSignal[tuple[ImmichPersonMatch, ...]]:
        return await self.adapter.search_people(name=name)

    async def search_assets_by_person(
        self, person_id: str, page: int = 1, size: int = 50
    ) -> IntelligenceSignal[ImmichPersonAssetSearchPage]:
        return await self.adapter.search_assets_by_person(person_id=person_id, page=page, size=size)

    async def list_albums(self) -> IntelligenceSignal[tuple[ImmichAlbumContext, ...]]:
        return await self.adapter.list_albums()

    async def list_stacks(self) -> IntelligenceSignal[tuple[ImmichStackContext, ...]]:
        return await self.adapter.list_stacks()

    async def search_text(self, query: str, page: int = 1, size: int = 50) -> IntelligenceSignal[ImmichSmartSearchPage]:
        return await self.adapter.search_text(query=query, page=page, size=size)

    async def search_text_for_person(
        self, query: str, person_id: str, page: int = 1, size: int = 50
    ) -> IntelligenceSignal[ImmichSmartSearchPage]:
        return await self.adapter.search_text_for_person(query=query, person_id=person_id, page=page, size=size)

    async def search_by_asset(self, asset_id: str, page: int = 1, size: int = 50) -> IntelligenceSignal[ImmichSmartSearchPage]:
        return await self.adapter.search_by_asset(asset_id=asset_id, page=page, size=size)
