from __future__ import annotations

from typing import Any

from immich_ai_curator.adapters.immich.exceptions import ImmichError
from immich_ai_curator.adapters.immich.mutation_v3 import ImmichV3MutationAdapter
from immich_ai_curator.adapters.sqlalchemy_storage import SQLAlchemyStorageProvider
from immich_ai_curator.config import load_config
from immich_ai_curator.plugins.delete_recommendation import DeleteRecommendationPlugin
from immich_ai_curator.plugins.duplicate_detector import DuplicateDetectorPlugin
from immich_ai_curator.plugins.ocr import OCRPlugin
from immich_ai_curator.plugins.quality import QualityPlugin
from immich_ai_curator.plugins.smart_album import SmartAlbumPlugin
from immich_ai_curator.plugins.vlm import VLMPlugin
from immich_ai_curator.services.asset_provider import AssetProvider
from immich_ai_curator.services.conversation import (
    BoundedConversationService,
    LLMProvider,
    OpenAICompatibleLLMProvider,
    UnavailableLLMProvider,
)
from immich_ai_curator.services.curator_tools import CuratorToolService
from immich_ai_curator.services.duplicate_discovery import DuplicateDiscoveryService
from immich_ai_curator.services.durable_actions import DurableActionService
from immich_ai_curator.services.immich_intelligence_provider import ImmichIntelligenceProvider
from immich_ai_curator.services.intelligence import IntelligenceProvider
from immich_ai_curator.services.mutations import AlbumMutationProvider
from immich_ai_curator.services.photo_query import PhotoQueryService
from immich_ai_curator.services.storage import StorageProvider
from immich_ai_curator.services.vertical_slice import (
    FactValidator,
    MockObservationProvider,
    SemanticMemory,
    SimpleReasoningEngine,
    VerticalSliceService,
)


class AnalysisService:
    def __init__(
        self,
        settings=None,
        asset_provider: AssetProvider | None = None,
        storage: StorageProvider | None = None,
        intelligence_provider: IntelligenceProvider | None = None,
        mutation_provider: AlbumMutationProvider | None = None,
        llm_provider: LLMProvider | None = None,
    ) -> None:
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
        self.intelligence_provider = intelligence_provider
        self.mutation_provider = mutation_provider
        self.llm_provider = llm_provider
        self.storage = storage or SQLAlchemyStorageProvider()
        self._results_by_asset: dict[str, dict[str, Any]] = {}

    @property
    def demo_reasoning_enabled(self) -> bool:
        service_settings = getattr(self.settings, "service", None)
        return bool(getattr(service_settings, "enable_demo_reasoning", False))

    def get_immich_intelligence_provider(self) -> IntelligenceProvider:
        if self.intelligence_provider is None:
            self.intelligence_provider = ImmichIntelligenceProvider(self.settings)
        return self.intelligence_provider

    async def query_photos(self, query: str, limit: int = 50) -> dict[str, Any]:
        execution = await PhotoQueryService(self.get_immich_intelligence_provider()).execute(query, limit=limit)
        return execution.to_dict()

    def get_curator_tool_service(self) -> CuratorToolService:
        """Return the closed typed tool boundary; no public arbitrary-tool endpoint exists yet."""
        return CuratorToolService(self.get_immich_intelligence_provider())

    def get_album_mutation_provider(self) -> AlbumMutationProvider:
        if self.mutation_provider is None:
            immich = self.settings.immich
            self.mutation_provider = ImmichV3MutationAdapter(
                immich.api_base_url,
                immich.api_key,
                timeout_seconds=getattr(immich, "intelligence_timeout_seconds", 15.0),
                max_response_bytes=getattr(immich, "intelligence_max_response_bytes", 1_000_000),
            )
        return self.mutation_provider

    def get_durable_action_service(self) -> DurableActionService:
        return DurableActionService(self.storage, self.get_album_mutation_provider())

    def get_llm_provider(self) -> LLMProvider:
        if self.llm_provider is not None:
            return self.llm_provider
        llm_config = getattr(self.settings, "llm", None)
        if llm_config is None or not getattr(llm_config, "is_configured", False):
            self.llm_provider = UnavailableLLMProvider()
            return self.llm_provider
        options = llm_config.model_dump_for_provider()
        self.llm_provider = OpenAICompatibleLLMProvider(**options)
        return self.llm_provider

    def get_bounded_conversation_service(self) -> BoundedConversationService:
        return BoundedConversationService(
            self.get_curator_tool_service(),
            self.get_llm_provider(),
            durable_actions=self.get_durable_action_service(),
        )

    async def converse(self, message: str) -> dict[str, Any]:
        return (await self.get_bounded_conversation_service().converse(message)).to_dict()

    async def discover_duplicates(
        self,
        page_size: int = 100,
        run_id: str = "default",
        max_assets: int | None = None,
        progress_sink=None,
        resume: bool = True,
    ) -> dict[str, Any]:
        client = getattr(self.asset_provider, "client", None)
        if client is None:
            raise RuntimeError("Duplicate discovery requires an Immich asset provider")
        return await DuplicateDiscoveryService(client, self.storage, page_size=page_size).discover(
            run_id=run_id,
            max_assets=max_assets,
            progress_sink=progress_sink,
            resume=resume,
        )

    async def analyze_asset(self, asset_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = dict(payload or {"asset_id": asset_id})
        data["asset_id"] = asset_id
        results: dict[str, Any] = {}
        if self.asset_provider is None:
            asset = {"id": asset_id}
        elif hasattr(self.asset_provider, "fetch_asset_async"):
            asset = await self.asset_provider.fetch_asset_async(asset_id)
        else:
            asset = self.asset_provider.fetch_asset(asset_id)
        data["asset"] = asset
        fetch_thumbnail = getattr(self.asset_provider, "fetch_thumbnail", None)
        if fetch_thumbnail is not None:
            try:
                data["asset_bytes"] = await fetch_thumbnail(asset_id)
            except ImmichError as exc:
                data["media_error"] = str(exc)
                data["asset_bytes"] = None

            candidate_ids = data.get("duplicate_candidate_ids", [])
            if isinstance(candidate_ids, list):
                candidates: list[dict[str, Any]] = []
                for candidate_id in candidate_ids:
                    if not isinstance(candidate_id, str) or candidate_id == asset_id:
                        continue
                    try:
                        candidate_bytes = await fetch_thumbnail(candidate_id)
                    except ImmichError:
                        continue
                    candidates.append({"asset_id": candidate_id, "bytes": candidate_bytes})
                data["duplicate_candidates"] = candidates

        enabled_plugins = set(self.settings.plugins.enabled) - set(getattr(self.settings.plugins, "disabled", []))
        for plugin_name in enabled_plugins:
            plugin = self.plugins.get(plugin_name)
            if plugin is None:
                continue
            results[plugin_name] = await plugin.run(data)

        if self.demo_reasoning_enabled:
            vertical_slice_service = VerticalSliceService(
                provider=MockObservationProvider(asset_id=asset_id),
                validator=FactValidator(),
                memory=SemanticMemory(storage=self.storage),
                reasoning=SimpleReasoningEngine(),
                storage=self.storage,
            )
            slice_result = await vertical_slice_service.run(goal="reduce clutter", asset_id=asset_id)
            facts = slice_result["facts"]
            recommendation = slice_result["recommendation"]
            observations = slice_result.get("observations", [])
            evidence = slice_result.get("evidence", [])
            knowledge = slice_result.get("knowledge", [])
        else:
            facts = []
            observations = []
            evidence = []
            knowledge = []
            recommendation = {
                "action": "noop",
                "confidence": 0.0,
                "explanation": "No production reasoning provider is configured.",
            }

        explanation = {
            "observations": observations,
            "evidence": evidence,
            "facts": facts,
            "knowledge": knowledge,
            "recommendation": recommendation,
        }

        analysis_result = {
            "asset_id": asset_id,
            "asset": asset,
            "results": results,
            "confidence_threshold": self.settings.thresholds.confidence_min,
            "recommendation": recommendation,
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
