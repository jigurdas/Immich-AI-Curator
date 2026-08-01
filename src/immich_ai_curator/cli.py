from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

import click

from immich_ai_curator.config import load_config
from immich_ai_curator.services.analysis import AnalysisService
from immich_ai_curator.services.asset_provider import AssetProvider
from immich_ai_curator.services.immich_asset_service import ImmichAssetProvider


@click.group()
def main() -> None:
    """CLI for Immich AI Curator."""


@main.command()
@click.argument("asset_id")
def analyze(asset_id: str) -> None:
    """Analyze a single asset and print a pretty JSON payload."""
    settings = load_config()
    provider = _build_provider(settings)
    service = AnalysisService(settings=settings, asset_provider=provider)

    result = asyncio.run(service.analyze_asset(asset_id))
    click.echo(json.dumps(result, indent=2, sort_keys=True))


def _build_provider(settings: Any) -> AssetProvider:
    return ImmichAssetProvider(settings=settings)


if __name__ == "__main__":
    main()
