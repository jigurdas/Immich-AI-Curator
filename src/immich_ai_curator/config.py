import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, Field, ValidationError
from pydantic_settings import BaseSettings


class ServiceConfig(BaseModel):
    name: str = "immich-ai-curator"
    debug: bool = False
    enable_demo_reasoning: bool = False
    host: str = "0.0.0.0"
    port: int = 8000


class ImmichConfig(BaseModel):
    api_base_url: str = "http://immich-server:2283/api"
    api_key: str = "change-me"
    sync_interval_seconds: int = 300
    intelligence_timeout_seconds: float = Field(default=5.0, gt=0)
    intelligence_max_response_bytes: int = Field(default=1_000_000, ge=1)

    @classmethod
    def from_env(cls) -> "ImmichConfig":
        api_base_url = os.getenv("IMMICH_URL")
        if api_base_url is None:
            api_base_url = os.getenv("IMMICH_API_BASE_URL")
        if api_base_url is None:
            api_base_url = cls.model_fields["api_base_url"].default

        api_key = os.getenv("IMMICH_API_KEY")
        if api_key is None:
            api_key = cls.model_fields["api_key"].default

        return cls(
            api_base_url=api_base_url,
            api_key=api_key,
            intelligence_timeout_seconds=os.getenv("IMMICH_INTELLIGENCE_TIMEOUT_SECONDS", "15.0"),
            intelligence_max_response_bytes=os.getenv("IMMICH_INTELLIGENCE_MAX_RESPONSE_BYTES", "1000000"),
        )


class PluginsConfig(BaseModel):
    enabled: list[str] = Field(default_factory=lambda: ["vlm", "ocr", "quality", "duplicate_detector", "smart_album", "delete_recommendation"])
    disabled: list[str] = Field(default_factory=list)


class ModelsConfig(BaseModel):
    vlm: str = "qwen2.5-vl"
    ocr: str = "paddleocr"
    device: str = "auto"


class ThresholdsConfig(BaseModel):
    confidence_min: float = 0.55
    delete_probability_threshold: float = 75.0
    duplicate_similarity_threshold: float = 0.88


class StorageConfig(BaseModel):
    database_url: str = "sqlite:///data/immich_ai_curator.db"
    data_dir: str = "/app/data"


class AppSettings(BaseSettings):
    service: ServiceConfig = ServiceConfig()
    immich: ImmichConfig = ImmichConfig()
    plugins: PluginsConfig = PluginsConfig()
    models: ModelsConfig = ModelsConfig()
    thresholds: ThresholdsConfig = ThresholdsConfig()
    storage: StorageConfig = StorageConfig()

    class Config:
        env_prefix = "IMMICH_AI_CURATOR_"
        extra = "ignore"

    def __init__(self, **data: Any) -> None:
        if "immich" not in data:
            data["immich"] = ImmichConfig.from_env()
        super().__init__(**data)


Settings = AppSettings


def load_config(path: str | None = None) -> AppSettings:
    config_path = Path(path or "config/config.yaml")
    try:
        if not config_path.exists():
            return AppSettings()

        with config_path.open("r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}

        return AppSettings(**data)
    except ValidationError as exc:
        raise ValueError(f"Invalid configuration: {exc}") from exc


def validate_startup_config(settings: AppSettings | None = None) -> AppSettings:
    resolved = settings or load_config()
    if not resolved.immich.api_key or resolved.immich.api_key == "change-me":
        raise ValueError("IMMICH_API_KEY must be set to a non-default value")
    if not resolved.immich.api_base_url:
        raise ValueError("IMMICH_API_BASE_URL must be configured")
    parsed_url = urlsplit(resolved.immich.api_base_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise ValueError("IMMICH_API_BASE_URL must be an absolute HTTP(S) URL")
    return resolved
