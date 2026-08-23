import os
import re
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


class LLMConfig(BaseModel):
    api_base_url: str | None = None
    api_key: str | None = None
    model: str = "gpt-5-mini"
    timeout_seconds: float = Field(default=20.0, gt=0, le=60.0)
    max_response_bytes: int = Field(default=1_000_000, ge=1, le=5_000_000)
    max_completion_tokens: int = Field(default=2_000, ge=128, le=8_000)
    completion_token_parameter: str = "max_completion_tokens"
    use_json_schema: bool = True

    @classmethod
    def from_env(cls) -> "LLMConfig":
        return cls(
            api_base_url=os.getenv("IMMICH_AI_CURATOR_LLM_API_BASE_URL"),
            api_key=os.getenv("IMMICH_AI_CURATOR_LLM_API_KEY"),
            model=os.getenv("IMMICH_AI_CURATOR_LLM_MODEL", "gpt-5-mini"),
            timeout_seconds=os.getenv("IMMICH_AI_CURATOR_LLM_TIMEOUT_SECONDS", "20.0"),
            max_response_bytes=os.getenv("IMMICH_AI_CURATOR_LLM_MAX_RESPONSE_BYTES", "1000000"),
            max_completion_tokens=os.getenv("IMMICH_AI_CURATOR_LLM_MAX_COMPLETION_TOKENS", "2000"),
            completion_token_parameter=os.getenv(
                "IMMICH_AI_CURATOR_LLM_COMPLETION_TOKEN_PARAMETER", "max_completion_tokens"
            ),
            use_json_schema=os.getenv("IMMICH_AI_CURATOR_LLM_USE_JSON_SCHEMA", "true").casefold()
            in {"1", "true", "yes"},
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.api_base_url and self.api_key)

    def model_dump_for_provider(self) -> dict[str, str | int | float | None]:
        if self.completion_token_parameter not in {"max_tokens", "max_completion_tokens"}:
            raise ValueError("LLM completion token parameter must be max_tokens or max_completion_tokens")
        return {
            "api_base_url": self.api_base_url,
            "api_key": self.api_key,
            "model": self.model,
            "timeout_seconds": self.timeout_seconds,
            "max_response_bytes": self.max_response_bytes,
            "max_completion_tokens": self.max_completion_tokens,
            "completion_token_parameter": self.completion_token_parameter,
            "use_json_schema": self.use_json_schema,
        }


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
    llm: LLMConfig = LLMConfig()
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
        if "llm" not in data:
            data["llm"] = LLMConfig.from_env()
        super().__init__(**data)


Settings = AppSettings


_ENV_PLACEHOLDER = re.compile(r"^\$\{(?P<name>[A-Za-z_][A-Za-z0-9_]*)(?::(?P<default>[^}]*))?\}$")


def _resolve_env_placeholder(value: object) -> object:
    """Resolve one complete `${NAME:default}` value without overriding literal YAML."""
    if not isinstance(value, str):
        return value
    match = _ENV_PLACEHOLDER.fullmatch(value)
    if match is None:
        return value
    default = match.group("default")
    return os.getenv(match.group("name"), default if default is not None else value)


def _resolve_immich_yaml_placeholders(data: object) -> object:
    """Apply runtime interpolation only to documented Immich YAML placeholder values."""
    if not isinstance(data, dict) or not isinstance(data.get("immich"), dict):
        return data
    composed = dict(data)
    immich = dict(data["immich"])
    for field in ("api_base_url", "api_key"):
        if field in immich:
            immich[field] = _resolve_env_placeholder(immich[field])
    composed["immich"] = immich
    return composed


def _has_unresolved_env_placeholder(value: object) -> bool:
    return isinstance(value, str) and _ENV_PLACEHOLDER.fullmatch(value) is not None


def load_config(path: str | None = None) -> AppSettings:
    config_path = Path(path or "config/config.yaml")
    try:
        if not config_path.exists():
            return AppSettings()

        with config_path.open("r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}

        return AppSettings(**_resolve_immich_yaml_placeholders(data))
    except ValidationError as exc:
        raise ValueError(f"Invalid configuration: {exc}") from exc


def validate_startup_config(settings: AppSettings | None = None) -> AppSettings:
    resolved = settings or load_config()
    if _has_unresolved_env_placeholder(resolved.immich.api_base_url) or _has_unresolved_env_placeholder(
        resolved.immich.api_key
    ):
        raise ValueError("invalid_immich_configuration: unresolved_environment_placeholder")
    if not resolved.immich.api_key or resolved.immich.api_key == "change-me":
        raise ValueError("IMMICH_API_KEY must be set to a non-default value")
    if not resolved.immich.api_base_url:
        raise ValueError("IMMICH_API_BASE_URL must be configured")
    parsed_url = urlsplit(resolved.immich.api_base_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise ValueError("IMMICH_API_BASE_URL must be an absolute HTTP(S) URL")
    return resolved
