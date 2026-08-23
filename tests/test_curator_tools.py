from __future__ import annotations

import inspect
from dataclasses import dataclass, field

import pytest

from immich_ai_curator.services.curator_tools import (
    AddAssetsToAlbumActionParameters,
    AlbumSuggestionInput,
    AssetContextInput,
    ComposedSmartSearchInput,
    ConversationalSearchInput,
    CuratorToolService,
    DisabledMutationExecutor,
    ListAlbumsInput,
    ListPeopleInput,
    MutationActionOutcome,
    MutationActionStatus,
    PersonSearchInput,
    SuggestionEvidence,
    ToolCategory,
    ToolResultStatus,
)
from immich_ai_curator.services.intelligence import (
    ImmichAlbumContext,
    ImmichAssetContext,
    ImmichPeoplePage,
    ImmichPersonAssetSearchPage,
    ImmichPersonContext,
    ImmichPersonMatch,
    ImmichSmartSearchPage,
    IntelligenceCapabilities,
    IntelligenceCapability,
    IntelligenceSignal,
)


@dataclass
class RecordingProvider:
    capabilities: frozenset[IntelligenceCapability] = field(
        default_factory=lambda: frozenset(
            {
                IntelligenceCapability.CONVERSATIONAL_QUERY,
                IntelligenceCapability.PERSON_SEARCH,
                IntelligenceCapability.PERSON_CONSTRAINED_SMART_SEARCH,
                IntelligenceCapability.ALBUM_LIST,
                IntelligenceCapability.PEOPLE_LIST,
                IntelligenceCapability.ASSET_CONTEXT,
            }
        )
    )
    calls: list[tuple[str, object]] = field(default_factory=list)

    async def get_capabilities(self) -> IntelligenceCapabilities:
        self.calls.append(("get_capabilities", None))
        return IntelligenceCapabilities("immich", "3.x", self.capabilities)

    async def search_people(self, name: str):
        self.calls.append(("search_people", name))
        return IntelligenceSignal.available((ImmichPersonMatch("person-1", "Andrii"),))

    async def search_text_for_person(self, query: str, person_id: str, page: int = 1, size: int = 50):
        self.calls.append(("search_text_for_person", (query, person_id, page, size)))
        return IntelligenceSignal.available(
            ImmichSmartSearchPage("text_person", ("asset-1",), None, 1), signal_present=True
        )

    async def search_assets_by_person(self, person_id: str, page: int = 1, size: int = 50):
        self.calls.append(("search_assets_by_person", (person_id, page, size)))
        return IntelligenceSignal.available(ImmichPersonAssetSearchPage(person_id, (), None, 0), signal_present=False)

    async def search_text(self, query: str, page: int = 1, size: int = 50):
        self.calls.append(("search_text", (query, page, size)))
        return IntelligenceSignal.available(ImmichSmartSearchPage("text", (), None, 0), signal_present=False)

    async def list_albums(self):
        self.calls.append(("list_albums", None))
        return IntelligenceSignal.available((ImmichAlbumContext("album-1", 1, False),))

    async def list_people(self, page: int = 1, size: int = 100):
        self.calls.append(("list_people", (page, size)))
        return IntelligenceSignal.available(
            ImmichPeoplePage((ImmichPersonContext("person-1", "Andrii", False, False),), False)
        )

    async def get_asset_context(self, asset_id: str):
        self.calls.append(("get_asset_context", asset_id))
        return IntelligenceSignal.available(
            ImmichAssetContext(asset_id, "2024-01-01T00:00:00Z", (), None, (), False, False, None, "image")
        )


@dataclass
class RecordingMutationExecutor:
    calls: list[tuple[str, bool]] = field(default_factory=list)

    async def execute(self, proposal, *, confirmed: bool) -> MutationActionOutcome:
        self.calls.append((proposal.action_id, confirmed))
        return MutationActionOutcome(proposal.action_id, MutationActionStatus.NOT_IMPLEMENTED, False, "test_executor")


def suggestion_input() -> AlbumSuggestionInput:
    evidence = SuggestionEvidence(
        kind="immich_smart_search",
        source="immich",
        source_version="3.x",
        reference="bounded-query",
        summary="Curator received a bounded server-ranked result set.",
    )
    return AlbumSuggestionInput(
        title="Kyiv 2023",
        asset_ids=("asset-2", "asset-1", "asset-2"),
        evidence=(evidence,),
        explanation="This is a non-authoritative proposal based on supplied evidence.",
        uncertainty="The grouping has not been independently inferred by Curator.",
    )


@pytest.mark.asyncio
async def test_registry_is_closed_typed_and_exposes_only_declared_read_and_suggest_tools() -> None:
    provider = RecordingProvider()
    definitions = await CuratorToolService(provider).list_tools()

    names = {definition.name for definition in definitions}
    assert names == {
        "conversational_search",
        "search_person",
        "search_smart_for_person",
        "list_albums",
        "list_people",
        "get_asset_context",
        "suggest_album",
    }
    assert all(definition.category in {ToolCategory.READ, ToolCategory.SUGGEST} for definition in definitions)
    assert all(definition.category is not ToolCategory.MUTATE for definition in definitions)
    assert all(definition.input_type is not dict and definition.output_type is not dict for definition in definitions)
    assert all(definition.version == "v1" for definition in definitions)
    assert "arbitrary_http" not in names
    assert "create_album" not in names


@pytest.mark.asyncio
async def test_unsupported_adapter_capabilities_are_not_exposed_or_called() -> None:
    provider = RecordingProvider(capabilities=frozenset({IntelligenceCapability.PERSON_SEARCH}))
    tools = CuratorToolService(provider)

    definitions = await tools.list_tools()
    unavailable = await tools.list_albums(ListAlbumsInput())

    assert {definition.name for definition in definitions} == {"search_person", "suggest_album"}
    assert unavailable.status is ToolResultStatus.UNAVAILABLE
    assert unavailable.error_reason == "unsupported_capability:list_albums"
    assert not any(name == "list_albums" for name, _ in provider.calls)


@pytest.mark.asyncio
async def test_read_tools_delegate_only_to_existing_typed_provider_and_preserve_provenance() -> None:
    provider = RecordingProvider()
    tools = CuratorToolService(provider)

    person = await tools.search_person(PersonSearchInput("Andrii"))
    smart = await tools.search_smart_for_person(ComposedSmartSearchInput("red Subaru", "person-1"))
    albums = await tools.list_albums(ListAlbumsInput())
    people = await tools.list_people(ListPeopleInput(page=1, size=10))
    context = await tools.get_asset_context(AssetContextInput("asset-1"))

    assert person.status is ToolResultStatus.AVAILABLE
    assert person.data.matches[0].display_name == "Andrii"
    assert smart.data.page.query_type == "text_person"
    assert albums.data.albums[0].asset_count == 1
    assert people.data.page.people[0].person_id == "person-1"
    assert context.data.context.asset_id == "asset-1"
    assert all(result.evidence[0].source == "immich" for result in (person, smart, albums, people, context))
    assert ("search_people", "Andrii") in provider.calls
    assert ("search_text_for_person", ("red Subaru", "person-1", 1, 10)) in provider.calls
    assert ("list_albums", None) in provider.calls
    assert ("list_people", (1, 10)) in provider.calls
    assert ("get_asset_context", "asset-1") in provider.calls
    source = inspect.getsource(CuratorToolService)
    assert "httpx." not in source
    assert "requests." not in source
    assert "urllib" not in source


@pytest.mark.asyncio
async def test_conversational_search_reuses_pr6_composed_query_service_without_independent_retrieval() -> None:
    provider = RecordingProvider()
    result = await CuratorToolService(provider).conversational_search(
        ConversationalSearchInput("find Andrii near red Subaru", limit=3)
    )

    assert result.status is ToolResultStatus.AVAILABLE
    assert result.data.execution.combination == "server_side_person_constrained"
    assert [item.asset_id for item in result.data.execution.results] == ["asset-1"]
    assert ("search_people", "Andrii") in provider.calls
    assert ("search_text_for_person", ("red Subaru", "person-1", 1, 10)) in provider.calls
    assert not any(name in {"search_assets_by_person", "search_text"} for name, _ in provider.calls)


def test_typed_inputs_reject_blank_or_unbounded_values() -> None:
    with pytest.raises(ValueError, match="query is required"):
        ConversationalSearchInput(" ")
    with pytest.raises(ValueError, match="limit must be between 1 and 100"):
        ConversationalSearchInput("search red car", limit=101)
    with pytest.raises(ValueError, match="person_id is required"):
        ComposedSmartSearchInput("red car", "")
    with pytest.raises(ValueError, match="page must be positive"):
        ListPeopleInput(page=0)
    with pytest.raises(ValueError, match="at least one non-empty asset_id is required"):
        AlbumSuggestionInput("Album", (), (), "reason", "uncertain")


def test_suggestion_is_non_mutating_recommendation_with_evidence_and_confirmation_requirement() -> None:
    provider = RecordingProvider()
    tools = CuratorToolService(provider)

    suggestion_result = tools.suggest_album(suggestion_input())
    proposal = tools.propose_create_album(suggestion_result.data)

    assert suggestion_result.status is ToolResultStatus.AVAILABLE
    assert suggestion_result.data.suggestion_type == "album_suggestion"
    assert suggestion_result.data.candidate_asset_ids == ("asset-1", "asset-2")
    assert suggestion_result.data.confirmation_required is True
    assert proposal.action_type.value == "create_album"
    assert proposal.affected_count == 2
    assert proposal.confirmation_required is True
    assert proposal.status is MutationActionStatus.PROPOSED
    assert provider.calls == []


@pytest.mark.asyncio
async def test_unconfirmed_mutation_never_reaches_executor_and_confirmed_action_remains_disabled() -> None:
    recording_executor = RecordingMutationExecutor()
    tools = CuratorToolService(RecordingProvider(), mutation_executor=recording_executor)
    proposal = tools.propose_create_album(tools.suggest_album(suggestion_input()).data)

    unconfirmed = await tools.execute_mutation(proposal, confirmed=False)
    confirmed = await tools.execute_mutation(proposal, confirmed=True)

    assert unconfirmed.status is MutationActionStatus.CONFIRMATION_REQUIRED
    assert unconfirmed.executed is False
    assert recording_executor.calls == [(proposal.action_id, True)]
    assert confirmed.status is MutationActionStatus.NOT_IMPLEMENTED
    assert confirmed.executed is False


@pytest.mark.asyncio
async def test_default_mutation_executor_is_disabled_even_after_confirmation() -> None:
    tools = CuratorToolService(RecordingProvider(), mutation_executor=DisabledMutationExecutor())
    proposal = tools.propose_create_album(tools.suggest_album(suggestion_input()).data)

    outcome = await tools.execute_mutation(proposal, confirmed=True)

    assert outcome.status is MutationActionStatus.NOT_IMPLEMENTED
    assert outcome.executed is False
    assert outcome.error_reason == "mutation_executor_disabled"


def test_mutation_parameter_types_reject_invalid_proposals_before_any_executor_exists() -> None:
    with pytest.raises(ValueError, match="album_id is required"):
        AddAssetsToAlbumActionParameters("", ("asset-1",))
