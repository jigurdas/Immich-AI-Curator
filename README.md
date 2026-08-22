# Immich AI Curator

Immich AI Curator is a standalone, self-hosted Docker service for understanding an Immich photo library with local AI plugins. It never modifies the Immich database directly and never deletes anything automatically.

## Architecture overview

The project follows a layered architecture with:
- a FastAPI API layer
- a service layer for analysis orchestration
- adapter modules for Immich and storage backends
- a plugin-based execution model
- a vertical-slice implementation used for the first alpha release

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m immich_ai_curator analyze asset-1
```

Or with Docker Compose:

```bash
docker compose up --build
```

## Installation

1. Clone the repository.
2. Create a Python virtual environment.
3. Install dependencies with `pip install -r requirements.txt`.
4. Configure environment variables such as `IMMICH_API_KEY` and `IMMICH_API_BASE_URL`.

## Runtime status

The current alpha release includes a clearly isolated demo reasoning pipeline. It is disabled by default because it uses mock observations and must not be treated as production AI analysis. Enable it only for development demonstrations with:

```yaml
service:
  enable_demo_reasoning: true
```

The VLM, OCR, quality, smart-album, and deletion plugins are still scaffolding. Duplicate discovery uses the Immich v3 `POST /api/search/metadata` contract, retrieves original media, computes deterministic SHA-256 hashes incrementally through a streaming response, and groups equal hashes with a hash index rather than pairwise comparisons. Perceptual similarity is not implemented. Production recommendations remain `noop` unless the reasoning demo is explicitly enabled.

All analysis, facts, recommendation, explanation, and statistics endpoints require the `X-API-Key` header. Set `IMMICH_AI_CURATOR_API_KEY` before starting the service. `/health` remains unauthenticated for container health checks.

## Docker

```bash
docker compose up --build
```

## CLI

```bash
python -m immich_ai_curator analyze asset-1
```

## API

- GET /health
- POST /api/analyze
- POST /api/analysis/{asset_id}
- GET /api/facts/{asset_id}
- GET /api/recommendations/{asset_id}
- GET /api/explanation/{asset_id}
- GET /api/statistics
- POST /api/duplicates/discover

## Project structure

- `src/immich_ai_curator/api` – API routes
- `src/immich_ai_curator/services` – orchestration and domain services
- `src/immich_ai_curator/adapters` – integrations such as Immich and storage
- `src/immich_ai_curator/plugins` – analysis plugins
- `tests` – regression and integration tests

## Running tests

Run the unit suite without integration tests:

```bash
python -m pytest -m "not integration"
```

Run the HTTP integration suite separately:

```bash
python -m pytest -m integration
```

The integration tests start a real lightweight TCP HTTP server that implements the confirmed Immich v3 metadata-search response: `POST /api/search/metadata` with `{page, size}` returns `assets.items`, `count`, `total`, `nextPage`, and `facets`. They use the actual async `httpx` transport, `ImmichClient`, `ImmichAssetProvider`, `AnalysisService`, and deterministic duplicate detector. No `ImmichClient` mock is used in this suite.

Library-wide exact duplicate discovery enumerates assets page by page using the v3 `nextPage` value, streams original media, computes one SHA-256 digest per asset without buffering the whole file for hashing, and groups equal digests using a hash index rather than pairwise O(N²) comparisons. Each asset receives a durable checkpoint with status, hash when available, failure reason when applicable, source fingerprint, and timestamp. A failed asset is isolated from the run, is not classified as `duplicate=false`, and can be retried or resumed later. Progress callbacks expose discovered, processed, hashed, failed, skipped/resumed, duplicate-group, current-asset, and elapsed-time state. When `max_assets` is set, it limits new processing attempts; successful resumed assets are skipped without consuming that attempt budget.

Run everything together with:

```bash
python -m pytest
```

## Roadmap

The alpha release focuses on a minimal public release with API, CLI, Docker support, health checks, tests, and release readiness.

## Contributing

Contributions are welcome. Please keep changes focused on release readiness, maintenance, and correctness.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
