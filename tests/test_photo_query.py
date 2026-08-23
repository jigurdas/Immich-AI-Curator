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
        composed_smart_assets: IntelligenceSignal[ImmichSmartSearchPage] | None = None,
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
        self.composed_smart_assets = composed_smart_assets or IntelligenceSignal.available(
            ImmichSmartSearchPage(query_type="text_person", asset_ids=(), next_page=None, total=0),
            signal_present=False,
        )
        self.people_calls: list[str] = []
        self.person_asset_calls: list[tuple[str, int, int]] = []
        self.smart_calls: list[tuple[str, int, int]] = []
        self.composed_smart_calls: list[tuple[str, str, int, int]] = []

    async def search_people(self, name: str):
        self.people_calls.append(name)
        return self.people

    async def search_assets_by_person(self, person_id: str, page: int = 1, size: int = 50):
        self.person_asset_calls.append((person_id, page, size))
        return self.person_assets

    async def search_text(self, query: str, page: int = 1, size: int = 50):
        self.smart_calls.append((query, page, size))
        return self.smart_assets

    async def search_text_for_person(self, query: str, person_id: str, page: int = 1, size: int = 50):
        self.composed_smart_calls.append((query, person_id, page, size))
        return self.composed_smart_assets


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


def smart_assets(*asset_ids: str, total: int | None = None, next_page: int | None = None, query_type: str = "text"):
    return IntelligenceSignal.available(
        ImmichSmartSearchPage(
            query_type=query_type,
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
async def test_person_and_semantic_use_server_composed_smart_search_without_independent_candidate_retrieval() -> None:
    provider = StubIntelligenceProvider(
        people=person_match(),
        person_assets=person_assets("person-only-candidate"),
        smart_assets=smart_assets("global-smart-candidate"),
        composed_smart_assets=smart_assets("desired-asset", "desired-asset", query_type="text_person"),
    )

    result = await PhotoQueryService(provider).execute("Find Andrii in front of a red Subaru", limit=3)

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.combination == "server_side_person_constrained"
    assert [asset.asset_id for asset in result.results] == ["desired-asset"]
    assert provider.people_calls == ["Andrii"]
    assert provider.composed_smart_calls == [("red Subaru", "person-1", 1, 10)]
    assert provider.person_asset_calls == []
    assert provider.smart_calls == []
    assert result.signals[0].person_id is None
    assert result.signals[1].strategy == "server_side_person_constrained"
    assert result.signals[1].person_constraint == "Andrii"
    assert result.signals[1].request_count == 1
    assert "constrained to person 'Andrii'" in result.explanation


@pytest.mark.asyncio
async def test_composed_query_finds_person_asset_absent_from_first_global_smart_candidates_without_intersection() -> None:
    provider = StubIntelligenceProvider(
        people=person_match(),
        person_assets=person_assets("desired-person-asset"),
        smart_assets=smart_assets(*(f"global-{index}" for index in range(10))),
        composed_smart_assets=smart_assets("desired-person-asset", query_type="text_person"),
    )

    result = await PhotoQueryService(provider).execute("find Andrii near red car")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert [asset.asset_id for asset in result.results] == ["desired-person-asset"]
    assert provider.person_asset_calls == []
    assert provider.smart_calls == []
    assert provider.composed_smart_calls == [("red car", "person-1", 1, 10)]


@pytest.mark.asyncio
async def test_empty_composed_result_is_available_empty_without_non_existence_claim() -> None:
    provider = StubIntelligenceProvider(people=person_match(), composed_smart_assets=smart_assets(query_type="text_person"))

    result = await PhotoQueryService(provider).execute("find Andrii near red Subaru")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.combination == "server_side_person_constrained"
    assert result.results == ()
    assert "No matching result was returned by Immich Smart Search" in result.explanation
    assert "no photo exists" not in result.explanation
    assert provider.person_asset_calls == []
    assert provider.smart_calls == []


@pytest.mark.asyncio
async def test_person_only_query_preserves_person_metadata_path() -> None:
    provider = StubIntelligenceProvider(people=person_match(), person_assets=person_assets("asset-1"))

    result = await PhotoQueryService(provider).execute("show Andrii")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.combination == "person_only"
    assert [asset.asset_id for asset in result.results] == ["asset-1"]
    assert provider.person_asset_calls == [("person-1", 1, 10)]
    assert provider.composed_smart_calls == []


@pytest.mark.asyncio
async def test_semantic_only_query_preserves_unconstrained_smart_search_path() -> None:
    provider = StubIntelligenceProvider(smart_assets=smart_assets("asset-2"))

    result = await PhotoQueryService(provider).execute("search red Subaru")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.combination == "semantic_only"
    assert [asset.asset_id for asset in result.results] == ["asset-2"]
    assert provider.smart_calls == [("red Subaru", 1, 10)]
    assert provider.composed_smart_calls == []


@pytest.mark.asyncio
async def test_person_not_found_is_explicit_and_does_not_call_smart_search() -> None:
    provider = StubIntelligenceProvider(people=IntelligenceSignal.available((), signal_present=False))

    result = await PhotoQueryService(provider).execute("find Andrii near red Subaru")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.combination == "person_not_found"
    assert result.results == ()
    assert result.signals[0].error_reason == "person_not_found"
    assert provider.composed_smart_calls == []
    assert provider.smart_calls == []
    assert provider.person_asset_calls == []


@pytest.mark.asyncio
async def test_ambiguous_person_is_explicit_and_does_not_fall_back_to_global_smart_search() -> None:
    provider = StubIntelligenceProvider(
        people=IntelligenceSignal.available(
            (
                ImmichPersonMatch(person_id="person-1", display_name="Andrii"),
                ImmichPersonMatch(person_id="person-2", display_name="Andrii"),
            )
        ),
        smart_assets=smart_assets("would-be-global-fallback"),
    )

    result = await PhotoQueryService(provider).execute("find Andrii near red Subaru")

    assert result.status is PhotoQueryStatus.UNAVAILABLE
    assert result.results == ()
    assert result.signals[0].error_reason == "ambiguous_person_match"
    assert provider.composed_smart_calls == []
    assert provider.smart_calls == []
    assert provider.person_asset_calls == []


@pytest.mark.asyncio
async def test_composed_smart_failure_is_failed_and_never_falls_back_to_person_metadata() -> None:
    provider = StubIntelligenceProvider(
        people=person_match(),
        person_assets=person_assets("would-be-person-fallback"),
        composed_smart_assets=IntelligenceSignal.failed("timeout"),
    )

    result = await PhotoQueryService(provider).execute("find Andrii in front of red Subaru")

    assert result.status is PhotoQueryStatus.FAILED
    assert result.results == ()
    assert result.signals[1].signal == "smart_search"
    assert result.signals[1].error_reason == "timeout"
    assert provider.person_asset_calls == []
    assert provider.smart_calls == []


@pytest.mark.asyncio
async def test_person_resolution_failure_is_failed_and_never_falls_back_to_global_smart_search() -> None:
    provider = StubIntelligenceProvider(
        people=IntelligenceSignal.failed("request_failed"),
        smart_assets=smart_assets("would-be-global-fallback"),
    )

    result = await PhotoQueryService(provider).execute("find Andrii in front of red Subaru")

    assert result.status is PhotoQueryStatus.FAILED
    assert result.results == ()
    assert result.signals[0].error_reason == "request_failed"
    assert provider.composed_smart_calls == []
    assert provider.smart_calls == []
    assert provider.person_asset_calls == []


@pytest.mark.asyncio
async def test_no_person_match_is_available_empty_for_person_only() -> None:
    provider = StubIntelligenceProvider(people=IntelligenceSignal.available((), signal_present=False))

    result = await PhotoQueryService(provider).execute("find Andrii")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.to_dict()["count"] == 0
    assert result.signals[0].status.value == "available"
    assert result.signals[0].error_reason == "person_not_found"
    assert result.to_dict()["unavailable_signals"] == []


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
