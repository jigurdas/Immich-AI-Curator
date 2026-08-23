from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import httpx

from immich_ai_curator.adapters.immich.exceptions import ImmichConfigurationError
from immich_ai_curator.services.intelligence import (
    ImmichAlbumContext,
    ImmichAssetContext,
    ImmichDuplicateGroup,
    ImmichFaceContext,
    ImmichPeoplePage,
    ImmichPersonAssetSearchPage,
    ImmichPersonContext,
    ImmichPersonMatch,
    ImmichSmartSearchPage,
    ImmichStackContext,
    IntelligenceCapabilities,
    IntelligenceCapability,
    IntelligenceProvider,
    IntelligenceSignal,
)


class ImmichV3IntelligenceAdapter(IntelligenceProvider):
    """Versioned, media-free reader for documented Immich v3 intelligence APIs.

    This adapter permits only GET plus read-only POST /search requests. It never
    delegates to the original-media or thumbnail endpoints and refuses oversized
    responses before JSON parsing can make a partial result appear authoritative.
    """

    _MAX_PAGE_SIZE = 1000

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

    @property
    def _headers(self) -> dict[str, str]:
        return {"x-api-key": self.api_key}

    async def get_capabilities(self) -> IntelligenceCapabilities:
        return IntelligenceCapabilities(
            source="immich",
            source_version="3.x",
            supported=frozenset(
                {
                    IntelligenceCapability.CONVERSATIONAL_QUERY,
                    IntelligenceCapability.PERSON_SEARCH,
                    IntelligenceCapability.PERSON_CONSTRAINED_SMART_SEARCH,
                    IntelligenceCapability.ALBUM_LIST,
                    IntelligenceCapability.PEOPLE_LIST,
                    IntelligenceCapability.ASSET_CONTEXT,
                    IntelligenceCapability.STACK_LIST,
                    IntelligenceCapability.DUPLICATE_GROUP_LIST,
                }
            ),
        )

    async def get_duplicate_groups(self) -> IntelligenceSignal[tuple[ImmichDuplicateGroup, ...]]:
        payload, failure = await self._request_json("GET", "/duplicates")
        if failure is not None:
            return failure
        try:
            if not isinstance(payload, list):
                raise TypeError
            groups = tuple(self._parse_duplicate_group(item) for item in payload)
        except (TypeError, ValueError):
            return IntelligenceSignal.failed("malformed_response")
        return IntelligenceSignal.available(groups, signal_present=bool(groups))

    async def get_asset_context(self, asset_id: str) -> IntelligenceSignal[ImmichAssetContext]:
        if not asset_id:
            raise ValueError("asset_id is required")
        asset_payload, failure = await self._request_json(
            "GET", f"/assets/{asset_id}", not_found_reason="asset_not_found"
        )
        if failure is not None:
            return failure
        album_payload, album_failure = await self._request_json("GET", "/albums", params={"assetId": asset_id})
        if album_failure is not None:
            return IntelligenceSignal.failed(f"partial_signal_failure:album_context_{album_failure.error_reason}")
        try:
            if not isinstance(asset_payload, dict) or not isinstance(album_payload, list):
                raise TypeError
            context = ImmichAssetContext(
                asset_id=self._required_string(asset_payload, "id"),
                date_time=self._first_string(asset_payload, "localDateTime", "dateTimeOriginal", "fileCreatedAt"),
                people_ids=self._asset_people_ids(asset_payload),
                stack_id=self._stack_id(asset_payload.get("stack")),
                album_ids=tuple(self._required_string(album, "id") for album in album_payload),
                is_favorite=self._required_bool(asset_payload, "isFavorite"),
                is_archived=self._required_bool(asset_payload, "isArchived"),
                rating=self._optional_int(asset_payload.get("exifInfo"), "rating"),
                media_type=self._optional_string(asset_payload, "type"),
            )
        except (TypeError, ValueError):
            return IntelligenceSignal.failed("malformed_response")
        return IntelligenceSignal.available(context)

    async def get_asset_faces(self, asset_id: str) -> IntelligenceSignal[tuple[ImmichFaceContext, ...]]:
        if not asset_id:
            raise ValueError("asset_id is required")
        payload, failure = await self._request_json("GET", "/faces", params={"id": asset_id})
        if failure is not None:
            return failure
        try:
            if not isinstance(payload, list):
                raise TypeError
            faces = tuple(self._parse_face(item) for item in payload)
        except (TypeError, ValueError):
            return IntelligenceSignal.failed("malformed_response")
        return IntelligenceSignal.available(faces, signal_present=bool(faces))

    async def list_people(self, page: int = 1, size: int = 100) -> IntelligenceSignal[ImmichPeoplePage]:
        self._validate_page(page, size)
        payload, failure = await self._request_json("GET", "/people", params={"page": page, "size": size})
        if failure is not None:
            return failure
        try:
            if not isinstance(payload, dict):
                raise TypeError
            people_payload = payload.get("people")
            if not isinstance(people_payload, list):
                raise TypeError
            people = tuple(self._parse_person(item) for item in people_payload)
            page_result = ImmichPeoplePage(people=people, has_next_page=self._required_bool(payload, "hasNextPage"))
        except (TypeError, ValueError):
            return IntelligenceSignal.failed("malformed_response")
        return IntelligenceSignal.available(page_result, signal_present=bool(people))

    async def search_people(self, name: str) -> IntelligenceSignal[tuple[ImmichPersonMatch, ...]]:
        if not name or not name.strip():
            raise ValueError("name is required")
        payload, failure = await self._request_json(
            "GET", "/search/person", params={"name": name.strip(), "withHidden": False}
        )
        if failure is not None:
            return failure
        try:
            if not isinstance(payload, list):
                raise TypeError
            matches = tuple(self._parse_person_match(item) for item in payload)
        except (TypeError, ValueError):
            return IntelligenceSignal.failed("malformed_response")
        return IntelligenceSignal.available(matches, signal_present=bool(matches))

    async def search_assets_by_person(
        self, person_id: str, page: int = 1, size: int = 50
    ) -> IntelligenceSignal[ImmichPersonAssetSearchPage]:
        if not person_id:
            raise ValueError("person_id is required")
        self._validate_page(page, size)
        payload, failure = await self._request_json(
            "POST",
            "/search/metadata",
            json_body={"personIds": [person_id], "page": page, "size": size},
        )
        if failure is not None:
            return failure
        try:
            asset_ids, next_page, total = self._parse_asset_search_page(payload)
        except _MalformedNextPage:
            return IntelligenceSignal.failed("malformed_next_page")
        except (TypeError, ValueError):
            return IntelligenceSignal.failed("malformed_response")
        return IntelligenceSignal.available(
            ImmichPersonAssetSearchPage(
                person_id=person_id,
                asset_ids=asset_ids,
                next_page=next_page,
                total=total,
            ),
            signal_present=bool(asset_ids),
        )

    async def list_albums(self) -> IntelligenceSignal[tuple[ImmichAlbumContext, ...]]:
        payload, failure = await self._request_json("GET", "/albums")
        if failure is not None:
            return failure
        try:
            if not isinstance(payload, list):
                raise TypeError
            albums = tuple(self._parse_album(item) for item in payload)
        except (TypeError, ValueError):
            return IntelligenceSignal.failed("malformed_response")
        return IntelligenceSignal.available(albums, signal_present=bool(albums))

    async def list_stacks(self) -> IntelligenceSignal[tuple[ImmichStackContext, ...]]:
        payload, failure = await self._request_json("GET", "/stacks")
        if failure is not None:
            return failure
        try:
            if not isinstance(payload, list):
                raise TypeError
            stacks = tuple(self._parse_stack(item) for item in payload)
        except (TypeError, ValueError):
            return IntelligenceSignal.failed("malformed_response")
        return IntelligenceSignal.available(stacks, signal_present=bool(stacks))

    async def search_text(self, query: str, page: int = 1, size: int = 50) -> IntelligenceSignal[ImmichSmartSearchPage]:
        if not query or not query.strip():
            raise ValueError("query is required")
        return await self._search({"query": query.strip(), "page": page, "size": size}, query_type="text")

    async def search_text_for_person(
        self, query: str, person_id: str, page: int = 1, size: int = 50
    ) -> IntelligenceSignal[ImmichSmartSearchPage]:
        if not query or not query.strip():
            raise ValueError("query is required")
        if not person_id:
            raise ValueError("person_id is required")
        return await self._search(
            {"query": query.strip(), "personIds": [person_id], "page": page, "size": size},
            query_type="text_person",
        )

    async def search_by_asset(self, asset_id: str, page: int = 1, size: int = 50) -> IntelligenceSignal[ImmichSmartSearchPage]:
        if not asset_id:
            raise ValueError("asset_id is required")
        return await self._search({"queryAssetId": asset_id, "page": page, "size": size}, query_type="asset")

    async def _search(self, request: dict[str, Any], *, query_type: str) -> IntelligenceSignal[ImmichSmartSearchPage]:
        self._validate_page(int(request["page"]), int(request["size"]))
        payload, failure = await self._request_json("POST", "/search/smart", json_body=request)
        if failure is not None:
            return failure
        try:
            asset_ids, next_page, total = self._parse_asset_search_page(payload)
        except _MalformedNextPage:
            return IntelligenceSignal.failed("malformed_next_page")
        except (TypeError, ValueError):
            return IntelligenceSignal.failed("malformed_response")
        return IntelligenceSignal.available(
            ImmichSmartSearchPage(
                query_type=query_type,
                asset_ids=asset_ids,
                next_page=next_page,
                total=total,
            ),
            signal_present=bool(asset_ids),
        )

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str | int | bool] | None = None,
        json_body: dict[str, Any] | None = None,
        not_found_reason: str = "capability_or_resource_unavailable",
    ) -> tuple[Any | None, IntelligenceSignal[Any] | None]:
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client, client.stream(
                method,
                url,
                headers=self._headers,
                params=params,
                json=json_body,
            ) as response:
                if response.status_code >= 400:
                    body = await self._read_limited(response)
                    return None, self._http_failure(response.status_code, body, not_found_reason)
                body = await self._read_limited(response)
        except _ResponseTooLarge:
            return None, IntelligenceSignal.failed("response_too_large")
        except httpx.TimeoutException:
            return None, IntelligenceSignal.failed("timeout")
        except httpx.RequestError:
            return None, IntelligenceSignal.failed("request_failed")

        try:
            return json.loads(body), None
        except (TypeError, json.JSONDecodeError):
            return None, IntelligenceSignal.failed("malformed_response")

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
    def _http_failure(status_code: int, body: bytes, not_found_reason: str) -> IntelligenceSignal[Any]:
        message = body.decode("utf-8", errors="ignore").lower()
        if status_code == 400 and "no embedding" in message:
            return IntelligenceSignal.unavailable("embedding_unavailable")
        if status_code == 401:
            return IntelligenceSignal.failed("authentication_failed")
        if status_code == 403:
            return IntelligenceSignal.failed("permission_denied")
        if status_code == 404:
            return IntelligenceSignal.unavailable(not_found_reason)
        if status_code == 429:
            return IntelligenceSignal.failed("rate_limited")
        if status_code >= 500:
            return IntelligenceSignal.failed("server_error")
        return IntelligenceSignal.failed("request_rejected")

    @staticmethod
    def _parse_duplicate_group(payload: object) -> ImmichDuplicateGroup:
        if not isinstance(payload, dict):
            raise TypeError
        assets = payload.get("assets")
        suggested = payload.get("suggestedKeepAssetIds")
        if not isinstance(assets, list) or not isinstance(suggested, list):
            raise TypeError
        return ImmichDuplicateGroup(
            duplicate_id=ImmichV3IntelligenceAdapter._required_string(payload, "duplicateId"),
            asset_ids=tuple(ImmichV3IntelligenceAdapter._required_string(asset, "id") for asset in assets),
            suggested_keep_asset_ids=tuple(ImmichV3IntelligenceAdapter._string_value(item) for item in suggested),
        )

    @staticmethod
    def _parse_face(payload: object) -> ImmichFaceContext:
        if not isinstance(payload, dict):
            raise TypeError
        person = payload.get("person")
        person_id = ImmichV3IntelligenceAdapter._optional_string(person, "id")
        return ImmichFaceContext(
            face_id=ImmichV3IntelligenceAdapter._required_string(payload, "id"),
            person_id=person_id,
        )

    @staticmethod
    def _parse_person(payload: object) -> ImmichPersonContext:
        if not isinstance(payload, dict):
            raise TypeError
        return ImmichPersonContext(
            person_id=ImmichV3IntelligenceAdapter._required_string(payload, "id"),
            display_name=ImmichV3IntelligenceAdapter._optional_string(payload, "name"),
            is_hidden=ImmichV3IntelligenceAdapter._required_bool(payload, "isHidden"),
            is_favorite=ImmichV3IntelligenceAdapter._required_bool(payload, "isFavorite"),
        )

    @staticmethod
    def _parse_person_match(payload: object) -> ImmichPersonMatch:
        if not isinstance(payload, dict):
            raise TypeError
        return ImmichPersonMatch(
            person_id=ImmichV3IntelligenceAdapter._required_string(payload, "id"),
            display_name=ImmichV3IntelligenceAdapter._required_string(payload, "name"),
        )

    @staticmethod
    def _parse_asset_search_page(payload: object) -> tuple[tuple[str, ...], int | None, int | None]:
        if not isinstance(payload, dict):
            raise TypeError
        assets = payload.get("assets")
        if not isinstance(assets, dict):
            raise TypeError
        items = assets.get("items")
        if not isinstance(items, list):
            raise TypeError
        return (
            tuple(ImmichV3IntelligenceAdapter._required_string(item, "id") for item in items),
            ImmichV3IntelligenceAdapter._next_page(assets.get("nextPage")),
            ImmichV3IntelligenceAdapter._optional_int(assets, "total"),
        )

    @staticmethod
    def _parse_album(payload: object) -> ImmichAlbumContext:
        if not isinstance(payload, dict):
            raise TypeError
        return ImmichAlbumContext(
            album_id=ImmichV3IntelligenceAdapter._required_string(payload, "id"),
            asset_count=ImmichV3IntelligenceAdapter._optional_int(payload, "assetCount"),
            is_shared=ImmichV3IntelligenceAdapter._optional_bool(payload, "shared"),
        )

    @staticmethod
    def _parse_stack(payload: object) -> ImmichStackContext:
        if not isinstance(payload, dict):
            raise TypeError
        return ImmichStackContext(
            stack_id=ImmichV3IntelligenceAdapter._required_string(payload, "id"),
            primary_asset_id=ImmichV3IntelligenceAdapter._required_string(payload, "primaryAssetId"),
            asset_count=ImmichV3IntelligenceAdapter._required_int(payload, "assetCount"),
        )

    @staticmethod
    def _asset_people_ids(payload: dict[str, Any]) -> tuple[str, ...]:
        people = payload.get("people", [])
        if not isinstance(people, list):
            raise TypeError
        return tuple(ImmichV3IntelligenceAdapter._required_string(person, "id") for person in people)

    @staticmethod
    def _stack_id(payload: object) -> str | None:
        if payload is None:
            return None
        return ImmichV3IntelligenceAdapter._required_string(payload, "id")

    @staticmethod
    def _next_page(value: object) -> int | None:
        if value in (None, ""):
            return None
        if isinstance(value, bool):
            raise _MalformedNextPage
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise _MalformedNextPage from exc
        if parsed < 1:
            raise _MalformedNextPage
        return parsed

    @staticmethod
    def _first_string(payload: dict[str, Any], *keys: str) -> str | None:
        for key in keys:
            value = payload.get(key)
            if value is not None:
                return ImmichV3IntelligenceAdapter._string_value(value)
        return None

    @staticmethod
    def _required_string(payload: object, key: str) -> str:
        if not isinstance(payload, dict):
            raise TypeError
        return ImmichV3IntelligenceAdapter._string_value(payload.get(key))

    @staticmethod
    def _string_value(value: object) -> str:
        if not isinstance(value, str) or not value:
            raise ValueError
        return value

    @staticmethod
    def _optional_string(payload: object, key: str) -> str | None:
        if payload is None:
            return None
        if not isinstance(payload, dict):
            raise TypeError
        value = payload.get(key)
        if value is None:
            return None
        return ImmichV3IntelligenceAdapter._string_value(value)

    @staticmethod
    def _required_bool(payload: object, key: str) -> bool:
        if not isinstance(payload, dict) or not isinstance(payload.get(key), bool):
            raise TypeError
        return payload[key]

    @staticmethod
    def _optional_bool(payload: object, key: str) -> bool | None:
        if not isinstance(payload, dict):
            raise TypeError
        value = payload.get(key)
        if value is None:
            return None
        if not isinstance(value, bool):
            raise TypeError
        return value

    @staticmethod
    def _required_int(payload: object, key: str) -> int:
        value = ImmichV3IntelligenceAdapter._optional_int(payload, key)
        if value is None:
            raise TypeError
        return value

    @staticmethod
    def _optional_int(payload: object, key: str) -> int | None:
        if not isinstance(payload, dict):
            raise TypeError
        value = payload.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError
        return value

    @classmethod
    def _validate_page(cls, page: int, size: int) -> None:
        if page < 1:
            raise ValueError("page must be positive")
        if size < 1 or size > cls._MAX_PAGE_SIZE:
            raise ValueError(f"size must be between 1 and {cls._MAX_PAGE_SIZE}")


class _ResponseTooLarge(Exception):
    pass


class _MalformedNextPage(Exception):
    pass
