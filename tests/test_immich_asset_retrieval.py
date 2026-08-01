from types import SimpleNamespace

import pytest

from immich_ai_curator.services.analysis import AnalysisService
from immich_ai_curator.services.asset_provider import AssetProvider


@pytest.mark.asyncio
async def test_analysis_service_uses_immich_asset_metadata(monkeypatch) -> None:
    settings = SimpleNamespace(
        plugins=SimpleNamespace(enabled=[]),
        thresholds=SimpleNamespace(confidence_min=0.55),
        immich=SimpleNamespace(api_base_url="http://immich.test/api", api_key="secret"),
    )

    class FakeAssetProvider(AssetProvider):
        def fetch_asset(self, asset_id: str) -> dict:
            return {"id": asset_id, "originalFileName": "IMG_001.jpg", "type": "IMAGE"}

    service = AnalysisService(settings=settings, asset_provider=FakeAssetProvider())

    result = await service.analyze_asset("asset-123")

    assert result["asset"]["id"] == "asset-123"
    assert result["asset"]["originalFileName"] == "IMG_001.jpg"
    assert result["asset"]["type"] == "IMAGE"
