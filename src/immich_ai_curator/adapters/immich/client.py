from __future__ import annotations

from typing import Any

import httpx

from immich_ai_curator.adapters.immich.exceptions import (
    ImmichAuthenticationError,
    ImmichConfigurationError,
    ImmichError,
    ImmichNotFoundError,
    ImmichTimeoutError,
)


class ImmichClient:
    def __init__(self, base_url: str, api_key: str, timeout: float = 5.0, thumbnail_timeout: float = 10.0) -> None:
        if not base_url:
            raise ImmichConfigurationError("IMMICH_URL is required")
        if not api_key:
            raise ImmichConfigurationError("IMMICH_API_KEY is required")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.thumbnail_timeout = thumbnail_timeout

    def get_asset(self, asset_id: str) -> dict[str, Any]:
        url = f"{self.base_url}/assets/{asset_id}"
        try:
            response = httpx.get(url, headers={"x-api-key": self.api_key}, timeout=self.timeout)
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ImmichTimeoutError("Immich request timed out") from exc
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code if exc.response else None
            if status_code == 401:
                raise ImmichAuthenticationError("Invalid Immich API key") from exc
            if status_code == 404:
                raise ImmichNotFoundError(f"Asset {asset_id} not found") from exc
            raise ImmichError("Immich request failed") from exc
        except httpx.RequestError as exc:
            raise ImmichTimeoutError("Immich request failed") from exc

        return response.json()

    async def aget_asset(self, asset_id: str) -> dict[str, Any]:
        url = f"{self.base_url}/assets/{asset_id}"
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, headers={"x-api-key": self.api_key}, timeout=self.timeout)
                response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ImmichTimeoutError("Immich request timed out") from exc
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code if exc.response else None
            if status_code == 401:
                raise ImmichAuthenticationError("Invalid Immich API key") from exc
            if status_code == 404:
                raise ImmichNotFoundError(f"Asset {asset_id} not found") from exc
            raise ImmichError("Immich request failed") from exc
        except httpx.RequestError as exc:
            raise ImmichError("Immich request failed") from exc

        return response.json()

    async def alist_assets(self, page: int = 1, size: int = 100) -> list[dict[str, Any]]:
        url = f"{self.base_url}/assets"
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    url,
                    headers={"x-api-key": self.api_key},
                    params={"page": page, "size": size},
                    timeout=self.timeout,
                )
                response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ImmichTimeoutError("Immich asset listing timed out") from exc
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code if exc.response else None
            if status_code == 401:
                raise ImmichAuthenticationError("Invalid Immich API key") from exc
            raise ImmichError("Immich asset listing failed") from exc
        except httpx.RequestError as exc:
            raise ImmichError("Immich asset listing failed") from exc

        payload = response.json()
        if not isinstance(payload, list):
            raise ImmichError("Immich asset listing returned an invalid payload")
        return payload

    async def aget_original(self, asset_id: str) -> bytes:
        url = f"{self.base_url}/assets/{asset_id}/original"
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, headers={"x-api-key": self.api_key}, timeout=self.thumbnail_timeout)
                response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ImmichTimeoutError("Immich original media request timed out") from exc
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code if exc.response else None
            if status_code == 401:
                raise ImmichAuthenticationError("Invalid Immich API key") from exc
            if status_code == 404:
                raise ImmichNotFoundError(f"Original media for asset {asset_id} not found") from exc
            raise ImmichError("Immich original media request failed") from exc
        except httpx.RequestError as exc:
            raise ImmichError("Immich original media request failed") from exc

        return response.content

    async def aget_thumbnail(self, asset_id: str) -> bytes:
        url = f"{self.base_url}/assets/{asset_id}/thumbnail"
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, headers={"x-api-key": self.api_key}, timeout=self.thumbnail_timeout)
                response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ImmichTimeoutError("Immich thumbnail request timed out") from exc
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code if exc.response else None
            if status_code == 401:
                raise ImmichAuthenticationError("Invalid Immich API key") from exc
            if status_code == 404:
                raise ImmichNotFoundError(f"Thumbnail for asset {asset_id} not found") from exc
            raise ImmichError("Immich thumbnail request failed") from exc
        except httpx.RequestError as exc:
            raise ImmichError("Immich thumbnail request failed") from exc

        return response.content
