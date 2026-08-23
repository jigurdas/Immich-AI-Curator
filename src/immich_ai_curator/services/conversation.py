from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import ClassVar, Protocol

import httpx

from immich_ai_curator.services.curator_tools import (
    AlbumListOutput,
    AlbumSuggestionInput,
    AssetContextInput,
    AssetContextOutput,
    ComposedSmartSearchInput,
    ComposedSmartSearchOutput,
    ConversationalSearchInput,
    ConversationalSearchOutput,
    CuratorToolService,
    ListAlbumsInput,
    ListPeopleInput,
    PeopleListOutput,
    PersonSearchInput,
    PersonSearchOutput,
    SuggestionEvidence,
    ToolResult,
    ToolResultStatus,
)
from immich_ai_curator.services.durable_actions import DurableActionRecord, DurableActionService


class ConversationStatus(StrEnum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


class ConversationTraceStatus(StrEnum):
    AVAILABLE = "available"
    EMPTY = "empty"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"
    REJECTED = "rejected"
    BUDGET_EXHAUSTED = "budget_exhausted"


@dataclass(frozen=True, slots=True)
class ConversationBudget:
    max_rounds: int = 4
    max_tool_calls: int = 8
    max_same_tool_calls: int = 2
    max_tool_calls_per_round: int = 2
    max_result_items: int = 20
    max_evidence_references: int = 20
    max_execution_seconds: float = 20.0

    def __post_init__(self) -> None:
        if not 1 <= self.max_rounds <= 8:
            raise ValueError("max_rounds must be between 1 and 8")
        if not 1 <= self.max_tool_calls <= 16:
            raise ValueError("max_tool_calls must be between 1 and 16")
        if not 1 <= self.max_same_tool_calls <= self.max_tool_calls:
            raise ValueError("max_same_tool_calls is invalid")
        if not 1 <= self.max_tool_calls_per_round <= 4:
            raise ValueError("max_tool_calls_per_round must be between 1 and 4")
        if not 1 <= self.max_result_items <= 50:
            raise ValueError("max_result_items must be between 1 and 50")
        if not 1 <= self.max_evidence_references <= 50:
            raise ValueError("max_evidence_references must be between 1 and 50")
        if not 1 <= self.max_execution_seconds <= 60:
            raise ValueError("max_execution_seconds must be between 1 and 60")


@dataclass(frozen=True, slots=True)
class LLMToolCall:
    tool: str
    input: dict[str, object]


@dataclass(frozen=True, slots=True)
class LLMDecision:
    tool_calls: tuple[LLMToolCall, ...]
    finalize: bool


@dataclass(frozen=True, slots=True)
class LLMClaim:
    text: str
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LLMAlbumSuggestion:
    title: str
    asset_ids: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    explanation: str
    uncertainty: str


@dataclass(frozen=True, slots=True)
class LLMFinalAnswer:
    answer: str
    facts: tuple[LLMClaim, ...]
    inferences: tuple[LLMClaim, ...]
    recommendation: LLMClaim | None
    album_suggestion: LLMAlbumSuggestion | None


@dataclass(frozen=True, slots=True)
class ToolTrace:
    trace_id: str
    round_number: int
    tool: str
    status: ConversationTraceStatus
    source: str
    source_version: str
    result_count: int
    truncated: bool
    error_reason: str | None
    result: dict[str, object]
    evidence: tuple[SuggestionEvidence, ...]

    def for_model(self) -> dict[str, object]:
        return {
            "trace_id": self.trace_id,
            "tool": self.tool,
            "status": self.status.value,
            "source": self.source,
            "source_version": self.source_version,
            "result_count": self.result_count,
            "truncated": self.truncated,
            "error_reason": self.error_reason,
            "result": self.result,
        }


@dataclass(frozen=True, slots=True)
class ConversationTimingStage:
    stage: str
    duration_ms: int
    remaining_budget_before_ms: int
    round_number: int | None
    tool: str | None
    outcome: str

    def to_dict(self) -> dict[str, object]:
        return {
            "stage": self.stage,
            "duration_ms": self.duration_ms,
            "remaining_budget_before_ms": self.remaining_budget_before_ms,
            "round": self.round_number,
            "tool": self.tool,
            "outcome": self.outcome,
        }


@dataclass(frozen=True, slots=True)
class ConversationTiming:
    total_duration_ms: int
    execution_budget_ms: int
    finalizer_started: bool
    stages: tuple[ConversationTimingStage, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "total_duration_ms": self.total_duration_ms,
            "execution_budget_ms": self.execution_budget_ms,
            "finalizer_started": self.finalizer_started,
            "stages": [stage.to_dict() for stage in self.stages],
        }


@dataclass(frozen=True, slots=True)
class ConversationResult:
    status: ConversationStatus
    answer: str
    facts: tuple[LLMClaim, ...]
    inferences: tuple[LLMClaim, ...]
    recommendation: LLMClaim | None
    tool_trace: tuple[ToolTrace, ...]
    action: DurableActionRecord | None
    reason: str | None
    budget: ConversationBudget
    timing: ConversationTiming | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "answer": self.answer,
            "facts": [_claim_to_dict(claim) for claim in self.facts],
            "inferences": [_claim_to_dict(claim) for claim in self.inferences],
            "recommendation": _claim_to_dict(self.recommendation) if self.recommendation else None,
            "tool_trace": [
                {
                    "trace_id": trace.trace_id,
                    "round": trace.round_number,
                    "tool": trace.tool,
                    "status": trace.status.value,
                    "source": trace.source,
                    "source_version": trace.source_version,
                    "result_count": trace.result_count,
                    "truncated": trace.truncated,
                    "error_reason": trace.error_reason,
                    "result": trace.result,
                    "evidence": [asdict(item) for item in trace.evidence],
                }
                for trace in self.tool_trace
            ],
            "action": self.action.to_dict() if self.action else None,
            "reason": self.reason,
            "budget": asdict(self.budget),
            "timing": self.timing.to_dict() if self.timing is not None else None,
        }


class _ConversationTimingRecorder:
    def __init__(self, budget: ConversationBudget) -> None:
        self.started = time.monotonic()
        self.execution_budget_ms = int(budget.max_execution_seconds * 1_000)
        self._stages: list[ConversationTimingStage] = []

    def start_stage(self) -> tuple[float, int]:
        now = time.monotonic()
        elapsed_ms = int((now - self.started) * 1_000)
        return now, max(0, self.execution_budget_ms - elapsed_ms)

    def finish_stage(
        self,
        *,
        stage: str,
        started: float,
        remaining_budget_before_ms: int,
        outcome: str,
        round_number: int | None = None,
        tool: str | None = None,
    ) -> None:
        self._stages.append(
            ConversationTimingStage(
                stage=stage,
                duration_ms=max(0, int((time.monotonic() - started) * 1_000)),
                remaining_budget_before_ms=remaining_budget_before_ms,
                round_number=round_number,
                tool=tool,
                outcome=outcome,
            )
        )

    def snapshot(self, *, finalizer_started: bool) -> ConversationTiming:
        return ConversationTiming(
            total_duration_ms=max(0, int((time.monotonic() - self.started) * 1_000)),
            execution_budget_ms=self.execution_budget_ms,
            finalizer_started=finalizer_started,
            stages=tuple(self._stages),
        )


class LLMProviderError(Exception):
    pass


class LLMProvider(Protocol):
    async def decide(self, *, user_message: str, tools: tuple[dict[str, object], ...], trace: tuple[dict[str, object], ...], budget: ConversationBudget) -> LLMDecision:
        raise NotImplementedError

    async def finalize(self, *, user_message: str, trace: tuple[dict[str, object], ...], budget: ConversationBudget) -> LLMFinalAnswer:
        raise NotImplementedError


class UnavailableLLMProvider:
    async def decide(self, **_: object) -> LLMDecision:
        raise LLMProviderError("llm_unavailable")

    async def finalize(self, **_: object) -> LLMFinalAnswer:
        raise LLMProviderError("llm_unavailable")


class OpenAICompatibleLLMProvider:
    """OpenAI-compatible structured-output provider; it has no Immich capability or credential."""

    _DECISION_SCHEMA: ClassVar[dict[str, object]] = {
        "name": "curator_decision",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "tool_calls": {
                    "type": "array",
                    "maxItems": 2,
                    "items": {
                        "type": "object",
                        "properties": {
                            "tool": {"type": "string", "enum": ["conversational_search", "search_person", "search_smart_for_person", "list_albums", "list_people", "get_asset_context"]},
                            "input": {
                                "type": "object",
                                "properties": {
                                    "query": {"type": ["string", "null"]},
                                    "name": {"type": ["string", "null"]},
                                    "person_id": {"type": ["string", "null"]},
                                    "asset_id": {"type": ["string", "null"]},
                                },
                                "required": ["query", "name", "person_id", "asset_id"],
                                "additionalProperties": False,
                            },
                        },
                        "required": ["tool", "input"],
                        "additionalProperties": False,
                    },
                },
                "finalize": {"type": "boolean"},
            },
            "required": ["tool_calls", "finalize"],
            "additionalProperties": False,
        },
    }
    _FINAL_SCHEMA: ClassVar[dict[str, object]] = {
        "name": "curator_final_answer",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "answer": {"type": "string", "maxLength": 2000},
                "facts": {"type": "array", "maxItems": 20, "items": {"type": "object", "properties": {"text": {"type": "string", "maxLength": 1000}, "evidence_refs": {"type": "array", "minItems": 1, "maxItems": 20, "items": {"type": "string"}}}, "required": ["text", "evidence_refs"], "additionalProperties": False}},
                "inferences": {"type": "array", "maxItems": 20, "items": {"type": "object", "properties": {"text": {"type": "string", "maxLength": 1000}, "evidence_refs": {"type": "array", "minItems": 1, "maxItems": 20, "items": {"type": "string"}}}, "required": ["text", "evidence_refs"], "additionalProperties": False}},
                "recommendation": {"type": ["object", "null"], "properties": {"text": {"type": "string", "maxLength": 1000}, "evidence_refs": {"type": "array", "minItems": 1, "maxItems": 20, "items": {"type": "string"}}}, "required": ["text", "evidence_refs"], "additionalProperties": False},
                "album_suggestion": {"type": ["object", "null"], "properties": {"title": {"type": "string", "maxLength": 255}, "asset_ids": {"type": "array", "minItems": 1, "maxItems": 100, "items": {"type": "string"}}, "evidence_refs": {"type": "array", "minItems": 1, "maxItems": 20, "items": {"type": "string"}}, "explanation": {"type": "string", "maxLength": 1000}, "uncertainty": {"type": "string", "maxLength": 1000}}, "required": ["title", "asset_ids", "evidence_refs", "explanation", "uncertainty"], "additionalProperties": False},
            },
            "required": ["answer", "facts", "inferences", "recommendation", "album_suggestion"],
            "additionalProperties": False,
        },
    }

    def __init__(
        self,
        *,
        api_base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_response_bytes: int,
        max_completion_tokens: int,
        completion_token_parameter: str,
        use_json_schema: bool,
    ) -> None:
        if not all((api_base_url, api_key, model)):
            raise ValueError("LLM provider configuration is incomplete")
        if completion_token_parameter not in {"max_tokens", "max_completion_tokens"}:
            raise ValueError("unsupported completion token parameter")
        self.api_base_url = api_base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = httpx.Timeout(timeout_seconds)
        self.max_response_bytes = max_response_bytes
        self.max_completion_tokens = max_completion_tokens
        self.completion_token_parameter = completion_token_parameter
        self.use_json_schema = use_json_schema

    @staticmethod
    def _decision_system_prompt() -> str:
        return (
            "You are a bounded Curator planner. You may select only tools from the provided closed catalogue. "
            "Never request a URL, HTTP method, header, database query, media file, mutation, confirmation, or tool not listed. "
            "Use at most the supplied per-round count. When sufficient evidence exists or budget is exhausted, set finalize=true. "
            "Return one JSON object only, exactly with tool_calls (an array of {tool,input} objects) and finalize (a boolean); use an empty tool_calls array when no tool is needed."
        )

    @staticmethod
    def _final_system_prompt() -> str:
        return (
            "You are an evidence-grounded Curator responder. Use only the supplied typed traces. "
            "Every fact, inference, recommendation and album suggestion must cite one or more trace_id values. "
            "Keep facts, inferences and recommendations separate. Do not claim exhaustive recall when a trace is truncated. Return one JSON object only. "
            "You may suggest an album, but you cannot confirm or execute a mutation."
        )

    async def decide(self, *, user_message: str, tools: tuple[dict[str, object], ...], trace: tuple[dict[str, object], ...], budget: ConversationBudget) -> LLMDecision:
        payload = await self._complete(
            system=self._decision_system_prompt(),
            user={"user_message": user_message, "tools": tools, "prior_tool_trace": trace, "budget": asdict(budget)},
            schema=self._DECISION_SCHEMA,
        )
        return _parse_decision(payload)

    async def finalize(self, *, user_message: str, trace: tuple[dict[str, object], ...], budget: ConversationBudget) -> LLMFinalAnswer:
        payload = await self._complete(
            system=self._final_system_prompt(),
            user={"user_message": user_message, "tool_trace": trace, "budget": asdict(budget)},
            schema=self._FINAL_SCHEMA,
        )
        return _parse_final(payload)

    async def _complete(self, *, system: str, user: dict[str, object], schema: dict[str, object]) -> dict[str, object]:
        request: dict[str, object] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(user, ensure_ascii=False, separators=(",", ":"))},
            ],
            self.completion_token_parameter: self.max_completion_tokens,
        }
        if self.use_json_schema:
            request["response_format"] = {"type": "json_schema", "json_schema": schema}
        else:
            request["response_format"] = {"type": "json_object"}
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client, client.stream(
                "POST",
                f"{self.api_base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=request,
            ) as response:
                body = await _read_limited(response, self.max_response_bytes)
                if response.status_code >= 400:
                    raise LLMProviderError(f"llm_http_{response.status_code}")
        except _ResponseTooLarge:
            raise LLMProviderError("llm_response_too_large") from None
        except httpx.TimeoutException:
            raise LLMProviderError("llm_timeout") from None
        except httpx.RequestError:
            raise LLMProviderError("llm_request_failed") from None
        try:
            parsed = json.loads(body)
            content = parsed["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise TypeError
            payload = json.loads(content)
            if not isinstance(payload, dict):
                raise TypeError
            return payload
        except (KeyError, IndexError, TypeError, json.JSONDecodeError):
            raise LLMProviderError("llm_malformed_response") from None


class BoundedConversationService:
    """Runs a finite, validated read-only research loop above CuratorToolService."""

    _VERSION = "v1"
    _READ_TOOLS = frozenset(
        {
            "conversational_search",
            "search_person",
            "search_smart_for_person",
            "list_albums",
            "list_people",
            "get_asset_context",
        }
    )

    def __init__(
        self,
        tools: CuratorToolService,
        llm_provider: LLMProvider,
        *,
        durable_actions: DurableActionService | None = None,
        budget: ConversationBudget = ConversationBudget(),
    ) -> None:
        self.tools = tools
        self.llm_provider = llm_provider
        self.durable_actions = durable_actions
        self.budget = budget

    async def converse(self, user_message: str) -> ConversationResult:
        if not user_message or not user_message.strip() or len(user_message) > 1_000:
            return self._failed_result("invalid_user_message")
        timing = _ConversationTimingRecorder(self.budget)
        try:
            definitions = await self.tools.list_tools()
        except (RuntimeError, ValueError):
            return self._unavailable_result("tool_registry_unavailable")
        exposed = {definition.name for definition in definitions if definition.name in self._READ_TOOLS}
        catalogue = tuple(_tool_definition_for_model(definition.name, definition.description) for definition in definitions if definition.name in exposed)
        if not catalogue:
            return self._unavailable_result("no_read_tools_available")

        started = timing.started
        traces: list[ToolTrace] = []
        observed_person_ids: set[str] = set()
        observed_asset_ids: set[str] = set()
        call_fingerprints: set[str] = set()
        calls_by_tool: dict[str, int] = {}
        total_calls = 0
        stop_reason: str | None = None

        for round_number in range(1, self.budget.max_rounds + 1):
            if self._deadline_reached(started):
                stop_reason = "execution_time_budget_exhausted"
                traces.append(self._budget_trace(round_number, stop_reason))
                break
            planner_started, planner_remaining = timing.start_stage()
            try:
                decision = await self.llm_provider.decide(
                    user_message=user_message.strip(),
                    tools=catalogue,
                    trace=tuple(trace.for_model() for trace in traces),
                    budget=self.budget,
                )
            except LLMProviderError as exc:
                timing.finish_stage(
                    stage="planner",
                    started=planner_started,
                    remaining_budget_before_ms=planner_remaining,
                    round_number=round_number,
                    outcome="llm_provider_error",
                )
                return self._finalize_unavailable_or_failed(traces, str(exc), timing=timing.snapshot(finalizer_started=False))
            except (RuntimeError, ValueError, TypeError):
                timing.finish_stage(
                    stage="planner",
                    started=planner_started,
                    remaining_budget_before_ms=planner_remaining,
                    round_number=round_number,
                    outcome="failed",
                )
                return self._finalize_unavailable_or_failed(
                    traces, "llm_provider_failed", timing=timing.snapshot(finalizer_started=False)
                )
            timing.finish_stage(
                stage="planner",
                started=planner_started,
                remaining_budget_before_ms=planner_remaining,
                round_number=round_number,
                outcome="completed",
            )

            if len(decision.tool_calls) > self.budget.max_tool_calls_per_round:
                traces.append(self._rejected_trace(round_number, "agent_decision", "too_many_tool_calls_in_round"))
                decision = LLMDecision(decision.tool_calls[: self.budget.max_tool_calls_per_round], decision.finalize)

            if decision.finalize and not decision.tool_calls:
                break
            if not decision.tool_calls:
                stop_reason = "agent_returned_no_tool_calls"
                break

            for proposed_call in decision.tool_calls:
                if total_calls >= self.budget.max_tool_calls:
                    stop_reason = "tool_call_budget_exhausted"
                    traces.append(self._budget_trace(round_number, stop_reason))
                    break
                total_calls += 1
                tool_started, tool_remaining = timing.start_stage()
                trace = await self._execute_call(
                    trace_id=f"trace-{len(traces) + 1}",
                    round_number=round_number,
                    proposed=proposed_call,
                    exposed=exposed,
                    calls_by_tool=calls_by_tool,
                    call_fingerprints=call_fingerprints,
                    observed_person_ids=observed_person_ids,
                    observed_asset_ids=observed_asset_ids,
                )
                timing.finish_stage(
                    stage="tool",
                    started=tool_started,
                    remaining_budget_before_ms=tool_remaining,
                    round_number=round_number,
                    tool=proposed_call.tool,
                    outcome=trace.status.value,
                )
                traces.append(trace)
                self._observe_ids(trace, observed_person_ids, observed_asset_ids)
            if stop_reason is not None:
                break
            if decision.finalize:
                break
        else:
            stop_reason = "reasoning_round_budget_exhausted"
            traces.append(self._budget_trace(self.budget.max_rounds, stop_reason))

        return await self._finalize(
            user_message=user_message.strip(),
            traces=traces,
            observed_asset_ids=observed_asset_ids,
            stop_reason=stop_reason,
            timing=timing,
        )

    async def _execute_call(
        self,
        *,
        trace_id: str,
        round_number: int,
        proposed: LLMToolCall,
        exposed: set[str],
        calls_by_tool: dict[str, int],
        call_fingerprints: set[str],
        observed_person_ids: set[str],
        observed_asset_ids: set[str],
    ) -> ToolTrace:
        if proposed.tool not in self._READ_TOOLS or proposed.tool not in exposed:
            return self._rejected_trace(round_number, proposed.tool, "unknown_or_unavailable_tool", trace_id)
        if calls_by_tool.get(proposed.tool, 0) >= self.budget.max_same_tool_calls:
            return self._rejected_trace(round_number, proposed.tool, "same_tool_budget_exhausted", trace_id)
        fingerprint = _fingerprint(proposed.tool, proposed.input)
        if fingerprint in call_fingerprints:
            return self._rejected_trace(round_number, proposed.tool, "repeated_tool_call", trace_id)
        try:
            result = await self._dispatch(proposed, observed_person_ids, observed_asset_ids)
        except ValueError as exc:
            return self._rejected_trace(round_number, proposed.tool, f"invalid_tool_input:{exc}", trace_id)
        except RuntimeError:
            return self._failed_trace(round_number, proposed.tool, "tool_dispatch_failed", trace_id)
        calls_by_tool[proposed.tool] = calls_by_tool.get(proposed.tool, 0) + 1
        call_fingerprints.add(fingerprint)
        return _trace_from_tool_result(trace_id, round_number, proposed.tool, result, self.budget.max_result_items)

    async def _dispatch(
        self, proposed: LLMToolCall, observed_person_ids: set[str], observed_asset_ids: set[str]
    ) -> ToolResult[object]:
        data = proposed.input
        if proposed.tool == "conversational_search":
            return await self.tools.conversational_search(ConversationalSearchInput(_bounded_string(data, "query", 500), limit=20))
        if proposed.tool == "search_person":
            return await self.tools.search_person(PersonSearchInput(_bounded_string(data, "name", 120)))
        if proposed.tool == "search_smart_for_person":
            person_id = _bounded_string(data, "person_id", 255, allowed_keys={"query", "person_id"})
            if person_id not in observed_person_ids:
                raise ValueError("person_id_not_observed")
            return await self.tools.search_smart_for_person(
                ComposedSmartSearchInput(
                    _bounded_string(data, "query", 500, allowed_keys={"query", "person_id"}),
                    person_id,
                    page=1,
                    size=20,
                )
            )
        if proposed.tool == "list_albums":
            _require_empty_input(data)
            return await self.tools.list_albums(ListAlbumsInput())
        if proposed.tool == "list_people":
            _require_empty_input(data)
            return await self.tools.list_people(ListPeopleInput(page=1, size=20))
        if proposed.tool == "get_asset_context":
            asset_id = _bounded_string(data, "asset_id", 255)
            if asset_id not in observed_asset_ids:
                raise ValueError("asset_id_not_observed")
            return await self.tools.get_asset_context(AssetContextInput(asset_id))
        raise ValueError("unsupported_tool")

    async def _finalize(
        self,
        *,
        user_message: str,
        traces: list[ToolTrace],
        observed_asset_ids: set[str],
        stop_reason: str | None,
        timing: _ConversationTimingRecorder,
    ) -> ConversationResult:
        finalizer_started, finalizer_remaining = timing.start_stage()
        try:
            final = await self.llm_provider.finalize(
                user_message=user_message,
                trace=tuple(trace.for_model() for trace in traces),
                budget=self.budget,
            )
        except LLMProviderError as exc:
            timing.finish_stage(
                stage="finalizer",
                started=finalizer_started,
                remaining_budget_before_ms=finalizer_remaining,
                outcome="llm_provider_error",
            )
            return self._finalize_unavailable_or_failed(
                traces, str(exc), stop_reason, timing=timing.snapshot(finalizer_started=True)
            )
        except (RuntimeError, ValueError, TypeError):
            timing.finish_stage(
                stage="finalizer",
                started=finalizer_started,
                remaining_budget_before_ms=finalizer_remaining,
                outcome="failed",
            )
            return self._finalize_unavailable_or_failed(
                traces, "llm_provider_failed", stop_reason, timing=timing.snapshot(finalizer_started=True)
            )
        timing.finish_stage(
            stage="finalizer",
            started=finalizer_started,
            remaining_budget_before_ms=finalizer_remaining,
            outcome="completed",
        )

        available_refs = {trace.trace_id for trace in traces if trace.status in {ConversationTraceStatus.AVAILABLE, ConversationTraceStatus.EMPTY}}
        facts = _validated_claims(final.facts, available_refs, self.budget.max_evidence_references)
        inferences = _validated_claims(final.inferences, available_refs, self.budget.max_evidence_references)
        recommendation = _validated_claim(final.recommendation, available_refs, self.budget.max_evidence_references)
        action = await self._persist_valid_suggestion(final.album_suggestion, traces, observed_asset_ids, available_refs)
        status, reason = _conversation_status(traces, stop_reason)
        if action is None and final.album_suggestion is not None and status is ConversationStatus.COMPLETED:
            status, reason = ConversationStatus.PARTIAL, "invalid_or_unavailable_album_suggestion"
        answer = final.answer.strip()[:2000] if final.answer.strip() else _fallback_answer(status, traces, reason)
        return ConversationResult(
            status, answer, facts, inferences, recommendation, tuple(traces), action, reason, self.budget,
            timing.snapshot(finalizer_started=True),
        )

    async def _persist_valid_suggestion(
        self,
        suggestion: LLMAlbumSuggestion | None,
        traces: list[ToolTrace],
        observed_asset_ids: set[str],
        available_refs: set[str],
    ) -> DurableActionRecord | None:
        if suggestion is None or self.durable_actions is None:
            return None
        if not _valid_refs(suggestion.evidence_refs, available_refs, self.budget.max_evidence_references):
            return None
        unique_asset_ids = tuple(sorted(set(suggestion.asset_ids)))
        if not unique_asset_ids or len(unique_asset_ids) > 100 or any(asset_id not in observed_asset_ids for asset_id in unique_asset_ids):
            return None
        try:
            selected_traces = [trace for trace in traces if trace.trace_id in suggestion.evidence_refs]
            evidence = tuple(item for trace in selected_traces for item in trace.evidence)[:20]
            if not evidence:
                return None
            typed_suggestion = self.tools.suggest_album(
                AlbumSuggestionInput(
                    title=suggestion.title.strip(),
                    asset_ids=unique_asset_ids,
                    evidence=evidence,
                    explanation=suggestion.explanation.strip(),
                    uncertainty=suggestion.uncertainty.strip(),
                )
            )
            if typed_suggestion.status is not ToolResultStatus.AVAILABLE or typed_suggestion.data is None:
                return None
            return await self.durable_actions.create_album_proposal(
                parameters=self.tools.propose_create_album(typed_suggestion.data).parameters,
                evidence=typed_suggestion.data.evidence,
                explanation=typed_suggestion.data.explanation,
            )
        except ValueError:
            return None

    def _observe_ids(self, trace: ToolTrace, person_ids: set[str], asset_ids: set[str]) -> None:
        person_ids.update(_strings(trace.result.get("person_ids")))
        asset_ids.update(_strings(trace.result.get("asset_ids")))

    def _deadline_reached(self, started: float) -> bool:
        return time.monotonic() - started >= self.budget.max_execution_seconds

    def _failed_result(self, reason: str) -> ConversationResult:
        return ConversationResult(ConversationStatus.FAILED, _fallback_answer(ConversationStatus.FAILED, [], reason), (), (), None, (), None, reason, self.budget)

    def _unavailable_result(self, reason: str) -> ConversationResult:
        return ConversationResult(ConversationStatus.UNAVAILABLE, _fallback_answer(ConversationStatus.UNAVAILABLE, [], reason), (), (), None, (), None, reason, self.budget)

    def _finalize_unavailable_or_failed(
        self,
        traces: list[ToolTrace],
        reason: str,
        stop_reason: str | None = None,
        timing: ConversationTiming | None = None,
    ) -> ConversationResult:
        status = ConversationStatus.PARTIAL if traces else ConversationStatus.UNAVAILABLE
        combined_reason = stop_reason or reason
        return ConversationResult(
            status, _fallback_answer(status, traces, combined_reason), (), (), None, tuple(traces), None,
            combined_reason, self.budget, timing,
        )

    def _rejected_trace(self, round_number: int, tool: str, reason: str, trace_id: str | None = None) -> ToolTrace:
        return ToolTrace(trace_id or f"trace-{round_number}-{tool}-{uuid_fragment(len(tool))}", round_number, tool, ConversationTraceStatus.REJECTED, "curator", self._VERSION, 0, False, reason, {}, ())

    def _failed_trace(self, round_number: int, tool: str, reason: str, trace_id: str | None = None) -> ToolTrace:
        return ToolTrace(trace_id or f"trace-{round_number}-{tool}-{uuid_fragment(len(tool))}", round_number, tool, ConversationTraceStatus.FAILED, "curator", self._VERSION, 0, False, reason, {}, ())

    def _budget_trace(self, round_number: int, reason: str) -> ToolTrace:
        return ToolTrace(f"trace-{round_number}-budget-{uuid_fragment(round_number)}", round_number, "budget", ConversationTraceStatus.BUDGET_EXHAUSTED, "curator", self._VERSION, 0, False, reason, {}, ())


class _ResponseTooLarge(Exception):
    pass


async def _read_limited(response: httpx.Response, max_bytes: int) -> bytes:
    content_length = response.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > max_bytes:
                raise _ResponseTooLarge
        except ValueError:
            raise _ResponseTooLarge from None
    chunks = bytearray()
    async for chunk in response.aiter_bytes():
        if len(chunks) + len(chunk) > max_bytes:
            raise _ResponseTooLarge
        chunks.extend(chunk)
    return bytes(chunks)


def _parse_decision(payload: dict[str, object]) -> LLMDecision:
    if set(payload) == {"tool", "input", "finalize"}:
        tool_calls: object = [{"tool": payload["tool"], "input": payload["input"]}]
    else:
        tool_calls = payload.get("tool_calls")
    finalize = payload.get("finalize")
    if not isinstance(tool_calls, list) or not isinstance(finalize, bool):
        raise LLMProviderError("llm_malformed_decision")
    calls: list[LLMToolCall] = []
    for item in tool_calls:
        if not isinstance(item, dict) or set(item) != {"tool", "input"}:
            raise LLMProviderError("llm_malformed_decision")
        name, input_value = item.get("tool"), item.get("input")
        if not isinstance(name, str) or not isinstance(input_value, dict):
            raise LLMProviderError("llm_malformed_decision")
        if any(value is not None and not isinstance(value, str) for value in input_value.values()):
            raise LLMProviderError("llm_malformed_decision")
        calls.append(LLMToolCall(name, {key: value for key, value in input_value.items() if isinstance(value, str)}))
    return LLMDecision(tuple(calls), finalize)


def _parse_final(payload: dict[str, object]) -> LLMFinalAnswer:
    required = {"answer", "facts", "inferences", "recommendation", "album_suggestion"}
    if set(payload) != required or not isinstance(payload["answer"], str):
        raise LLMProviderError("llm_malformed_final")
    facts = _parse_claims(payload["facts"])
    inferences = _parse_claims(payload["inferences"])
    recommendation = _parse_claim(payload["recommendation"])
    suggestion = _parse_suggestion(payload["album_suggestion"])
    return LLMFinalAnswer(payload["answer"], facts, inferences, recommendation, suggestion)


def _parse_claims(value: object) -> tuple[LLMClaim, ...]:
    if not isinstance(value, list) or len(value) > 20:
        raise LLMProviderError("llm_malformed_final")
    return tuple(_parse_claim(item) for item in value if item is not None)


def _parse_claim(value: object) -> LLMClaim | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"text", "evidence_refs"}:
        raise LLMProviderError("llm_malformed_final")
    text, refs = value.get("text"), value.get("evidence_refs")
    if not isinstance(text, str) or not text.strip() or len(text) > 1000 or not isinstance(refs, list):
        raise LLMProviderError("llm_malformed_final")
    if not all(isinstance(reference, str) and reference for reference in refs):
        raise LLMProviderError("llm_malformed_final")
    return LLMClaim(text.strip(), tuple(refs))


def _parse_suggestion(value: object) -> LLMAlbumSuggestion | None:
    if value is None:
        return None
    expected = {"title", "asset_ids", "evidence_refs", "explanation", "uncertainty"}
    if not isinstance(value, dict) or set(value) != expected:
        raise LLMProviderError("llm_malformed_final")
    title, asset_ids, evidence_refs, explanation, uncertainty = (
        value.get("title"),
        value.get("asset_ids"),
        value.get("evidence_refs"),
        value.get("explanation"),
        value.get("uncertainty"),
    )
    if not all(isinstance(item, str) and item.strip() for item in (title, explanation, uncertainty)):
        raise LLMProviderError("llm_malformed_final")
    if not isinstance(asset_ids, list) or not isinstance(evidence_refs, list):
        raise LLMProviderError("llm_malformed_final")
    if not all(isinstance(item, str) and item for item in asset_ids + evidence_refs):
        raise LLMProviderError("llm_malformed_final")
    return LLMAlbumSuggestion(title.strip(), tuple(asset_ids), tuple(evidence_refs), explanation.strip(), uncertainty.strip())


def _trace_from_tool_result(trace_id: str, round_number: int, tool: str, result: ToolResult[object], max_items: int) -> ToolTrace:
    serialized, count, asset_ids, person_ids, truncated = _serialize_tool_data(result.data, max_items)
    if asset_ids:
        serialized["asset_ids"] = list(asset_ids)
    if person_ids:
        serialized["person_ids"] = list(person_ids)
    if result.status is ToolResultStatus.AVAILABLE:
        trace_status = ConversationTraceStatus.EMPTY if count == 0 else ConversationTraceStatus.AVAILABLE
    elif result.status is ToolResultStatus.UNAVAILABLE:
        trace_status = ConversationTraceStatus.UNAVAILABLE
    elif result.status is ToolResultStatus.FAILED:
        trace_status = ConversationTraceStatus.FAILED
    else:
        trace_status = ConversationTraceStatus.REJECTED
    evidence = tuple(
        SuggestionEvidence(
            kind=f"tool:{tool}:{item.signal}",
            source=item.source,
            source_version=item.source_version,
            reference=trace_id,
            summary=f"{tool} returned {trace_status.value}; signal={item.signal}; present={item.signal_present}; truncated={truncated}",
        )
        for item in result.evidence[:20]
    )
    return ToolTrace(
        trace_id,
        round_number,
        tool,
        trace_status,
        result.provenance.source,
        result.provenance.source_version,
        count,
        truncated,
        result.error_reason,
        serialized,
        evidence,
    )


def _serialize_tool_data(data: object | None, max_items: int) -> tuple[dict[str, object], int, tuple[str, ...], tuple[str, ...], bool]:
    if data is None:
        return {}, 0, (), (), False
    if isinstance(data, PersonSearchOutput):
        matches = tuple(data.matches[:max_items])
        return (
            {"people": [{"person_id": item.person_id, "display_name": item.display_name} for item in matches]},
            len(matches),
            (),
            tuple(item.person_id for item in matches),
            len(data.matches) > len(matches),
        )
    if isinstance(data, ComposedSmartSearchOutput):
        ids = tuple(data.page.asset_ids[:max_items])
        return (
            {"query_type": data.page.query_type, "total": data.page.total, "next_page": data.page.next_page},
            len(ids),
            ids,
            (),
            data.page.next_page is not None or len(data.page.asset_ids) > len(ids),
        )
    if isinstance(data, AlbumListOutput):
        albums = tuple(data.albums[:max_items])
        return (
            {"albums": [{"album_id": item.album_id, "asset_count": item.asset_count, "is_shared": item.is_shared} for item in albums]},
            len(albums),
            (),
            (),
            len(data.albums) > len(albums),
        )
    if isinstance(data, PeopleListOutput):
        people = tuple(data.page.people[:max_items])
        return (
            {"people": [{"person_id": item.person_id, "display_name": item.display_name} for item in people], "has_next_page": data.page.has_next_page},
            len(people),
            (),
            tuple(item.person_id for item in people),
            data.page.has_next_page or len(data.page.people) > len(people),
        )
    if isinstance(data, AssetContextOutput):
        context = data.context
        return (
            {
                "asset_context": {
                    "asset_id": context.asset_id,
                    "date_time": context.date_time,
                    "people_ids": list(context.people_ids),
                    "stack_id": context.stack_id,
                    "album_ids": list(context.album_ids),
                    "is_favorite": context.is_favorite,
                    "is_archived": context.is_archived,
                    "rating": context.rating,
                    "media_type": context.media_type,
                }
            },
            1,
            (context.asset_id,),
            tuple(context.people_ids),
            False,
        )
    if isinstance(data, ConversationalSearchOutput):
        execution = data.execution
        asset_ids = tuple(item.asset_id for item in execution.results[:max_items])
        truncated = any(signal.truncated for signal in execution.signals)
        return (
            {
                "query_status": execution.status.value,
                "result_count": len(execution.results),
                "combination": execution.combination,
                "reason": execution.reason,
            },
            len(asset_ids),
            asset_ids,
            (),
            truncated or execution.status.value == "partial" or len(execution.results) > len(asset_ids),
        )
    return {}, 0, (), (), False


def _tool_definition_for_model(name: str, description: str) -> dict[str, object]:
    schemas: dict[str, dict[str, object]] = {
        "conversational_search": {"query": "non-empty string, max 500 chars"},
        "search_person": {"name": "non-empty string, max 120 chars"},
        "search_smart_for_person": {
            "query": "non-empty string, max 500 chars",
            "person_id": "person ID returned by search_person or list_people",
        },
        "list_albums": {},
        "list_people": {},
        "get_asset_context": {"asset_id": "asset ID returned by a prior tool result"},
    }
    return {"name": name, "description": description, "input_schema": schemas.get(name, {})}


def _bounded_string(
    payload: dict[str, object], key: str, max_length: int, *, allowed_keys: set[str] | None = None
) -> str:
    if set(payload) != (allowed_keys or {key}) or not isinstance(payload.get(key), str):
        raise ValueError(f"{key}_schema")
    value = str(payload[key]).strip()
    if not value or len(value) > max_length:
        raise ValueError(f"{key}_bounds")
    return value


def _require_empty_input(payload: dict[str, object]) -> None:
    if payload:
        raise ValueError("tool_input_must_be_empty")


def _fingerprint(name: str, payload: dict[str, object]) -> str:
    try:
        return f"{name}:{json.dumps(payload, sort_keys=True, separators=(",", ":"))}"
    except (TypeError, ValueError):
        return f"{name}:nonserializable"


def _strings(value: object | None) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(item for item in value if isinstance(item, str) and item)


def _valid_refs(refs: tuple[str, ...], available: set[str], max_refs: int) -> bool:
    return bool(refs) and len(refs) <= max_refs and set(refs).issubset(available)


def _validated_claims(claims: tuple[LLMClaim, ...], available: set[str], max_refs: int) -> tuple[LLMClaim, ...]:
    return tuple(claim for claim in claims if _valid_refs(claim.evidence_refs, available, max_refs))


def _validated_claim(claim: LLMClaim | None, available: set[str], max_refs: int) -> LLMClaim | None:
    return claim if claim is not None and _valid_refs(claim.evidence_refs, available, max_refs) else None


def _conversation_status(traces: list[ToolTrace], stop_reason: str | None) -> tuple[ConversationStatus, str | None]:
    if stop_reason is not None:
        return ConversationStatus.PARTIAL, stop_reason
    statuses = {trace.status for trace in traces}
    if ConversationTraceStatus.FAILED in statuses or ConversationTraceStatus.REJECTED in statuses:
        return ConversationStatus.PARTIAL, "one_or_more_tool_calls_failed_or_rejected"
    if ConversationTraceStatus.UNAVAILABLE in statuses:
        return ConversationStatus.PARTIAL if ConversationTraceStatus.AVAILABLE in statuses or ConversationTraceStatus.EMPTY in statuses else ConversationStatus.UNAVAILABLE, "one_or_more_tools_unavailable"
    if not traces:
        return ConversationStatus.PARTIAL, "no_research_performed"
    return ConversationStatus.COMPLETED, None


def _fallback_answer(status: ConversationStatus, traces: list[ToolTrace], reason: str | None) -> str:
    if status is ConversationStatus.UNAVAILABLE:
        return "The configured reasoning or read capability is unavailable, so I could not complete this request."
    if status is ConversationStatus.FAILED:
        return "I could not process this request safely."
    if status is ConversationStatus.PARTIAL:
        return "I completed only bounded partial research; review the tool trace and evidence before relying on a broader conclusion."
    return f"I completed bounded research using {len(traces)} typed tool result(s)."


def _claim_to_dict(claim: LLMClaim) -> dict[str, object]:
    return {"text": claim.text, "evidence_refs": list(claim.evidence_refs)}


def uuid_fragment(seed: int) -> str:
    return f"{seed:04d}-{int(datetime.now(UTC).timestamp() * 1000000) % 1_000_000:06d}"
