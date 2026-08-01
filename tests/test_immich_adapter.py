import os
from types import SimpleNamespace

import httpx
import pytest

from immich_ai_curator.adapters.immich.client import ImmichClient
from immich_ai_curator.adapters.immich.exceptions import (
    ImmichAuthenticationError,
    ImmichNotFoundError,
    ImmichTimeoutError,
)
from immich_ai_curator.adapters.immich.mapper import map_immich_asset
from immich_ai_curator.config import load_config
from immich_ai_curator.services.analysis import AnalysisService
from immich_ai_curator.services.asset_provider import AssetProvider


def test_successful_asset_retrieval(monkeypatch) -> None:
    def fake_get(url, headers=None, timeout=None):
        class Response:
            def __init__(self):
                self.status_code = 200
                self._payload = {"id": "asset-1", "originalFileName": "IMG_001.jpg", "type": "IMAGE"}

            def raise_for_status(self):
                return None

            def json(self):
                return self._payload

        return Response()

    monkeypatch.setattr("immich_ai_curator.adapters.immich.client.httpx.get", fake_get)
    client = ImmichClient(base_url="http://immich.test/api", api_key="secret")

    asset = client.get_asset("asset-1")

    assert asset["id"] == "asset-1"
    assert asset["originalFileName"] == "IMG_001.jpg"


def test_invalid_api_key(monkeypatch) -> None:
    def fake_get(url, headers=None, timeout=None):
        class Response:
            status_code = 401

            def raise_for_status(self):
                raise httpx.HTTPStatusError("unauthorized", request=httpx.Request("GET", url), response=httpx.Response(401, request=httpx.Request("GET", url)))

        return Response()

    monkeypatch.setattr("immich_ai_curator.adapters.immich.client.httpx.get", fake_get)
    client = ImmichClient(base_url="http://immich.test/api", api_key="bad")

    with pytest.raises(ImmichAuthenticationError):
        client.get_asset("asset-2")


def test_asset_not_found(monkeypatch) -> None:
    def fake_get(url, headers=None, timeout=None):
        class Response:
            status_code = 404

            def raise_for_status(self):
                raise httpx.HTTPStatusError("not found", request=httpx.Request("GET", url), response=httpx.Response(404, request=httpx.Request("GET", url)))

        return Response()

    monkeypatch.setattr("immich_ai_curator.adapters.immich.client.httpx.get", fake_get)
    client = ImmichClient(base_url="http://immich.test/api", api_key="secret")

    with pytest.raises(ImmichNotFoundError):
        client.get_asset("missing")


def test_timeout(monkeypatch) -> None:
    def fake_get(url, headers=None, timeout=None):
        raise httpx.TimeoutException("timed out")

    monkeypatch.setattr("immich_ai_curator.adapters.immich.client.httpx.get", fake_get)
    client = ImmichClient(base_url="http://immich.test/api", api_key="secret")

    with pytest.raises(ImmichTimeoutError):
        client.get_asset("asset-3")


def test_mapper_correctness() -> None:
    payload = {"id": "asset-1", "originalFileName": "IMG_001.jpg", "type": "IMAGE", "isFavorite": True}
    asset = map_immich_asset(payload)

    assert asset.id == "asset-1"
    assert asset.original_file_name == "IMG_001.jpg"
    assert asset.asset_type == "IMAGE"
    assert asset.favorite is True


@pytest.mark.asyncio
async def test_adapter_isolation(monkeypatch) -> None:
    class FakeAssetProvider(AssetProvider):
        def fetch_asset(self, asset_id: str) -> dict:
            return {"id": asset_id, "originalFileName": "IMG_001.jpg", "type": "IMAGE"}

    settings = SimpleNamespace(
        plugins=SimpleNamespace(enabled=[]),
        thresholds=SimpleNamespace(confidence_min=0.55),
    )
    service = AnalysisService(settings=settings, asset_provider=FakeAssetProvider())

    result = await service.analyze_asset("asset-4")

    assert result["asset"]["id"] == "asset-4"


def test_config_reads_env_values(monkeypatch) -> None:
    monkeypatch.setenv("IMMICH_URL", "http://immich-env.test/api")
    monkeypatch.setenv("IMMICH_API_KEY", "env-secret")
    config = load_config(path="/tmp/does-not-exist")

    assert config.immich.api_base_url == "http://immich-env.test/api"
    assert config.immich.api_key == "env-secret"


@pytest.mark.skipif(not os.getenv("IMMICH_URL") and not os.getenv("IMMICH_API_BASE_URL"), reason="Immich integration not configured")
def test_real_immich_integration_smoke() -> None:
    config = load_config(path="/tmp/does-not-exist")
    client = ImmichClient(base_url=config.immich.api_base_url, api_key=config.immich.api_key)

    asset = client.get_asset("1")
    assert asset["id"]
