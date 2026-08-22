from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from immich_ai_curator.services.intelligence import IntelligenceProvider, IntelligenceSignal, SignalStatus


class PhotoQueryStatus(StrEnum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    UNSUPPORTED_QUERY = "unsupported_query"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class ParsedPhotoQuery:
    original_query: str
    normalized_query: str
    person_name: str | None
    semantic_query: str | None


@dataclass(frozen=True, slots=True)
class QuerySignal:
    signal: str
    status: SignalStatus
    source: str
    source_version: str
    requested_value: str
    count: int | None
    total_count: int | None
    limit: int
    truncated: bool
    used: bool
    error_reason: str | None = None
    person_id: str | None = None
    person_name: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "signal": self.signal,
            "status": self.status.value,
            "source": self.source,
            "source_version": self.source_version,
            "requested_value": self.requested_value,
            "count": self.count,
            "total_count": self.total_count,
            "limit": self.limit,
            "truncated": self.truncated,
            "used": self.used,
            "error_reason": self.error_reason,
            "person_id": self.person_id,
            "person_name": self.person_name,
        }


@dataclass(frozen=True, slots=True)
class QueryAssetResult:
    asset_id: str
    signals: tuple[QuerySignal, ...]

    def to_dict(self) -> dict[str, object]:
        return {"asset_id": self.asset_id, "signals": [signal.to_dict() for signal in self.signals]}


@dataclass(frozen=True, slots=True)
class PhotoQueryExecution:
    status: PhotoQueryStatus
    query: str
    normalized_query: str
    parsed_query: ParsedPhotoQuery | None
    results: tuple[QueryAssetResult, ...]
    combination: str | None
    explanation: str
    signals: tuple[QuerySignal, ...]
    reason: str | None = None

    def to_dict(self) -> dict[str, object]:
        unavailable = [signal.to_dict() for signal in self.signals if signal.status is SignalStatus.UNAVAILABLE]
        failed = [signal.to_dict() for signal in self.signals if signal.status is SignalStatus.FAILED]
        return {
            "status": self.status.value,
            "query": self.query,
            "normalized_query": self.normalized_query,
            "parsed_query": (
                None
                if self.parsed_query is None
                else {
                    "person_name": self.parsed_query.person_name,
                    "semantic_query": self.parsed_query.semantic_query,
                }
            ),
            "results": [result.to_dict() for result in self.results],
            "count": len(self.results),
            "explanation": {
                "summary": self.explanation,
                "combination": self.combination,
            },
            "signals": [signal.to_dict() for signal in self.signals],
            "unavailable_signals": unavailable,
            "failed_signals": failed,
            "reason": self.reason,
        }


class PhotoQueryParser:
    """Intentionally small parser for explicit, documented first-slice query patterns."""

    _PERSON_AND_SEMANTIC = re.compile(
        r"^(?:find|show)\s+(?P<person>[\w.'-]+)(?:\s+(?:in front of|near|with)\s+)(?P<semantic>.+)$",
        re.IGNORECASE,
    )
    _PERSON_ONLY = re.compile(r"^(?:find|show)\s+(?P<person>[\w.'-]+)$", re.IGNORECASE)
    _SEMANTIC_ONLY = re.compile(r"^search\s+(?P<semantic>.+)$", re.IGNORECASE)
    _LEADING_ARTICLE = re.compile(r"^(?:a|an|the)\s+", re.IGNORECASE)

    @classmethod
    def parse(cls, query: str) -> ParsedPhotoQuery | None:
        normalized = " ".join(query.split())
        if not normalized:
            return None

        person_and_semantic = cls._PERSON_AND_SEMANTIC.fullmatch(normalized)
        if person_and_semantic:
            return ParsedPhotoQuery(
                original_query=query,
                normalized_query=normalized,
                person_name=cls._normalize_person(person_and_semantic.group("person")),
                semantic_query=cls._normalize_semantic(person_and_semantic.group("semantic")),
            )

        person_only = cls._PERSON_ONLY.fullmatch(normalized)
        if person_only:
            return ParsedPhotoQuery(
                original_query=query,
                normalized_query=normalized,
                person_name=cls._normalize_person(person_only.group("person")),
                semantic_query=None,
            )

        semantic_only = cls._SEMANTIC_ONLY.fullmatch(normalized)
        if semantic_only:
            return ParsedPhotoQuery(
                original_query=query,
                normalized_query=normalized,
                person_name=None,
                semantic_query=cls._normalize_semantic(semantic_only.group("semantic")),
            )

        return None

    @staticmethod
    def _normalize_person(value: str) -> str:
        return " ".join(part.capitalize() for part in value.split())

    @classmethod
    def _normalize_semantic(cls, value: str) -> str:
        normalized = " ".join(value.split()).rstrip(".!?")
        return cls._LEADING_ARTICLE.sub("", normalized).strip()


class PhotoQueryService:
    """Bounded deterministic query executor over typed Immich signals."""

    _MAX_RESULT_LIMIT = 100

    def __init__(self, provider: IntelligenceProvider) -> None:
        self.provider = provider

    async def execute(self, query: str, limit: int = 50) -> PhotoQueryExecution:
        if limit < 1 or limit > self._MAX_RESULT_LIMIT:
            raise ValueError(f"limit must be between 1 and {self._MAX_RESULT_LIMIT}")
        parsed = PhotoQueryParser.parse(query)
        normalized_query = " ".join(query.split())
        if parsed is None:
            return PhotoQueryExecution(
                status=PhotoQueryStatus.UNSUPPORTED_QUERY,
                query=query,
                normalized_query=normalized_query,
                parsed_query=None,
                results=(),
                combination=None,
                explanation=(
                    "Unsupported query. Supported patterns are 'find <person>', "
                    "'find <person> in front of <scene>', and 'search <scene>'."
                ),
                signals=(),
                reason="supported_constraints: person_name, semantic_query",
            )

        person_signal: QuerySignal | None = None
        person_asset_ids: tuple[str, ...] | None = None
        semantic_signal: QuerySignal | None = None
        semantic_asset_ids: tuple[str, ...] | None = None

        if parsed.person_name is not None:
            person_signal, person_asset_ids = await self._execute_person_signal(parsed.person_name, limit)
        if parsed.semantic_query is not None:
            semantic_signal, semantic_asset_ids = await self._execute_semantic_signal(parsed.semantic_query, limit)

        signals = tuple(signal for signal in (person_signal, semantic_signal) if signal is not None)
        return self._aggregate(parsed, person_signal, person_asset_ids, semantic_signal, semantic_asset_ids, signals)

    async def _execute_person_signal(self, person_name: str, limit: int) -> tuple[QuerySignal, tuple[str, ...] | None]:
        resolution = await self.provider.search_people(person_name)
        if resolution.status is not SignalStatus.AVAILABLE:
            return self._from_failure_or_unavailable("person", person_name, resolution, limit), None

        matches = tuple(match for match in resolution.data or () if match.display_name.casefold() == person_name.casefold())
        if not matches:
            return (
                QuerySignal(
                    signal="person",
                    status=SignalStatus.AVAILABLE,
                    source=resolution.source,
                    source_version=resolution.source_version,
                    requested_value=person_name,
                    count=0,
                    total_count=0,
                    limit=limit,
                    truncated=False,
                    used=True,
                    error_reason="person_not_found",
                ),
                (),
            )
        if len(matches) > 1:
            return (
                QuerySignal(
                    signal="person",
                    status=SignalStatus.AVAILABLE,
                    source=resolution.source,
                    source_version=resolution.source_version,
                    requested_value=person_name,
                    count=0,
                    total_count=len(matches),
                    limit=limit,
                    truncated=False,
                    used=False,
                    error_reason="ambiguous_person_match",
                ),
                None,
            )

        person = matches[0]
        assets = await self.provider.search_assets_by_person(person.person_id, page=1, size=limit)
        if assets.status is not SignalStatus.AVAILABLE:
            return self._from_failure_or_unavailable("person", person_name, assets, limit, person.person_id, person.display_name), None

        asset_ids = self._stable_ids(assets.data.asset_ids if assets.data else ())
        total = assets.data.total if assets.data else 0
        return (
            QuerySignal(
                signal="person",
                status=SignalStatus.AVAILABLE,
                source=assets.source,
                source_version=assets.source_version,
                requested_value=person_name,
                count=len(asset_ids),
                total_count=total,
                limit=limit,
                truncated=self._is_truncated(total, asset_ids, assets.data.next_page if assets.data else None),
                used=True,
                person_id=person.person_id,
                person_name=person.display_name,
            ),
            asset_ids,
        )

    async def _execute_semantic_signal(self, semantic_query: str, limit: int) -> tuple[QuerySignal, tuple[str, ...] | None]:
        result = await self.provider.search_text(semantic_query, page=1, size=limit)
        if result.status is not SignalStatus.AVAILABLE:
            return self._from_failure_or_unavailable("smart_search", semantic_query, result, limit), None

        asset_ids = self._stable_ids(result.data.asset_ids if result.data else ())
        total = result.data.total if result.data else 0
        return (
            QuerySignal(
                signal="smart_search",
                status=SignalStatus.AVAILABLE,
                source=result.source,
                source_version=result.source_version,
                requested_value=semantic_query,
                count=len(asset_ids),
                total_count=total,
                limit=limit,
                truncated=self._is_truncated(total, asset_ids, result.data.next_page if result.data else None),
                used=True,
            ),
            asset_ids,
        )

    @staticmethod
    def _from_failure_or_unavailable(
        signal: str,
        requested_value: str,
        result: IntelligenceSignal[object],
        limit: int,
        person_id: str | None = None,
        person_name: str | None = None,
    ) -> QuerySignal:
        return QuerySignal(
            signal=signal,
            status=result.status,
            source=result.source,
            source_version=result.source_version,
            requested_value=requested_value,
            count=None,
            total_count=None,
            limit=limit,
            truncated=False,
            used=False,
            error_reason=result.error_reason,
            person_id=person_id,
            person_name=person_name,
        )

    def _aggregate(
        self,
        parsed: ParsedPhotoQuery,
        person_signal: QuerySignal | None,
        person_asset_ids: tuple[str, ...] | None,
        semantic_signal: QuerySignal | None,
        semantic_asset_ids: tuple[str, ...] | None,
        signals: tuple[QuerySignal, ...],
    ) -> PhotoQueryExecution:
        available_person = person_signal is not None and person_asset_ids is not None
        available_semantic = semantic_signal is not None and semantic_asset_ids is not None

        if available_person and available_semantic:
            asset_ids = tuple(sorted(set(person_asset_ids).intersection(semantic_asset_ids)))
            combination = "intersection"
            status = PhotoQueryStatus.COMPLETED
        elif available_person:
            asset_ids = person_asset_ids
            combination = "person_only"
            status = self._fallback_status(signals)
        elif available_semantic:
            asset_ids = semantic_asset_ids
            combination = "semantic_only"
            status = self._fallback_status(signals)
        else:
            return PhotoQueryExecution(
                status=self._no_signal_status(signals),
                query=parsed.original_query,
                normalized_query=parsed.normalized_query,
                parsed_query=parsed,
                results=(),
                combination=None,
                explanation=self._no_signal_explanation(signals),
                signals=signals,
                reason="No requested constraint could be evaluated.",
            )

        evidence = tuple(
            signal
            for signal, is_available in ((person_signal, available_person), (semantic_signal, available_semantic))
            if signal is not None and is_available
        )
        results = tuple(QueryAssetResult(asset_id=asset_id, signals=evidence) for asset_id in asset_ids)
        return PhotoQueryExecution(
            status=status,
            query=parsed.original_query,
            normalized_query=parsed.normalized_query,
            parsed_query=parsed,
            results=results,
            combination=combination,
            explanation=self._explanation(results, person_signal, available_person, semantic_signal, available_semantic),
            signals=signals,
        )

    @staticmethod
    def _stable_ids(asset_ids: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(sorted(set(asset_ids)))

    @staticmethod
    def _is_truncated(total: int | None, asset_ids: tuple[str, ...], next_page: int | None) -> bool:
        return next_page is not None or (total is not None and total > len(asset_ids))

    @staticmethod
    def _fallback_status(signals: tuple[QuerySignal, ...]) -> PhotoQueryStatus:
        return PhotoQueryStatus.PARTIAL if any(not signal.used for signal in signals) else PhotoQueryStatus.COMPLETED

    @staticmethod
    def _no_signal_status(signals: tuple[QuerySignal, ...]) -> PhotoQueryStatus:
        if any(signal.status is SignalStatus.FAILED for signal in signals):
            return PhotoQueryStatus.FAILED
        return PhotoQueryStatus.UNAVAILABLE

    @staticmethod
    def _no_signal_explanation(signals: tuple[QuerySignal, ...]) -> str:
        descriptions = ", ".join(
            f"{signal.signal}: {signal.error_reason or signal.status.value}" for signal in signals
        )
        return f"No requested constraint could be evaluated ({descriptions})."

    @staticmethod
    def _explanation(
        results: tuple[QueryAssetResult, ...],
        person_signal: QuerySignal | None,
        available_person: bool,
        semantic_signal: QuerySignal | None,
        available_semantic: bool,
    ) -> str:
        count = len(results)
        if available_person and available_semantic:
            return (
                f"Found {count} assets after intersecting {person_signal.count} assets matching person "
                f"'{person_signal.person_name or person_signal.requested_value}' and {semantic_signal.count} assets "
                f"matching Smart Search query '{semantic_signal.requested_value}'."
            )
        if available_person:
            if semantic_signal is None:
                return f"Found {count} assets matching person '{person_signal.person_name or person_signal.requested_value}'."
            return (
                f"Found {count} assets matching person '{person_signal.person_name or person_signal.requested_value}'. "
                f"The Smart Search constraint was not evaluated because {semantic_signal.error_reason or semantic_signal.status.value}."
            )
        if person_signal is None:
            return f"Found {count} assets matching Smart Search query '{semantic_signal.requested_value}'."
        return (
            f"Found {count} assets matching Smart Search query '{semantic_signal.requested_value}'. "
            f"The person constraint was not evaluated because {person_signal.error_reason or person_signal.status.value}."
        )
