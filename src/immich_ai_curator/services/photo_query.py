from __future__ import annotations

import re
from dataclasses import dataclass, replace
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
    pages_examined: int
    page_budget: int
    examined_candidates: int
    candidate_budget: int
    unique_candidates: int
    request_count: int
    stop_reason: str | None
    failed_page: int | None
    error_reason: str | None = None
    person_id: str | None = None
    person_name: str | None = None
    strategy: str | None = None
    person_constraint: str | None = None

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
            "pages_examined": self.pages_examined,
            "page_budget": self.page_budget,
            "examined_candidates": self.examined_candidates,
            "candidate_budget": self.candidate_budget,
            "unique_candidates": self.unique_candidates,
            "request_count": self.request_count,
            "stop_reason": self.stop_reason,
            "failed_page": self.failed_page,
            "error_reason": self.error_reason,
            "person_id": self.person_id,
            "person_name": self.person_name,
            "strategy": self.strategy,
            "person_constraint": self.person_constraint,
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
            "explanation": {"summary": self.explanation, "combination": self.combination},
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


@dataclass(slots=True)
class _RequestBudget:
    maximum: int
    used: int = 0

    def consume(self) -> bool:
        if self.used >= self.maximum:
            return False
        self.used += 1
        return True


@dataclass(frozen=True, slots=True)
class _RetrievedCandidates:
    signal: QuerySignal
    asset_ids: tuple[str, ...] | None


@dataclass(frozen=True, slots=True)
class _ResolvedPerson:
    signal: QuerySignal
    person_id: str | None
    display_name: str | None


class PhotoQueryService:
    """Deterministic read-only query executor with fixed bounded pagination budgets."""

    _MAX_RESULT_LIMIT = 100
    _PAGE_SIZE = 10
    _PAGE_BUDGET = 3
    _CANDIDATE_BUDGET = 30
    _MAX_EXTERNAL_REQUESTS = 7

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

        budget = _RequestBudget(self._MAX_EXTERNAL_REQUESTS)
        if parsed.person_name is not None and parsed.semantic_query is not None:
            return await self._execute_person_constrained_smart_search(parsed, budget)

        person_result: _RetrievedCandidates | None = None
        semantic_result: _RetrievedCandidates | None = None
        if parsed.person_name is not None:
            person_result = await self._execute_person_signal(parsed.person_name, budget)
        if parsed.semantic_query is not None:
            semantic_result = await self._execute_semantic_signal(parsed.semantic_query, budget)

        signals = tuple(
            result.signal for result in (person_result, semantic_result) if result is not None
        )
        return self._aggregate(parsed, person_result, semantic_result, signals)

    async def _execute_person_signal(
        self, person_name: str, budget: _RequestBudget
    ) -> _RetrievedCandidates:
        resolved = await self._resolve_person(person_name, budget)
        if resolved.person_id is None:
            asset_ids = () if resolved.signal.error_reason == "person_not_found" else None
            return _RetrievedCandidates(resolved.signal, asset_ids)
        return await self._retrieve_pages(
            signal="person",
            requested_value=person_name,
            budget=budget,
            fetch_page=lambda page: self.provider.search_assets_by_person(
                resolved.person_id, page=page, size=self._PAGE_SIZE
            ),
            person_id=resolved.person_id,
            person_name=resolved.display_name,
            initial_request_count=resolved.signal.request_count,
        )

    async def _resolve_person(self, person_name: str, budget: _RequestBudget) -> _ResolvedPerson:
        if not budget.consume():
            signal = self._request_budget_exhausted("person", person_name, request_count=0).signal
            return _ResolvedPerson(signal, None, None)
        resolution = await self.provider.search_people(person_name)
        if resolution.status is not SignalStatus.AVAILABLE:
            signal = self._from_terminal_signal("person", person_name, resolution, request_count=1).signal
            return _ResolvedPerson(signal, None, None)

        matches = tuple(
            match for match in resolution.data or () if match.display_name.casefold() == person_name.casefold()
        )
        if not matches:
            return _ResolvedPerson(
                self._signal(
                    "person",
                    SignalStatus.AVAILABLE,
                    resolution.source,
                    resolution.source_version,
                    person_name,
                    count=0,
                    total_count=0,
                    used=True,
                    pages_examined=0,
                    examined_candidates=0,
                    unique_candidates=0,
                    request_count=1,
                    stop_reason="end_of_results",
                    error_reason="person_not_found",
                ),
                None,
                None,
            )
        if len(matches) > 1:
            return _ResolvedPerson(
                self._signal(
                    "person",
                    SignalStatus.AVAILABLE,
                    resolution.source,
                    resolution.source_version,
                    person_name,
                    count=0,
                    total_count=len(matches),
                    used=False,
                    pages_examined=0,
                    examined_candidates=0,
                    unique_candidates=0,
                    request_count=1,
                    stop_reason=None,
                    error_reason="ambiguous_person_match",
                ),
                None,
                None,
            )

        person = matches[0]
        return _ResolvedPerson(
            self._signal(
                "person",
                SignalStatus.AVAILABLE,
                resolution.source,
                resolution.source_version,
                person_name,
                count=1,
                total_count=1,
                used=True,
                pages_examined=0,
                examined_candidates=0,
                unique_candidates=0,
                request_count=1,
                stop_reason="end_of_results",
                person_name=person.display_name,
            ),
            person.person_id,
            person.display_name,
        )

    async def _execute_semantic_signal(
        self, semantic_query: str, budget: _RequestBudget
    ) -> _RetrievedCandidates:
        return await self._retrieve_pages(
            signal="smart_search",
            requested_value=semantic_query,
            budget=budget,
            fetch_page=lambda page: self.provider.search_text(semantic_query, page=page, size=self._PAGE_SIZE),
        )

    async def _execute_person_constrained_smart_search(
        self, parsed: ParsedPhotoQuery, budget: _RequestBudget
    ) -> PhotoQueryExecution:
        assert parsed.person_name is not None
        assert parsed.semantic_query is not None
        resolved = await self._resolve_person(parsed.person_name, budget)
        if resolved.person_id is None:
            if resolved.signal.error_reason == "person_not_found":
                return self._execution(
                    PhotoQueryStatus.COMPLETED,
                    parsed,
                    (),
                    "person_not_found",
                    (resolved.signal,),
                    f"No exact Immich person match was found for '{parsed.person_name}'; Smart Search was not requested.",
                    reason="person_not_found",
                )
            status = PhotoQueryStatus.FAILED if resolved.signal.status is SignalStatus.FAILED else PhotoQueryStatus.UNAVAILABLE
            return self._execution(
                status,
                parsed,
                (),
                None,
                (resolved.signal,),
                self._person_resolution_failure_explanation(resolved.signal),
                reason=resolved.signal.error_reason,
            )

        smart_result = await self._retrieve_pages(
            signal="smart_search",
            requested_value=parsed.semantic_query,
            budget=budget,
            fetch_page=lambda page: self.provider.search_text_for_person(
                parsed.semantic_query, resolved.person_id, page=page, size=self._PAGE_SIZE
            ),
        )
        composed_signal = replace(
            smart_result.signal,
            strategy="server_side_person_constrained",
            person_id=None,
            person_name=resolved.display_name,
            person_constraint=resolved.display_name,
        )
        smart_result = _RetrievedCandidates(composed_signal, smart_result.asset_ids)
        signals = (resolved.signal, composed_signal)
        if composed_signal.status is SignalStatus.AVAILABLE and composed_signal.used:
            return self._execution(
                PhotoQueryStatus.COMPLETED,
                parsed,
                smart_result.asset_ids or (),
                "server_side_person_constrained",
                signals,
                self._server_composed_explanation(smart_result.asset_ids or (), composed_signal),
            )

        status = PhotoQueryStatus.FAILED if composed_signal.status is SignalStatus.FAILED else PhotoQueryStatus.UNAVAILABLE
        return self._execution(
            status,
            parsed,
            (),
            "server_side_person_constrained",
            signals,
            self._server_composed_failure_explanation(composed_signal),
            reason=composed_signal.error_reason or composed_signal.stop_reason,
        )

    async def _retrieve_pages(
        self,
        *,
        signal: str,
        requested_value: str,
        budget: _RequestBudget,
        fetch_page,
        person_id: str | None = None,
        person_name: str | None = None,
        initial_request_count: int = 0,
    ) -> _RetrievedCandidates:
        page = 1
        seen_pages: set[int] = set()
        raw_ids: list[str] = []
        pages_examined = 0
        request_count = initial_request_count
        total_count: int | None = None
        source = "immich"
        source_version = "3.x"

        while True:
            if page in seen_pages:
                return self._failed_retrieval(
                    signal, requested_value, source, source_version, raw_ids, total_count,
                    pages_examined, request_count, "repeated_next_page", page, person_id, person_name
                )
            if pages_examined >= self._PAGE_BUDGET:
                return self._available_retrieval(
                    signal, requested_value, source, source_version, raw_ids, total_count,
                    pages_examined, request_count, "page_budget_exhausted", True, person_id, person_name
                )
            if len(raw_ids) >= self._CANDIDATE_BUDGET:
                return self._available_retrieval(
                    signal, requested_value, source, source_version, raw_ids, total_count,
                    pages_examined, request_count, "candidate_budget_exhausted", True, person_id, person_name
                )
            if not budget.consume():
                return self._available_retrieval(
                    signal, requested_value, source, source_version, raw_ids, total_count,
                    pages_examined, request_count, "request_budget_exhausted", True, person_id, person_name
                )

            request_count += 1
            seen_pages.add(page)
            result = await fetch_page(page)
            source = result.source
            source_version = result.source_version
            if result.status is not SignalStatus.AVAILABLE:
                if result.error_reason == "malformed_next_page":
                    return self._failed_retrieval(
                        signal, requested_value, source, source_version, raw_ids, total_count,
                        pages_examined, request_count, "malformed_next_page", page, person_id, person_name,
                        result.error_reason,
                    )
                if pages_examined == 0:
                    return _RetrievedCandidates(
                        self._signal(
                            signal, result.status, source, source_version, requested_value,
                            count=None, total_count=None, used=False, pages_examined=0,
                            examined_candidates=0, unique_candidates=0, request_count=request_count,
                            stop_reason=None, error_reason=result.error_reason,
                            person_id=person_id, person_name=person_name,
                        ),
                        None,
                    )
                stop_reason = "page_timeout" if result.error_reason == "timeout" else "page_request_failed"
                if result.error_reason == "malformed_next_page":
                    stop_reason = "malformed_next_page"
                return self._failed_retrieval(
                    signal, requested_value, source, source_version, raw_ids, total_count,
                    pages_examined, request_count, stop_reason, page, person_id, person_name, result.error_reason
                )

            data = result.data
            if data is None:
                return self._failed_retrieval(
                    signal, requested_value, source, source_version, raw_ids, total_count,
                    pages_examined, request_count, "page_request_failed", page, person_id, person_name, "missing_page_data"
                )

            page_asset_ids = data.asset_ids
            next_page = data.next_page
            total_count = data.total if data.total is not None else total_count
            if not page_asset_ids and next_page is not None:
                return self._failed_retrieval(
                    signal, requested_value, source, source_version, raw_ids, total_count,
                    pages_examined, request_count, "empty_page_with_continuation", page, person_id, person_name
                )

            remaining = self._CANDIDATE_BUDGET - len(raw_ids)
            consumed_ids = page_asset_ids[:remaining]
            raw_ids.extend(consumed_ids)
            pages_examined += 1
            if len(page_asset_ids) > remaining:
                return self._available_retrieval(
                    signal, requested_value, source, source_version, raw_ids, total_count,
                    pages_examined, request_count, "candidate_budget_exhausted", True, person_id, person_name
                )
            if next_page is None:
                return self._available_retrieval(
                    signal, requested_value, source, source_version, raw_ids, total_count,
                    pages_examined, request_count, "end_of_results", False, person_id, person_name
                )
            if next_page in seen_pages or next_page <= page:
                return self._failed_retrieval(
                    signal, requested_value, source, source_version, raw_ids, total_count,
                    pages_examined, request_count, "repeated_next_page", page, person_id, person_name
                )
            if pages_examined >= self._PAGE_BUDGET:
                return self._available_retrieval(
                    signal, requested_value, source, source_version, raw_ids, total_count,
                    pages_examined, request_count, "page_budget_exhausted", True, person_id, person_name
                )
            if len(raw_ids) >= self._CANDIDATE_BUDGET:
                return self._available_retrieval(
                    signal, requested_value, source, source_version, raw_ids, total_count,
                    pages_examined, request_count, "candidate_budget_exhausted", True, person_id, person_name
                )
            page = next_page

    def _from_terminal_signal(
        self, signal: str, requested_value: str, result: IntelligenceSignal[object], *, request_count: int
    ) -> _RetrievedCandidates:
        return _RetrievedCandidates(
            self._signal(
                signal, result.status, result.source, result.source_version, requested_value,
                count=None, total_count=None, used=False, pages_examined=0,
                examined_candidates=0, unique_candidates=0, request_count=request_count,
                stop_reason=None, error_reason=result.error_reason,
            ),
            None,
        )

    def _request_budget_exhausted(self, signal: str, requested_value: str, *, request_count: int) -> _RetrievedCandidates:
        return _RetrievedCandidates(
            self._signal(
                signal, SignalStatus.UNAVAILABLE, "immich", "3.x", requested_value,
                count=None, total_count=None, used=False, pages_examined=0,
                examined_candidates=0, unique_candidates=0, request_count=request_count,
                stop_reason="request_budget_exhausted", truncated=True, error_reason="request_budget_exhausted",
            ),
            None,
        )

    def _available_retrieval(
        self, signal: str, requested_value: str, source: str, source_version: str,
        raw_ids: list[str], total_count: int | None, pages_examined: int, request_count: int,
        stop_reason: str, truncated: bool, person_id: str | None, person_name: str | None,
    ) -> _RetrievedCandidates:
        asset_ids = self._stable_ids(raw_ids)
        return _RetrievedCandidates(
            self._signal(
                signal, SignalStatus.AVAILABLE, source, source_version, requested_value,
                count=len(asset_ids), total_count=total_count, used=True,
                pages_examined=pages_examined, examined_candidates=len(raw_ids),
                unique_candidates=len(asset_ids), request_count=request_count,
                stop_reason=stop_reason, truncated=truncated,
                person_id=person_id, person_name=person_name,
            ),
            asset_ids,
        )

    def _failed_retrieval(
        self, signal: str, requested_value: str, source: str, source_version: str,
        raw_ids: list[str], total_count: int | None, pages_examined: int, request_count: int,
        stop_reason: str, failed_page: int, person_id: str | None, person_name: str | None,
        error_reason: str | None = None,
    ) -> _RetrievedCandidates:
        asset_ids = self._stable_ids(raw_ids)
        return _RetrievedCandidates(
            self._signal(
                signal, SignalStatus.FAILED, source, source_version, requested_value,
                count=len(asset_ids), total_count=total_count, used=False,
                pages_examined=pages_examined, examined_candidates=len(raw_ids),
                unique_candidates=len(asset_ids), request_count=request_count,
                stop_reason=stop_reason, failed_page=failed_page,
                error_reason=error_reason or stop_reason, person_id=person_id, person_name=person_name,
            ),
            asset_ids,
        )

    def _signal(
        self, signal: str, status: SignalStatus, source: str, source_version: str, requested_value: str,
        *, count: int | None, total_count: int | None, used: bool, pages_examined: int,
        examined_candidates: int, unique_candidates: int, request_count: int,
        stop_reason: str | None, truncated: bool = False, failed_page: int | None = None,
        error_reason: str | None = None, person_id: str | None = None, person_name: str | None = None,
        strategy: str | None = None, person_constraint: str | None = None,
    ) -> QuerySignal:
        return QuerySignal(
            signal=signal, status=status, source=source, source_version=source_version,
            requested_value=requested_value, count=count, total_count=total_count,
            limit=self._PAGE_SIZE, truncated=truncated, used=used,
            pages_examined=pages_examined, page_budget=self._PAGE_BUDGET,
            examined_candidates=examined_candidates, candidate_budget=self._CANDIDATE_BUDGET,
            unique_candidates=unique_candidates, request_count=request_count,
            stop_reason=stop_reason, failed_page=failed_page, error_reason=error_reason,
            person_id=person_id, person_name=person_name, strategy=strategy,
            person_constraint=person_constraint,
        )

    def _aggregate(
        self,
        parsed: ParsedPhotoQuery,
        person_result: _RetrievedCandidates | None,
        semantic_result: _RetrievedCandidates | None,
        signals: tuple[QuerySignal, ...],
    ) -> PhotoQueryExecution:
        if person_result is not None:
            signal = person_result.signal
            if signal.status is SignalStatus.AVAILABLE and signal.used and person_result.asset_ids is not None:
                return self._execution(
                    PhotoQueryStatus.COMPLETED,
                    parsed,
                    person_result.asset_ids,
                    "person_only",
                    signals,
                    self._fallback_explanation(signal, None),
                )
        if semantic_result is not None:
            signal = semantic_result.signal
            if signal.status is SignalStatus.AVAILABLE and signal.used and semantic_result.asset_ids is not None:
                return self._execution(
                    PhotoQueryStatus.COMPLETED,
                    parsed,
                    semantic_result.asset_ids,
                    "semantic_only",
                    signals,
                    self._fallback_explanation(signal, None),
                )

        failed = any(signal.status is SignalStatus.FAILED for signal in signals)
        status = PhotoQueryStatus.FAILED if failed else PhotoQueryStatus.UNAVAILABLE
        return self._execution(
            status, parsed, (), None, signals, self._no_signal_explanation(signals),
            reason="The requested signal could not be fully evaluated.",
        )

    def _execution(
        self, status: PhotoQueryStatus, parsed: ParsedPhotoQuery, asset_ids: tuple[str, ...],
        combination: str | None, signals: tuple[QuerySignal, ...], explanation: str,
        reason: str | None = None,
    ) -> PhotoQueryExecution:
        evidence = tuple(signal for signal in signals if signal.status is SignalStatus.AVAILABLE)
        results = tuple(QueryAssetResult(asset_id=asset_id, signals=evidence) for asset_id in asset_ids)
        return PhotoQueryExecution(
            status=status, query=parsed.original_query, normalized_query=parsed.normalized_query,
            parsed_query=parsed, results=results, combination=combination,
            explanation=explanation, signals=signals, reason=reason,
        )

    @staticmethod
    def _stable_ids(asset_ids: list[str] | tuple[str, ...]) -> tuple[str, ...]:
        return tuple(sorted(set(asset_ids)))

    @staticmethod
    def _server_composed_explanation(asset_ids: tuple[str, ...], signal: QuerySignal) -> str:
        person = signal.person_constraint or signal.person_name or "the resolved person"
        if asset_ids:
            truncation = (
                " Results are bounded to the examined server-ranked candidate set and may be incomplete."
                if signal.truncated
                else ""
            )
            return (
                f"Found {len(asset_ids)} assets from Immich Smart Search query '{signal.requested_value}' "
                f"constrained to person '{person}'.{truncation}"
            )
        if signal.truncated:
            return (
                "No matching result was returned within the examined bounded server-ranked result set; "
                "this does not prove that no photo exists."
            )
        return (
            f"No matching result was returned by Immich Smart Search for query '{signal.requested_value}' "
            f"with person constraint '{person}'."
        )

    @staticmethod
    def _server_composed_failure_explanation(signal: QuerySignal) -> str:
        reason = signal.stop_reason or signal.error_reason or signal.status.value
        qualifier = "was not evaluated" if signal.pages_examined == 0 else "did not complete"
        return f"Server-side person-constrained Smart Search {qualifier} because {reason}."

    @staticmethod
    def _person_resolution_failure_explanation(signal: QuerySignal) -> str:
        reason = signal.stop_reason or signal.error_reason or signal.status.value
        return f"Person resolution was not available because {reason}; Smart Search was not requested."

    @staticmethod
    def _fallback_explanation(available_signal: QuerySignal, incomplete_signal: QuerySignal | None) -> str:
        if available_signal.signal == "person":
            found = (
                f"Found {available_signal.unique_candidates} assets matching person "
                f"'{available_signal.person_name or available_signal.requested_value}'."
            )
        else:
            found = f"Found {available_signal.unique_candidates} assets matching Smart Search query '{available_signal.requested_value}'."
        if incomplete_signal is None:
            return found
        label = "Smart Search" if incomplete_signal.signal == "smart_search" else "person"
        reason = incomplete_signal.stop_reason or incomplete_signal.error_reason or incomplete_signal.status.value
        qualifier = "was not evaluated" if incomplete_signal.pages_examined == 0 else "was not fully evaluated"
        return f"{found} The {label} constraint {qualifier} because {reason}."

    @staticmethod
    def _no_signal_explanation(signals: tuple[QuerySignal, ...]) -> str:
        descriptions = ", ".join(
            f"{signal.signal}: {signal.stop_reason or signal.error_reason or signal.status.value}" for signal in signals
        )
        return f"No requested constraint could be fully evaluated ({descriptions})."
