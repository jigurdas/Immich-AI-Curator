from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace

from fastapi.testclient import TestClient

from immich_ai_curator.api.routes import get_analysis_service, require_api_key
from immich_ai_curator.main import app
from immich_ai_curator.services.analysis import AnalysisService
from immich_ai_curator.services.conversation import LLMClaim, LLMDecision, LLMFinalAnswer, LLMToolCall
from immich_ai_curator.services.intelligence import (
    ImmichPersonMatch,
    IntelligenceCapabilities,
    IntelligenceCapability,
    IntelligenceSignal,
)
from immich_ai_curator.services.mutations import (
    AlbumMutationResult,
    MutationAdapterResult,
    MutationCapabilities,
    MutationCapability,
)
from immich_ai_curator.services.storage import InMemoryStorageProvider


@dataclass
class ApiReadProvider:
    async def get_capabilities(self) -> IntelligenceCapabilities:
        return IntelligenceCapabilities("immich", "3.x", frozenset({IntelligenceCapability.PERSON_SEARCH}))

    async def search_people(self, name: str):
        return IntelligenceSignal.available((ImmichPersonMatch("person-1", "Andrii"),))


@dataclass
class ApiMutationProvider:
    calls: list[object] = field(default_factory=list)

    async def get_mutation_capabilities(self) -> MutationCapabilities:
        return MutationCapabilities("immich", "3.x", frozenset({MutationCapability.ALBUM_CREATE}))

    async def create_album(self, request) -> MutationAdapterResult:
        self.calls.append(request)
        return MutationAdapterResult(True, AlbumMutationResult("album-1", request.album_name, len(request.asset_ids), None))


@dataclass
class ApiLLM:
    async def decide(self, **kwargs) -> LLMDecision:
        return LLMDecision((LLMToolCall("search_person", {"name": "Andrii"}),), True)

    async def finalize(self, **kwargs) -> LLMFinalAnswer:
        return LLMFinalAnswer(
            "I found a bounded person match.",
            (LLMClaim("Immich returned a person match.", ("trace-1",)),),
            (),
            None,
            None,
        )


def make_client(monkeypatch):
    saved_overrides = dict(app.dependency_overrides)
    monkeypatch.setenv("IMMICH_AI_CURATOR_API_KEY", "conversation-test-key")
    mutation = ApiMutationProvider()
    service = AnalysisService(
        settings=SimpleNamespace(service=SimpleNamespace(enable_demo_reasoning=False)),
        storage=InMemoryStorageProvider(),
        intelligence_provider=ApiReadProvider(),
        mutation_provider=mutation,
        llm_provider=ApiLLM(),
    )
    app.dependency_overrides[get_analysis_service] = lambda: service
    return TestClient(app), mutation, saved_overrides


def restore_overrides(saved_overrides) -> None:
    app.dependency_overrides.clear()
    app.dependency_overrides.update(saved_overrides)


def test_conversation_api_requires_auth_and_forbids_untyped_fields(monkeypatch) -> None:
    client, mutation, saved_overrides = make_client(monkeypatch)
    app.dependency_overrides.pop(require_api_key, None)
    try:
        assert client.post("/api/conversations", json={"message": "Find Andrii"}).status_code == 401
        assert mutation.calls == []
    finally:
        restore_overrides(saved_overrides)


def test_conversation_api_returns_typed_evidence_response_without_mutation(monkeypatch) -> None:
    client, mutation, saved_overrides = make_client(monkeypatch)
    headers = {"X-API-Key": "conversation-test-key"}
    try:
        forbidden = client.post(
            "/api/conversations",
            headers=headers,
            json={"message": "Find Andrii", "tool": "create_album", "confirmed": True},
        )
        response = client.post("/api/conversations", headers=headers, json={"message": "Find Andrii"})

        assert forbidden.status_code == 422
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "completed"
        assert payload["tool_trace"][0]["tool"] == "search_person"
        assert payload["facts"][0]["evidence_refs"] == ["trace-1"]
        assert payload["action"] is None
        assert mutation.calls == []
        assert client.post("/api/tools/search_person", headers=headers).status_code == 404
    finally:
        restore_overrides(saved_overrides)
