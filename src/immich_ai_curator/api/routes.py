import os
import secrets
from functools import lru_cache
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field

from immich_ai_curator.services.analysis import AnalysisService
from immich_ai_curator.services.asset_provider import AssetProvider
from immich_ai_curator.services.curator_tools import CreateAlbumActionParameters, SuggestionEvidence
from immich_ai_curator.services.durable_actions import DurableActionRecord
from immich_ai_curator.services.immich_asset_service import ImmichAssetProvider

router = APIRouter(prefix="/api", tags=["core"])


class AnalyzeRequest(BaseModel):
    asset_id: str = Field(min_length=1, max_length=255)
    duplicate_candidate_ids: list[str] = Field(default_factory=list, max_length=100)


class DuplicateDiscoveryRequest(BaseModel):
    page_size: int = Field(default=100, ge=1, le=1000)
    run_id: str = Field(default="default", min_length=1, max_length=128)
    max_assets: int | None = Field(default=None, ge=1, le=100000)
    resume: bool = True


class PhotoQueryRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=50, ge=1, le=100)


class ActionEvidenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(min_length=1, max_length=100)
    source: str = Field(min_length=1, max_length=100)
    source_version: str = Field(min_length=1, max_length=100)
    reference: str = Field(min_length=1, max_length=255)
    summary: str = Field(min_length=1, max_length=500)


class CreateAlbumActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    album_name: str = Field(min_length=1, max_length=255)
    asset_ids: list[str] = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    evidence: list[ActionEvidenceRequest] = Field(min_length=1, max_length=20)
    explanation: str = Field(min_length=1, max_length=1000)


class CreateAlbumActionParametersResponse(BaseModel):
    album_name: str
    asset_ids: list[str]
    description: str | None


class ActionEvidenceResponse(BaseModel):
    kind: str
    source: str
    source_version: str
    reference: str
    summary: str


class AlbumMutationResultResponse(BaseModel):
    album_id: str
    album_name: str
    asset_count: int
    created_at: str | None


class ActionResponse(BaseModel):
    action_id: str
    action_type: Literal["create_album"]
    status: Literal[
        "proposed",
        "awaiting_confirmation",
        "confirmed",
        "executing",
        "succeeded",
        "failed",
        "rejected",
        "expired",
    ]
    created_at: str
    updated_at: str
    expires_at: str | None
    requested_by: str | None
    parameters: CreateAlbumActionParametersResponse
    affected_asset_count: int
    evidence: list[ActionEvidenceResponse]
    explanation: str
    confirmation_required: bool
    confirmed_at: str | None
    executed_at: str | None
    failure_reason: str | None
    provider: str
    provider_version: str
    result: AlbumMutationResultResponse | None


class ConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=1000)


class ConversationClaimResponse(BaseModel):
    text: str
    evidence_refs: list[str]


class ConversationTraceResponse(BaseModel):
    trace_id: str
    round: int
    tool: str
    status: Literal["available", "empty", "unavailable", "failed", "rejected", "budget_exhausted"]
    source: str
    source_version: str
    result_count: int
    truncated: bool
    error_reason: str | None
    result: dict[str, Any]
    evidence: list[ActionEvidenceResponse]


class ConversationBudgetResponse(BaseModel):
    max_rounds: int
    max_tool_calls: int
    max_same_tool_calls: int
    max_tool_calls_per_round: int
    max_result_items: int
    max_evidence_references: int
    max_execution_seconds: float


class ConversationTimingStageResponse(BaseModel):
    stage: Literal["planner", "tool", "finalizer"]
    duration_ms: int
    remaining_budget_before_ms: int
    round: int | None
    tool: str | None
    outcome: str


class ConversationTimingResponse(BaseModel):
    total_duration_ms: int
    execution_budget_ms: int
    finalizer_started: bool
    stages: list[ConversationTimingStageResponse]


class ConversationResponse(BaseModel):
    status: Literal["completed", "partial", "unavailable", "failed"]
    answer: str
    facts: list[ConversationClaimResponse]
    inferences: list[ConversationClaimResponse]
    recommendation: ConversationClaimResponse | None
    tool_trace: list[ConversationTraceResponse]
    action: ActionResponse | None
    reason: str | None
    budget: ConversationBudgetResponse
    timing: ConversationTimingResponse | None


class ParsedPhotoQueryResponse(BaseModel):
    person_name: str | None
    semantic_query: str | None


class QuerySignalResponse(BaseModel):
    signal: Literal["person", "smart_search"]
    status: Literal["available", "unavailable", "failed"]
    source: str
    source_version: str
    requested_value: str
    count: int | None
    total_count: int | None
    limit: int
    truncated: bool
    used: bool
    pages_examined: int
    page_budget: int
    examined_candidates: int
    candidate_budget: int
    unique_candidates: int
    request_count: int
    stop_reason: str | None
    failed_page: int | None
    error_reason: str | None
    person_id: str | None
    person_name: str | None
    strategy: str | None
    person_constraint: str | None


class QueryAssetResponse(BaseModel):
    asset_id: str
    signals: list[QuerySignalResponse]


class QueryExplanationResponse(BaseModel):
    summary: str
    combination: Literal[
        "intersection", "person_only", "semantic_only", "server_side_person_constrained", "person_not_found"
    ] | None


class PhotoQueryResponse(BaseModel):
    status: Literal["completed", "partial", "unsupported_query", "unavailable", "failed"]
    query: str
    normalized_query: str
    parsed_query: ParsedPhotoQueryResponse | None
    results: list[QueryAssetResponse]
    count: int
    explanation: QueryExplanationResponse
    signals: list[QuerySignalResponse]
    unavailable_signals: list[QuerySignalResponse]
    failed_signals: list[QuerySignalResponse]
    reason: str | None


AssetId = Annotated[str, Path(min_length=1, max_length=255)]
ActionId = Annotated[str, Path(min_length=1, max_length=255)]


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected_key = os.getenv("IMMICH_AI_CURATOR_API_KEY")
    if not expected_key:
        raise HTTPException(status_code=503, detail="API authentication is not configured")
    if not x_api_key or not secrets.compare_digest(x_api_key, expected_key):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


def create_analysis_service(asset_provider: AssetProvider | None = None) -> AnalysisService:
    provider = asset_provider or ImmichAssetProvider()
    return AnalysisService(asset_provider=provider)


@lru_cache(maxsize=1)
def get_analysis_service() -> AnalysisService:
    return create_analysis_service()


@router.get("/health")
def health() -> dict[str, object]:
    return {"status": "ok", "service": "immich-ai-curator"}


@router.post("/analyze")
async def analyze(
    payload: AnalyzeRequest | None = None,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    asset_id = None
    if payload:
        asset_id = payload.asset_id

    if not asset_id:
        raise HTTPException(status_code=400, detail="asset_id is required")

    result = await analysis_service.analyze_asset(asset_id, payload=payload.model_dump() if payload else None)
    if not result:
        raise HTTPException(status_code=500, detail="Analysis failed")
    return result


@router.post("/conversations", response_model=ConversationResponse)
async def converse(
    request: ConversationRequest,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    return await analysis_service.converse(request.message)


@router.post("/query", response_model=PhotoQueryResponse)
async def query_photos(
    request: PhotoQueryRequest,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    return await analysis_service.query_photos(request.query, limit=request.limit)


def _action_response(action: DurableActionRecord) -> dict[str, object]:
    return action.to_dict()


@router.post("/actions/albums", response_model=ActionResponse, status_code=201)
async def create_album_action_proposal(
    request: CreateAlbumActionRequest,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    parameters = CreateAlbumActionParameters(
        album_name=request.album_name,
        asset_ids=tuple(request.asset_ids),
        description=request.description,
    )
    evidence = tuple(
        SuggestionEvidence(
            kind=item.kind,
            source=item.source,
            source_version=item.source_version,
            reference=item.reference,
            summary=item.summary,
        )
        for item in request.evidence
    )
    action = await analysis_service.get_durable_action_service().create_album_proposal(
        parameters,
        evidence=evidence,
        explanation=request.explanation,
    )
    return _action_response(action)


@router.get("/actions/{action_id}", response_model=ActionResponse)
def get_action(
    action_id: ActionId,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    action = analysis_service.get_durable_action_service().get_action(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return _action_response(action)


@router.post("/actions/{action_id}/confirm", response_model=ActionResponse)
async def confirm_action(
    action_id: ActionId,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    action = await analysis_service.get_durable_action_service().confirm_action(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return _action_response(action)


@router.post("/actions/{action_id}/reject", response_model=ActionResponse)
def reject_action(
    action_id: ActionId,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    action = analysis_service.get_durable_action_service().reject_action(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return _action_response(action)


@router.post("/duplicates/discover")
async def discover_duplicates(
    request: DuplicateDiscoveryRequest | None = None,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    page_size = request.page_size if request else 100
    run_id = request.run_id if request else "default"
    max_assets = request.max_assets if request else None
    resume = request.resume if request else True
    return await analysis_service.discover_duplicates(
        page_size=page_size,
        run_id=run_id,
        max_assets=max_assets,
        resume=resume,
    )


@router.post("/analysis/{asset_id}")
async def analyze_asset(
    asset_id: AssetId,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    return await analysis_service.analyze_asset(asset_id, payload={"asset_id": asset_id})


@router.get("/facts/{asset_id}")
def get_facts(
    asset_id: AssetId,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    result = analysis_service.get_facts(asset_id)
    if not result["facts"]:
        raise HTTPException(status_code=404, detail="No facts found")
    return result


@router.get("/recommendations/{asset_id}")
def get_recommendations(
    asset_id: AssetId,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    result = analysis_service.get_recommendation(asset_id)
    if not result["recommendation"]:
        raise HTTPException(status_code=404, detail="No recommendation found")
    return result


@router.get("/explanation/{asset_id}")
def get_explanation(
    asset_id: AssetId,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    result = analysis_service.get_explanation(asset_id)
    if not result["explanation"]["facts"]:
        raise HTTPException(status_code=404, detail="No explanation found")
    return result


@router.get("/statistics")
def statistics(
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, int]:
    enabled = set(analysis_service.settings.plugins.enabled)
    disabled = set(getattr(analysis_service.settings.plugins, "disabled", []))
    return {"assets_analyzed": len(analysis_service._results_by_asset), "active_plugins": len(enabled - disabled)}
