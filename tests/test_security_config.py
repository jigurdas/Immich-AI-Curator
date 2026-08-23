from types import SimpleNamespace

import pytest

from immich_ai_curator.config import load_config, validate_startup_config


@pytest.mark.parametrize(
    "api_key,api_base_url",
    [
        ("secret", ""),
        ("secret", "file:///etc/passwd"),
        ("secret", "localhost:2283/api"),
    ],
)
def test_startup_config_rejects_invalid_immich_url(api_key: str, api_base_url: str) -> None:
    settings = SimpleNamespace(immich=SimpleNamespace(api_key=api_key, api_base_url=api_base_url))

    with pytest.raises(ValueError):
        validate_startup_config(settings)


def test_startup_config_rejects_default_api_key() -> None:
    settings = SimpleNamespace(immich=SimpleNamespace(api_key="change-me", api_base_url="http://immich:2283/api"))

    with pytest.raises(ValueError):
        validate_startup_config(settings)


def test_load_config_resolves_documented_immich_yaml_placeholders_from_environment(tmp_path, monkeypatch) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "immich:\n  api_base_url: ${IMMICH_API_BASE_URL:http://fallback.invalid/api}\n  api_key: ${IMMICH_API_KEY:}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("IMMICH_API_BASE_URL", "https://configured.invalid/api")
    monkeypatch.setenv("IMMICH_API_KEY", "environment-key")

    settings = load_config(str(config_path))

    assert settings.immich.api_base_url == "https://configured.invalid/api"
    assert settings.immich.api_key == "environment-key"


def test_load_config_preserves_explicit_immich_yaml_values_over_environment(tmp_path, monkeypatch) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "immich:\n  api_base_url: https://yaml.invalid/api\n  api_key: yaml-key\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("IMMICH_API_BASE_URL", "https://environment.invalid/api")
    monkeypatch.setenv("IMMICH_API_KEY", "environment-key")

    settings = load_config(str(config_path))

    assert settings.immich.api_base_url == "https://yaml.invalid/api"
    assert settings.immich.api_key == "yaml-key"


def test_startup_config_fails_fast_for_unresolved_immich_yaml_placeholders(tmp_path, monkeypatch) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "immich:\n  api_base_url: ${IMMICH_API_BASE_URL}\n  api_key: ${IMMICH_API_KEY}\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("IMMICH_API_BASE_URL", raising=False)
    monkeypatch.delenv("IMMICH_API_KEY", raising=False)

    settings = load_config(str(config_path))

    with pytest.raises(ValueError, match="invalid_immich_configuration: unresolved_environment_placeholder"):
        validate_startup_config(settings)
