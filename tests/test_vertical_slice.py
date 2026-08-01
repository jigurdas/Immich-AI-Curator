import pytest

from immich_ai_curator.services.vertical_slice import (
    FactValidator,
    MockObservationProvider,
    SemanticMemory,
    SimpleReasoningEngine,
    VerticalSliceService,
)


@pytest.mark.asyncio
async def test_vertical_slice_creates_facts_and_recommendation() -> None:
    provider = MockObservationProvider()
    validator = FactValidator()
    memory = SemanticMemory()
    reasoning = SimpleReasoningEngine()
    service = VerticalSliceService(provider, validator, memory, reasoning)

    result = await service.run(goal="reduce clutter")

    assert result["facts"]
    assert result["recommendation"]["action"] == "review_duplicate"
    assert result["recommendation"]["confidence"] >= 0.8
    assert "duplicate" in result["recommendation"]["explanation"].lower()
    assert memory.get_all()
    assert memory.get_all()[0].statement == "Asset asset-2 appears to be a duplicate of asset-1."
