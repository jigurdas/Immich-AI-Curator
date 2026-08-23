from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class SignalStatus(StrEnum):
    """Transport and capability state of a read-only external signal."""

    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


class IntelligenceCapability(StrEnum):
    """Closed set of read operations implemented by a versioned intelligence adapter."""

    CONVERSATIONAL_QUERY = "conversational_query"
    PERSON_SEARCH = "person_search"
    PERSON_CONSTRAINED_SMART_SEARCH = "person_constrained_smart_search"
    ALBUM_LIST = "album_list"
    PEOPLE_LIST = "people_list"
    ASSET_CONTEXT = "asset_context"
    STACK_LIST = "stack_list"
    DUPLICATE_GROUP_LIST = "duplicate_group_list"


@dataclass(frozen=True, slots=True)
class IntelligenceCapabilities:
    """Declared typed read capabilities of one versioned provider boundary."""

    source: str
    source_version: str
    supported: frozenset[IntelligenceCapability]

    def supports(self, capability: IntelligenceCapability) -> bool:
        return capability in self.supported


@dataclass(frozen=True, slots=True)
class IntelligenceSignal[T]:
    """Typed, provenance-preserving result for one Immich read operation.

    `signal_present` distinguishes a successful empty/absent signal (`False`) from
    an unknown result caused by an unavailable capability or request failure (`None`).
    """

    status: SignalStatus
    source: str
    source_version: str
    fetched_at: datetime
    data: T | None
    signal_present: bool | None
    error_reason: str | None = None

    @classmethod
    def available(cls, data: T, *, signal_present: bool = True) -> IntelligenceSignal[T]:
        return cls(
            status=SignalStatus.AVAILABLE,
            source="immich",
            source_version="3.x",
            fetched_at=datetime.now().astimezone(),
            data=data,
            signal_present=signal_present,
        )

    @classmethod
    def unavailable(cls, reason: str) -> IntelligenceSignal[T]:
        return cls(
            status=SignalStatus.UNAVAILABLE,
            source="immich",
            source_version="3.x",
            fetched_at=datetime.now().astimezone(),
            data=None,
            signal_present=None,
            error_reason=reason,
        )

    @classmethod
    def failed(cls, reason: str) -> IntelligenceSignal[T]:
        return cls(
            status=SignalStatus.FAILED,
            source="immich",
            source_version="3.x",
            fetched_at=datetime.now().astimezone(),
            data=None,
            signal_present=None,
            error_reason=reason,
        )


@dataclass(frozen=True, slots=True)
class ImmichDuplicateGroup:
    duplicate_id: str
    asset_ids: tuple[str, ...]
    suggested_keep_asset_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ImmichAssetContext:
    asset_id: str
    date_time: str | None
    people_ids: tuple[str, ...]
    stack_id: str | None
    album_ids: tuple[str, ...]
    is_favorite: bool
    is_archived: bool
    rating: int | None
    media_type: str | None


@dataclass(frozen=True, slots=True)
class ImmichFaceContext:
    face_id: str
    person_id: str | None


@dataclass(frozen=True, slots=True)
class ImmichPersonContext:
    person_id: str
    display_name: str | None
    is_hidden: bool
    is_favorite: bool


@dataclass(frozen=True, slots=True)
class ImmichPersonMatch:
    person_id: str
    display_name: str


@dataclass(frozen=True, slots=True)
class ImmichPeoplePage:
    people: tuple[ImmichPersonContext, ...]
    has_next_page: bool


@dataclass(frozen=True, slots=True)
class ImmichAlbumContext:
    album_id: str
    asset_count: int | None
    is_shared: bool | None


@dataclass(frozen=True, slots=True)
class ImmichStackContext:
    stack_id: str
    primary_asset_id: str
    asset_count: int


@dataclass(frozen=True, slots=True)
class ImmichSmartSearchPage:
    query_type: str
    asset_ids: tuple[str, ...]
    next_page: int | None
    total: int | None = None


@dataclass(frozen=True, slots=True)
class ImmichPersonAssetSearchPage:
    person_id: str
    asset_ids: tuple[str, ...]
    next_page: int | None
    total: int | None = None


class IntelligenceProvider(ABC):
    """Read-only, media-free abstraction over versioned Immich intelligence APIs."""

    @abstractmethod
    async def get_capabilities(self) -> IntelligenceCapabilities:
        """Return only operations that this provider boundary intentionally implements."""
        raise NotImplementedError

    @abstractmethod
    async def get_duplicate_groups(self) -> IntelligenceSignal[tuple[ImmichDuplicateGroup, ...]]:
        raise NotImplementedError

    @abstractmethod
    async def get_asset_context(self, asset_id: str) -> IntelligenceSignal[ImmichAssetContext]:
        raise NotImplementedError

    @abstractmethod
    async def get_asset_faces(self, asset_id: str) -> IntelligenceSignal[tuple[ImmichFaceContext, ...]]:
        raise NotImplementedError

    @abstractmethod
    async def list_people(self, page: int = 1, size: int = 100) -> IntelligenceSignal[ImmichPeoplePage]:
        raise NotImplementedError

    @abstractmethod
    async def search_people(self, name: str) -> IntelligenceSignal[tuple[ImmichPersonMatch, ...]]:
        raise NotImplementedError

    @abstractmethod
    async def search_assets_by_person(
        self, person_id: str, page: int = 1, size: int = 50
    ) -> IntelligenceSignal[ImmichPersonAssetSearchPage]:
        raise NotImplementedError

    @abstractmethod
    async def list_albums(self) -> IntelligenceSignal[tuple[ImmichAlbumContext, ...]]:
        raise NotImplementedError

    @abstractmethod
    async def list_stacks(self) -> IntelligenceSignal[tuple[ImmichStackContext, ...]]:
        raise NotImplementedError

    @abstractmethod
    async def search_text(self, query: str, page: int = 1, size: int = 50) -> IntelligenceSignal[ImmichSmartSearchPage]:
        raise NotImplementedError

    @abstractmethod
    async def search_text_for_person(
        self, query: str, person_id: str, page: int = 1, size: int = 50
    ) -> IntelligenceSignal[ImmichSmartSearchPage]:
        """Perform one server-side Smart Search constrained by one resolved person."""
        raise NotImplementedError

    @abstractmethod
    async def search_by_asset(self, asset_id: str, page: int = 1, size: int = 50) -> IntelligenceSignal[ImmichSmartSearchPage]:
        raise NotImplementedError
