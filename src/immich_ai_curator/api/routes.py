import os
import secrets
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Path
from pydantic import BaseModel, Field

from immich_ai_curator.services.analysis import AnalysisService
from immich_ai_curator.services.asset_provider import AssetProvider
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


@router.post("/query", response_model=PhotoQueryResponse)
async def query_photos(
    request: PhotoQueryRequest,
    analysis_service: AnalysisService = Depends(get_analysis_service),
    _: None = Depends(require_api_key),
) -> dict[str, object]:
    return await analysis_service.query_photos(request.query, limit=request.limit)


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
