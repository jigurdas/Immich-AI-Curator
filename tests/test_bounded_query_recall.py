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
    people: IntelligenceSignal[tuple[ImmichPersonMatch, ...]] = field(
        default_factory=lambda: IntelligenceSignal.available((ImmichPersonMatch("person-1", "Andrii"),))
    )
    people_calls: list[str] = field(default_factory=list)
    person_calls: list[tuple[int, int]] = field(default_factory=list)
    smart_calls: list[tuple[int, int]] = field(default_factory=list)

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


def person_page(*ids: str, page: int | None = None) -> IntelligenceSignal[ImmichPersonAssetSearchPage]:
    return IntelligenceSignal.available(ImmichPersonAssetSearchPage("person-1", ids, page, None))


def smart_page(*ids: str, page: int | None = None) -> IntelligenceSignal[ImmichSmartSearchPage]:
    return IntelligenceSignal.available(ImmichSmartSearchPage("text", ids, page, None))


@pytest.mark.asyncio
async def test_overlap_on_person_page_two_is_found_with_bounded_retrieval() -> None:
    provider = PagedProvider(
        person_pages={1: person_page("person-first", page=2), 2: person_page("shared")},
        smart_pages={1: smart_page("shared")},
    )

    result = await PhotoQueryService(provider).execute("find Andrii near red car")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert [item.asset_id for item in result.results] == ["shared"]
    assert result.signals[0].pages_examined == 2
    assert result.signals[0].request_count == 3  # resolution + 2 person pages
    assert provider.person_calls == [(1, 10), (2, 10)]


@pytest.mark.asyncio
async def test_overlap_on_smart_page_three_is_found_with_exact_page_count() -> None:
    provider = PagedProvider(
        person_pages={1: person_page("shared")},
        smart_pages={
            1: smart_page("first", page=2),
            2: smart_page("second", page=3),
            3: smart_page("shared"),
        },
    )

    result = await PhotoQueryService(provider).execute("find Andrii in front of red car")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert [item.asset_id for item in result.results] == ["shared"]
    assert result.signals[1].pages_examined == 3
    assert provider.smart_calls == [(1, 10), (2, 10), (3, 10)]
    assert len(provider.people_calls) + len(provider.person_calls) + len(provider.smart_calls) == 5


@pytest.mark.asyncio
async def test_dedupes_within_and_across_pages_and_orders_results_stably() -> None:
    provider = PagedProvider(
        person_pages={1: person_page("b", "a", "b", page=2), 2: person_page("c", "a")},
        smart_pages={1: smart_page("c", "b", "b", "a")},
    )

    result = await PhotoQueryService(provider).execute("find Andrii with red car")

    assert [item.asset_id for item in result.results] == ["a", "b", "c"]
    assert result.signals[0].examined_candidates == 5
    assert result.signals[0].unique_candidates == 3


@pytest.mark.asyncio
async def test_end_of_results_does_not_request_extra_page() -> None:
    provider = PagedProvider(person_pages={1: person_page("a")})

    result = await PhotoQueryService(provider).execute("find Andrii")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert provider.person_calls == [(1, 10)]
    assert result.signals[0].stop_reason == "end_of_results"
    assert result.signals[0].truncated is False


@pytest.mark.asyncio
async def test_page_budget_exhaustion_is_explicit_and_never_requests_page_four() -> None:
    provider = PagedProvider(
        smart_pages={
            1: smart_page("a", page=2),
            2: smart_page("b", page=3),
            3: smart_page("c", page=4),
        }
    )

    result = await PhotoQueryService(provider).execute("search red car")

    signal = result.signals[0]
    assert result.status is PhotoQueryStatus.COMPLETED
    assert provider.smart_calls == [(1, 10), (2, 10), (3, 10)]
    assert signal.pages_examined == 3
    assert signal.stop_reason == "page_budget_exhausted"
    assert signal.truncated is True


@pytest.mark.asyncio
async def test_candidate_budget_counts_raw_candidates_and_caps_at_thirty() -> None:
    provider = PagedProvider(smart_pages={1: smart_page(*(f"asset-{index}" for index in range(31)), page=2)})

    result = await PhotoQueryService(provider).execute("search red car")

    signal = result.signals[0]
    assert signal.examined_candidates == 30
    assert signal.unique_candidates == 30
    assert signal.stop_reason == "candidate_budget_exhausted"
    assert signal.truncated is True
    assert provider.smart_calls == [(1, 10)]


@pytest.mark.asyncio
async def test_empty_page_with_continuation_fails_closed() -> None:
    provider = PagedProvider(smart_pages={1: smart_page(page=2)})

    result = await PhotoQueryService(provider).execute("search red car")

    signal = result.signals[0]
    assert result.status is PhotoQueryStatus.FAILED
    assert signal.status.value == "failed"
    assert signal.stop_reason == "empty_page_with_continuation"
    assert signal.failed_page == 1
    assert provider.smart_calls == [(1, 10)]


@pytest.mark.asyncio
async def test_repeated_or_non_progressing_next_page_fails_closed() -> None:
    provider = PagedProvider(smart_pages={1: smart_page("a", page=1)})

    result = await PhotoQueryService(provider).execute("search red car")

    signal = result.signals[0]
    assert result.status is PhotoQueryStatus.FAILED
    assert signal.stop_reason == "repeated_next_page"
    assert provider.smart_calls == [(1, 10)]


@pytest.mark.asyncio
async def test_malformed_next_page_is_typed_failure_not_empty_result() -> None:
    provider = PagedProvider(smart_pages={1: IntelligenceSignal.failed("malformed_next_page")})

    result = await PhotoQueryService(provider).execute("search red car")

    signal = result.signals[0]
    assert result.status is PhotoQueryStatus.FAILED
    assert signal.stop_reason == "malformed_next_page"
    assert signal.failed_page == 1
    assert signal.error_reason == "malformed_next_page"
    assert signal.count == 0


@pytest.mark.asyncio
async def test_timeout_on_person_page_two_is_partial_not_completed_intersection() -> None:
    provider = PagedProvider(
        person_pages={1: person_page("a", page=2), 2: IntelligenceSignal.failed("timeout")},
        smart_pages={1: smart_page("a")},
    )

    result = await PhotoQueryService(provider).execute("find Andrii near red car")

    person = result.signals[0]
    assert result.status is PhotoQueryStatus.PARTIAL
    assert result.combination == "semantic_only"
    assert person.status.value == "failed"
    assert person.stop_reason == "page_timeout"
    assert person.failed_page == 2
    assert result.results[0].asset_id == "a"


@pytest.mark.asyncio
async def test_http_failure_on_smart_page_three_is_partial_and_tracks_page() -> None:
    provider = PagedProvider(
        person_pages={1: person_page("a")},
        smart_pages={
            1: smart_page("a", page=2),
            2: smart_page("b", page=3),
            3: IntelligenceSignal.failed("server_error"),
        },
    )

    result = await PhotoQueryService(provider).execute("find Andrii with red car")

    smart = result.signals[1]
    assert result.status is PhotoQueryStatus.PARTIAL
    assert result.combination == "person_only"
    assert smart.stop_reason == "page_request_failed"
    assert smart.failed_page == 3


@pytest.mark.asyncio
async def test_combined_query_never_exceeds_seven_external_requests() -> None:
    provider = PagedProvider(
        person_pages={
            1: person_page("p1", page=2),
            2: person_page("p2", page=3),
            3: person_page("p3", page=4),
        },
        smart_pages={
            1: smart_page("s1", page=2),
            2: smart_page("s2", page=3),
            3: smart_page("s3", page=4),
        },
    )

    result = await PhotoQueryService(provider).execute("find Andrii with red car")

    assert result.status is PhotoQueryStatus.COMPLETED
    total_requests = len(provider.people_calls) + len(provider.person_calls) + len(provider.smart_calls)
    assert total_requests == 7
    assert total_requests <= 7
    assert all(signal.request_count <= 4 for signal in result.signals)


@pytest.mark.asyncio
async def test_truncated_empty_intersection_never_claims_non_existence() -> None:
    provider = PagedProvider(
        person_pages={
            1: person_page("person-only-1", page=2),
            2: person_page("person-only-2", page=3),
            3: person_page("person-only-3", page=4),
        },
        smart_pages={
            1: smart_page("smart-only-1", page=2),
            2: smart_page("smart-only-2", page=3),
            3: smart_page("smart-only-3", page=4),
        },
    )

    result = await PhotoQueryService(provider).execute("find Andrii near red car")

    assert result.status is PhotoQueryStatus.COMPLETED
    assert result.results == ()
    assert "does not prove that no photo exists" in result.explanation
