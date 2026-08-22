from types import SimpleNamespace

import pytest

from immich_ai_curator.config import validate_startup_config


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
