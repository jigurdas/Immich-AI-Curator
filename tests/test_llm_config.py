from __future__ import annotations

import pytest

from immich_ai_curator.config import AppSettings, LLMConfig


def test_llm_provider_config_supports_qwen_compatible_endpoint_without_code_change(monkeypatch) -> None:
    monkeypatch.setenv("IMMICH_AI_CURATOR_LLM_API_BASE_URL", "http://qwen.local/v1")
    monkeypatch.setenv("IMMICH_AI_CURATOR_LLM_API_KEY", "local-token")
    monkeypatch.setenv("IMMICH_AI_CURATOR_LLM_MODEL", "qwen3-3b-instruct")
    monkeypatch.setenv("IMMICH_AI_CURATOR_LLM_COMPLETION_TOKEN_PARAMETER", "max_tokens")
    monkeypatch.setenv("IMMICH_AI_CURATOR_LLM_USE_JSON_SCHEMA", "false")

    settings = AppSettings()

    assert settings.llm.is_configured is True
    assert settings.llm.model == "qwen3-3b-instruct"
    assert settings.llm.model_dump_for_provider()["completion_token_parameter"] == "max_tokens"
    assert settings.llm.model_dump_for_provider()["use_json_schema"] is False


def test_llm_provider_rejects_unsupported_completion_token_parameter() -> None:
    config = LLMConfig(api_base_url="http://llm.local/v1", api_key="token", completion_token_parameter="unsafe")

    with pytest.raises(ValueError, match="completion token parameter"):
        config.model_dump_for_provider()
