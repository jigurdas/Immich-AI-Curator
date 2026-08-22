from __future__ import annotations

import hashlib

import pytest

from immich_ai_curator.services.duplicate_discovery import DuplicateDiscoveryService
from immich_ai_curator.services.storage import InMemoryStorageProvider


class TrackingClient:
    def __init__(self, assets: dict[str, bytes], failures: set[str] | None = None) -> None:
        self.assets = assets
        self.failures = failures or set()
        self.original_calls: list[str] = []

    async def alist_assets_page(self, page: int = 1, size: int = 100):
        values = list(self.assets)
        start = (page - 1) * size
        items = [{"id": asset_id} for asset_id in values[start : start + size]]
        next_page = page + 1 if start + size < len(values) else None
        return items, next_page

    async def aget_original_sha256(self, asset_id: str, chunk_size: int = 1024 * 1024):
        self.original_calls.append(asset_id)
        if asset_id in self.failures:
            raise TimeoutError(f"failed {asset_id}")
        content = self.assets[asset_id]
        return hashlib.sha256(content).hexdigest(), len(content)


@pytest.mark.asyncio
async def test_timeout_is_isolated_and_progress_is_structured() -> None:
    client = TrackingClient({"a": b"same", "bad": b"ignored", "b": b"same"}, {"bad"})
    storage = InMemoryStorageProvider()
    progress: list[dict] = []

    result = await DuplicateDiscoveryService(client, storage, page_size=1).discover(
        run_id="run-1", progress_sink=progress.append
    )

    assert result["assets_seen"] == 3
    assert result["assets_processed"] == 2
    assert result["hashed"] == 2
    assert result["unavailable_assets"][0]["asset_id"] == "bad"
    assert result["duplicate_groups"][0]["asset_ids"] == ["a", "b"]
    assert storage.get_discovery_checkpoints("run-1")["bad"]["status"] == "failed"
    assert {"discovered", "processed", "hashed", "failed", "skipped_resumed", "duplicate_groups", "current_asset", "elapsed_seconds"} <= progress[-1].keys()


@pytest.mark.asyncio
async def test_checkpoint_survives_partial_failure_and_resume_skips_successes() -> None:
    storage = InMemoryStorageProvider()
    first_client = TrackingClient({"a": b"a", "b": b"b"}, {"b"})
    first = await DuplicateDiscoveryService(first_client, storage, page_size=2).discover(run_id="run-2")

    assert first["assets_processed"] == 1
    assert storage.get_discovery_checkpoints("run-2")["a"]["status"] == "success"
    assert storage.get_discovery_checkpoints("run-2")["b"]["status"] == "failed"

    second_client = TrackingClient({"a": b"a", "b": b"b"})
    second = await DuplicateDiscoveryService(second_client, storage, page_size=2).discover(run_id="run-2")

    assert second["skipped_resumed"] == 1
    assert second_client.original_calls == ["b"]
    assert second["assets_processed"] == 2
    assert all(checkpoint["status"] == "success" for checkpoint in storage.get_discovery_checkpoints("run-2").values())


@pytest.mark.asyncio
async def test_failed_asset_is_not_claimed_as_non_duplicate() -> None:
    client = TrackingClient({"a": b"same", "bad": b"ignored", "b": b"same"}, {"bad"})
    result = await DuplicateDiscoveryService(client, InMemoryStorageProvider()).discover(run_id="run-3")

    assert result["duplicate_groups"][0]["asset_ids"] == ["a", "b"]
    assert all(group["asset_ids"] != ["bad"] for group in result["duplicate_groups"])
    assert result["unavailable_assets"][0]["reason"].startswith("TimeoutError:")

@pytest.mark.asyncio
async def test_sqlalchemy_checkpoint_survives_provider_recreation(tmp_path) -> None:
    from immich_ai_curator.adapters.sqlalchemy_storage import SQLAlchemyStorageProvider

    database_url = f"sqlite:///{tmp_path / 'checkpoints.sqlite'}"
    first_storage = SQLAlchemyStorageProvider(database_url)
    first_storage.store_discovery_checkpoint(
        "run-durable",
        "asset-1",
        {"status": "success", "sha256": "abc", "source_fingerprint": "v1", "timestamp": "2026-01-01T00:00:00+00:00"},
    )

    second_storage = SQLAlchemyStorageProvider(database_url)
    checkpoint = second_storage.get_discovery_checkpoints("run-durable")["asset-1"]

    assert checkpoint["status"] == "success"
    assert checkpoint["sha256"] == "abc"
    assert checkpoint["source_fingerprint"] == "v1"


@pytest.mark.asyncio
async def test_max_assets_counts_new_attempts_not_resumed_assets() -> None:
    storage = InMemoryStorageProvider()
    seed_client = TrackingClient({"a": b"a", "b": b"b", "c": b"c"})
    await DuplicateDiscoveryService(seed_client, storage, page_size=3).discover(run_id="run-budget", max_assets=3)

    client = TrackingClient({"a": b"a", "b": b"b", "c": b"c", "d": b"d", "e": b"e"})
    result = await DuplicateDiscoveryService(client, storage, page_size=3).discover(run_id="run-budget", max_assets=2)

    assert result["skipped_resumed"] == 3
    assert result["hashed"] == 2
    assert client.original_calls == ["d", "e"]
    assert result["assets_processed"] == 5
