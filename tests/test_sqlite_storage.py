from pathlib import Path

from immich_ai_curator.adapters.sqlalchemy_storage import SQLAlchemyStorageProvider


def test_sqlite_storage_provider_persists_and_reloads(tmp_path: Path) -> None:
    db_path = tmp_path / "semantic.sqlite"
    provider = SQLAlchemyStorageProvider(database_url=f"sqlite:///{db_path}")

    provider.store_observation(
        "asset-1",
        {"source": "mock", "payload": {"asset_id": "asset-1", "duplicate_of": "asset-2"}},
    )
    provider.store_evidence(
        "asset-1",
        {"kind": "duplicate_signal", "confidence": 0.91, "source": "mock"},
    )
    provider.store_fact(
        "asset-1",
        {"statement": "Asset asset-1 appears to be a duplicate.", "confidence": 0.91, "source": "mock"},
    )
    provider.store_knowledge(
        "asset-1",
        {"statement": "Asset asset-1 appears to be a duplicate.", "confidence": 0.91},
    )
    provider.store_recommendation(
        "asset-1",
        {"action": "review_duplicate", "confidence": 0.92, "explanation": "Review duplicate evidence"},
    )
    provider.store_explanation_chain(
        "asset-1",
        {
            "observations": [{"source": "mock", "payload": {"asset_id": "asset-1", "duplicate_of": "asset-2"}}],
            "facts": [{"statement": "Asset asset-1 appears to be a duplicate.", "confidence": 0.91, "source": "mock"}],
        },
    )

    reloaded = SQLAlchemyStorageProvider(database_url=f"sqlite:///{db_path}")

    assert reloaded.get_facts("asset-1")
    assert reloaded.get_recommendations("asset-1")
    assert reloaded.get_explanation_chains("asset-1")
    assert reloaded.get_evidence("asset-1")
    assert reloaded.get_knowledge("asset-1")
    assert reloaded.get_observations("asset-1")


def test_sqlite_storage_provider_returns_empty_lists_for_missing_asset(tmp_path: Path) -> None:
    provider = SQLAlchemyStorageProvider(database_url=f"sqlite:///{tmp_path / 'empty.sqlite'}")

    assert provider.get_facts("missing") == []
    assert provider.get_recommendations("missing") == []
    assert provider.get_explanation_chains("missing") == []
    assert provider.get_evidence("missing") == []
    assert provider.get_knowledge("missing") == []
    assert provider.get_observations("missing") == []
