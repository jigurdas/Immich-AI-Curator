from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from immich_ai_curator.services.curator_tools import (
    CreateAlbumActionParameters,
    MutationActionStatus,
    MutationActionType,
    SuggestionEvidence,
)
from immich_ai_curator.services.mutations import (
    AlbumMutationProvider,
    AlbumMutationResult,
    CreateAlbumInput,
    MutationCapability,
)
from immich_ai_curator.services.storage import StorageProvider


@dataclass(frozen=True, slots=True)
class DurableActionRecord:
    action_id: str
    action_type: MutationActionType
    status: MutationActionStatus
    created_at: str
    updated_at: str
    expires_at: str | None
    requested_by: str | None
    parameters: CreateAlbumActionParameters
    affected_asset_count: int
    evidence: tuple[SuggestionEvidence, ...]
    explanation: str
    confirmation_required: bool
    confirmed_at: str | None
    executed_at: str | None
    failure_reason: str | None
    provider: str
    provider_version: str
    result: AlbumMutationResult | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "action_type": self.action_type.value,
            "status": self.status.value,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "expires_at": self.expires_at,
            "requested_by": self.requested_by,
            "parameters": asdict(self.parameters),
            "affected_asset_count": self.affected_asset_count,
            "evidence": [asdict(item) for item in self.evidence],
            "explanation": self.explanation,
            "confirmation_required": self.confirmation_required,
            "confirmed_at": self.confirmed_at,
            "executed_at": self.executed_at,
            "failure_reason": self.failure_reason,
            "provider": self.provider,
            "provider_version": self.provider_version,
            "result": asdict(self.result) if self.result is not None else None,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> DurableActionRecord:
        try:
            parameters_payload = payload["parameters"]
            if not isinstance(parameters_payload, dict):
                raise TypeError
            evidence_payload = payload["evidence"]
            if not isinstance(evidence_payload, list) or not evidence_payload or any(
                not isinstance(item, dict) for item in evidence_payload
            ):
                raise TypeError
            result_payload = payload.get("result")
            result = None
            if result_payload is not None:
                if not isinstance(result_payload, dict):
                    raise TypeError
                result = AlbumMutationResult(
                    album_id=_required_string(result_payload, "album_id"),
                    album_name=_required_string(result_payload, "album_name"),
                    asset_count=_required_nonnegative_int(result_payload, "asset_count"),
                    created_at=_optional_string(result_payload, "created_at"),
                )
            return cls(
                action_id=_required_string(payload, "action_id"),
                action_type=MutationActionType(_required_string(payload, "action_type")),
                status=MutationActionStatus(_required_string(payload, "status")),
                created_at=_required_string(payload, "created_at"),
                updated_at=_required_string(payload, "updated_at"),
                expires_at=_optional_string(payload, "expires_at"),
                requested_by=_optional_string(payload, "requested_by"),
                parameters=CreateAlbumActionParameters(
                    album_name=_required_string(parameters_payload, "album_name"),
                    asset_ids=_tuple_of_strings(parameters_payload.get("asset_ids")),
                    description=_optional_string(parameters_payload, "description"),
                ),
                affected_asset_count=_required_nonnegative_int(payload, "affected_asset_count"),
                evidence=tuple(
                    SuggestionEvidence(
                        kind=_required_string(item, "kind"),
                        source=_required_string(item, "source"),
                        source_version=_required_string(item, "source_version"),
                        reference=_required_string(item, "reference"),
                        summary=_required_string(item, "summary"),
                    )
                    for item in evidence_payload
                ),
                explanation=_required_string(payload, "explanation"),
                confirmation_required=_required_bool(payload, "confirmation_required"),
                confirmed_at=_optional_string(payload, "confirmed_at"),
                executed_at=_optional_string(payload, "executed_at"),
                failure_reason=_optional_string(payload, "failure_reason"),
                provider=_required_string(payload, "provider"),
                provider_version=_required_string(payload, "provider_version"),
                result=result,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("malformed_action_record") from exc


class DurableActionService:
    """Durable create-album workflow; only one conditional action claim may call Immich."""

    _MAX_EVIDENCE_ITEMS = 20
    _EXECUTING_POLL_ATTEMPTS = 100
    _EXECUTING_POLL_SECONDS = 0.01

    def __init__(self, storage: StorageProvider, mutation_provider: AlbumMutationProvider) -> None:
        self.storage = storage
        self.mutation_provider = mutation_provider

    async def create_album_proposal(
        self,
        parameters: CreateAlbumActionParameters,
        *,
        evidence: tuple[SuggestionEvidence, ...],
        explanation: str,
        requested_by: str | None = None,
    ) -> DurableActionRecord:
        if len(evidence) == 0 or len(evidence) > self._MAX_EVIDENCE_ITEMS:
            raise ValueError("evidence must contain between 1 and 20 items")
        if not explanation or not explanation.strip():
            raise ValueError("explanation is required")
        capabilities = await self.mutation_provider.get_mutation_capabilities()
        now = _now()
        action = DurableActionRecord(
            action_id=str(uuid4()),
            action_type=MutationActionType.CREATE_ALBUM,
            status=MutationActionStatus.PROPOSED,
            created_at=now,
            updated_at=now,
            expires_at=None,
            requested_by=requested_by,
            parameters=parameters,
            affected_asset_count=len(parameters.asset_ids),
            evidence=evidence,
            explanation=explanation.strip(),
            confirmation_required=True,
            confirmed_at=None,
            executed_at=None,
            failure_reason=None,
            provider=capabilities.source,
            provider_version=capabilities.source_version,
            result=None,
        )
        self.storage.create_action_record(action.action_id, action.to_dict())
        pending = self._transition(action.action_id, (MutationActionStatus.PROPOSED,), MutationActionStatus.AWAITING_CONFIRMATION)
        if pending is None:
            raise RuntimeError("action_transition_failed")
        return pending

    def get_action(self, action_id: str) -> DurableActionRecord | None:
        payload = self.storage.get_action_record(action_id)
        return DurableActionRecord.from_dict(payload) if payload is not None else None

    def reject_action(self, action_id: str) -> DurableActionRecord | None:
        action = self.get_action(action_id)
        if action is None or action.status is not MutationActionStatus.AWAITING_CONFIRMATION:
            return action
        return self._transition(action_id, (MutationActionStatus.AWAITING_CONFIRMATION,), MutationActionStatus.REJECTED)

    async def confirm_action(self, action_id: str) -> DurableActionRecord | None:
        action = self.get_action(action_id)
        if action is None:
            return None
        if action.status is MutationActionStatus.EXECUTING:
            return await self._wait_for_execution(action_id)
        if action.status in {
            MutationActionStatus.SUCCEEDED,
            MutationActionStatus.FAILED,
            MutationActionStatus.REJECTED,
            MutationActionStatus.EXPIRED,
        }:
            return action
        if action.status is MutationActionStatus.AWAITING_CONFIRMATION:
            confirmed = self._transition(
                action_id,
                (MutationActionStatus.AWAITING_CONFIRMATION,),
                MutationActionStatus.CONFIRMED,
                {"confirmed_at": _now()},
            )
            if confirmed is None:
                return self.get_action(action_id)
            action = confirmed
        if action.status is not MutationActionStatus.CONFIRMED:
            return self.get_action(action_id)

        try:
            request = CreateAlbumInput(
                album_name=action.parameters.album_name,
                asset_ids=action.parameters.asset_ids,
                description=action.parameters.description,
            )
        except ValueError:
            return self._terminal_failure(action_id, MutationActionStatus.CONFIRMED, "invalid_parameters")

        capabilities = await self.mutation_provider.get_mutation_capabilities()
        if not capabilities.supports(MutationCapability.ALBUM_CREATE):
            return self._terminal_failure(action_id, MutationActionStatus.CONFIRMED, "unsupported_capability")

        executing = self._transition(
            action_id,
            (MutationActionStatus.CONFIRMED,),
            MutationActionStatus.EXECUTING,
            {"executed_at": _now(), "provider": capabilities.source, "provider_version": capabilities.source_version},
        )
        if executing is None:
            current = self.get_action(action_id)
            if current is not None and current.status is MutationActionStatus.EXECUTING:
                return await self._wait_for_execution(action_id)
            return current

        result = await self.mutation_provider.create_album(request)
        if not result.succeeded or result.data is None:
            return self._terminal_failure(
                action_id,
                MutationActionStatus.EXECUTING,
                result.error_reason or "mutation_failed",
            )
        succeeded = self._transition(
            action_id,
            (MutationActionStatus.EXECUTING,),
            MutationActionStatus.SUCCEEDED,
            {"result": asdict(result.data), "failure_reason": None},
        )
        return succeeded or self.get_action(action_id)

    async def _wait_for_execution(self, action_id: str) -> DurableActionRecord | None:
        for _ in range(self._EXECUTING_POLL_ATTEMPTS):
            action = self.get_action(action_id)
            if action is None or action.status is not MutationActionStatus.EXECUTING:
                return action
            await asyncio.sleep(self._EXECUTING_POLL_SECONDS)
        return self.get_action(action_id)

    def _terminal_failure(
        self, action_id: str, expected_status: MutationActionStatus, reason: str
    ) -> DurableActionRecord | None:
        return self._transition(
            action_id,
            (expected_status,),
            MutationActionStatus.FAILED,
            {"failure_reason": reason},
        ) or self.get_action(action_id)

    def _transition(
        self,
        action_id: str,
        expected: tuple[MutationActionStatus, ...],
        target: MutationActionStatus,
        updates: dict[str, Any] | None = None,
    ) -> DurableActionRecord | None:
        payload = self.storage.transition_action_record(
            action_id,
            expected_statuses=tuple(status.value for status in expected),
            new_status=target.value,
            updates={"updated_at": _now(), **(updates or {})},
        )
        return DurableActionRecord.from_dict(payload) if payload is not None else None


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _required_string(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(key)
    return value


def _optional_string(payload: dict[str, Any], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError(key)
    return value


def _required_nonnegative_int(payload: dict[str, Any], key: str) -> int:
    value = payload.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(key)
    return value


def _required_bool(payload: dict[str, Any], key: str) -> bool:
    value = payload.get(key)
    if not isinstance(value, bool):
        raise TypeError(key)
    return value


def _tuple_of_strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or not value or any(not isinstance(item, str) or not item for item in value):
        raise ValueError("asset_ids")
    return tuple(value)
