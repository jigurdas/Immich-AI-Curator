from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, Column, Integer, String, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from immich_ai_curator.services.storage import StorageProvider

Base = declarative_base()


class ObservationRecord(Base):
    __tablename__ = "observations"

    id = Column(Integer, primary_key=True)
    asset_id = Column(String, nullable=False, index=True)
    payload = Column(JSON, nullable=False)


class EvidenceRecord(Base):
    __tablename__ = "evidence"

    id = Column(Integer, primary_key=True)
    asset_id = Column(String, nullable=False, index=True)
    payload = Column(JSON, nullable=False)


class FactRecord(Base):
    __tablename__ = "facts"

    id = Column(Integer, primary_key=True)
    asset_id = Column(String, nullable=False, index=True)
    payload = Column(JSON, nullable=False)


class KnowledgeRecord(Base):
    __tablename__ = "knowledge"

    id = Column(Integer, primary_key=True)
    asset_id = Column(String, nullable=False, index=True)
    payload = Column(JSON, nullable=False)


class RecommendationRecord(Base):
    __tablename__ = "recommendations"

    id = Column(Integer, primary_key=True)
    asset_id = Column(String, nullable=False, index=True)
    payload = Column(JSON, nullable=False)


class ExplanationChainRecord(Base):
    __tablename__ = "explanation_chains"

    id = Column(Integer, primary_key=True)
    asset_id = Column(String, nullable=False, index=True)
    payload = Column(JSON, nullable=False)


class ContentHashRecord(Base):
    __tablename__ = "content_hashes"

    asset_id = Column(String, primary_key=True)
    sha256 = Column(String, nullable=False, index=True)


class DiscoveryCheckpointRecord(Base):
    __tablename__ = "discovery_checkpoints"

    run_id = Column(String, primary_key=True)
    asset_id = Column(String, primary_key=True)
    status = Column(String, nullable=False)
    sha256 = Column(String, nullable=True)
    error = Column(String, nullable=True)
    source_fingerprint = Column(String, nullable=True)
    timestamp = Column(String, nullable=False)


class SQLAlchemyStorageProvider(StorageProvider):
    def __init__(self, database_url: str = "sqlite:///./semantic_memory.sqlite") -> None:
        self.engine = create_engine(database_url)
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)

    def _write(self, record_cls: type[Base], asset_id: str, payload: dict[str, Any]) -> None:
        with self.session_factory() as session:
            session.add(record_cls(asset_id=asset_id, payload=payload))
            session.commit()

    def _read(self, record_cls: type[Base], asset_id: str) -> list[dict[str, Any]]:
        with self.session_factory() as session:
            records = session.query(record_cls).filter(record_cls.asset_id == asset_id).all()
            return [dict(record.payload) for record in records]

    def store_observation(self, asset_id: str, payload: dict[str, Any]) -> None:
        self._write(ObservationRecord, asset_id, payload)

    def store_evidence(self, asset_id: str, payload: dict[str, Any]) -> None:
        self._write(EvidenceRecord, asset_id, payload)

    def store_fact(self, asset_id: str, payload: dict[str, Any]) -> None:
        self._write(FactRecord, asset_id, payload)

    def store_knowledge(self, asset_id: str, payload: dict[str, Any]) -> None:
        self._write(KnowledgeRecord, asset_id, payload)

    def store_recommendation(self, asset_id: str, payload: dict[str, Any]) -> None:
        self._write(RecommendationRecord, asset_id, payload)

    def store_explanation_chain(self, asset_id: str, payload: dict[str, Any]) -> None:
        self._write(ExplanationChainRecord, asset_id, payload)

    def get_observations(self, asset_id: str) -> list[dict[str, Any]]:
        return self._read(ObservationRecord, asset_id)

    def get_evidence(self, asset_id: str) -> list[dict[str, Any]]:
        return self._read(EvidenceRecord, asset_id)

    def get_facts(self, asset_id: str) -> list[dict[str, Any]]:
        return self._read(FactRecord, asset_id)

    def get_knowledge(self, asset_id: str) -> list[dict[str, Any]]:
        return self._read(KnowledgeRecord, asset_id)

    def get_recommendations(self, asset_id: str) -> list[dict[str, Any]]:
        return self._read(RecommendationRecord, asset_id)

    def get_explanation_chains(self, asset_id: str) -> list[dict[str, Any]]:
        return self._read(ExplanationChainRecord, asset_id)

    def store_content_hash(self, asset_id: str, sha256: str) -> None:
        with self.session_factory() as session:
            record = session.get(ContentHashRecord, asset_id)
            if record is None:
                session.add(ContentHashRecord(asset_id=asset_id, sha256=sha256))
            else:
                record.sha256 = sha256
            session.commit()

    def get_content_hashes(self) -> dict[str, str]:
        with self.session_factory() as session:
            records = session.query(ContentHashRecord).all()
            return {record.asset_id: record.sha256 for record in records}

    def store_discovery_checkpoint(self, run_id: str, asset_id: str, checkpoint: dict[str, Any]) -> None:
        with self.session_factory() as session:
            record = session.get(DiscoveryCheckpointRecord, (run_id, asset_id))
            values = {
                "status": checkpoint["status"],
                "sha256": checkpoint.get("sha256"),
                "error": checkpoint.get("error"),
                "source_fingerprint": checkpoint.get("source_fingerprint"),
                "timestamp": checkpoint["timestamp"],
            }
            if record is None:
                session.add(DiscoveryCheckpointRecord(run_id=run_id, asset_id=asset_id, **values))
            else:
                for key, value in values.items():
                    setattr(record, key, value)
            session.commit()

    def get_discovery_checkpoints(self, run_id: str) -> dict[str, dict[str, Any]]:
        with self.session_factory() as session:
            records = session.query(DiscoveryCheckpointRecord).filter(DiscoveryCheckpointRecord.run_id == run_id).all()
            return {
                record.asset_id: {
                    "status": record.status,
                    "sha256": record.sha256,
                    "error": record.error,
                    "source_fingerprint": record.source_fingerprint,
                    "timestamp": record.timestamp,
                }
                for record in records
            }
