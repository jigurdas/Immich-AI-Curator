from __future__ import annotations

import hashlib
from typing import Any

import httpx

from immich_ai_curator.adapters.immich.exceptions import (
    ImmichAuthenticationError,
    ImmichConfigurationError,
    ImmichError,
    ImmichNotFoundError,
    ImmichTimeoutError,
)
from immich_ai_curator.adapters.immich.v3_contract import (
    SEARCH_METADATA_PATH,
    build_search_metadata_request,
    parse_search_metadata_response,
)


class ImmichClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout: float = 5.0,
        thumbnail_timeout: float = 10.0,
        read_timeout: float | None = None,
    ) -> None:
        if not base_url:
            raise ImmichConfigurationError("IMMICH_URL is required")
        if not api_key:
            raise ImmichConfigurationError("IMMICH_API_KEY is required")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.thumbnail_timeout = thumbnail_timeout
        self.read_timeout = read_timeout if read_timeout is not None else thumbnail_timeout
        self.request_timeout = httpx.Timeout(timeout, connect=timeout, read=timeout, write=timeout, pool=timeout)
        self.media_timeout = httpx.Timeout(
            self.read_timeout,
            connect=timeout,
            read=self.read_timeout,
            write=thumbnail_timeout,
            pool=timeout,
        )

    def get_asset(self, asset_id: str) -> dict[str, Any]:
        url = f"{self.base_url}/assets/{asset_id}"
        try:
            response = httpx.get(url, headers={"x-api-key": self.api_key}, timeout=self.request_timeout)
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
                response = await client.get(url, headers={"x-api-key": self.api_key}, timeout=self.request_timeout)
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

    async def alist_assets_page(self, page: int = 1, size: int = 100) -> tuple[list[dict[str, Any]], int | None]:
        url = f"{self.base_url}{SEARCH_METADATA_PATH}"
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    url,
                    headers={"x-api-key": self.api_key},
                    json=build_search_metadata_request(page, size),
                    timeout=self.request_timeout,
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

        try:
            payload = response.json()
            items, next_page = parse_search_metadata_response(payload)
        except (ValueError, TypeError) as exc:
            raise ImmichError("Immich v3 search returned an invalid payload") from exc
        return items, next_page

    async def alist_assets(self, page: int = 1, size: int = 100) -> list[dict[str, Any]]:
        items, _ = await self.alist_assets_page(page=page, size=size)
        return items

    async def aget_original_sha256(self, asset_id: str, chunk_size: int = 1024 * 1024) -> tuple[str, int]:
        if chunk_size < 1:
            raise ValueError("chunk_size must be positive")
        url = f"{self.base_url}/assets/{asset_id}/original"
        digest = hashlib.sha256()
        bytes_read = 0
        try:
            async with httpx.AsyncClient(timeout=self.media_timeout) as client, client.stream(
                "GET", url, headers={"x-api-key": self.api_key}
            ) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes(chunk_size=chunk_size):
                    digest.update(chunk)
                    bytes_read += len(chunk)
        except httpx.TimeoutException as exc:
            raise ImmichTimeoutError("Immich original media stream timed out") from exc
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code if exc.response else None
            if status_code == 401:
                raise ImmichAuthenticationError("Invalid Immich API key") from exc
            if status_code == 404:
                raise ImmichNotFoundError(f"Original media for asset {asset_id} not found") from exc
            raise ImmichError("Immich original media stream failed") from exc
        except httpx.RequestError as exc:
            raise ImmichError("Immich original media stream failed") from exc
        return digest.hexdigest(), bytes_read

    async def aget_original(self, asset_id: str) -> bytes:
        url = f"{self.base_url}/assets/{asset_id}/original"
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, headers={"x-api-key": self.api_key}, timeout=self.media_timeout)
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
                response = await client.get(url, headers={"x-api-key": self.api_key}, timeout=self.media_timeout)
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
