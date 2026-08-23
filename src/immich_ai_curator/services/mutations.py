from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class MutationCapability(StrEnum):
    ALBUM_CREATE = "album.create"


@dataclass(frozen=True, slots=True)
class MutationCapabilities:
    source: str
    source_version: str
    supported: frozenset[MutationCapability]

    def supports(self, capability: MutationCapability) -> bool:
        return capability in self.supported


@dataclass(frozen=True, slots=True)
class CreateAlbumInput:
    album_name: str
    asset_ids: tuple[str, ...]
    description: str | None = None

    def __post_init__(self) -> None:
        if not self.album_name or not self.album_name.strip():
            raise ValueError("album_name is required")
        if not self.asset_ids or any(not asset_id for asset_id in self.asset_ids):
            raise ValueError("at least one non-empty asset_id is required")
        if self.description is not None and not self.description.strip():
            raise ValueError("description must be non-empty when provided")


@dataclass(frozen=True, slots=True)
class AlbumMutationResult:
    album_id: str
    album_name: str
    asset_count: int
    created_at: str | None


@dataclass(frozen=True, slots=True)
class MutationAdapterResult:
    succeeded: bool
    data: AlbumMutationResult | None
    error_reason: str | None = None


class AlbumMutationProvider:
    async def get_mutation_capabilities(self) -> MutationCapabilities:
        raise NotImplementedError

    async def create_album(self, request: CreateAlbumInput) -> MutationAdapterResult:
        raise NotImplementedError
