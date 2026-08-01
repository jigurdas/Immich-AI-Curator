from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class AssetProvider(ABC):
    @abstractmethod
    def fetch_asset(self, asset_id: str) -> dict[str, Any]:
        """Return an asset payload for the given asset id."""
