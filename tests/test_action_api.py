from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace

from fastapi.testclient import TestClient

from immich_ai_curator.api.routes import get_analysis_service, require_api_key
from immich_ai_curator.main import app
from immich_ai_curator.services.analysis import AnalysisService
from immich_ai_curator.services.mutations import (
    AlbumMutationResult,
    MutationAdapterResult,
    MutationCapabilities,
    MutationCapability,
)
from immich_ai_curator.services.storage import InMemoryStorageProvider


@dataclass
class FakeMutationProvider:
    calls: list[object] = field(default_factory=list)

    async def get_mutation_capabilities(self) -> MutationCapabilities:
        return MutationCapabilities("immich", "3.x", frozenset({MutationCapability.ALBUM_CREATE}))

    async def create_album(self, request) -> MutationAdapterResult:
        self.calls.append(request)
        return MutationAdapterResult(True, AlbumMutationResult("album-1", request.album_name, len(request.asset_ids), None))


def action_payload() -> dict[str, object]:
    return {
        "album_name": "Kyiv 2023",
        "asset_ids": ["asset-1", "asset-2"],
        "description": "A reviewable action",
        "evidence": [
            {
                "kind": "immich_smart_search",
                "source": "immich",
                "source_version": "3.x",
                "reference": "bounded-query",
                "summary": "Bounded evidence only.",
            }
        ],
        "explanation": "Create an album only after explicit confirmation.",
    }


def make_client(monkeypatch):
    saved_overrides = dict(app.dependency_overrides)
    monkeypatch.setenv("IMMICH_AI_CURATOR_API_KEY", "curator-test-key")
    provider = FakeMutationProvider()
    service = AnalysisService(
        settings=SimpleNamespace(service=SimpleNamespace(enable_demo_reasoning=False)),
        storage=InMemoryStorageProvider(),
        mutation_provider=provider,
    )
    app.dependency_overrides[get_analysis_service] = lambda: service
    return TestClient(app), provider, saved_overrides


def restore_overrides(saved_overrides) -> None:
    app.dependency_overrides.clear()
    app.dependency_overrides.update(saved_overrides)


def test_action_endpoints_require_existing_api_key(monkeypatch) -> None:
    client, provider, saved_overrides = make_client(monkeypatch)
    app.dependency_overrides.pop(require_api_key, None)
    try:
        assert client.post("/api/actions/albums", json=action_payload()).status_code == 401
        assert client.get("/api/actions/not-created").status_code == 401
        assert client.post("/api/actions/not-created/confirm").status_code == 401
        assert client.post("/api/actions/not-created/reject").status_code == 401
        assert provider.calls == []
    finally:
        restore_overrides(saved_overrides)


def test_action_api_requires_persisted_proposal_and_reject_never_executes(monkeypatch) -> None:
    client, provider, saved_overrides = make_client(monkeypatch)
    headers = {"X-API-Key": "curator-test-key"}
    try:
        created = client.post("/api/actions/albums", headers=headers, json=action_payload())
        assert created.status_code == 201
        action_id = created.json()["action_id"]
        assert created.json()["status"] == "awaiting_confirmation"
        assert provider.calls == []

        fetched = client.get(f"/api/actions/{action_id}", headers=headers)
        rejected = client.post(f"/api/actions/{action_id}/reject", headers=headers)
        after_reject = client.post(f"/api/actions/{action_id}/confirm", headers=headers)

        assert fetched.status_code == 200
        assert rejected.json()["status"] == "rejected"
        assert after_reject.json()["status"] == "rejected"
        assert provider.calls == []
    finally:
        restore_overrides(saved_overrides)


def test_action_api_confirm_executes_once_and_forbids_arbitrary_transport_fields(monkeypatch) -> None:
    client, provider, saved_overrides = make_client(monkeypatch)
    headers = {"X-API-Key": "curator-test-key"}
    try:
        forbidden = {**action_payload(), "url": "https://not-immich.example", "confirmed": True, "method": "DELETE"}
        assert client.post("/api/actions/albums", headers=headers, json=forbidden).status_code == 422
        assert provider.calls == []

        created = client.post("/api/actions/albums", headers=headers, json=action_payload())
        action_id = created.json()["action_id"]
        confirmed = client.post(f"/api/actions/{action_id}/confirm", headers=headers)
        repeated = client.post(f"/api/actions/{action_id}/confirm", headers=headers)

        assert confirmed.status_code == 200
        assert confirmed.json()["status"] == "succeeded"
        assert confirmed.json()["result"]["album_id"] == "album-1"
        assert repeated.status_code == 200
        assert repeated.json()["status"] == "succeeded"
        assert len(provider.calls) == 1
        assert client.post("/api/tools/create_album", headers=headers).status_code == 404
    finally:
        restore_overrides(saved_overrides)
