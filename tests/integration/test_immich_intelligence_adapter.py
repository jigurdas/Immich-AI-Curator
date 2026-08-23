from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from immich_ai_curator.adapters.immich.intelligence_v3 import ImmichV3IntelligenceAdapter
from immich_ai_curator.api.routes import get_analysis_service, require_api_key
from immich_ai_curator.main import app
from immich_ai_curator.services.analysis import AnalysisService
from immich_ai_curator.services.immich_intelligence_provider import ImmichIntelligenceProvider
from immich_ai_curator.services.intelligence import SignalStatus
from immich_ai_curator.services.storage import InMemoryStorageProvider


class _IntelligenceFixtureHandler(BaseHTTPRequestHandler):
    server: IntelligenceFixtureServer

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        self.server.requests.append(("GET", path, parse_qs(parsed.query)))
        if not self._authorize_or_respond():
            return
        if self._apply_behavior("GET", path):
            return

        if path == "/api/duplicates":
            payload = [] if self.server.empty_duplicates else self.server.duplicate_groups
            self._send_json(payload)
            return
        if path == "/api/search/person":
            name = parse_qs(parsed.query).get("name", [""])[0]
            if name.casefold() == "andrii":
                self._send_json([{"id": "person-1", "name": "Andrii"}])
            elif name.casefold() == "ambiguous":
                self._send_json(
                    [
                        {"id": "person-1", "name": "Ambiguous"},
                        {"id": "person-2", "name": "Ambiguous"},
                    ]
                )
            else:
                self._send_json([])
            return
        if path == "/api/people":
            self._send_json(
                {
                    "people": [
                        {"id": "person-1", "name": "Andrii", "isHidden": False, "isFavorite": True},
                        {"id": "person-2", "name": "Daria", "isHidden": True, "isFavorite": False},
                    ],
                    "total": 2,
                    "hidden": 1,
                    "hasNextPage": False,
                }
            )
            return
        if path == "/api/faces":
            if parse_qs(parsed.query).get("id") != ["asset-a"]:
                self._send_json({"message": "invalid id"}, status=400)
                return
            self._send_json(
                [
                    {
                        "id": "face-1",
                        "person": {"id": "person-1"},
                        "boundingBoxX1": 0.1,
                        "boundingBoxY1": 0.2,
                        "boundingBoxX2": 0.3,
                        "boundingBoxY2": 0.4,
                    }
                ]
            )
            return
        if path == "/api/albums":
            self._send_json([{"id": "album-1", "assetCount": 4, "shared": False}])
            return
        if path == "/api/stacks":
            self._send_json([{"id": "stack-1", "primaryAssetId": "asset-a", "assetCount": 2}])
            return
        if path == "/api/assets/asset-a":
            self._send_json(
                {
                    "id": "asset-a",
                    "localDateTime": "2026-08-23T10:00:00.000Z",
                    "people": [{"id": "person-1"}],
                    "stack": {"id": "stack-1"},
                    "isFavorite": True,
                    "isArchived": False,
                    "exifInfo": {"rating": 5, "latitude": 1.0, "longitude": 2.0},
                    "type": "IMAGE",
                    "originalFileName": "must-not-be-normalized.jpg",
                    "originalPath": "/private/must-not-be-normalized.jpg",
                }
            )
            return
        if path == "/api/assets/missing":
            self._send_json({"message": "not found"}, status=404)
            return
        self._send_json({"message": "not found"}, status=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        self.server.requests.append(("POST", path, {}))
        if not self._authorize_or_respond():
            return
        if self._apply_behavior("POST", path):
            return
        length = int(self.headers.get("content-length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        self.server.post_payloads.append((path, payload))
        if path == "/api/albums":
            album_name = payload.get("albumName")
            asset_ids = payload.get("assetIds")
            description = payload.get("description")
            if not isinstance(album_name, str) or not album_name or not isinstance(asset_ids, list):
                self._send_json({"message": "invalid create album body"}, status=400)
                return
            if description is not None and not isinstance(description, str):
                self._send_json({"message": "invalid description"}, status=400)
                return
            self.server.album_create_count += 1
            self._send_json(
                {
                    "id": f"album-created-{self.server.album_create_count}",
                    "albumName": album_name,
                    "assetCount": len(asset_ids),
                    "createdAt": "2026-08-23T00:00:00.000Z",
                    "description": description or "",
                    "shared": False,
                },
                status=201,
            )
            return
        if path == "/api/search/metadata":
            person_ids = payload.get("personIds")
            page = payload.get("page", 1)
            status = self.server.page_status_overrides.get((path, page))
            if status is not None:
                self._send_json({"message": f"fixture page status {status}"}, status=status)
                return
            if person_ids == ["person-1"]:
                asset_ids, total, next_page = self.server.person_search_pages.get(page, ([], 0, None))
                self._send_json(self._asset_search_response(asset_ids, total=total, next_page=next_page))
                return
            self._send_json(self._asset_search_response([], total=0, next_page=None))
            return
        if path != "/api/search/smart":
            self._send_json({"message": "not found"}, status=404)
            return

        if payload.get("queryAssetId") == "asset-unembedded":
            self._send_json({"message": "Asset asset-unembedded has no embedding"}, status=400)
            return
        if "query" not in payload and "queryAssetId" not in payload:
            self._send_json({"message": "missing query"}, status=400)
            return
        query = payload.get("query")
        page = payload.get("page", 1)
        status = self.server.page_status_overrides.get((path, page))
        if status is not None:
            self._send_json({"message": f"fixture page status {status}"}, status=status)
            return
        person_ids = payload.get("personIds")
        if person_ids is not None:
            if person_ids != ["person-1"]:
                self._send_json(self._asset_search_response([], total=0, next_page=None))
                return
            asset_ids, total, next_page = self.server.composed_smart_search_pages.get(query, {}).get(page, ([], 0, None))
            self._send_json(self._asset_search_response(asset_ids, total=total, next_page=next_page))
            return
        if query in self.server.smart_search_pages:
            asset_ids, total, next_page = self.server.smart_search_pages[query].get(page, ([], 0, None))
            self._send_json(self._asset_search_response(asset_ids, total=total, next_page=next_page))
            return
        if query == "empty":
            self._send_json(self._asset_search_response([], total=0, next_page=None))
            return
        self._send_json(self._asset_search_response(["asset-b"], total=1, next_page=None))

    @staticmethod
    def _asset_search_response(asset_ids: list[str], *, total: int, next_page: int | None) -> dict[str, object]:
        return {
            "albums": [],
            "assets": {
                "items": [{"id": asset_id} for asset_id in asset_ids],
                "count": len(asset_ids),
                "total": total,
                "nextPage": next_page,
                "facets": [],
            },
        }

    def _authorize_or_respond(self) -> bool:
        if self.headers.get("x-api-key") != self.server.api_key:
            self._send_json({"message": "unauthorized"}, status=401)
            return False
        return True

    def _apply_behavior(self, method: str, path: str) -> bool:
        if (method, path) in self.server.timeout_paths:
            time.sleep(self.server.timeout_delay_seconds)
        status = self.server.status_overrides.get((method, path))
        if status is not None:
            self._send_json({"message": f"fixture status {status}"}, status=status)
            return True
        if (method, path) in self.server.malformed_paths:
            self._send_json({"unexpected": "shape"})
            return True
        if (method, path) in self.server.oversized_paths:
            self._send_json({"padding": "x" * self.server.oversized_padding_length})
            return True
        if (method, path) in self.server.streamed_oversized_paths:
            self._send_json({"padding": "x" * self.server.oversized_padding_length}, include_content_length=False)
            return True
        return False

    def _send_json(self, payload: object, status: int = 200, *, include_content_length: bool = True) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        if include_content_length:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

    def log_message(self, format: str, *args) -> None:
        return None


class IntelligenceFixtureServer(ThreadingHTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _IntelligenceFixtureHandler)
        self.api_key = "intelligence-fixture-key"
        self.duplicate_groups = [
            {
                "duplicateId": "duplicate-group-1",
                "assets": [{"id": "asset-a"}, {"id": "asset-b"}],
                "suggestedKeepAssetIds": ["asset-a"],
            }
        ]
        self.empty_duplicates = False
        self.person_search_pages: dict[int, tuple[list[str], int, int | None]] = {
            1: (["asset-a", "asset-b", "asset-b"], 5, 2),
            2: ([], 5, None),
        }
        self.smart_search_pages: dict[str, dict[int, tuple[list[str], int, int | None]]] = {
            "red Subaru": {1: (["global-asset-a", "global-asset-b"], 2, None)}
        }
        self.composed_smart_search_pages: dict[str, dict[int, tuple[list[str], int, int | None]]] = {
            "red Subaru": {1: (["asset-b", "asset-c", "asset-c"], 3, None)}
        }
        self.status_overrides: dict[tuple[str, str], int] = {}
        self.page_status_overrides: dict[tuple[str, int], int] = {}
        self.malformed_paths: set[tuple[str, str]] = set()
        self.oversized_paths: set[tuple[str, str]] = set()
        self.streamed_oversized_paths: set[tuple[str, str]] = set()
        self.timeout_paths: set[tuple[str, str]] = set()
        self.timeout_delay_seconds = 0.2
        self.oversized_padding_length = 4096
        self.requests: list[tuple[str, str, dict[str, list[str]]]] = []
        self.post_payloads: list[tuple[str, dict[str, object]]] = []
        self.album_create_count = 0
        self.thread = threading.Thread(target=self.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}/api"

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.shutdown()
        self.server_close()
        self.thread.join(timeout=2)


@pytest.fixture
def intelligence_server():
    server = IntelligenceFixtureServer()
    server.start()
    try:
        yield server
    finally:
        server.stop()


def make_provider(
    server: IntelligenceFixtureServer,
    *,
    timeout_seconds: float = 1.0,
    max_response_bytes: int = 100_000,
) -> ImmichIntelligenceProvider:
    adapter = ImmichV3IntelligenceAdapter(
        server.base_url,
        server.api_key,
        timeout_seconds=timeout_seconds,
        max_response_bytes=max_response_bytes,
    )
    settings = SimpleNamespace(
        immich=SimpleNamespace(
            api_base_url=server.base_url,
            api_key=server.api_key,
            intelligence_timeout_seconds=timeout_seconds,
            intelligence_max_response_bytes=max_response_bytes,
        )
    )
    return ImmichIntelligenceProvider(settings, adapter=adapter)


def make_query_service(server: IntelligenceFixtureServer) -> AnalysisService:
    settings = SimpleNamespace(
        service=SimpleNamespace(enable_demo_reasoning=False),
        plugins=SimpleNamespace(enabled=[], disabled=[]),
        thresholds=SimpleNamespace(confidence_min=0.55),
        immich=SimpleNamespace(
            api_base_url=server.base_url,
            api_key=server.api_key,
            intelligence_timeout_seconds=1.0,
            intelligence_max_response_bytes=100_000,
        ),
    )
    return AnalysisService(
        settings=settings,
        storage=InMemoryStorageProvider(),
        intelligence_provider=make_provider(server),
    )


@pytest.mark.integration
@pytest.mark.asyncio
async def test_reads_normalized_intelligence_signals_over_real_http(intelligence_server: IntelligenceFixtureServer) -> None:
    provider = make_provider(intelligence_server)

    duplicates = await provider.get_duplicate_groups()
    context = await provider.get_asset_context("asset-a")
    faces = await provider.get_asset_faces("asset-a")
    people = await provider.list_people(page=1, size=2)
    albums = await provider.list_albums()
    stacks = await provider.list_stacks()
    text_search = await provider.search_text("travel", page=1, size=2)
    person_text_search = await provider.search_text_for_person("red Subaru", "person-1", page=1, size=2)
    asset_search = await provider.search_by_asset("asset-a", page=1, size=2)

    assert duplicates.status is SignalStatus.AVAILABLE
    assert duplicates.data[0].duplicate_id == "duplicate-group-1"
    assert duplicates.data[0].asset_ids == ("asset-a", "asset-b")
    assert duplicates.data[0].suggested_keep_asset_ids == ("asset-a",)
    assert duplicates.source == "immich"
    assert duplicates.source_version == "3.x"
    assert duplicates.fetched_at.tzinfo is not None

    assert context.status is SignalStatus.AVAILABLE
    assert context.data.asset_id == "asset-a"
    assert context.data.people_ids == ("person-1",)
    assert context.data.stack_id == "stack-1"
    assert context.data.album_ids == ("album-1",)
    assert context.data.rating == 5
    assert context.data.media_type == "IMAGE"
    assert not hasattr(context.data, "original_path")
    assert not hasattr(context.data, "original_file_name")
    assert not hasattr(context.data, "latitude")

    assert faces.data[0].face_id == "face-1"
    assert faces.data[0].person_id == "person-1"
    assert not hasattr(faces.data[0], "bounding_box")
    assert people.data.people[0].person_id == "person-1"
    assert albums.data[0].album_id == "album-1"
    assert stacks.data[0].primary_asset_id == "asset-a"
    assert text_search.data.query_type == "text"
    assert person_text_search.data.query_type == "text_person"
    assert asset_search.data.query_type == "asset"
    assert text_search.data.asset_ids == ("asset-b",)
    assert person_text_search.data.asset_ids == ("asset-b", "asset-c", "asset-c")
    assert asset_search.data.asset_ids == ("asset-b",)
    assert ("/api/search/smart", {"query": "red Subaru", "personIds": ["person-1"], "page": 1, "size": 2}) in intelligence_server.post_payloads

    methods_and_paths = {(method, path) for method, path, _ in intelligence_server.requests}
    assert ("GET", "/api/duplicates") in methods_and_paths
    assert ("GET", "/api/assets/asset-a") in methods_and_paths
    assert ("GET", "/api/faces") in methods_and_paths
    assert ("POST", "/api/search/smart") in methods_and_paths
    assert all("/original" not in path and "/thumbnail" not in path for _, path, _ in intelligence_server.requests)
    assert all(method == "GET" or path == "/api/search/smart" for method, path, _ in intelligence_server.requests)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_empty_signal_is_available_and_not_a_failed_request(intelligence_server: IntelligenceFixtureServer) -> None:
    intelligence_server.empty_duplicates = True

    result = await make_provider(intelligence_server).get_duplicate_groups()

    assert result.status is SignalStatus.AVAILABLE
    assert result.signal_present is False
    assert result.data == ()
    assert result.error_reason is None


@pytest.mark.integration
@pytest.mark.asyncio
async def test_asset_without_embedding_has_typed_unavailable_result(intelligence_server: IntelligenceFixtureServer) -> None:
    result = await make_provider(intelligence_server).search_by_asset("asset-unembedded")

    assert result.status is SignalStatus.UNAVAILABLE
    assert result.error_reason == "embedding_unavailable"
    assert result.data is None
    assert all("/original" not in path and "/thumbnail" not in path for _, path, _ in intelligence_server.requests)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_missing_asset_is_unavailable_without_being_a_capability_failure(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    result = await make_provider(intelligence_server).get_asset_context("missing")

    assert result.status is SignalStatus.UNAVAILABLE
    assert result.error_reason == "asset_not_found"
    assert result.signal_present is None


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status_code", "expected_status", "expected_reason"),
    [
        (401, SignalStatus.FAILED, "authentication_failed"),
        (403, SignalStatus.FAILED, "permission_denied"),
        (404, SignalStatus.UNAVAILABLE, "capability_or_resource_unavailable"),
        (429, SignalStatus.FAILED, "rate_limited"),
        (503, SignalStatus.FAILED, "server_error"),
    ],
)
async def test_http_errors_map_to_typed_signal_states(
    intelligence_server: IntelligenceFixtureServer,
    status_code: int,
    expected_status: SignalStatus,
    expected_reason: str,
) -> None:
    intelligence_server.status_overrides[("GET", "/api/duplicates")] = status_code

    result = await make_provider(intelligence_server).get_duplicate_groups()

    assert result.status is expected_status
    assert result.error_reason == expected_reason
    assert result.signal_present is None
    assert result.data is None


@pytest.mark.integration
@pytest.mark.asyncio
async def test_timeout_malformed_oversized_and_partial_signals_fail_closed(intelligence_server: IntelligenceFixtureServer) -> None:
    intelligence_server.timeout_paths.add(("GET", "/api/duplicates"))
    timed_out = await make_provider(intelligence_server, timeout_seconds=0.02).get_duplicate_groups()
    assert timed_out.status is SignalStatus.FAILED
    assert timed_out.error_reason == "timeout"

    intelligence_server.timeout_paths.clear()
    intelligence_server.malformed_paths.add(("GET", "/api/duplicates"))
    malformed = await make_provider(intelligence_server).get_duplicate_groups()
    assert malformed.status is SignalStatus.FAILED
    assert malformed.error_reason == "malformed_response"

    intelligence_server.malformed_paths.clear()
    intelligence_server.oversized_paths.add(("GET", "/api/duplicates"))
    oversized = await make_provider(intelligence_server, max_response_bytes=100).get_duplicate_groups()
    assert oversized.status is SignalStatus.FAILED
    assert oversized.error_reason == "response_too_large"

    intelligence_server.oversized_paths.clear()
    intelligence_server.streamed_oversized_paths.add(("GET", "/api/duplicates"))
    streamed_oversized = await make_provider(intelligence_server, max_response_bytes=100).get_duplicate_groups()
    assert streamed_oversized.status is SignalStatus.FAILED
    assert streamed_oversized.error_reason == "response_too_large"

    intelligence_server.streamed_oversized_paths.clear()
    intelligence_server.status_overrides[("GET", "/api/albums")] = 503
    partial = await make_provider(intelligence_server).get_asset_context("asset-a")
    assert partial.status is SignalStatus.FAILED
    assert partial.error_reason == "partial_signal_failure:album_context_server_error"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_composed_smart_search_maps_timeout_and_http_failures_over_real_http(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    intelligence_server.status_overrides[("POST", "/api/search/smart")] = 400
    rejected = await make_provider(intelligence_server).search_text_for_person("red Subaru", "person-1", page=1, size=2)

    assert rejected.status is SignalStatus.FAILED
    assert rejected.error_reason == "request_rejected"

    intelligence_server.status_overrides.clear()
    intelligence_server.status_overrides[("POST", "/api/search/smart")] = 503
    failed = await make_provider(intelligence_server).search_text_for_person("red Subaru", "person-1", page=1, size=2)

    assert failed.status is SignalStatus.FAILED
    assert failed.error_reason == "server_error"

    intelligence_server.status_overrides.clear()
    intelligence_server.timeout_paths.add(("POST", "/api/search/smart"))
    timed_out = await make_provider(intelligence_server, timeout_seconds=0.02).search_text_for_person(
        "red Subaru", "person-1", page=1, size=2
    )

    assert timed_out.status is SignalStatus.FAILED
    assert timed_out.error_reason == "timeout"
    assert all("/original" not in path and "/thumbnail" not in path for _, path, _ in intelligence_server.requests)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_person_resolution_and_person_asset_constraint_use_supported_real_http_contract(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    provider = make_provider(intelligence_server)

    people = await provider.search_people("Andrii")
    assets = await provider.search_assets_by_person("person-1", page=1, size=3)

    assert people.status is SignalStatus.AVAILABLE
    assert people.data[0].person_id == "person-1"
    assert people.data[0].display_name == "Andrii"
    assert assets.status is SignalStatus.AVAILABLE
    assert assets.data.asset_ids == ("asset-a", "asset-b", "asset-b")
    assert assets.data.total == 5
    assert assets.data.next_page == 2
    assert ("/api/search/metadata", {"personIds": ["person-1"], "page": 1, "size": 3}) in intelligence_server.post_payloads
    assert all("/original" not in path and "/thumbnail" not in path for _, path, _ in intelligence_server.requests)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_person_and_smart_search_empty_ambiguous_unavailable_and_timeout_states_are_explicit(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    provider = make_provider(intelligence_server, timeout_seconds=0.02)

    no_match = await provider.search_people("nobody")
    ambiguous = await provider.search_people("ambiguous")
    empty_search = await provider.search_text("empty", page=1, size=2)
    intelligence_server.status_overrides[("GET", "/api/search/person")] = 503
    failed_people = await provider.search_people("Andrii")
    intelligence_server.status_overrides.clear()
    intelligence_server.timeout_paths.add(("POST", "/api/search/smart"))
    timed_out_search = await provider.search_text("red Subaru", page=1, size=2)

    assert no_match.status is SignalStatus.AVAILABLE
    assert no_match.signal_present is False
    assert no_match.data == ()
    assert ambiguous.status is SignalStatus.AVAILABLE
    assert len(ambiguous.data) == 2
    assert empty_search.status is SignalStatus.AVAILABLE
    assert empty_search.signal_present is False
    assert empty_search.data.asset_ids == ()
    assert failed_people.status is SignalStatus.FAILED
    assert failed_people.error_reason == "server_error"
    assert timed_out_search.status is SignalStatus.FAILED
    assert timed_out_search.error_reason == "timeout"
    assert ("/api/search/smart", {"query": "empty", "page": 1, "size": 2}) in intelligence_server.post_payloads


@pytest.mark.integration
@pytest.mark.asyncio
async def test_conversational_query_runs_full_real_http_flow_without_media_download(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    result = await make_query_service(intelligence_server).query_photos(
        "Find Andrii in front of a red Subaru.", limit=3
    )

    assert result["status"] == "completed"
    assert result["parsed_query"] == {"person_name": "Andrii", "semantic_query": "red Subaru"}
    assert result["count"] == 2
    assert [item["asset_id"] for item in result["results"]] == ["asset-b", "asset-c"]
    assert result["explanation"]["combination"] == "server_side_person_constrained"
    assert "Immich Smart Search query 'red Subaru' constrained to person 'Andrii'" in result["explanation"]["summary"]
    assert result["unavailable_signals"] == []
    assert result["failed_signals"] == []
    assert result["signals"][1]["strategy"] == "server_side_person_constrained"
    assert result["signals"][1]["person_constraint"] == "Andrii"

    methods_and_paths = {(method, path) for method, path, _ in intelligence_server.requests}
    assert ("GET", "/api/search/person") in methods_and_paths
    assert ("POST", "/api/search/metadata") not in methods_and_paths
    assert ("/api/search/smart", {"query": "red Subaru", "personIds": ["person-1"], "page": 1, "size": 10}) in intelligence_server.post_payloads
    assert all("/original" not in path and "/thumbnail" not in path for _, path, _ in intelligence_server.requests)
    assert all(method == "GET" or path == "/api/search/smart" for method, path, _ in intelligence_server.requests)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_query_preserves_unavailable_and_failed_signal_states_over_real_http(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    intelligence_server.status_overrides[("GET", "/api/search/person")] = 404
    person_unavailable = await make_query_service(intelligence_server).query_photos(
        "find Andrii in front of red Subaru", limit=3
    )

    assert person_unavailable["status"] == "unavailable"
    assert person_unavailable["results"] == []
    assert person_unavailable["explanation"]["combination"] is None
    assert person_unavailable["unavailable_signals"][0]["signal"] == "person"
    assert person_unavailable["unavailable_signals"][0]["error_reason"] == "capability_or_resource_unavailable"
    assert "Smart Search was not requested" in person_unavailable["explanation"]["summary"]
    assert not any(path == "/api/search/metadata" for path, _ in intelligence_server.post_payloads)
    assert not any(path == "/api/search/smart" for path, _ in intelligence_server.post_payloads)

    intelligence_server.requests.clear()
    intelligence_server.post_payloads.clear()
    intelligence_server.status_overrides.clear()
    intelligence_server.status_overrides[("POST", "/api/search/smart")] = 503
    smart_failed = await make_query_service(intelligence_server).query_photos(
        "find Andrii in front of red Subaru", limit=3
    )

    assert smart_failed["status"] == "failed"
    assert smart_failed["results"] == []
    assert smart_failed["explanation"]["combination"] == "server_side_person_constrained"
    assert smart_failed["failed_signals"][0]["signal"] == "smart_search"
    assert smart_failed["failed_signals"][0]["error_reason"] == "server_error"
    assert "Server-side person-constrained Smart Search was not evaluated" in smart_failed["explanation"]["summary"]
    assert not any(path == "/api/search/metadata" for path, _ in intelligence_server.post_payloads)
    assert ("POST", "/api/search/smart", {}) in intelligence_server.requests


@pytest.mark.integration
@pytest.mark.asyncio
async def test_query_api_requires_auth_and_returns_typed_real_http_result(
    monkeypatch,
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    service = make_query_service(intelligence_server)
    monkeypatch.setenv("IMMICH_AI_CURATOR_API_KEY", "curator-secret")
    previous_service_override = app.dependency_overrides.get(get_analysis_service)
    previous_auth_override = app.dependency_overrides.get(require_api_key)
    app.dependency_overrides[get_analysis_service] = lambda: service
    app.dependency_overrides.pop(require_api_key, None)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://curator.test") as client:
            missing = await client.post("/api/query", json={"query": "find Andrii"})
            invalid = await client.post(
                "/api/query", json={"query": "find Andrii"}, headers={"X-API-Key": "wrong"}
            )
            valid = await client.post(
                "/api/query",
                json={"query": "find Andrii in front of red Subaru", "limit": 3},
                headers={"X-API-Key": "curator-secret"},
            )
            empty = await client.post(
                "/api/query", json={"query": ""}, headers={"X-API-Key": "curator-secret"}
            )
            over_limit = await client.post(
                "/api/query",
                json={"query": "search red Subaru", "limit": 101},
                headers={"X-API-Key": "curator-secret"},
            )
            unsupported = await client.post(
                "/api/query",
                json={"query": "what happened in Kyiv?"},
                headers={"X-API-Key": "curator-secret"},
            )
            health = await client.get("/api/health")
    finally:
        if previous_auth_override is None:
            app.dependency_overrides.pop(require_api_key, None)
        else:
            app.dependency_overrides[require_api_key] = previous_auth_override
        if previous_service_override is None:
            app.dependency_overrides.pop(get_analysis_service, None)
        else:
            app.dependency_overrides[get_analysis_service] = previous_service_override

    assert missing.status_code == 401
    assert invalid.status_code == 401
    assert valid.status_code == 200
    assert empty.status_code == 422
    assert over_limit.status_code == 422
    assert unsupported.status_code == 200
    assert unsupported.json()["status"] == "unsupported_query"
    payload = valid.json()
    assert payload["status"] == "completed"
    assert payload["explanation"]["combination"] == "server_side_person_constrained"
    assert [item["asset_id"] for item in payload["results"]] == ["asset-b", "asset-c"]
    evidence = payload["results"][0]["signals"]
    assert [signal["signal"] for signal in evidence] == ["person", "smart_search"]
    assert evidence[0]["person_id"] is None
    assert evidence[0]["limit"] == 10
    assert evidence[0]["pages_examined"] == 0
    assert evidence[0]["request_count"] == 1
    assert evidence[1]["limit"] == 10
    assert evidence[1]["pages_examined"] == 1
    assert evidence[1]["examined_candidates"] == 3
    assert evidence[1]["candidate_budget"] == 30
    assert evidence[1]["request_count"] == 1
    assert evidence[1]["failed_page"] is None
    assert evidence[1]["strategy"] == "server_side_person_constrained"
    assert evidence[1]["person_constraint"] == "Andrii"
    assert health.status_code == 200
    assert all("/original" not in path and "/thumbnail" not in path for _, path, _ in intelligence_server.requests)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_bounded_multi_page_composed_query_uses_four_real_http_requests_and_never_uses_independent_sets(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    intelligence_server.smart_search_pages["red car"] = {1: (["global-top-n-only"], 1, None)}
    intelligence_server.composed_smart_search_pages["red car"] = {
        1: (["person-ranked-1"], 30, 2),
        2: (["person-ranked-2"], 30, 3),
        3: (["desired-person-result"], 30, 4),
    }

    result = await make_query_service(intelligence_server).query_photos("find Andrii near red car")

    assert result["status"] == "completed"
    assert result["explanation"]["combination"] == "server_side_person_constrained"
    assert [asset["asset_id"] for asset in result["results"]] == [
        "desired-person-result",
        "person-ranked-1",
        "person-ranked-2",
    ]
    person, smart = result["signals"]
    assert person["pages_examined"] == 0
    assert smart["pages_examined"] == 3
    assert smart["stop_reason"] == "page_budget_exhausted"
    assert smart["examined_candidates"] == 3
    assert smart["strategy"] == "server_side_person_constrained"

    metadata_pages = [payload for path, payload in intelligence_server.post_payloads if path == "/api/search/metadata"]
    smart_payloads = [
        payload for path, payload in intelligence_server.post_payloads if path == "/api/search/smart"
    ]
    assert metadata_pages == []
    assert smart_payloads == [
        {"query": "red car", "personIds": ["person-1"], "page": 1, "size": 10},
        {"query": "red car", "personIds": ["person-1"], "page": 2, "size": 10},
        {"query": "red car", "personIds": ["person-1"], "page": 3, "size": 10},
    ]
    external_requests = [
        (method, path)
        for method, path, _ in intelligence_server.requests
        if path in {"/api/search/person", "/api/search/metadata", "/api/search/smart"}
    ]
    assert len(external_requests) == 4
    assert len(external_requests) <= 7
    assert all("/original" not in path and "/thumbnail" not in path for _, path, _ in intelligence_server.requests)
    assert all(method == "GET" or path == "/api/search/smart" for method, path, _ in intelligence_server.requests)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_real_http_repeated_next_page_and_composed_page_two_failure_fail_closed_without_hidden_fanout(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    intelligence_server.smart_search_pages["loop car"] = {1: (["asset-a"], 2, 1)}
    looped = await make_query_service(intelligence_server).query_photos("search loop car")

    assert looped["status"] == "failed"
    assert looped["signals"][0]["stop_reason"] == "repeated_next_page"
    assert looped["signals"][0]["failed_page"] == 1
    loop_pages = [
        payload["page"]
        for path, payload in intelligence_server.post_payloads
        if path == "/api/search/smart" and payload.get("query") == "loop car"
    ]
    assert loop_pages == [1]

    intelligence_server.requests.clear()
    intelligence_server.post_payloads.clear()
    intelligence_server.composed_smart_search_pages["failure car"] = {1: (["asset-a"], 2, 2)}
    intelligence_server.page_status_overrides[("/api/search/smart", 2)] = 503
    failed = await make_query_service(intelligence_server).query_photos("find Andrii near failure car")

    assert failed["status"] == "failed"
    assert failed["results"] == []
    person, smart = failed["signals"]
    assert person["status"] == "available"
    assert smart["status"] == "failed"
    assert smart["stop_reason"] == "page_request_failed"
    assert smart["failed_page"] == 2
    assert len(intelligence_server.post_payloads) == 2
    assert all(path == "/api/search/smart" for path, _ in intelligence_server.post_payloads)
    assert all(payload.get("personIds") == ["person-1"] for _, payload in intelligence_server.post_payloads)
    assert all("/original" not in path and "/thumbnail" not in path for _, path, _ in intelligence_server.requests)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_real_http_composed_malformed_next_page_is_typed_query_failure(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    intelligence_server.composed_smart_search_pages["malformed car"] = {
        1: (["asset-a"], 1, "not-a-page")
    }  # type: ignore[dict-item]

    result = await make_query_service(intelligence_server).query_photos("find Andrii near malformed car")

    assert result["status"] == "failed"
    signal = result["signals"][1]
    assert signal["status"] == "failed"
    assert signal["stop_reason"] == "malformed_next_page"
    assert signal["failed_page"] == 1
    assert signal["error_reason"] == "malformed_next_page"
    assert result["results"] == []
    assert all("/original" not in path and "/thumbnail" not in path for _, path, _ in intelligence_server.requests)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_disabled_tool_action_executor_never_mutates_real_tcp_fixture(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    from immich_ai_curator.services.curator_tools import (
        AlbumSuggestionInput,
        CuratorToolService,
        SuggestionEvidence,
    )

    tools = CuratorToolService(make_provider(intelligence_server))
    suggestion = tools.suggest_album(
        AlbumSuggestionInput(
            title="Proposal only",
            asset_ids=("asset-a",),
            evidence=(
                SuggestionEvidence(
                    kind="fixture_signal",
                    source="immich",
                    source_version="3.x",
                    reference="fixture-only",
                    summary="Non-mutating test evidence.",
                ),
            ),
            explanation="A proposal is not an executed action.",
            uncertainty="No event inference is implemented.",
        )
    ).data
    proposal = tools.propose_create_album(suggestion)

    unconfirmed = await tools.execute_mutation(proposal, confirmed=False)
    confirmed = await tools.execute_mutation(proposal, confirmed=True)

    assert unconfirmed.executed is False
    assert unconfirmed.error_reason == "explicit_confirmation_required"
    assert confirmed.executed is False
    assert confirmed.error_reason == "mutation_executor_disabled"
    assert intelligence_server.requests == []
    assert intelligence_server.post_payloads == []


@pytest.mark.integration
@pytest.mark.asyncio
async def test_mutation_adapter_create_album_uses_only_documented_typed_body(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    from immich_ai_curator.adapters.immich.mutation_v3 import ImmichV3MutationAdapter
    from immich_ai_curator.services.mutations import CreateAlbumInput, MutationCapability

    adapter = ImmichV3MutationAdapter(intelligence_server.base_url, intelligence_server.api_key)
    capabilities = await adapter.get_mutation_capabilities()
    result = await adapter.create_album(CreateAlbumInput("Kyiv 2023", ("asset-a", "asset-b"), "Proposal"))

    assert capabilities.supports(MutationCapability.ALBUM_CREATE)
    assert result.succeeded is True
    assert result.data.album_id == "album-created-1"
    assert intelligence_server.requests == [("POST", "/api/albums", {})]
    assert intelligence_server.post_payloads == [
        ("/api/albums", {"albumName": "Kyiv 2023", "assetIds": ["asset-a", "asset-b"], "description": "Proposal"})
    ]


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "expected"),
    [(400, "invalid_request"), (401, "authentication_failed"), (403, "permission_denied"), (404, "upstream_not_found"), (500, "server_error")],
)
async def test_mutation_adapter_maps_http_failure_to_typed_result(
    intelligence_server: IntelligenceFixtureServer, status: int, expected: str
) -> None:
    from immich_ai_curator.adapters.immich.mutation_v3 import ImmichV3MutationAdapter
    from immich_ai_curator.services.mutations import CreateAlbumInput

    intelligence_server.status_overrides[("POST", "/api/albums")] = status
    result = await ImmichV3MutationAdapter(
        intelligence_server.base_url, intelligence_server.api_key
    ).create_album(CreateAlbumInput("Kyiv 2023", ("asset-a",)))

    assert result.succeeded is False
    assert result.error_reason == expected
    assert intelligence_server.album_create_count == 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_durable_confirmed_create_album_calls_real_tcp_fixture_once_and_repeated_confirmation_is_idempotent(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    from immich_ai_curator.adapters.immich.mutation_v3 import ImmichV3MutationAdapter
    from immich_ai_curator.services.curator_tools import CreateAlbumActionParameters, SuggestionEvidence
    from immich_ai_curator.services.durable_actions import DurableActionService
    from immich_ai_curator.services.storage import InMemoryStorageProvider

    service = DurableActionService(
        InMemoryStorageProvider(),
        ImmichV3MutationAdapter(intelligence_server.base_url, intelligence_server.api_key),
    )
    proposal = await service.create_album_proposal(
        CreateAlbumActionParameters("Kyiv 2023", ("asset-a",)),
        evidence=(
            SuggestionEvidence(
                kind="fixture_signal",
                source="immich",
                source_version="3.x",
                reference="fixture-reference",
                summary="Bounded test evidence.",
            ),
        ),
        explanation="A persisted proposal requires confirmation.",
    )

    assert intelligence_server.requests == []
    succeeded = await service.confirm_action(proposal.action_id)
    repeated = await service.confirm_action(proposal.action_id)

    assert succeeded.status.value == "succeeded"
    assert repeated == succeeded
    assert intelligence_server.album_create_count == 1
    assert [request[:2] for request in intelligence_server.requests] == [("POST", "/api/albums")]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_durable_rejection_makes_zero_real_tcp_mutation_calls(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    from immich_ai_curator.adapters.immich.mutation_v3 import ImmichV3MutationAdapter
    from immich_ai_curator.services.curator_tools import CreateAlbumActionParameters, SuggestionEvidence
    from immich_ai_curator.services.durable_actions import DurableActionService
    from immich_ai_curator.services.storage import InMemoryStorageProvider

    service = DurableActionService(
        InMemoryStorageProvider(),
        ImmichV3MutationAdapter(intelligence_server.base_url, intelligence_server.api_key),
    )
    proposal = await service.create_album_proposal(
        CreateAlbumActionParameters("Never Create", ("asset-a",)),
        evidence=(
            SuggestionEvidence(
                kind="fixture_signal",
                source="immich",
                source_version="3.x",
                reference="fixture-reference",
                summary="Bounded test evidence.",
            ),
        ),
        explanation="A persisted proposal can be rejected.",
    )

    rejected = service.reject_action(proposal.action_id)

    assert rejected.status.value == "rejected"
    assert intelligence_server.requests == []
    assert intelligence_server.post_payloads == []


@pytest.mark.integration
@pytest.mark.asyncio
async def test_mutation_adapter_maps_malformed_response_and_timeout_without_retry(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    from immich_ai_curator.adapters.immich.mutation_v3 import ImmichV3MutationAdapter
    from immich_ai_curator.services.mutations import CreateAlbumInput

    intelligence_server.malformed_paths.add(("POST", "/api/albums"))
    malformed = await ImmichV3MutationAdapter(
        intelligence_server.base_url, intelligence_server.api_key
    ).create_album(CreateAlbumInput("Malformed", ("asset-a",)))

    intelligence_server.malformed_paths.clear()
    intelligence_server.timeout_paths.add(("POST", "/api/albums"))
    timed_out = await ImmichV3MutationAdapter(
        intelligence_server.base_url, intelligence_server.api_key, timeout_seconds=0.01
    ).create_album(CreateAlbumInput("Timeout", ("asset-a",)))

    assert malformed.succeeded is False
    assert malformed.error_reason == "malformed_response"
    assert timed_out.succeeded is False
    assert timed_out.error_reason == "timeout"
    assert len([request for request in intelligence_server.requests if request[:2] == ("POST", "/api/albums")]) == 2


@pytest.mark.integration
@pytest.mark.asyncio
async def test_bounded_llm_research_uses_closed_tools_over_real_tcp_and_persists_proposal_without_mutation(
    intelligence_server: IntelligenceFixtureServer,
) -> None:
    from dataclasses import dataclass

    from immich_ai_curator.services.conversation import (
        BoundedConversationService,
        LLMAlbumSuggestion,
        LLMClaim,
        LLMDecision,
        LLMFinalAnswer,
        LLMToolCall,
    )
    from immich_ai_curator.services.curator_tools import CuratorToolService
    from immich_ai_curator.services.durable_actions import DurableActionService
    from immich_ai_curator.services.mutations import MutationCapabilities, MutationCapability
    from immich_ai_curator.services.storage import InMemoryStorageProvider

    @dataclass
    class FixtureLLM:
        decisions: list[LLMDecision]

        async def decide(self, **kwargs) -> LLMDecision:
            return self.decisions.pop(0)

        async def finalize(self, **kwargs) -> LLMFinalAnswer:
            return LLMFinalAnswer(
                "I found bounded matching assets and prepared a proposal.",
                (LLMClaim("Immich returned bounded person-constrained matches.", ("trace-2",)),),
                (),
                None,
                LLMAlbumSuggestion(
                    "Subaru review",
                    ("asset-b", "asset-c", "asset-c"),
                    ("trace-2",),
                    "The bounded Smart Search response supplied these assets.",
                    "This is not a full-library recall claim.",
                ),
            )

    @dataclass
    class NoCallMutationProvider:
        calls: list[object]

        async def get_mutation_capabilities(self) -> MutationCapabilities:
            return MutationCapabilities("immich", "3.x", frozenset({MutationCapability.ALBUM_CREATE}))

        async def create_album(self, request):
            self.calls.append(request)
            raise AssertionError("conversation proposal must not execute a mutation")

    mutation = NoCallMutationProvider([])
    service = BoundedConversationService(
        CuratorToolService(make_provider(intelligence_server)),
        FixtureLLM(
            [
                LLMDecision((LLMToolCall("search_person", {"name": "Andrii"}),), False),
                LLMDecision(
                    (LLMToolCall("search_smart_for_person", {"query": "red Subaru", "person_id": "person-1"}),),
                    True,
                ),
            ]
        ),
        durable_actions=DurableActionService(InMemoryStorageProvider(), mutation),
    )

    result = await service.converse("Find Andrii near a red Subaru and suggest an album")

    assert result.status.value == "completed"
    assert result.action is not None
    assert result.action.status.value == "awaiting_confirmation"
    assert result.action.parameters.asset_ids == ("asset-b", "asset-c")
    assert mutation.calls == []
    assert [request[:2] for request in intelligence_server.requests] == [
        ("GET", "/api/search/person"),
        ("POST", "/api/search/smart"),
    ]
    assert intelligence_server.post_payloads == [
        ("/api/search/smart", {"query": "red Subaru", "personIds": ["person-1"], "page": 1, "size": 20})
    ]
    assert not any("original" in path or "thumbnail" in path or path == "/api/albums" for _, path, _ in intelligence_server.requests)
