from types import SimpleNamespace

from fastapi.testclient import TestClient

from immich_ai_curator.api.routes import get_analysis_service, require_api_key
from immich_ai_curator.main import app
from immich_ai_curator.services.analysis import AnalysisService
from immich_ai_curator.services.asset_provider import AssetProvider


class FakeAssetProvider(AssetProvider):
    def fetch_asset(self, asset_id: str) -> dict:
        return {"id": asset_id, "originalFileName": "IMG_001.jpg", "type": "IMAGE"}


test_service = AnalysisService(
    settings=SimpleNamespace(
        service=SimpleNamespace(enable_demo_reasoning=True),
        plugins=SimpleNamespace(enabled=[], disabled=[]),
        thresholds=SimpleNamespace(confidence_min=0.55),
        immich=SimpleNamespace(api_base_url="http://immich.test/api", api_key="secret"),
    ),
    asset_provider=FakeAssetProvider(),
)


app.dependency_overrides[get_analysis_service] = lambda: test_service
app.dependency_overrides[require_api_key] = lambda: None
client = TestClient(app)


def test_vertical_slice_api_exposes_explainable_chain() -> None:
    response = client.post("/api/analyze", json={"asset_id": "asset-1"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["asset_id"] == "asset-1"
    assert payload["recommendation"]["action"] == "review_duplicate"
    assert payload["recommendation"]["confidence"] >= 0.8
    assert payload["explanation"]["facts"]
    assert payload["explanation"]["recommendation"]["action"] == "review_duplicate"

    facts_response = client.get("/api/facts/asset-1")
    assert facts_response.status_code == 200
    assert facts_response.json()["facts"]

    recommendations_response = client.get("/api/recommendations/asset-1")
    assert recommendations_response.status_code == 200
    assert recommendations_response.json()["recommendation"]["action"] == "review_duplicate"

    explanation_response = client.get("/api/explanation/asset-1")
    assert explanation_response.status_code == 200
    assert explanation_response.json()["explanation"]["facts"]


def test_path_analysis_endpoint_uses_injected_service() -> None:
    response = client.post("/api/analysis/asset-2")

    assert response.status_code == 200
    assert response.json()["asset_id"] == "asset-2"


def test_analyze_rejects_non_string_asset_id() -> None:
    response = client.post("/api/analyze", json={"asset_id": 123})

    assert response.status_code == 422


def test_asset_id_has_a_bounded_length() -> None:
    response = client.post("/api/analysis/" + "x" * 256)

    assert response.status_code == 422


def test_protected_endpoint_rejects_missing_api_key(monkeypatch) -> None:
    app.dependency_overrides.pop(require_api_key)
    monkeypatch.setenv("IMMICH_AI_CURATOR_API_KEY", "expected")
    try:
        response = client.post("/api/analysis/asset-3")
        stats_response = client.get("/api/statistics")
    finally:
        app.dependency_overrides[require_api_key] = lambda: None

    assert response.status_code == 401
    assert stats_response.status_code == 401
