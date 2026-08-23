from __future__ import annotations

from typing import Any


class StorageProvider:
    def store_observation(self, asset_id: str, payload: dict[str, Any]) -> None:
        raise NotImplementedError

    def store_evidence(self, asset_id: str, payload: dict[str, Any]) -> None:
        raise NotImplementedError

    def store_fact(self, asset_id: str, payload: dict[str, Any]) -> None:
        raise NotImplementedError

    def store_knowledge(self, asset_id: str, payload: dict[str, Any]) -> None:
        raise NotImplementedError

    def store_recommendation(self, asset_id: str, payload: dict[str, Any]) -> None:
        raise NotImplementedError

    def store_explanation_chain(self, asset_id: str, payload: dict[str, Any]) -> None:
        raise NotImplementedError

    def get_observations(self, asset_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    def get_evidence(self, asset_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    def get_facts(self, asset_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    def get_knowledge(self, asset_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    def get_recommendations(self, asset_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    def get_explanation_chains(self, asset_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    def store_content_hash(self, asset_id: str, sha256: str) -> None:
        raise NotImplementedError

    def get_content_hashes(self) -> dict[str, str]:
        raise NotImplementedError

    def store_discovery_checkpoint(self, run_id: str, asset_id: str, checkpoint: dict[str, Any]) -> None:
        raise NotImplementedError

    def get_discovery_checkpoints(self, run_id: str) -> dict[str, dict[str, Any]]:
        raise NotImplementedError

    def create_action_record(self, action_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def get_action_record(self, action_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    def transition_action_record(
        self,
        action_id: str,
        *,
        expected_statuses: tuple[str, ...],
        new_status: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Atomically transition one record only from an expected persisted state."""
        raise NotImplementedError


class InMemoryStorageProvider(StorageProvider):
    def __init__(self) -> None:
        self._observations: dict[str, list[dict[str, Any]]] = {}
        self._evidence: dict[str, list[dict[str, Any]]] = {}
        self._facts: dict[str, list[dict[str, Any]]] = {}
        self._knowledge: dict[str, list[dict[str, Any]]] = {}
        self._recommendations: dict[str, list[dict[str, Any]]] = {}
        self._explanation_chains: dict[str, list[dict[str, Any]]] = {}
        self._content_hashes: dict[str, str] = {}
        self._discovery_checkpoints: dict[tuple[str, str], dict[str, Any]] = {}
        self._action_records: dict[str, dict[str, Any]] = {}

    def _append(self, store: dict[str, list[dict[str, Any]]], asset_id: str, payload: dict[str, Any]) -> None:
        store.setdefault(asset_id, []).append(payload)

    def store_observation(self, asset_id: str, payload: dict[str, Any]) -> None:
        self._append(self._observations, asset_id, payload)

    def store_evidence(self, asset_id: str, payload: dict[str, Any]) -> None:
        self._append(self._evidence, asset_id, payload)

    def store_fact(self, asset_id: str, payload: dict[str, Any]) -> None:
        self._append(self._facts, asset_id, payload)

    def store_knowledge(self, asset_id: str, payload: dict[str, Any]) -> None:
        self._append(self._knowledge, asset_id, payload)

    def store_recommendation(self, asset_id: str, payload: dict[str, Any]) -> None:
        self._append(self._recommendations, asset_id, payload)

    def store_explanation_chain(self, asset_id: str, payload: dict[str, Any]) -> None:
        self._append(self._explanation_chains, asset_id, payload)

    def get_observations(self, asset_id: str) -> list[dict[str, Any]]:
        return list(self._observations.get(asset_id, []))

    def get_evidence(self, asset_id: str) -> list[dict[str, Any]]:
        return list(self._evidence.get(asset_id, []))

    def get_facts(self, asset_id: str) -> list[dict[str, Any]]:
        return list(self._facts.get(asset_id, []))

    def get_knowledge(self, asset_id: str) -> list[dict[str, Any]]:
        return list(self._knowledge.get(asset_id, []))

    def get_recommendations(self, asset_id: str) -> list[dict[str, Any]]:
        return list(self._recommendations.get(asset_id, []))

    def get_explanation_chains(self, asset_id: str) -> list[dict[str, Any]]:
        return list(self._explanation_chains.get(asset_id, []))

    def store_content_hash(self, asset_id: str, sha256: str) -> None:
        self._content_hashes[asset_id] = sha256

    def get_content_hashes(self) -> dict[str, str]:
        return dict(self._content_hashes)

    def store_discovery_checkpoint(self, run_id: str, asset_id: str, checkpoint: dict[str, Any]) -> None:
        self._discovery_checkpoints[(run_id, asset_id)] = dict(checkpoint)

    def get_discovery_checkpoints(self, run_id: str) -> dict[str, dict[str, Any]]:
        return {
            asset_id: dict(checkpoint)
            for (checkpoint_run_id, asset_id), checkpoint in self._discovery_checkpoints.items()
            if checkpoint_run_id == run_id
        }

    def create_action_record(self, action_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action_id in self._action_records:
            raise ValueError("action_id already exists")
        record = dict(payload)
        record["action_id"] = action_id
        self._action_records[action_id] = record
        return dict(record)

    def get_action_record(self, action_id: str) -> dict[str, Any] | None:
        record = self._action_records.get(action_id)
        return dict(record) if record is not None else None

    def transition_action_record(
        self,
        action_id: str,
        *,
        expected_statuses: tuple[str, ...],
        new_status: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        record = self._action_records.get(action_id)
        if record is None or record.get("status") not in expected_statuses:
            return None
        updated = {**record, **updates, "status": new_status}
        self._action_records[action_id] = updated
        return dict(updated)


