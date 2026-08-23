from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from immich_ai_curator.services.conversation import (
    BoundedConversationService,
    ConversationBudget,
    ConversationStatus,
    LLMAlbumSuggestion,
    LLMClaim,
    LLMDecision,
    LLMFinalAnswer,
    LLMToolCall,
)
from immich_ai_curator.services.curator_tools import CuratorToolService
from immich_ai_curator.services.durable_actions import DurableActionService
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
from immich_ai_curator.services.mutations import (
    AlbumMutationResult,
    MutationAdapterResult,
    MutationCapabilities,
    MutationCapability,
)
from immich_ai_curator.services.storage import InMemoryStorageProvider


@dataclass
class ConversationProvider:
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
    smart_next_page: int | None = None
    smart_failure: str | None = None
    calls: list[tuple[str, object]] = field(default_factory=list)

    async def get_capabilities(self) -> IntelligenceCapabilities:
        self.calls.append(("get_capabilities", None))
        return IntelligenceCapabilities("immich", "3.x", self.capabilities)

    async def search_people(self, name: str):
        self.calls.append(("search_people", name))
        return IntelligenceSignal.available((ImmichPersonMatch("person-1", "Andrii"),))

    async def search_text_for_person(self, query: str, person_id: str, page: int = 1, size: int = 50):
        self.calls.append(("search_text_for_person", (query, person_id, page, size)))
        if self.smart_failure:
            return IntelligenceSignal.failed(self.smart_failure)
        return IntelligenceSignal.available(
            ImmichSmartSearchPage("text_person", ("asset-2", "asset-1", "asset-2"), self.smart_next_page, 3)
        )

    async def search_assets_by_person(self, person_id: str, page: int = 1, size: int = 50):
        return IntelligenceSignal.available(ImmichPersonAssetSearchPage(person_id, (), None, 0), signal_present=False)

    async def search_text(self, query: str, page: int = 1, size: int = 50):
        return IntelligenceSignal.available(ImmichSmartSearchPage("text", (), None, 0), signal_present=False)

    async def list_albums(self):
        self.calls.append(("list_albums", None))
        return IntelligenceSignal.available((ImmichAlbumContext("album-1", 3, False),))

    async def list_people(self, page: int = 1, size: int = 100):
        self.calls.append(("list_people", (page, size)))
        return IntelligenceSignal.available(
            ImmichPeoplePage((ImmichPersonContext("person-1", "Andrii", False, False),), False)
        )

    async def get_asset_context(self, asset_id: str):
        self.calls.append(("get_asset_context", asset_id))
        return IntelligenceSignal.available(
            ImmichAssetContext(asset_id, "2023-05-01T10:00:00Z", ("person-1",), None, (), False, False, None, "image")
        )


@dataclass
class FakeMutationProvider:
    calls: list[object] = field(default_factory=list)

    async def get_mutation_capabilities(self) -> MutationCapabilities:
        return MutationCapabilities("immich", "3.x", frozenset({MutationCapability.ALBUM_CREATE}))

    async def create_album(self, request) -> MutationAdapterResult:
        self.calls.append(request)
        return MutationAdapterResult(True, AlbumMutationResult("album-1", request.album_name, len(request.asset_ids), None))


@dataclass
class ScriptedLLM:
    decisions: list[LLMDecision]
    final: LLMFinalAnswer
    decision_inputs: list[dict[str, object]] = field(default_factory=list)
    final_inputs: list[dict[str, object]] = field(default_factory=list)

    async def decide(self, **kwargs) -> LLMDecision:
        self.decision_inputs.append(kwargs)
        return self.decisions.pop(0) if self.decisions else LLMDecision((), True)

    async def finalize(self, **kwargs) -> LLMFinalAnswer:
        self.final_inputs.append(kwargs)
        return self.final


def final_with_refs(*refs: str, suggestion: LLMAlbumSuggestion | None = None) -> LLMFinalAnswer:
    return LLMFinalAnswer(
        answer="I completed bounded research from typed Immich signals.",
        facts=(LLMClaim("Immich returned bounded matching assets.", tuple(refs)),),
        inferences=(LLMClaim("This may be a related context, not a confirmed event.", tuple(refs)),),
        recommendation=LLMClaim("Review the bounded results before acting.", tuple(refs)),
        album_suggestion=suggestion,
    )


def service(
    llm: ScriptedLLM,
    *,
    provider: ConversationProvider | None = None,
    budget: ConversationBudget = ConversationBudget(),
):
    intelligence = provider or ConversationProvider()
    mutation = FakeMutationProvider()
    return (
        BoundedConversationService(
            CuratorToolService(intelligence),
            llm,
            durable_actions=DurableActionService(InMemoryStorageProvider(), mutation),
            budget=budget,
        ),
        intelligence,
        mutation,
    )


@pytest.mark.asyncio
async def test_multiple_bounded_read_calls_preserve_provenance_and_persist_proposal_without_mutation() -> None:
    album_suggestion = LLMAlbumSuggestion(
        "Kyiv 2023",
        ("asset-2", "asset-1", "asset-2"),
        ("trace-2",),
        "The bounded person-constrained search returned these assets.",
        "The bounded result is not proof of every library asset.",
    )
    llm = ScriptedLLM(
        [
            LLMDecision((LLMToolCall("search_person", {"name": "Andrii"}),), False),
            LLMDecision((LLMToolCall("search_smart_for_person", {"query": "Kyiv", "person_id": "person-1"}),), True),
        ],
        final_with_refs("trace-1", "trace-2", suggestion=album_suggestion),
    )
    conversation, provider, mutation = service(llm)

    result = await conversation.converse("Find Andrii in Kyiv and suggest an album")

    assert result.status is ConversationStatus.COMPLETED
    assert [trace.tool for trace in result.tool_trace] == ["search_person", "search_smart_for_person"]
    assert result.action is not None
    assert result.action.status.value == "awaiting_confirmation"
    assert result.action.parameters.asset_ids == ("asset-1", "asset-2")
    assert mutation.calls == []
    assert ("search_people", "Andrii") in provider.calls
    assert ("search_text_for_person", ("Kyiv", "person-1", 1, 20)) in provider.calls
    assert all("api_key" not in str(value).casefold() for value in llm.decision_inputs + llm.final_inputs)


@pytest.mark.asyncio
async def test_unknown_and_invalid_tool_calls_are_typed_rejections_without_provider_bypass() -> None:
    llm = ScriptedLLM(
        [
            LLMDecision(
                (
                    LLMToolCall("create_album", {"album_name": "Never"}),
                    LLMToolCall("search_person", {"name": "Andrii", "url": "https://bad.example"}),
                ),
                True,
            )
        ],
        final_with_refs("trace-1"),
    )
    conversation, provider, mutation = service(llm)

    result = await conversation.converse("Do something unsafe")

    assert result.status is ConversationStatus.PARTIAL
    assert [trace.status.value for trace in result.tool_trace] == ["rejected", "rejected"]
    assert not any(name in {"create_album", "search_people"} for name, _ in provider.calls)
    assert mutation.calls == []


@pytest.mark.asyncio
async def test_repeated_tool_call_is_rejected_and_not_sent_to_provider_twice() -> None:
    llm = ScriptedLLM(
        [
            LLMDecision((LLMToolCall("search_person", {"name": "Andrii"}),), False),
            LLMDecision((LLMToolCall("search_person", {"name": "Andrii"}),), True),
        ],
        final_with_refs("trace-1"),
    )
    conversation, provider, _ = service(llm)

    result = await conversation.converse("Find Andrii")

    assert result.status is ConversationStatus.PARTIAL
    assert [trace.status.value for trace in result.tool_trace] == ["available", "rejected"]
    assert [item for item in provider.calls if item[0] == "search_people"] == [("search_people", "Andrii")]


@pytest.mark.asyncio
async def test_unobserved_person_id_is_rejected_before_smart_search_dispatch() -> None:
    llm = ScriptedLLM(
        [LLMDecision((LLMToolCall("search_smart_for_person", {"query": "Kyiv", "person_id": "invented"}),), True)],
        final_with_refs("trace-1"),
    )
    conversation, provider, _ = service(llm)

    result = await conversation.converse("Find an invented person")

    assert result.status is ConversationStatus.PARTIAL
    assert result.tool_trace[0].error_reason == "invalid_tool_input:person_id_not_observed"
    assert not any(name == "search_text_for_person" for name, _ in provider.calls)


@pytest.mark.asyncio
async def test_truncated_and_failed_tool_results_produce_explicit_partial_result() -> None:
    truncated_provider = ConversationProvider(smart_next_page=2)
    llm = ScriptedLLM(
        [
            LLMDecision((LLMToolCall("search_person", {"name": "Andrii"}),), False),
            LLMDecision((LLMToolCall("search_smart_for_person", {"query": "Kyiv", "person_id": "person-1"}),), True),
        ],
        final_with_refs("trace-1", "trace-2"),
    )
    conversation, _, _ = service(llm, provider=truncated_provider)
    truncated = await conversation.converse("Find Andrii in Kyiv")

    assert truncated.status is ConversationStatus.COMPLETED
    assert truncated.tool_trace[-1].truncated is True

    failed_provider = ConversationProvider(smart_failure="timeout")
    failed_llm = ScriptedLLM(
        [
            LLMDecision((LLMToolCall("search_person", {"name": "Andrii"}),), False),
            LLMDecision((LLMToolCall("search_smart_for_person", {"query": "Kyiv", "person_id": "person-1"}),), True),
        ],
        final_with_refs("trace-1"),
    )
    failed_conversation, _, _ = service(failed_llm, provider=failed_provider)
    failed = await failed_conversation.converse("Find Andrii in Kyiv")

    assert failed.status is ConversationStatus.PARTIAL
    assert failed.tool_trace[-1].status.value == "failed"
    assert failed.tool_trace[-1].error_reason == "timeout"


@pytest.mark.asyncio
async def test_tool_call_budget_is_enforced_outside_model() -> None:
    llm = ScriptedLLM(
        [
            LLMDecision((LLMToolCall("search_person", {"name": "Andrii"}),), False),
            LLMDecision((LLMToolCall("list_albums", {}),), False),
            LLMDecision((LLMToolCall("list_people", {}),), False),
        ],
        final_with_refs("trace-1"),
    )
    conversation, provider, _ = service(llm, budget=ConversationBudget(max_rounds=4, max_tool_calls=2, max_same_tool_calls=2))

    result = await conversation.converse("Research within limits")

    assert result.status is ConversationStatus.PARTIAL
    assert result.reason == "tool_call_budget_exhausted"
    assert result.tool_trace[-1].status.value == "budget_exhausted"
    assert [name for name, _ in provider.calls if name in {"search_people", "list_albums", "list_people"}] == [
        "search_people",
        "list_albums",
    ]


@pytest.mark.asyncio
async def test_unavailable_capability_is_explicit_and_does_not_call_unavailable_provider_method() -> None:
    provider = ConversationProvider(capabilities=frozenset({IntelligenceCapability.PERSON_SEARCH}))
    llm = ScriptedLLM(
        [LLMDecision((LLMToolCall("list_albums", {}),), True)],
        final_with_refs("trace-1"),
    )
    conversation, provider, _ = service(llm, provider=provider)

    result = await conversation.converse("List albums")

    assert result.status is ConversationStatus.PARTIAL
    assert result.tool_trace[0].status.value == "rejected"
    assert result.tool_trace[0].error_reason == "unknown_or_unavailable_tool"
    assert not any(name == "list_albums" for name, _ in provider.calls)


@pytest.mark.asyncio
async def test_oversized_tool_input_is_rejected_before_provider_transport() -> None:
    llm = ScriptedLLM(
        [LLMDecision((LLMToolCall("search_person", {"name": "x" * 121}),), True)],
        final_with_refs("trace-1"),
    )
    conversation, provider, _ = service(llm)

    result = await conversation.converse("Find a person")

    assert result.status is ConversationStatus.PARTIAL
    assert result.tool_trace[0].status.value == "rejected"
    assert result.tool_trace[0].error_reason == "invalid_tool_input:name_bounds"
    assert not any(name == "search_people" for name, _ in provider.calls)


def test_parse_decision_accepts_only_exact_single_tool_fallback_shape() -> None:
    from immich_ai_curator.services.conversation import _parse_decision

    decision = _parse_decision(
        {
            "tool": "search_person",
            "input": {"name": "Andrii"},
            "finalize": False,
        }
    )

    assert decision == LLMDecision((LLMToolCall("search_person", {"name": "Andrii"}),), False)


def test_parse_decision_rejects_single_tool_fallback_with_extra_fields() -> None:
    from immich_ai_curator.services.conversation import LLMProviderError, _parse_decision

    with pytest.raises(LLMProviderError, match="llm_malformed_decision"):
        _parse_decision(
            {
                "tool": "search_person",
                "input": {"name": "Andrii"},
                "finalize": False,
                "unexpected": True,
            }
        )


def test_conversational_search_serialization_uses_photo_query_execution_contract() -> None:
    from immich_ai_curator.services.conversation import _serialize_tool_data
    from immich_ai_curator.services.curator_tools import ConversationalSearchOutput
    from immich_ai_curator.services.photo_query import PhotoQueryExecution, PhotoQueryStatus, QueryAssetResult

    data = ConversationalSearchOutput(
        PhotoQueryExecution(
            status=PhotoQueryStatus.COMPLETED,
            query="Find Andrii near a car",
            normalized_query="Find Andrii near a car",
            parsed_query=None,
            results=(QueryAssetResult("asset-1", ()), QueryAssetResult("asset-2", ())),
            combination="server_side_person_constrained",
            explanation="Bounded typed query completed.",
            signals=(),
        )
    )

    serialized, count, asset_ids, person_ids, truncated = _serialize_tool_data(data, max_items=1)

    assert serialized == {
        "query_status": "completed",
        "result_count": 2,
        "combination": "server_side_person_constrained",
        "reason": None,
    }
    assert count == 1
    assert asset_ids == ("asset-1",)
    assert person_ids == ()
    assert truncated is True


@pytest.mark.asyncio
async def test_conversation_timing_records_planner_tool_and_finalizer_without_sensitive_payloads() -> None:
    llm = ScriptedLLM(
        [LLMDecision((LLMToolCall("search_person", {"name": "Andrii"}),), True)],
        final_with_refs("trace-1"),
    )
    conversation, _, _ = service(llm)

    result = await conversation.converse("Find Andrii")

    assert result.timing is not None
    timing = result.timing.to_dict()
    assert timing["execution_budget_ms"] == 20_000
    assert timing["total_duration_ms"] >= 0
    assert timing["finalizer_started"] is True
    assert [stage["stage"] for stage in timing["stages"]] == ["planner", "tool", "finalizer"]
    assert timing["stages"][1]["tool"] == "search_person"
    assert all(stage["duration_ms"] >= 0 for stage in timing["stages"])
    assert all("Andrii" not in str(stage) for stage in timing["stages"])
