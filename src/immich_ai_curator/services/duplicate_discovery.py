from __future__ import annotations

import hashlib
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from immich_ai_curator.adapters.immich.client import ImmichClient
from immich_ai_curator.adapters.immich.exceptions import ImmichNotFoundError
from immich_ai_curator.services.storage import StorageProvider

ProgressSink = Callable[[dict[str, Any]], None]


class DuplicateDiscoveryService:
    """Stream, checkpoint, and group assets; max_assets limits new attempts, not resumed skips."""

    def __init__(self, client: ImmichClient, storage: StorageProvider, page_size: int = 100) -> None:
        if page_size < 1:
            raise ValueError("page_size must be positive")
        self.client = client
        self.storage = storage
        self.page_size = page_size

    async def discover(
        self,
        run_id: str = "default",
        max_assets: int | None = None,
        progress_sink: ProgressSink | None = None,
        resume: bool = True,
    ) -> dict[str, Any]:
        if max_assets is not None and max_assets < 1:
            raise ValueError("max_assets must be positive")
        started = time.perf_counter()
        hashes: dict[str, list[str]] = defaultdict(list)
        unavailable_assets: list[dict[str, str]] = []
        checkpoints = self.storage.get_discovery_checkpoints(run_id) if resume else {}
        discovered = processed = hashed = failed = skipped = 0
        page = 1
        current_asset: str | None = None

        def report() -> None:
            if progress_sink is not None:
                progress_sink(
                    {
                        "discovered": discovered,
                        "processed": processed,
                        "hashed": hashed,
                        "failed": failed,
                        "skipped_resumed": skipped,
                        "duplicate_groups": sum(1 for ids in hashes.values() if len(ids) > 1),
                        "current_asset": current_asset,
                        "elapsed_seconds": round(time.perf_counter() - started, 3),
                    }
                )

        while True:
            if hasattr(self.client, "alist_assets_page"):
                assets, next_page = await self.client.alist_assets_page(page=page, size=self.page_size)
            else:
                assets = await self.client.alist_assets(page=page, size=self.page_size)
                next_page = page + 1 if len(assets) == self.page_size else None
            if not assets:
                break

            for asset in assets:
                asset_id = asset.get("id") if isinstance(asset, dict) else None
                if not isinstance(asset_id, str) or not asset_id:
                    continue
                discovered += 1
                current_asset = asset_id
                checkpoint = checkpoints.get(asset_id)
                source_fingerprint = asset.get("checksum") or asset.get("updatedAt")
                checkpoint_matches_source = source_fingerprint is None or checkpoint.get("source_fingerprint") == source_fingerprint if checkpoint else False
                if resume and checkpoint and checkpoint.get("status") == "success" and checkpoint.get("sha256") and checkpoint_matches_source:
                    digest = checkpoint["sha256"]
                    hashes[digest].append(asset_id)
                    skipped += 1
                    processed += 1
                    report()
                    continue

                if max_assets is not None and hashed + failed >= max_assets:
                    break
                try:
                    if hasattr(self.client, "aget_original_sha256"):
                        digest, bytes_read = await self.client.aget_original_sha256(asset_id)
                    else:
                        original = await self.client.aget_original(asset_id)
                        bytes_read = len(original)
                        digest = hashlib.sha256(original).hexdigest()
                    self.storage.store_content_hash(asset_id, digest)
                    self.storage.store_discovery_checkpoint(
                        run_id,
                        asset_id,
                        {
                            "status": "success",
                            "sha256": digest,
                            "bytes_read": bytes_read,
                            "source_fingerprint": source_fingerprint,
                            "timestamp": datetime.now(UTC).isoformat(),
                        },
                    )
                    hashes[digest].append(asset_id)
                    processed += 1
                    hashed += 1
                except ImmichNotFoundError as exc:
                    reason = str(exc)
                    unavailable_assets.append({"asset_id": asset_id, "reason": reason})
                    self.storage.store_discovery_checkpoint(
                        run_id,
                        asset_id,
                        {"status": "unavailable", "error": reason, "timestamp": datetime.now(UTC).isoformat()},
                    )
                    failed += 1
                except Exception as exc:  # noqa: BLE001 - isolate one asset from the run
                    reason = f"{type(exc).__name__}: {exc}"
                    unavailable_assets.append({"asset_id": asset_id, "reason": reason})
                    self.storage.store_discovery_checkpoint(
                        run_id,
                        asset_id,
                        {"status": "failed", "error": reason, "timestamp": datetime.now(UTC).isoformat()},
                    )
                    failed += 1
                report()

            if max_assets is not None and hashed + failed >= max_assets:
                break
            if next_page is None:
                break
            page = next_page

        groups = [
            {"sha256": digest, "asset_ids": asset_ids, "size": len(asset_ids)}
            for digest, asset_ids in hashes.items()
            if len(asset_ids) > 1
        ]
        for group in groups:
            for asset_id in group["asset_ids"]:
                self.storage.store_evidence(
                    asset_id,
                    {
                        "kind": "exact_duplicate",
                        "sha256": group["sha256"],
                        "group_size": group["size"],
                        "asset_ids": group["asset_ids"],
                        "timestamp": datetime.now(UTC).isoformat(),
                    },
                )
        report()
        return {
            "run_id": run_id,
            "assets_seen": discovered,
            "assets_processed": processed,
            "hashed": hashed,
            "failed": failed,
            "skipped_resumed": skipped,
            "unavailable_assets": unavailable_assets,
            "duplicate_groups": groups,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        }
