from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from immich_ai_curator.services.storage import StorageProvider


@dataclass(slots=True)
class Observation:
    source: str
    payload: dict[str, Any]


@dataclass(slots=True)
class Fact:
    statement: str
    confidence: float
    source: str


@dataclass(slots=True)
class MemoryEntry:
    statement: str
    confidence: float
    source: str


class MockObservationProvider:
    def __init__(self, asset_id: str = "asset-1") -> None:
        self.asset_id = asset_id

    async def observe(self) -> list[Observation]:
        duplicate_id = "asset-2" if self.asset_id != "asset-2" else "asset-1"
        return [
            Observation(source="mock", payload={"asset_id": duplicate_id, "duplicate_of": self.asset_id}),
            Observation(source="mock", payload={"asset_id": self.asset_id, "duplicate_of": duplicate_id}),
        ]


class FactValidator:
    def validate(self, observation: Observation) -> Fact | None:
        duplicate_of = observation.payload.get("duplicate_of")
        if duplicate_of:
            return Fact(
                statement=f"Asset {observation.payload['asset_id']} appears to be a duplicate of {duplicate_of}.",
                confidence=0.91,
                source=observation.source,
            )
        return None


class SemanticMemory:
    def __init__(self, storage: StorageProvider | None = None) -> None:
        self.storage = storage
        self._entries: list[MemoryEntry] = []

    def store(self, fact: Fact, asset_id: str = "default") -> None:
        if self.storage is not None:
            self.storage.store_fact(
                asset_id=asset_id,
                payload={"statement": fact.statement, "confidence": fact.confidence, "source": fact.source},
            )
            return
        self._entries.append(MemoryEntry(statement=fact.statement, confidence=fact.confidence, source=fact.source))

    def get_all(self, asset_id: str = "default") -> list[MemoryEntry]:
        if self.storage is not None:
            facts = self.storage.get_facts(asset_id)
            return [MemoryEntry(statement=item["statement"], confidence=item["confidence"], source=item["source"]) for item in facts]
        return list(self._entries)


class SimpleReasoningEngine:
    def recommend(self, facts: list[Fact], goal: str) -> dict[str, Any]:
        if not facts:
            return {"action": "noop", "confidence": 0.0, "explanation": "No facts available."}

        if goal == "reduce clutter":
            return {
                "action": "review_duplicate",
                "confidence": 0.92,
                "explanation": "The duplicate evidence is strong and suggests a review of the repeated asset.",
            }

        return {
            "action": "noop",
            "confidence": 0.5,
            "explanation": "No matching reasoning path was found.",
        }


class VerticalSliceService:
    def __init__(
        self,
        provider: MockObservationProvider,
        validator: FactValidator,
        memory: SemanticMemory,
        reasoning: SimpleReasoningEngine,
        storage: StorageProvider | None = None,
    ) -> None:
        self.provider = provider
        self.validator = validator
        self.memory = memory
        self.reasoning = reasoning
        self.storage = storage

    async def run(self, goal: str, asset_id: str = "default") -> dict[str, Any]:
        observations = await self.provider.observe()
        facts: list[Fact] = []

        for observation in observations:
            if self.storage is not None:
                self.storage.store_observation(asset_id, {"source": observation.source, "payload": observation.payload})
            fact = self.validator.validate(observation)
            if fact is None:
                continue
            if self.storage is not None:
                self.storage.store_evidence(asset_id, {"kind": "duplicate_signal", "confidence": fact.confidence, "source": fact.source})
            self.memory.store(fact, asset_id=asset_id)
            facts.append(fact)

        recommendation = self.reasoning.recommend(facts, goal)
        if self.storage is not None:
            self.storage.store_recommendation(asset_id, recommendation)
            self.storage.store_explanation_chain(
                asset_id,
                {
                    "observations": [
                        {"source": observation.source, "payload": observation.payload} for observation in observations
                    ],
                    "facts": [
                        {"statement": fact.statement, "confidence": fact.confidence, "source": fact.source}
                        for fact in facts
                    ],
                    "recommendation": recommendation,
                },
            )
            self.storage.store_knowledge(
                asset_id,
                {"statement": facts[0].statement if facts else "", "confidence": facts[0].confidence if facts else 0.0},
            )
        return {
            "observations": [
                {"source": observation.source, "payload": observation.payload} for observation in observations
            ],
            "evidence": [
                {"kind": "duplicate_signal", "confidence": fact.confidence, "source": fact.source}
                for fact in facts
            ],
            "facts": [
                {
                    "statement": fact.statement,
                    "confidence": fact.confidence,
                    "source": fact.source,
                }
                for fact in facts
            ],
            "knowledge": [
                {"statement": fact.statement, "confidence": fact.confidence} for fact in facts
            ],
            "recommendation": recommendation,
        }
