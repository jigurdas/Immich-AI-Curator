from __future__ import annotations

from typing import Any

SEARCH_METADATA_PATH = "/search/metadata"


def build_search_metadata_request(page: int, size: int) -> dict[str, int]:
    if page < 1:
        raise ValueError("page must be positive")
    if size < 1 or size > 1000:
        raise ValueError("size must be between 1 and 1000")
    return {"page": page, "size": size}


def parse_search_metadata_response(payload: Any) -> tuple[list[dict[str, Any]], int | None]:
    if not isinstance(payload, dict):
        raise TypeError("Immich v3 search response must be an object")
    assets = payload.get("assets")
    if not isinstance(assets, dict):
        raise TypeError("Immich v3 search response is missing assets object")
    items = assets.get("items")
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError("Immich v3 search response is missing assets.items list")

    next_page = assets.get("nextPage")
    if next_page in (None, ""):
        return items, None
    try:
        parsed_next_page = int(next_page)
    except (TypeError, ValueError) as exc:
        raise ValueError("Immich v3 nextPage must be an integer-like value") from exc
    if parsed_next_page < 1:
        raise ValueError("Immich v3 nextPage must be positive")
    return items, parsed_next_page
