from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import urlparse

import httpx
import pytest

from immich_ai_curator.adapters.immich.client import ImmichClient
from immich_ai_curator.adapters.immich.exceptions import ImmichError, ImmichTimeoutError
from immich_ai_curator.api.routes import get_analysis_service, require_api_key
from immich_ai_curator.main import app
from immich_ai_curator.services.analysis import AnalysisService
from immich_ai_curator.services.duplicate_discovery import DuplicateDiscoveryService
from immich_ai_curator.services.immich_asset_service import ImmichAssetProvider
from immich_ai_curator.services.storage import InMemoryStorageProvider


class _ImmichFixtureHandler(BaseHTTPRequestHandler):
    server: ImmichFixtureServer

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if self.headers.get("x-api-key") != self.server.api_key:
            self.send_error(401, "unauthorized")
            return

        parts = [part for part in path.split("/") if part]
        asset_id = parts[2] if len(parts) >= 3 and parts[:2] == ["api", "assets"] else None
        is_thumbnail = len(parts) == 4 and parts[3] in {"thumbnail", "original"}
        is_original = len(parts) == 4 and parts[3] == "original"
        if asset_id is None:
            self.send_error(404, "not found")
            return
        if asset_id == "timeout":
            asyncio.run(asyncio.sleep(0.2))
        if asset_id == "server-error":
            self.send_error(503, "fixture failure")
            return
        if asset_id == "missing-media" and is_thumbnail:
            self.send_error(404, "thumbnail not found")
            return

        assets = self.server.asset_bytes
        if asset_id not in assets:
            self.send_error(404, "asset not found")
            return

        if is_thumbnail:
            if is_original:
                self._send_bytes(assets[asset_id], "application/octet-stream")
            else:
                self._send_bytes(assets[asset_id], "application/octet-stream")
        else:
            self._send_json({"id": asset_id, "originalFileName": f"{asset_id}.jpg", "type": "IMAGE"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if self.headers.get("x-api-key") != self.server.api_key or path != "/api/search/metadata":
            self.send_error(404, "not found")
            return
        length = int(self.headers.get("content-length", "0"))
        request = json.loads(self.rfile.read(length) or b"{}")
        page = int(request.get("page", 1))
        size = int(request.get("size", 100))
        assets = [
            {"id": asset_id, "originalFileName": f"{asset_id}.jpg", "type": "IMAGE"}
            for asset_id in self.server.asset_bytes
        ]
        start = (page - 1) * size
        items = assets[start : start + size]
        next_page = str(page + 1) if start + size < len(assets) else None
        self._send_json(
            {
                "albums": [],
                "assets": {
                    "items": items,
                    "count": len(items),
                    "total": len(assets),
                    "nextPage": next_page,
                    "facets": [],
                },
            }
        )

    def _send_json(self, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, body: bytes, content_type: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        return None


class ImmichFixtureServer(ThreadingHTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _ImmichFixtureHandler)
        self.api_key = "immich-fixture-key"
        self.asset_bytes = {
            "asset-a": b"same-image-bytes",
            "asset-b": b"same-image-bytes",
            "asset-c": b"different-image-bytes",
            "missing-media": b"metadata-only",
        }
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
def immich_server():
    server = ImmichFixtureServer()
    server.start()
    try:
        yield server
    finally:
        server.stop()


def make_service(server: ImmichFixtureServer, *, timeout: float = 5.0) -> AnalysisService:
    settings = SimpleNamespace(
        service=SimpleNamespace(enable_demo_reasoning=False),
        plugins=SimpleNamespace(enabled=["duplicate_detector"], disabled=[]),
        thresholds=SimpleNamespace(confidence_min=0.55),
        immich=SimpleNamespace(api_base_url=server.base_url, api_key=server.api_key),
    )
    provider = ImmichAssetProvider(settings=settings)
    provider.client.timeout = timeout
    provider.client.thumbnail_timeout = timeout
    provider.client.read_timeout = timeout
    provider.client.request_timeout = httpx.Timeout(timeout, connect=timeout, read=timeout, write=timeout, pool=timeout)
    provider.client.media_timeout = httpx.Timeout(timeout, connect=timeout, read=timeout, write=timeout, pool=timeout)
    return AnalysisService(settings=settings, asset_provider=provider, storage=InMemoryStorageProvider())


@pytest.mark.integration
@pytest.mark.asyncio
async def test_full_http_analysis_flow_reaches_deterministic_detector(immich_server: ImmichFixtureServer) -> None:
    service = make_service(immich_server)

    result = await service.analyze_asset(
        "asset-a",
        payload={"asset_id": "asset-a", "duplicate_candidate_ids": ["asset-b"]},
    )

    detector = result["results"]["duplicate_detector"]
    assert result["asset"]["id"] == "asset-a"
    assert detector["status"] == "complete"
    assert detector["is_duplicate"] is True
    assert detector["similarity_score"] == 1.0


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("asset_id, candidate_id, expected_duplicate", [("asset-a", "asset-b", True), ("asset-a", "asset-c", False)])
async def test_same_and_different_media_bytes_are_distinguished(
    immich_server: ImmichFixtureServer, asset_id: str, candidate_id: str, expected_duplicate: bool
) -> None:
    service = make_service(immich_server)

    result = await service.analyze_asset(
        asset_id,
        payload={"asset_id": asset_id, "duplicate_candidate_ids": [candidate_id]},
    )

    detector = result["results"]["duplicate_detector"]
    assert detector["status"] == "complete"
    assert detector["is_duplicate"] is expected_duplicate


@pytest.mark.integration
@pytest.mark.asyncio
async def test_missing_media_is_unavailable_without_fake_duplicate(immich_server: ImmichFixtureServer) -> None:
    result = await make_service(immich_server).analyze_asset("missing-media")

    detector = result["results"]["duplicate_detector"]
    assert detector["status"] == "unavailable"
    assert detector["is_duplicate"] is False
    assert detector["similarity_score"] == 0.0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_immich_timeout_and_5xx_are_mapped(immich_server: ImmichFixtureServer) -> None:
    client = ImmichClient(immich_server.base_url, immich_server.api_key, timeout=0.05, thumbnail_timeout=0.05)
    service = make_service(immich_server, timeout=0.05)

    with pytest.raises(ImmichTimeoutError):
        await client.aget_asset("timeout")
    with pytest.raises(ImmichError):
        await client.aget_asset("server-error")
    with pytest.raises(ImmichTimeoutError):
        await service.analyze_asset("timeout")
    with pytest.raises(ImmichError):
        await service.analyze_asset("server-error")


@pytest.mark.integration
@pytest.mark.asyncio
async def test_library_wide_discovery_uses_paginated_hash_index(immich_server: ImmichFixtureServer) -> None:
    storage = InMemoryStorageProvider()
    provider = ImmichAssetProvider(
        settings=SimpleNamespace(
            immich=SimpleNamespace(api_base_url=immich_server.base_url, api_key=immich_server.api_key)
        )
    )

    result = await DuplicateDiscoveryService(provider.client, storage, page_size=2).discover()

    assert result["assets_seen"] == 4
    assert result["unavailable_assets"][0]["asset_id"] == "missing-media"
    assert "not found" in result["unavailable_assets"][0]["reason"]
    assert result["duplicate_groups"] == [
        {
            "sha256": "".join(__import__("hashlib").sha256(b"same-image-bytes").hexdigest()),
            "asset_ids": ["asset-a", "asset-b"],
            "size": 2,
        }
    ]
    assert len(storage.get_content_hashes()) == 3


@pytest.mark.integration
@pytest.mark.asyncio
async def test_library_wide_discovery_scales_by_hash_index(immich_server: ImmichFixtureServer) -> None:
    immich_server.asset_bytes = {
        f"asset-{index:03d}": f"content-{index // 2:03d}".encode() for index in range(120)
    }
    storage = InMemoryStorageProvider()
    provider = ImmichAssetProvider(
        settings=SimpleNamespace(
            immich=SimpleNamespace(api_base_url=immich_server.base_url, api_key=immich_server.api_key)
        )
    )

    result = await DuplicateDiscoveryService(provider.client, storage, page_size=13).discover()

    assert result["assets_seen"] == 120
    assert len(result["duplicate_groups"]) == 60
    assert all(group["size"] == 2 for group in result["duplicate_groups"])
    assert len(storage.get_content_hashes()) == 120


@pytest.mark.integration
@pytest.mark.asyncio
async def test_curator_auth_cannot_be_bypassed_in_async_api_flow(monkeypatch, immich_server: ImmichFixtureServer) -> None:
    service = make_service(immich_server)
    monkeypatch.setenv("IMMICH_AI_CURATOR_API_KEY", "curator-secret")
    previous_service_override = app.dependency_overrides.get(get_analysis_service)
    previous_auth_override = app.dependency_overrides.get(require_api_key)
    app.dependency_overrides[get_analysis_service] = lambda: service
    app.dependency_overrides.pop(require_api_key, None)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://curator.test") as client:
            missing = await client.post("/api/analyze", json={"asset_id": "asset-a"})
            invalid = await client.post("/api/analyze", json={"asset_id": "asset-a"}, headers={"X-API-Key": "wrong"})
            valid = await client.post(
                "/api/analyze",
                json={"asset_id": "asset-a", "duplicate_candidate_ids": ["asset-b"]},
                headers={"X-API-Key": "curator-secret"},
            )
            discovery = await client.post(
                "/api/duplicates/discover",
                json={"page_size": 2},
                headers={"X-API-Key": "curator-secret"},
            )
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
    assert valid.json()["results"]["duplicate_detector"]["is_duplicate"] is True
    assert discovery.status_code == 200
    assert discovery.json()["duplicate_groups"][0]["asset_ids"] == ["asset-a", "asset-b"]
