from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

import pytest

from immich_ai_curator.adapters.sqlalchemy_storage import SQLAlchemyStorageProvider
from immich_ai_curator.services.curator_tools import (
    CreateAlbumActionParameters,
    MutationActionStatus,
    SuggestionEvidence,
)
from immich_ai_curator.services.durable_actions import DurableActionService
from immich_ai_curator.services.mutations import (
    AlbumMutationResult,
    MutationAdapterResult,
    MutationCapabilities,
    MutationCapability,
)
from immich_ai_curator.services.storage import InMemoryStorageProvider


@dataclass
class RecordingMutationProvider:
    supported: bool = True
    result: MutationAdapterResult = field(
        default_factory=lambda: MutationAdapterResult(
            succeeded=True,
            data=AlbumMutationResult("album-1", "Kyiv 2023", 2, "2024-01-01T00:00:00Z"),
        )
    )
    delay_seconds: float = 0.0
    calls: list[object] = field(default_factory=list)

    async def get_mutation_capabilities(self) -> MutationCapabilities:
        supported = frozenset({MutationCapability.ALBUM_CREATE}) if self.supported else frozenset()
        return MutationCapabilities("immich", "3.x", supported)

    async def create_album(self, request):
        self.calls.append(request)
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        return self.result


def evidence() -> tuple[SuggestionEvidence, ...]:
    return (
        SuggestionEvidence(
            kind="immich_smart_search",
            source="immich",
            source_version="3.x",
            reference="bounded-query",
            summary="A bounded signal supports a non-authoritative proposal.",
        ),
    )


def parameters() -> CreateAlbumActionParameters:
    return CreateAlbumActionParameters("Kyiv 2023", ("asset-1", "asset-2"), "A proposed album")


@pytest.mark.asyncio
async def test_proposal_persists_pending_action_and_never_calls_provider() -> None:
    provider = RecordingMutationProvider()
    service = DurableActionService(InMemoryStorageProvider(), provider)

    action = await service.create_album_proposal(parameters(), evidence=evidence(), explanation="Create a reviewable album.")

    assert action.status is MutationActionStatus.AWAITING_CONFIRMATION
    assert action.confirmation_required is True
    assert action.affected_asset_count == 2
    assert action.failure_reason is None
    assert action.result is None
    assert service.get_action(action.action_id) == action
    assert provider.calls == []


@pytest.mark.asyncio
async def test_confirmed_action_succeeds_once_and_repeated_confirmation_returns_persisted_result() -> None:
    provider = RecordingMutationProvider()
    service = DurableActionService(InMemoryStorageProvider(), provider)
    proposal = await service.create_album_proposal(parameters(), evidence=evidence(), explanation="Create a reviewable album.")

    first = await service.confirm_action(proposal.action_id)
    second = await service.confirm_action(proposal.action_id)

    assert first.status is MutationActionStatus.SUCCEEDED
    assert first.result.album_id == "album-1"
    assert second == first
    assert len(provider.calls) == 1


@pytest.mark.asyncio
async def test_reject_and_preconfirmation_state_never_call_provider() -> None:
    provider = RecordingMutationProvider()
    service = DurableActionService(InMemoryStorageProvider(), provider)
    proposal = await service.create_album_proposal(parameters(), evidence=evidence(), explanation="Create a reviewable album.")

    rejected = service.reject_action(proposal.action_id)
    after_confirmation = await service.confirm_action(proposal.action_id)

    assert rejected.status is MutationActionStatus.REJECTED
    assert after_confirmation.status is MutationActionStatus.REJECTED
    assert provider.calls == []


@pytest.mark.asyncio
async def test_unsupported_capability_persists_failed_action_without_network_call() -> None:
    provider = RecordingMutationProvider(supported=False)
    service = DurableActionService(InMemoryStorageProvider(), provider)
    proposal = await service.create_album_proposal(parameters(), evidence=evidence(), explanation="Create a reviewable album.")

    action = await service.confirm_action(proposal.action_id)

    assert action.status is MutationActionStatus.FAILED
    assert action.failure_reason == "unsupported_capability"
    assert provider.calls == []


@pytest.mark.asyncio
async def test_upstream_failure_is_persisted_and_never_silently_retried() -> None:
    provider = RecordingMutationProvider(result=MutationAdapterResult(False, None, "timeout"))
    service = DurableActionService(InMemoryStorageProvider(), provider)
    proposal = await service.create_album_proposal(parameters(), evidence=evidence(), explanation="Create a reviewable album.")

    failed = await service.confirm_action(proposal.action_id)
    repeated = await service.confirm_action(proposal.action_id)

    assert failed.status is MutationActionStatus.FAILED
    assert failed.failure_reason == "timeout"
    assert repeated == failed
    assert len(provider.calls) == 1


@pytest.mark.asyncio
async def test_action_persists_across_sqlite_restart(tmp_path) -> None:
    db_url = f"sqlite:///{tmp_path / 'actions.sqlite'}"
    provider = RecordingMutationProvider()
    service_before_restart = DurableActionService(SQLAlchemyStorageProvider(db_url), provider)
    proposal = await service_before_restart.create_album_proposal(
        parameters(), evidence=evidence(), explanation="Create a reviewable album."
    )

    service_after_restart = DurableActionService(SQLAlchemyStorageProvider(db_url), provider)
    restored = service_after_restart.get_action(proposal.action_id)

    assert restored == proposal
    assert restored.status is MutationActionStatus.AWAITING_CONFIRMATION
    assert provider.calls == []


@pytest.mark.asyncio
async def test_two_concurrent_confirmations_share_sqlite_conditional_claim_and_mutate_at_most_once(tmp_path) -> None:
    db_url = f"sqlite:///{tmp_path / 'concurrent-actions.sqlite'}"
    provider = RecordingMutationProvider(delay_seconds=0.05)
    creator = DurableActionService(SQLAlchemyStorageProvider(db_url), provider)
    proposal = await creator.create_album_proposal(parameters(), evidence=evidence(), explanation="Create a reviewable album.")
    first = DurableActionService(SQLAlchemyStorageProvider(db_url), provider)
    second = DurableActionService(SQLAlchemyStorageProvider(db_url), provider)

    results = await asyncio.gather(first.confirm_action(proposal.action_id), second.confirm_action(proposal.action_id))
    persisted = creator.get_action(proposal.action_id)

    assert len(provider.calls) == 1
    assert persisted.status is MutationActionStatus.SUCCEEDED
    assert results[0] == persisted
    assert results[1] == persisted


def test_invalid_action_input_is_rejected_before_persistence_or_execution() -> None:
    with pytest.raises(ValueError, match="album_name is required"):
        CreateAlbumActionParameters("", ("asset-1",))
