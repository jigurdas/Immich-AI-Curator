from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from immich_ai_curator.services.analysis import AnalysisService
from immich_ai_curator.services.asset_provider import AssetProvider
from immich_ai_curator.services.immich_asset_service import ImmichAssetProvider

router = APIRouter(prefix="/api", tags=["core"])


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
    payload: dict[str, Any] | None = None,
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> dict[str, object]:
    asset_id = None
    if payload:
        asset_id = payload.get("asset_id") or payload.get("assetId")

    if not asset_id:
        raise HTTPException(status_code=400, detail="asset_id is required")

    result = await analysis_service.analyze_asset(str(asset_id), payload=payload)
    if not result:
        raise HTTPException(status_code=500, detail="Analysis failed")
    return result


@router.post("/analysis/{asset_id}")
async def analyze_asset(
    asset_id: str,
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> dict[str, object]:
    return await analysis_service.analyze_asset(asset_id, payload={"asset_id": asset_id})


@router.get("/facts/{asset_id}")
def get_facts(
    asset_id: str,
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> dict[str, object]:
    result = analysis_service.get_facts(asset_id)
    if not result["facts"]:
        raise HTTPException(status_code=404, detail="No facts found")
    return result


@router.get("/recommendations/{asset_id}")
def get_recommendations(
    asset_id: str,
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> dict[str, object]:
    result = analysis_service.get_recommendation(asset_id)
    if not result["recommendation"]:
        raise HTTPException(status_code=404, detail="No recommendation found")
    return result


@router.get("/explanation/{asset_id}")
def get_explanation(
    asset_id: str,
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> dict[str, object]:
    result = analysis_service.get_explanation(asset_id)
    if not result["explanation"]["facts"]:
        raise HTTPException(status_code=404, detail="No explanation found")
    return result


@router.get("/statistics")
def statistics(analysis_service: AnalysisService = Depends(get_analysis_service)) -> dict[str, int]:
    return {"assets_analyzed": 0, "active_plugins": len(analysis_service.settings.plugins.enabled)}
