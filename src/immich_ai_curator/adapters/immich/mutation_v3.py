from __future__ import annotations

import json
from typing import Any

import httpx

from immich_ai_curator.adapters.immich.exceptions import ImmichConfigurationError
from immich_ai_curator.services.mutations import (
    AlbumMutationProvider,
    AlbumMutationResult,
    CreateAlbumInput,
    MutationAdapterResult,
    MutationCapabilities,
    MutationCapability,
)


class ImmichV3MutationAdapter(AlbumMutationProvider):
    """Versioned adapter for the single audited Immich v3 mutation: create album."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout_seconds: float = 15.0,
        max_response_bytes: int = 1_000_000,
    ) -> None:
        if not base_url:
            raise ImmichConfigurationError("IMMICH_URL is required")
        if not api_key:
            raise ImmichConfigurationError("IMMICH_API_KEY is required")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_response_bytes < 1:
            raise ValueError("max_response_bytes must be positive")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.max_response_bytes = max_response_bytes
        self.timeout = httpx.Timeout(
            timeout_seconds,
            connect=timeout_seconds,
            read=timeout_seconds,
            write=timeout_seconds,
            pool=timeout_seconds,
        )

    async def get_mutation_capabilities(self) -> MutationCapabilities:
        return MutationCapabilities(
            source="immich",
            source_version="3.x",
            supported=frozenset({MutationCapability.ALBUM_CREATE}),
        )

    async def create_album(self, request: CreateAlbumInput) -> MutationAdapterResult:
        body: dict[str, Any] = {
            "albumName": request.album_name.strip(),
            "assetIds": list(request.asset_ids),
        }
        if request.description is not None:
            body["description"] = request.description.strip()
        payload, error = await self._request_json("POST", "/albums", body)
        if error is not None:
            return MutationAdapterResult(succeeded=False, data=None, error_reason=error)
        try:
            if not isinstance(payload, dict):
                raise TypeError
            result = AlbumMutationResult(
                album_id=self._required_string(payload, "id"),
                album_name=self._required_string(payload, "albumName"),
                asset_count=self._required_nonnegative_int(payload, "assetCount"),
                created_at=self._optional_string(payload, "createdAt"),
            )
        except (TypeError, ValueError):
            return MutationAdapterResult(succeeded=False, data=None, error_reason="malformed_response")
        return MutationAdapterResult(succeeded=True, data=result)

    async def _request_json(self, method: str, path: str, body: dict[str, Any]) -> tuple[Any | None, str | None]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client, client.stream(
                method,
                f"{self.base_url}{path}",
                headers={"x-api-key": self.api_key},
                json=body,
            ) as response:
                raw_body = await self._read_limited(response)
                if response.status_code >= 400:
                    return None, self._http_error(response.status_code)
        except _ResponseTooLarge:
            return None, "response_too_large"
        except httpx.TimeoutException:
            return None, "timeout"
        except httpx.RequestError:
            return None, "request_failed"
        try:
            return json.loads(raw_body), None
        except (TypeError, json.JSONDecodeError):
            return None, "malformed_response"

    async def _read_limited(self, response: httpx.Response) -> bytes:
        content_length = response.headers.get("content-length")
        if content_length is not None:
            try:
                declared_length = int(content_length)
            except ValueError as exc:
                raise _ResponseTooLarge from exc
            if declared_length < 0 or declared_length > self.max_response_bytes:
                raise _ResponseTooLarge
        chunks = bytearray()
        async for chunk in response.aiter_bytes():
            if len(chunks) + len(chunk) > self.max_response_bytes:
                raise _ResponseTooLarge
            chunks.extend(chunk)
        return bytes(chunks)

    @staticmethod
    def _http_error(status_code: int) -> str:
        if status_code == 400:
            return "invalid_request"
        if status_code == 401:
            return "authentication_failed"
        if status_code == 403:
            return "permission_denied"
        if status_code == 404:
            return "upstream_not_found"
        if status_code == 429:
            return "rate_limited"
        if status_code >= 500:
            return "server_error"
        return "request_rejected"

    @staticmethod
    def _required_string(payload: dict[str, Any], key: str) -> str:
        value = payload.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(key)
        return value

    @staticmethod
    def _optional_string(payload: dict[str, Any], key: str) -> str | None:
        value = payload.get(key)
        if value is None:
            return None
        if not isinstance(value, str):
            raise TypeError(key)
        return value

    @staticmethod
    def _required_nonnegative_int(payload: dict[str, Any], key: str) -> int:
        value = payload.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError(key)
        return value


class _ResponseTooLarge(Exception):
    pass
