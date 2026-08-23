from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import uuid4

from immich_ai_curator.services.intelligence import (
    ImmichAlbumContext,
    ImmichAssetContext,
    ImmichPeoplePage,
    ImmichPersonMatch,
    ImmichSmartSearchPage,
    IntelligenceCapabilities,
    IntelligenceCapability,
    IntelligenceProvider,
    IntelligenceSignal,
    SignalStatus,
)
from immich_ai_curator.services.photo_query import PhotoQueryExecution, PhotoQueryService


class ToolCategory(StrEnum):
    READ = "read"
    SUGGEST = "suggest"
    MUTATE = "mutate"


class ToolResultStatus(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"
    REJECTED = "rejected"
    NOT_IMPLEMENTED = "not_implemented"


class MutationActionType(StrEnum):
    CREATE_ALBUM = "create_album"
    ADD_ASSETS_TO_ALBUM = "add_assets_to_album"
    RENAME_ALBUM = "rename_album"


class MutationActionStatus(StrEnum):
    PROPOSED = "proposed"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    CONFIRMED = "confirmed"
    EXECUTING = "executing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CONFIRMATION_REQUIRED = "confirmation_required"
    NOT_IMPLEMENTED = "not_implemented"


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """Closed, versioned contract for one future reasoning operation."""

    name: str
    category: ToolCategory
    description: str
    input_type: type
    output_type: type
    required_capabilities: frozenset[IntelligenceCapability]
    requires_confirmation: bool
    source: str
    version: str


@dataclass(frozen=True, slots=True)
class ToolProvenance:
    source: str
    source_version: str
    fetched_at: datetime


@dataclass(frozen=True, slots=True)
class ToolEvidence:
    """Structured support that remains distinct from inference and suggestion."""

    signal: str
    status: SignalStatus
    source: str
    source_version: str
    fetched_at: datetime
    signal_present: bool | None
    error_reason: str | None = None


@dataclass(frozen=True, slots=True)
class ToolResult[T]:
    status: ToolResultStatus
    data: T | None
    evidence: tuple[ToolEvidence, ...]
    provenance: ToolProvenance
    error_reason: str | None = None


@dataclass(frozen=True, slots=True)
class ConversationalSearchInput:
    query: str
    limit: int = 50

    def __post_init__(self) -> None:
        if not self.query or not self.query.strip():
            raise ValueError("query is required")
        if not 1 <= self.limit <= 100:
            raise ValueError("limit must be between 1 and 100")


@dataclass(frozen=True, slots=True)
class PersonSearchInput:
    name: str

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("name is required")


@dataclass(frozen=True, slots=True)
class ComposedSmartSearchInput:
    query: str
    person_id: str
    page: int = 1
    size: int = 10

    def __post_init__(self) -> None:
        if not self.query or not self.query.strip():
            raise ValueError("query is required")
        if not self.person_id:
            raise ValueError("person_id is required")
        if self.page < 1:
            raise ValueError("page must be positive")
        if not 1 <= self.size <= 100:
            raise ValueError("size must be between 1 and 100")


@dataclass(frozen=True, slots=True)
class ListPeopleInput:
    page: int = 1
    size: int = 100

    def __post_init__(self) -> None:
        if self.page < 1:
            raise ValueError("page must be positive")
        if not 1 <= self.size <= 100:
            raise ValueError("size must be between 1 and 100")


@dataclass(frozen=True, slots=True)
class ListAlbumsInput:
    pass


@dataclass(frozen=True, slots=True)
class AssetContextInput:
    asset_id: str

    def __post_init__(self) -> None:
        if not self.asset_id:
            raise ValueError("asset_id is required")


@dataclass(frozen=True, slots=True)
class ConversationalSearchOutput:
    execution: PhotoQueryExecution


@dataclass(frozen=True, slots=True)
class PersonSearchOutput:
    matches: tuple[ImmichPersonMatch, ...]


@dataclass(frozen=True, slots=True)
class ComposedSmartSearchOutput:
    page: ImmichSmartSearchPage


@dataclass(frozen=True, slots=True)
class AlbumListOutput:
    albums: tuple[ImmichAlbumContext, ...]


@dataclass(frozen=True, slots=True)
class PeopleListOutput:
    page: ImmichPeoplePage


@dataclass(frozen=True, slots=True)
class AssetContextOutput:
    context: ImmichAssetContext


@dataclass(frozen=True, slots=True)
class SuggestionEvidence:
    """Input evidence for a non-authoritative recommendation from a future reasoning layer."""

    kind: str
    source: str
    source_version: str
    reference: str
    summary: str

    def __post_init__(self) -> None:
        if not all((self.kind, self.source, self.source_version, self.reference, self.summary)):
            raise ValueError("suggestion evidence fields are required")


@dataclass(frozen=True, slots=True)
class AlbumSuggestionInput:
    title: str
    asset_ids: tuple[str, ...]
    evidence: tuple[SuggestionEvidence, ...]
    explanation: str
    uncertainty: str

    def __post_init__(self) -> None:
        if not self.title or not self.title.strip():
            raise ValueError("title is required")
        if not self.asset_ids or any(not asset_id for asset_id in self.asset_ids):
            raise ValueError("at least one non-empty asset_id is required")
        if not self.evidence:
            raise ValueError("suggestion evidence is required")
        if not self.explanation or not self.explanation.strip():
            raise ValueError("explanation is required")
        if not self.uncertainty or not self.uncertainty.strip():
            raise ValueError("uncertainty is required")


@dataclass(frozen=True, slots=True)
class AlbumSuggestion:
    suggestion_id: str
    suggestion_type: str
    title: str
    candidate_asset_ids: tuple[str, ...]
    evidence: tuple[SuggestionEvidence, ...]
    explanation: str
    uncertainty: str
    proposed_action: MutationActionType
    confirmation_required: bool


@dataclass(frozen=True, slots=True)
class CreateAlbumActionParameters:
    album_name: str
    asset_ids: tuple[str, ...]
    description: str | None = None

    def __post_init__(self) -> None:
        if not self.album_name or not self.album_name.strip():
            raise ValueError("album_name is required")
        if not self.asset_ids or any(not asset_id for asset_id in self.asset_ids):
            raise ValueError("at least one non-empty asset_id is required")


@dataclass(frozen=True, slots=True)
class AddAssetsToAlbumActionParameters:
    album_id: str
    asset_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.album_id:
            raise ValueError("album_id is required")
        if not self.asset_ids or any(not asset_id for asset_id in self.asset_ids):
            raise ValueError("at least one non-empty asset_id is required")


@dataclass(frozen=True, slots=True)
class RenameAlbumActionParameters:
    album_id: str
    album_name: str

    def __post_init__(self) -> None:
        if not self.album_id:
            raise ValueError("album_id is required")
        if not self.album_name or not self.album_name.strip():
            raise ValueError("album_name is required")


ActionParameters = CreateAlbumActionParameters | AddAssetsToAlbumActionParameters | RenameAlbumActionParameters


@dataclass(frozen=True, slots=True)
class MutationActionProposal:
    action_id: str
    action_type: MutationActionType
    parameters: ActionParameters
    affected_count: int
    evidence: tuple[SuggestionEvidence, ...]
    explanation: str
    confirmation_required: bool
    status: MutationActionStatus

    def __post_init__(self) -> None:
        if not self.action_id:
            raise ValueError("action_id is required")
        if self.affected_count < 0:
            raise ValueError("affected_count must be non-negative")
        if not self.evidence:
            raise ValueError("action evidence is required")
        if not self.explanation or not self.explanation.strip():
            raise ValueError("explanation is required")
        if not self.confirmation_required:
            raise ValueError("all mutation proposals must require confirmation")


@dataclass(frozen=True, slots=True)
class MutationActionOutcome:
    action_id: str
    status: MutationActionStatus
    executed: bool
    error_reason: str | None


class DisabledMutationExecutor:
    """Deliberately non-networked executor until a separately audited mutation adapter exists."""

    async def execute(self, proposal: MutationActionProposal, *, confirmed: bool) -> MutationActionOutcome:
        if not confirmed:
            return MutationActionOutcome(
                action_id=proposal.action_id,
                status=MutationActionStatus.CONFIRMATION_REQUIRED,
                executed=False,
                error_reason="explicit_confirmation_required",
            )
        return MutationActionOutcome(
            action_id=proposal.action_id,
            status=MutationActionStatus.NOT_IMPLEMENTED,
            executed=False,
            error_reason="mutation_executor_disabled",
        )


class CuratorToolService:
    """Closed tool registry over typed Curator services; it never accepts arbitrary HTTP operations."""

    _VERSION = "v1"

    def __init__(
        self,
        provider: IntelligenceProvider,
        *,
        query_service: PhotoQueryService | None = None,
        mutation_executor: DisabledMutationExecutor | None = None,
    ) -> None:
        self.provider = provider
        self.query_service = query_service or PhotoQueryService(provider)
        self.mutation_executor = mutation_executor or DisabledMutationExecutor()

    async def list_tools(self) -> tuple[ToolDefinition, ...]:
        capabilities = await self.provider.get_capabilities()
        return tuple(definition for definition in self._definitions() if self._is_exposed(definition, capabilities))

    async def conversational_search(self, request: ConversationalSearchInput) -> ToolResult[ConversationalSearchOutput]:
        capability = IntelligenceCapability.CONVERSATIONAL_QUERY
        unavailable = await self._unavailable_if_missing("conversational_search", capability)
        if unavailable is not None:
            return unavailable
        execution = await self.query_service.execute(request.query, limit=request.limit)
        evidence = tuple(
            ToolEvidence(
                signal=signal.signal,
                status=signal.status,
                source=signal.source,
                source_version=signal.source_version,
                fetched_at=datetime.now().astimezone(),
                signal_present=signal.status is SignalStatus.AVAILABLE,
                error_reason=signal.error_reason or signal.stop_reason,
            )
            for signal in execution.signals
        )
        status = (
            ToolResultStatus.FAILED
            if execution.status.value == "failed"
            else ToolResultStatus.UNAVAILABLE
            if execution.status.value == "unavailable"
            else ToolResultStatus.AVAILABLE
        )
        return ToolResult(
            status=status,
            data=ConversationalSearchOutput(execution=execution) if status is ToolResultStatus.AVAILABLE else None,
            evidence=evidence,
            provenance=ToolProvenance("curator", self._VERSION, datetime.now().astimezone()),
            error_reason=execution.reason if status is not ToolResultStatus.AVAILABLE else None,
        )

    async def search_person(self, request: PersonSearchInput) -> ToolResult[PersonSearchOutput]:
        unavailable = await self._unavailable_if_missing("search_person", IntelligenceCapability.PERSON_SEARCH)
        if unavailable is not None:
            return unavailable
        signal = await self.provider.search_people(request.name.strip())
        return self._from_signal(signal, lambda data: PersonSearchOutput(matches=data))

    async def search_smart_for_person(
        self, request: ComposedSmartSearchInput
    ) -> ToolResult[ComposedSmartSearchOutput]:
        unavailable = await self._unavailable_if_missing(
            "search_smart_for_person", IntelligenceCapability.PERSON_CONSTRAINED_SMART_SEARCH
        )
        if unavailable is not None:
            return unavailable
        signal = await self.provider.search_text_for_person(
            request.query.strip(), request.person_id, page=request.page, size=request.size
        )
        return self._from_signal(signal, lambda data: ComposedSmartSearchOutput(page=data))

    async def list_albums(self, request: ListAlbumsInput) -> ToolResult[AlbumListOutput]:
        del request
        unavailable = await self._unavailable_if_missing("list_albums", IntelligenceCapability.ALBUM_LIST)
        if unavailable is not None:
            return unavailable
        signal = await self.provider.list_albums()
        return self._from_signal(signal, lambda data: AlbumListOutput(albums=data))

    async def list_people(self, request: ListPeopleInput) -> ToolResult[PeopleListOutput]:
        unavailable = await self._unavailable_if_missing("list_people", IntelligenceCapability.PEOPLE_LIST)
        if unavailable is not None:
            return unavailable
        signal = await self.provider.list_people(page=request.page, size=request.size)
        return self._from_signal(signal, lambda data: PeopleListOutput(page=data))

    async def get_asset_context(self, request: AssetContextInput) -> ToolResult[AssetContextOutput]:
        unavailable = await self._unavailable_if_missing("get_asset_context", IntelligenceCapability.ASSET_CONTEXT)
        if unavailable is not None:
            return unavailable
        signal = await self.provider.get_asset_context(request.asset_id)
        return self._from_signal(signal, lambda data: AssetContextOutput(context=data))

    def suggest_album(self, request: AlbumSuggestionInput) -> ToolResult[AlbumSuggestion]:
        suggestion = AlbumSuggestion(
            suggestion_id=str(uuid4()),
            suggestion_type="album_suggestion",
            title=request.title.strip(),
            candidate_asset_ids=tuple(sorted(set(request.asset_ids))),
            evidence=request.evidence,
            explanation=request.explanation.strip(),
            uncertainty=request.uncertainty.strip(),
            proposed_action=MutationActionType.CREATE_ALBUM,
            confirmation_required=True,
        )
        return ToolResult(
            status=ToolResultStatus.AVAILABLE,
            data=suggestion,
            evidence=(),
            provenance=ToolProvenance("curator", self._VERSION, datetime.now().astimezone()),
        )

    def propose_create_album(self, suggestion: AlbumSuggestion) -> MutationActionProposal:
        return MutationActionProposal(
            action_id=str(uuid4()),
            action_type=MutationActionType.CREATE_ALBUM,
            parameters=CreateAlbumActionParameters(suggestion.title, suggestion.candidate_asset_ids),
            affected_count=len(suggestion.candidate_asset_ids),
            evidence=suggestion.evidence,
            explanation=suggestion.explanation,
            confirmation_required=True,
            status=MutationActionStatus.PROPOSED,
        )

    async def execute_mutation(
        self, proposal: MutationActionProposal, *, confirmed: bool
    ) -> MutationActionOutcome:
        if not confirmed:
            return MutationActionOutcome(
                action_id=proposal.action_id,
                status=MutationActionStatus.CONFIRMATION_REQUIRED,
                executed=False,
                error_reason="explicit_confirmation_required",
            )
        return await self.mutation_executor.execute(proposal, confirmed=True)

    def _definitions(self) -> tuple[ToolDefinition, ...]:
        read = ToolCategory.READ
        return (
            ToolDefinition(
                "conversational_search",
                read,
                "Execute the existing bounded deterministic conversational photo query service.",
                ConversationalSearchInput,
                ConversationalSearchOutput,
                frozenset({IntelligenceCapability.CONVERSATIONAL_QUERY}),
                False,
                "curator",
                self._VERSION,
            ),
            ToolDefinition(
                "search_person",
                read,
                "Resolve a person through the typed Immich people-search signal.",
                PersonSearchInput,
                PersonSearchOutput,
                frozenset({IntelligenceCapability.PERSON_SEARCH}),
                False,
                "immich",
                self._VERSION,
            ),
            ToolDefinition(
                "search_smart_for_person",
                read,
                "Run one bounded Immich Smart Search constrained by one resolved person ID.",
                ComposedSmartSearchInput,
                ComposedSmartSearchOutput,
                frozenset({IntelligenceCapability.PERSON_CONSTRAINED_SMART_SEARCH}),
                False,
                "immich",
                self._VERSION,
            ),
            ToolDefinition(
                "list_albums",
                read,
                "List minimal typed album context through the versioned adapter.",
                ListAlbumsInput,
                AlbumListOutput,
                frozenset({IntelligenceCapability.ALBUM_LIST}),
                False,
                "immich",
                self._VERSION,
            ),
            ToolDefinition(
                "list_people",
                read,
                "List minimal typed people context through the versioned adapter.",
                ListPeopleInput,
                PeopleListOutput,
                frozenset({IntelligenceCapability.PEOPLE_LIST}),
                False,
                "immich",
                self._VERSION,
            ),
            ToolDefinition(
                "get_asset_context",
                read,
                "Read minimal typed asset context without original or thumbnail media.",
                AssetContextInput,
                AssetContextOutput,
                frozenset({IntelligenceCapability.ASSET_CONTEXT}),
                False,
                "immich",
                self._VERSION,
            ),
            ToolDefinition(
                "suggest_album",
                ToolCategory.SUGGEST,
                "Create a typed non-mutating album suggestion from caller-supplied evidence.",
                AlbumSuggestionInput,
                AlbumSuggestion,
                frozenset(),
                False,
                "curator",
                self._VERSION,
            ),
        )

    @staticmethod
    def _is_exposed(definition: ToolDefinition, capabilities: IntelligenceCapabilities) -> bool:
        return definition.required_capabilities.issubset(capabilities.supported)

    async def _unavailable_if_missing(
        self, tool_name: str, capability: IntelligenceCapability
    ) -> ToolResult[object] | None:
        capabilities = await self.provider.get_capabilities()
        if capabilities.supports(capability):
            return None
        return ToolResult(
            status=ToolResultStatus.UNAVAILABLE,
            data=None,
            evidence=(),
            provenance=ToolProvenance(capabilities.source, capabilities.source_version, datetime.now().astimezone()),
            error_reason=f"unsupported_capability:{tool_name}",
        )

    @staticmethod
    def _from_signal[T, U](signal: IntelligenceSignal[T], output) -> ToolResult[U]:
        evidence = (
            ToolEvidence(
                signal="immich_signal",
                status=signal.status,
                source=signal.source,
                source_version=signal.source_version,
                fetched_at=signal.fetched_at,
                signal_present=signal.signal_present,
                error_reason=signal.error_reason,
            ),
        )
        status = (
            ToolResultStatus.AVAILABLE
            if signal.status is SignalStatus.AVAILABLE
            else ToolResultStatus.UNAVAILABLE
            if signal.status is SignalStatus.UNAVAILABLE
            else ToolResultStatus.FAILED
        )
        return ToolResult(
            status=status,
            data=output(signal.data) if status is ToolResultStatus.AVAILABLE and signal.data is not None else None,
            evidence=evidence,
            provenance=ToolProvenance(signal.source, signal.source_version, signal.fetched_at),
            error_reason=signal.error_reason,
        )
