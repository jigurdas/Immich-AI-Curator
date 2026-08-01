from __future__ import annotations

from typing import Any

from immich_ai_curator.adapters.sqlalchemy_storage import SQLAlchemyStorageProvider
from immich_ai_curator.config import load_config
from immich_ai_curator.plugins.delete_recommendation import DeleteRecommendationPlugin
from immich_ai_curator.plugins.duplicate_detector import DuplicateDetectorPlugin
from immich_ai_curator.plugins.ocr import OCRPlugin
from immich_ai_curator.plugins.quality import QualityPlugin
from immich_ai_curator.plugins.smart_album import SmartAlbumPlugin
from immich_ai_curator.plugins.vlm import VLMPlugin
from immich_ai_curator.services.asset_provider import AssetProvider
from immich_ai_curator.services.storage import StorageProvider
from immich_ai_curator.services.vertical_slice import FactValidator, MockObservationProvider, SemanticMemory, SimpleReasoningEngine, VerticalSliceService


class AnalysisService:
    def __init__(self, settings=None, asset_provider: AssetProvider | None = None, storage: StorageProvider | None = None) -> None:
        self.settings = settings or load_config()
        self.plugins = {
            "vlm": VLMPlugin(),
            "ocr": OCRPlugin(),
            "quality": QualityPlugin(),
            "duplicate_detector": DuplicateDetectorPlugin(),
            "delete_recommendation": DeleteRecommendationPlugin(),
            "smart_album": SmartAlbumPlugin(),
        }
        self.asset_provider = asset_provider
        self.storage = storage or SQLAlchemyStorageProvider()
        self._results_by_asset: dict[str, dict[str, Any]] = {}

    async def analyze_asset(self, asset_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {"asset_id": asset_id}
        results: dict[str, Any] = {}
        asset = self.asset_provider.fetch_asset(asset_id)
        data["asset"] = asset

        for plugin_name in self.settings.plugins.enabled:
            plugin = self.plugins.get(plugin_name)
            if plugin is None:
                continue
            results[plugin_name] = await plugin.run(data)

        vertical_slice_service = VerticalSliceService(
            provider=MockObservationProvider(),
            validator=FactValidator(),
            memory=SemanticMemory(storage=self.storage),
            reasoning=SimpleReasoningEngine(),
            storage=self.storage,
        )
        slice_result = await vertical_slice_service.run(goal="reduce clutter")

        explanation = {
            "observations": [{"source": "mock", "payload": {"asset_id": asset_id, "duplicate_of": "asset-2"}}],
            "evidence": [
                {
                    "kind": "duplicate_signal",
                    "confidence": fact["confidence"],
                    "source": fact["source"],
                }
                for fact in slice_result["facts"]
            ],
            "facts": slice_result["facts"],
            "knowledge": [
                {
                    "statement": fact["statement"],
                    "confidence": fact["confidence"],
                }
                for fact in slice_result["facts"]
            ],
            "recommendation": slice_result["recommendation"],
        }

        analysis_result = {
            "asset_id": asset_id,
            "asset": asset,
            "results": results,
            "confidence_threshold": self.settings.thresholds.confidence_min,
            "recommendation": slice_result["recommendation"],
            "explanation": explanation,
        }
        self._results_by_asset[asset_id] = analysis_result
        return analysis_result

    def get_facts(self, asset_id: str) -> dict[str, Any]:
        result = self._results_by_asset.get(asset_id)
        if not result:
            return {"asset_id": asset_id, "facts": []}
        return {"asset_id": asset_id, "facts": result["explanation"]["facts"]}

    def get_recommendation(self, asset_id: str) -> dict[str, Any]:
        result = self._results_by_asset.get(asset_id)
        if not result:
            return {"asset_id": asset_id, "recommendation": {"action": "noop", "confidence": 0.0, "explanation": "No analysis found."}}
        return {"asset_id": asset_id, "recommendation": result["recommendation"]}

    def get_explanation(self, asset_id: str) -> dict[str, Any]:
        result = self._results_by_asset.get(asset_id)
        if not result:
            return {"asset_id": asset_id, "explanation": {"observations": [], "evidence": [], "facts": [], "knowledge": [], "recommendation": {"action": "noop", "confidence": 0.0, "explanation": "No analysis found."}}}
        return {"asset_id": asset_id, "explanation": result["explanation"]}
