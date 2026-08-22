from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from immich_ai_curator.adapters.immich.intelligence_v3 import ImmichV3IntelligenceAdapter
from immich_ai_curator.services.immich_intelligence_provider import ImmichIntelligenceProvider
from immich_ai_curator.services.intelligence import SignalStatus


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
        if path == "/api/people":
            self._send_json(
                {
                    "people": [
                        {"id": "person-1", "isHidden": False, "isFavorite": True},
                        {"id": "person-2", "isHidden": True, "isFavorite": False},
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
        if path != "/api/search/smart":
            self._send_json({"message": "not found"}, status=404)
            return

        length = int(self.headers.get("content-length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        if payload.get("queryAssetId") == "asset-unembedded":
            self._send_json({"message": "Asset asset-unembedded has no embedding"}, status=400)
            return
        if "query" not in payload and "queryAssetId" not in payload:
            self._send_json({"message": "missing query"}, status=400)
            return
        self._send_json(
            {
                "albums": [],
                "assets": {
                    "items": [{"id": "asset-b"}],
                    "count": 1,
                    "total": 1,
                    "nextPage": None,
                    "facets": [],
                },
            }
        )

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
        self.status_overrides: dict[tuple[str, str], int] = {}
        self.malformed_paths: set[tuple[str, str]] = set()
        self.oversized_paths: set[tuple[str, str]] = set()
        self.streamed_oversized_paths: set[tuple[str, str]] = set()
        self.timeout_paths: set[tuple[str, str]] = set()
        self.timeout_delay_seconds = 0.2
        self.oversized_padding_length = 4096
        self.requests: list[tuple[str, str, dict[str, list[str]]]] = []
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
    assert asset_search.data.query_type == "asset"
    assert text_search.data.asset_ids == ("asset-b",)
    assert asset_search.data.asset_ids == ("asset-b",)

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
