from __future__ import annotations

import pytest

from immich_ai_curator.services.intelligence import (
    ImmichPersonAssetSearchPage,
    ImmichPersonMatch,
    ImmichSmartSearchPage,
    IntelligenceSignal,
)
from immich_ai_curator.services.photo_query import PhotoQueryParser, PhotoQueryService, PhotoQueryStatus


class StubIntelligenceProvider:
    def __init__(
        self,
        *,
        people: IntelligenceSignal[tuple[ImmichPersonMatch, ...]] | None = None,
        person_assets: IntelligenceSignal[ImmichPersonAssetSearchPage] | None = None,
        smart_assets: IntelligenceSignal[ImmichSmartSearchPage] | None = None,
    ) -> None:
        self.people = people or IntelligenceSignal.available(())
        self.person_assets = person_assets or IntelligenceSignal.available(
            ImmichPersonAssetSearchPage(person_id="person-1", asset_ids=(), next_page=None, total=0),
            signal_present=False,
        )
        self.smart_assets = smart_assets or IntelligenceSignal.available(
            ImmichSmartSearchPage(query_type="text", asset_ids=(), next_page=None, total=0),
            signal_present=False,
        )
        self.people_calls: list[str] = []
        self.person_asset_calls: list[tuple[str, int, int]] = []
        self.smart_calls: list[tuple[str, int, int]] = []

    async def search_people(self, name: str):
        self.people_calls.append(name)
        return self.people

    async def search_assets_by_person(self, person_id: str, page: int = 1, size: int = 50):
        self.person_asset_calls.append((person_id, page, size))
        return self.person_assets

    async def search_text(self, query: str, page: int = 1, size: int = 50):
        self.smart_calls.append((query, page, size))
        return self.smart_assets


def person_match(name: str = "Andrii", person_id: str = "person-1") -> IntelligenceSignal[tuple[ImmichPersonMatch, ...]]:
    return IntelligenceSignal.available((ImmichPersonMatch(person_id=person_id, display_name=name),))


def person_assets(*asset_ids: str, total: int | None = None, next_page: int | None = None):
    return IntelligenceSignal.available(
        ImmichPersonAssetSearchPage(
            person_id="person-1",
            asset_ids=asset_ids,
            next_page=next_page,
            total=total if total is not None else len(asset_ids),
        ),
        signal_present=bool(asset_ids),
    )


def smart_assets(*asset_ids: str, total: int | None = None, next_page: int | None = None):
    return IntelligenceSignal.available(
        ImmichSmartSearchPage(
            query_type="text",
            asset_ids=asset_ids,
            next_page=next_page,
            total=total if total is not None else len(asset_ids),
        ),
        signal_present=bool(asset_ids),
    )


@pytest.mark.parametrize(
    ("query", "person", "semantic"),
    [
        ("Find Andrii in front of a red Subaru", "Andrii", "red Subaru"),
        ("Find Andrii in front of a red Subaru.", "Andrii", "red Subaru"),
        ("  find   andrii   near   the red Subaru  ", "Andrii", "red Subaru"),
        ("show Andrii", "Andrii", None),
        ("search red Subaru", None, "red Subaru"),
    ],
)
def test_parser_supports_only_explicit_deterministic_patterns(query: str, person: str | None, semantic: str | None) -> None:
    parsed = PhotoQueryParser.parse(query)

    assert parsed is not None
    assert parsed.person_name == person
    assert parsed.semantic_query == semantic


@pytest.mark.parametrize("query", ["", "find", "Andrii red Subaru", "what happened in Kyiv?"])
def test_parser_rejects_unsupported_or_empty_queries(query: str) -> None:
    assert PhotoQueryParser.parse(query) is None


@pytest.mark.asyncio
async def test_intersection_is_deterministic_deduplicated_and_explainable() -> None:
    provider = StubIntelligenceProvider(
        people=person_match(),
        person_assets=person_assets("asset-c", "asset-b", "asset-b", "asset-a", total=8, next_page=2),
        smart_assets=smart_assets("asset-z", "asset-b", "asset-b", "asset-a", total=4),
    )

    result = await PhotoQueryService(provider).execute("Find Andrii in front of a red Subaru", limit=3)

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.combination == "intersection"
    assert [asset.asset_id for asset in result.results] == ["asset-a", "asset-b"]
    assert all(len(asset.signals) == 2 for asset in result.results)
    payload = result.to_dict()
    assert payload["signals"][0]["truncated"] is True
    assert "intersecting 3 assets matching person 'Andrii' and 3 assets matching Smart Search query 'red Subaru'" in payload["explanation"]["summary"]
    assert provider.people_calls == ["Andrii"]
    assert provider.person_asset_calls == [("person-1", 1, 3)]
    assert provider.smart_calls == [("red Subaru", 1, 3)]


@pytest.mark.asyncio
async def test_zero_overlap_is_a_completed_empty_intersection() -> None:
    provider = StubIntelligenceProvider(
        people=person_match(),
        person_assets=person_assets("asset-person"),
        smart_assets=smart_assets("asset-scene"),
    )

    result = await PhotoQueryService(provider).execute("find Andrii near red Subaru")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.combination == "intersection"
    assert result.results == ()
    assert "Found 0 assets after intersecting" in result.explanation


@pytest.mark.asyncio
async def test_person_only_query_never_claims_semantic_matching() -> None:
    provider = StubIntelligenceProvider(people=person_match(), person_assets=person_assets("asset-1"))

    result = await PhotoQueryService(provider).execute("show Andrii")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.combination == "person_only"
    assert [asset.asset_id for asset in result.results] == ["asset-1"]
    assert "Smart Search" not in result.explanation
    assert len(result.signals) == 1


@pytest.mark.asyncio
async def test_semantic_only_query_never_claims_person_matching() -> None:
    provider = StubIntelligenceProvider(smart_assets=smart_assets("asset-2"))

    result = await PhotoQueryService(provider).execute("search red Subaru")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.combination == "semantic_only"
    assert [asset.asset_id for asset in result.results] == ["asset-2"]
    assert "person constraint" not in result.explanation
    assert len(result.signals) == 1


@pytest.mark.asyncio
async def test_person_only_fallback_reports_unavailable_semantic_without_false_claim() -> None:
    provider = StubIntelligenceProvider(
        people=person_match(),
        person_assets=person_assets("asset-1", "asset-2"),
        smart_assets=IntelligenceSignal.unavailable("embedding_unavailable"),
    )

    result = await PhotoQueryService(provider).execute("find Andrii in front of red Subaru")

    assert result.status is PhotoQueryStatus.PARTIAL
    assert result.combination == "person_only"
    assert [asset.asset_id for asset in result.results] == ["asset-1", "asset-2"]
    assert result.signals[1].used is False
    assert "Smart Search constraint was not evaluated because embedding_unavailable" in result.explanation
    assert result.to_dict()["unavailable_signals"][0]["signal"] == "smart_search"


@pytest.mark.asyncio
async def test_semantic_only_fallback_reports_failed_person_without_false_claim() -> None:
    provider = StubIntelligenceProvider(
        people=IntelligenceSignal.failed("request_failed"),
        smart_assets=smart_assets("asset-2"),
    )

    result = await PhotoQueryService(provider).execute("find Andrii in front of red Subaru")

    assert result.status is PhotoQueryStatus.PARTIAL
    assert result.combination == "semantic_only"
    assert result.signals[0].used is False
    assert "person constraint was not evaluated because request_failed" in result.explanation
    assert result.to_dict()["failed_signals"][0]["signal"] == "person"


@pytest.mark.asyncio
async def test_no_person_match_is_available_empty_not_unavailable() -> None:
    provider = StubIntelligenceProvider(people=IntelligenceSignal.available((), signal_present=False))

    result = await PhotoQueryService(provider).execute("find Andrii")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.to_dict()["count"] == 0
    assert result.signals[0].status.value == "available"
    assert result.signals[0].error_reason == "person_not_found"
    assert result.to_dict()["unavailable_signals"] == []


@pytest.mark.asyncio
async def test_ambiguous_person_does_not_invent_a_person_match() -> None:
    provider = StubIntelligenceProvider(
        people=IntelligenceSignal.available(
            (
                ImmichPersonMatch(person_id="person-1", display_name="Andrii"),
                ImmichPersonMatch(person_id="person-2", display_name="Andrii"),
            )
        )
    )

    result = await PhotoQueryService(provider).execute("find Andrii")

    assert result.status is PhotoQueryStatus.UNAVAILABLE
    assert result.results == ()
    assert result.signals[0].used is False
    assert result.signals[0].error_reason == "ambiguous_person_match"
    assert provider.person_asset_calls == []


@pytest.mark.asyncio
async def test_unsupported_query_has_typed_honest_response() -> None:
    result = await PhotoQueryService(StubIntelligenceProvider()).execute("what happened in Kyiv?")

    assert result.status is PhotoQueryStatus.UNSUPPORTED_QUERY
    assert result.parsed_query is None
    assert result.results == ()
    assert "Supported patterns" in result.explanation


@pytest.mark.asyncio
async def test_limit_is_bounded_at_service_boundary() -> None:
    with pytest.raises(ValueError, match="between 1 and 100"):
        await PhotoQueryService(StubIntelligenceProvider()).execute("search red Subaru", limit=101)
