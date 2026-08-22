import pytest

from immich_ai_curator.plugins.duplicate_detector import DuplicateDetectorPlugin


@pytest.mark.asyncio
async def test_duplicate_detector_finds_exact_content_match() -> None:
    result = await DuplicateDetectorPlugin().run(
        {
            "asset_id": "asset-1",
            "asset_bytes": b"same-content",
            "duplicate_candidates": [{"asset_id": "asset-2", "bytes": b"same-content"}],
        }
    )

    assert result["status"] == "complete"
    assert result["is_duplicate"] is True
    assert result["similarity_score"] == 1.0
    assert result["duplicate_group"] == ["asset-1", "asset-2"]


@pytest.mark.asyncio
async def test_duplicate_detector_does_not_claim_analysis_without_bytes() -> None:
    result = await DuplicateDetectorPlugin().run({"asset_id": "asset-1"})

    assert result["status"] == "unavailable"
    assert result["is_duplicate"] is False
    assert result["similarity_score"] == 0.0
