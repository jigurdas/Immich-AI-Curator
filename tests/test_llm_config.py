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



def _object_schemas(schema: object):
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            yield schema
        for value in schema.values():
            yield from _object_schemas(value)
    elif isinstance(schema, list):
        for value in schema:
            yield from _object_schemas(value)


def test_strict_llm_response_schemas_close_every_object_and_inline_final_items() -> None:
    from immich_ai_curator.services.conversation import OpenAICompatibleLLMProvider

    for schema in (OpenAICompatibleLLMProvider._DECISION_SCHEMA, OpenAICompatibleLLMProvider._FINAL_SCHEMA):
        assert all(item.get("additionalProperties") is False for item in _object_schemas(schema))
    final_items = OpenAICompatibleLLMProvider._FINAL_SCHEMA["schema"]["properties"]["facts"]["items"]
    assert final_items["type"] == "object"
    assert "$ref" not in final_items


def test_decision_schema_uses_closed_nullable_input_for_strict_provider_compatibility() -> None:
    from immich_ai_curator.services.conversation import OpenAICompatibleLLMProvider

    items = OpenAICompatibleLLMProvider._DECISION_SCHEMA["schema"]["properties"]["tool_calls"]["items"]
    input_schema = items["properties"]["input"]

    assert items["type"] == "object"
    assert items["additionalProperties"] is False
    assert input_schema["type"] == "object"
    assert input_schema["additionalProperties"] is False
    assert input_schema["required"] == ["query", "name", "person_id", "asset_id"]
    assert all(value["type"] == ["string", "null"] for value in input_schema["properties"].values())
    assert "oneOf" not in items


def test_json_object_transport_prompts_explicitly_require_json() -> None:
    from immich_ai_curator.services.conversation import OpenAICompatibleLLMProvider

    assert "json" in OpenAICompatibleLLMProvider._decision_system_prompt().casefold()
    assert "json" in OpenAICompatibleLLMProvider._final_system_prompt().casefold()
