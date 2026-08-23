from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from immich_ai_curator.adapters.immich.intelligence_v3 import ImmichV3IntelligenceAdapter
from immich_ai_curator.config import ImmichConfig
from immich_ai_curator.services.analysis import AnalysisService
from immich_ai_curator.services.intelligence import (
    IntelligenceCapability,
    IntelligenceSignal,
    SignalStatus,
)
from immich_ai_curator.services.storage import InMemoryStorageProvider


def test_intelligence_default_timeout_is_conservative_for_bounded_remote_search(monkeypatch) -> None:
    monkeypatch.delenv("IMMICH_INTELLIGENCE_TIMEOUT_SECONDS", raising=False)
    monkeypatch.setenv("IMMICH_URL", "https://immich.example/api")
    monkeypatch.setenv("IMMICH_API_KEY", "test-key")

    assert ImmichConfig.from_env().intelligence_timeout_seconds == 15.0


def test_intelligence_limits_are_configurable_from_env(monkeypatch) -> None:
    monkeypatch.setenv("IMMICH_URL", "https://immich.example/api")
    monkeypatch.setenv("IMMICH_API_KEY", "test-key")
    monkeypatch.setenv("IMMICH_INTELLIGENCE_TIMEOUT_SECONDS", "2.5")
    monkeypatch.setenv("IMMICH_INTELLIGENCE_MAX_RESPONSE_BYTES", "2048")

    config = ImmichConfig.from_env()

    assert config.intelligence_timeout_seconds == 2.5
    assert config.intelligence_max_response_bytes == 2048


@pytest.mark.parametrize(
    "values",
    [
        {"intelligence_timeout_seconds": 0},
        {"intelligence_timeout_seconds": -1},
        {"intelligence_max_response_bytes": 0},
    ],
)
def test_invalid_intelligence_limits_are_rejected(values: dict[str, int]) -> None:
    with pytest.raises(ValidationError):
        ImmichConfig(**values)


def test_signal_states_distinguish_empty_available_from_unavailable_and_failed() -> None:
    empty = IntelligenceSignal.available((), signal_present=False)
    unavailable = IntelligenceSignal.unavailable("embedding_unavailable")
    failed = IntelligenceSignal.failed("timeout")

    assert empty.status is SignalStatus.AVAILABLE
    assert empty.signal_present is False
    assert empty.data == ()
    assert empty.error_reason is None
    assert unavailable.status is SignalStatus.UNAVAILABLE
    assert unavailable.signal_present is None
    assert unavailable.data is None
    assert failed.status is SignalStatus.FAILED
    assert failed.signal_present is None
    assert failed.data is None


@pytest.mark.asyncio
async def test_adapter_declares_closed_read_capabilities_without_transport() -> None:
    adapter = ImmichV3IntelligenceAdapter("https://immich.example/api", "test-key")

    capabilities = await adapter.get_capabilities()

    assert capabilities.source == "immich"
    assert capabilities.source_version == "3.x"
    assert capabilities.supports(IntelligenceCapability.CONVERSATIONAL_QUERY)
    assert capabilities.supports(IntelligenceCapability.PERSON_CONSTRAINED_SMART_SEARCH)
    assert capabilities.supports(IntelligenceCapability.ALBUM_LIST)
    assert "create_album" not in {capability.value for capability in capabilities.supported}


@pytest.mark.asyncio
async def test_adapter_rejects_invalid_search_input_before_transport() -> None:
    adapter = ImmichV3IntelligenceAdapter("https://immich.example/api", "test-key")

    with pytest.raises(ValueError, match="query is required"):
        await adapter.search_text("  ")
    with pytest.raises(ValueError, match="asset_id is required"):
        await adapter.search_by_asset("")
    with pytest.raises(ValueError, match="page must be positive"):
        await adapter.search_text("travel", page=0)
    with pytest.raises(ValueError, match="size must be between 1 and 1000"):
        await adapter.search_text("travel", size=1001)
    with pytest.raises(ValueError, match="query is required"):
        await adapter.search_text_for_person("  ", "person-1")
    with pytest.raises(ValueError, match="person_id is required"):
        await adapter.search_text_for_person("travel", "")
    with pytest.raises(ValueError, match="page must be positive"):
        await adapter.search_text_for_person("travel", "person-1", page=0)


def test_analysis_service_keeps_intelligence_provider_lazy_and_injected() -> None:
    sentinel = object()
    settings = SimpleNamespace(
        service=SimpleNamespace(enable_demo_reasoning=False),
        plugins=SimpleNamespace(enabled=[], disabled=[]),
        thresholds=SimpleNamespace(confidence_min=0.55),
    )
    service = AnalysisService(settings=settings, storage=InMemoryStorageProvider(), intelligence_provider=sentinel)

    assert service.get_immich_intelligence_provider() is sentinel
    assert service.get_curator_tool_service().provider is sentinel
