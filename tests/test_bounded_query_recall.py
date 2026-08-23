from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from immich_ai_curator.services.intelligence import (
    ImmichPersonAssetSearchPage,
    ImmichPersonMatch,
    ImmichSmartSearchPage,
    IntelligenceSignal,
)
from immich_ai_curator.services.photo_query import PhotoQueryService, PhotoQueryStatus


@dataclass
class PagedProvider:
    person_pages: dict[int, IntelligenceSignal[ImmichPersonAssetSearchPage]] = field(default_factory=dict)
    smart_pages: dict[int, IntelligenceSignal[ImmichSmartSearchPage]] = field(default_factory=dict)
    composed_pages: dict[int, IntelligenceSignal[ImmichSmartSearchPage]] = field(default_factory=dict)
    people: IntelligenceSignal[tuple[ImmichPersonMatch, ...]] = field(
        default_factory=lambda: IntelligenceSignal.available((ImmichPersonMatch("person-1", "Andrii"),))
    )
    people_calls: list[str] = field(default_factory=list)
    person_calls: list[tuple[int, int]] = field(default_factory=list)
    smart_calls: list[tuple[int, int]] = field(default_factory=list)
    composed_calls: list[tuple[str, str, int, int]] = field(default_factory=list)

    async def search_people(self, name: str):
        self.people_calls.append(name)
        return self.people

    async def search_assets_by_person(self, person_id: str, page: int = 1, size: int = 50):
        self.person_calls.append((page, size))
        return self.person_pages.get(
            page,
            IntelligenceSignal.available(ImmichPersonAssetSearchPage(person_id, (), None, 0), signal_present=False),
        )

    async def search_text(self, query: str, page: int = 1, size: int = 50):
        self.smart_calls.append((page, size))
        return self.smart_pages.get(
            page,
            IntelligenceSignal.available(ImmichSmartSearchPage("text", (), None, 0), signal_present=False),
        )

    async def search_text_for_person(self, query: str, person_id: str, page: int = 1, size: int = 50):
        self.composed_calls.append((query, person_id, page, size))
        return self.composed_pages.get(
            page,
            IntelligenceSignal.available(ImmichSmartSearchPage("text_person", (), None, 0), signal_present=False),
        )


def person_page(*ids: str, page: int | None = None) -> IntelligenceSignal[ImmichPersonAssetSearchPage]:
    return IntelligenceSignal.available(ImmichPersonAssetSearchPage("person-1", ids, page, None))


def smart_page(*ids: str, page: int | None = None, query_type: str = "text") -> IntelligenceSignal[ImmichSmartSearchPage]:
    return IntelligenceSignal.available(ImmichSmartSearchPage(query_type, ids, page, None))


@pytest.mark.asyncio
async def test_composed_path_finds_page_three_result_without_person_metadata_or_global_smart_pages() -> None:
    provider = PagedProvider(
        person_pages={1: person_page("would-not-be-requested")},
        smart_pages={1: smart_page("global-top-n-only")},
        composed_pages={
            1: smart_page("person-ranked-1", page=2, query_type="text_person"),
            2: smart_page("person-ranked-2", page=3, query_type="text_person"),
            3: smart_page("desired-person-result", query_type="text_person"),
        },
    )

    result = await PhotoQueryService(provider).execute("find Andrii near red car")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.combination == "server_side_person_constrained"
    assert [item.asset_id for item in result.results] == ["desired-person-result", "person-ranked-1", "person-ranked-2"]
    assert provider.people_calls == ["Andrii"]
    assert provider.composed_calls == [
        ("red car", "person-1", 1, 10),
        ("red car", "person-1", 2, 10),
        ("red car", "person-1", 3, 10),
    ]
    assert provider.person_calls == []
    assert provider.smart_calls == []
    assert result.signals[1].pages_examined == 3
    assert result.signals[1].strategy == "server_side_person_constrained"


@pytest.mark.asyncio
async def test_composed_path_dedupes_across_pages_and_orders_results_stably() -> None:
    provider = PagedProvider(
        composed_pages={
            1: smart_page("b", "a", "b", page=2, query_type="text_person"),
            2: smart_page("c", "a", query_type="text_person"),
        }
    )

    result = await PhotoQueryService(provider).execute("find Andrii with red car")

    assert [item.asset_id for item in result.results] == ["a", "b", "c"]
    signal = result.signals[1]
    assert signal.examined_candidates == 5
    assert signal.unique_candidates == 3
    assert provider.person_calls == []
    assert provider.smart_calls == []


@pytest.mark.asyncio
async def test_composed_page_budget_is_explicit_and_never_requests_page_four() -> None:
    provider = PagedProvider(
        composed_pages={
            1: smart_page("a", page=2, query_type="text_person"),
            2: smart_page("b", page=3, query_type="text_person"),
            3: smart_page("c", page=4, query_type="text_person"),
        }
    )

    result = await PhotoQueryService(provider).execute("find Andrii near red car")

    signal = result.signals[1]
    assert result.status is PhotoQueryStatus.COMPLETED
    assert provider.composed_calls == [
        ("red car", "person-1", 1, 10),
        ("red car", "person-1", 2, 10),
        ("red car", "person-1", 3, 10),
    ]
    assert signal.pages_examined == 3
    assert signal.stop_reason == "page_budget_exhausted"
    assert signal.truncated is True
    assert "Results are bounded to the examined server-ranked candidate set and may be incomplete." in result.explanation
    assert "does not prove that no photo exists" not in result.explanation


@pytest.mark.asyncio
async def test_composed_candidate_budget_counts_raw_candidates_and_caps_at_thirty() -> None:
    provider = PagedProvider(
        composed_pages={1: smart_page(*(f"asset-{index}" for index in range(31)), page=2, query_type="text_person")}
    )

    result = await PhotoQueryService(provider).execute("find Andrii near red car")

    signal = result.signals[1]
    assert signal.examined_candidates == 30
    assert signal.unique_candidates == 30
    assert signal.stop_reason == "candidate_budget_exhausted"
    assert signal.truncated is True
    assert provider.composed_calls == [("red car", "person-1", 1, 10)]


@pytest.mark.asyncio
async def test_composed_empty_page_with_continuation_fails_closed() -> None:
    provider = PagedProvider(composed_pages={1: smart_page(page=2, query_type="text_person")})

    result = await PhotoQueryService(provider).execute("find Andrii near red car")

    signal = result.signals[1]
    assert result.status is PhotoQueryStatus.FAILED
    assert result.results == ()
    assert signal.stop_reason == "empty_page_with_continuation"
    assert signal.failed_page == 1
    assert provider.person_calls == []
    assert provider.smart_calls == []


@pytest.mark.asyncio
async def test_composed_repeated_or_non_progressing_next_page_fails_closed() -> None:
    provider = PagedProvider(composed_pages={1: smart_page("a", page=1, query_type="text_person")})

    result = await PhotoQueryService(provider).execute("find Andrii near red car")

    signal = result.signals[1]
    assert result.status is PhotoQueryStatus.FAILED
    assert signal.stop_reason == "repeated_next_page"
    assert provider.composed_calls == [("red car", "person-1", 1, 10)]


@pytest.mark.asyncio
async def test_composed_malformed_next_page_is_typed_failure_not_empty_result() -> None:
    provider = PagedProvider(composed_pages={1: IntelligenceSignal.failed("malformed_next_page")})

    result = await PhotoQueryService(provider).execute("find Andrii near red car")

    signal = result.signals[1]
    assert result.status is PhotoQueryStatus.FAILED
    assert signal.stop_reason == "malformed_next_page"
    assert signal.failed_page == 1
    assert signal.error_reason == "malformed_next_page"
    assert result.results == ()


@pytest.mark.asyncio
async def test_composed_timeout_on_page_two_is_failed_without_person_or_global_fallback() -> None:
    provider = PagedProvider(
        person_pages={1: person_page("would-not-be-requested")},
        smart_pages={1: smart_page("would-not-be-requested")},
        composed_pages={
            1: smart_page("a", page=2, query_type="text_person"),
            2: IntelligenceSignal.failed("timeout"),
        },
    )

    result = await PhotoQueryService(provider).execute("find Andrii near red car")

    signal = result.signals[1]
    assert result.status is PhotoQueryStatus.FAILED
    assert result.results == ()
    assert signal.stop_reason == "page_timeout"
    assert signal.failed_page == 2
    assert provider.person_calls == []
    assert provider.smart_calls == []


@pytest.mark.asyncio
async def test_composed_http_failure_on_page_three_is_failed_without_partial_fallback() -> None:
    provider = PagedProvider(
        composed_pages={
            1: smart_page("a", page=2, query_type="text_person"),
            2: smart_page("b", page=3, query_type="text_person"),
            3: IntelligenceSignal.failed("server_error"),
        }
    )

    result = await PhotoQueryService(provider).execute("find Andrii with red car")

    signal = result.signals[1]
    assert result.status is PhotoQueryStatus.FAILED
    assert result.results == ()
    assert signal.stop_reason == "page_request_failed"
    assert signal.failed_page == 3


@pytest.mark.asyncio
async def test_combined_query_uses_at_most_four_requests_under_existing_global_request_budget() -> None:
    provider = PagedProvider(
        composed_pages={
            1: smart_page("s1", page=2, query_type="text_person"),
            2: smart_page("s2", page=3, query_type="text_person"),
            3: smart_page("s3", page=4, query_type="text_person"),
        }
    )

    result = await PhotoQueryService(provider).execute("find Andrii with red car")

    total_requests = len(provider.people_calls) + len(provider.person_calls) + len(provider.smart_calls) + len(provider.composed_calls)
    assert result.status is PhotoQueryStatus.COMPLETED
    assert total_requests == 4
    assert total_requests <= 7
    assert result.signals[0].request_count == 1
    assert result.signals[1].request_count == 3


@pytest.mark.asyncio
async def test_person_only_and_semantic_only_keep_existing_page_behavior() -> None:
    person_provider = PagedProvider(person_pages={1: person_page("person-only")})
    semantic_provider = PagedProvider(smart_pages={1: smart_page("semantic-only")})

    person_result = await PhotoQueryService(person_provider).execute("find Andrii")
    semantic_result = await PhotoQueryService(semantic_provider).execute("search red car")

    assert person_result.combination == "person_only"
    assert [item.asset_id for item in person_result.results] == ["person-only"]
    assert person_provider.person_calls == [(1, 10)]
    assert person_provider.composed_calls == []
    assert semantic_result.combination == "semantic_only"
    assert [item.asset_id for item in semantic_result.results] == ["semantic-only"]
    assert semantic_provider.smart_calls == [(1, 10)]
    assert semantic_provider.composed_calls == []
