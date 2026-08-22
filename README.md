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

The VLM, OCR, quality, smart-album, and deletion plugins are still scaffolding. Duplicate detection now performs deterministic exact-content hashing when asset bytes and candidate bytes are supplied; perceptual similarity and library-wide candidate discovery are not implemented yet. Production recommendations remain `noop` unless the reasoning demo is explicitly enabled.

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

The integration tests start a real lightweight TCP HTTP server that implements the Immich-compatible metadata, thumbnail, original-media, and paginated asset-list endpoints. They use the actual async `httpx` transport, `ImmichClient`, `ImmichAssetProvider`, `AnalysisService`, and deterministic duplicate detector. No `ImmichClient` mock is used in this suite.

Library-wide exact duplicate discovery enumerates assets page by page, retrieves original media bytes, computes one SHA-256 digest per asset, and groups equal digests. It uses a hash index rather than pairwise O(N²) comparisons. Assets whose original media is unavailable are reported separately and never receive a fabricated hash or duplicate result.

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
