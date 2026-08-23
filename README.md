# Immich AI Curator

> **A future conversational intelligence and reasoning layer for an Immich media library — not another photo analyzer and not a duplicate detector.**

Immich AI Curator is a self-hosted service that will help a person **talk to an Immich media library**. Immich is the primary authoritative source for media, metadata, indexing and intelligence signals **that it exposes through supported interfaces**. Curator’s role is to understand a user request, select available supported Immich signals, combine bounded context, make clearly marked inferences and explain a result.

The project is deliberately **Immich-first**. Curator must not re-download or re-analyze every photo when Immich already has a supported signal for people, Smart Search, duplicate groups, OCR, EXIF, time, location, albums, stacks, tags or user state.

## Vision

The intended experience is conversational rather than detector-first:

```text
User question
    ↓
Intent understanding and query planning
    ↓
Supported Immich signal queries
    ↓
Context aggregation and reasoning
    ↓
Explainable answer or reviewed suggestion
```

Examples of the intended product experience include:

- “Find Andrii in front of a red Subaru.”
- “Show screenshots where I searched for a 3D printer.”
- “What was interesting about my trip to Kyiv in 2023?”
- “Show the best moments of summer 2024.”

These examples are **product goals**, not claims that natural-language planning or an LLM is implemented today.

## Architecture

```text
User
  ↓
Web UI / API (planned conversational surface)
  ↓
AI Curator
  ├─ intent understanding and query planning (planned)
  ├─ signal aggregation and context reasoning (planned)
  └─ explainable results and reviewed suggestions (planned)
  ↓
Immich Signals
  ├─ people and faces
  ├─ Smart Search
  ├─ duplicate groups
  ├─ OCR, EXIF, date/time and location
  ├─ albums, stacks and tags
  └─ favorites, archive state and ratings
  ↓
Immich
  └─ storage, indexing, metadata and ML
```

The implementation keeps endpoint-specific Immich behavior behind versioned adapters. Business services should consume typed **signals**, retain source/provenance and distinguish an empty signal from a failed request or an unavailable Immich capability.

## Core principles

| Principle | Meaning |
|---|---|
| **Immich-first intelligence** | Ask whether Immich exposes the needed signal through a supported interface before considering custom media analysis. |
| **Facts are not inferences** | A provider signal is authoritative data; Curator’s interpretation must remain visibly separate. |
| **Evidence is traceable** | A result should preserve source, version, availability and the signals that supported it. |
| **No unnecessary re-analysis** | No custom pHash, dHash, embeddings, CLIP, face recognition or OCR without a measured supported-API gap. |
| **Privacy and local control** | Curator is self-hosted and avoids copying sensitive original paths, filenames, raw GPS, face coordinates or OCR text into generic logs. |
| **Human approval for mutations** | Future organisation changes are suggestions first. No destructive automation is enabled by default. |

## Status: implemented, in progress and planned

### Implemented foundation

The repository currently contains a tested alpha foundation:

- protected FastAPI API and configuration validation;
- asynchronous Immich HTTP client and an isolated Immich v3 metadata-search contract;
- real-TCP integration fixtures using `httpx`, rather than a mocked Immich client;
- durable local storage abstractions;
- **Curator Exact Evidence Provider**: page-by-page exact-content discovery that streams original media, computes SHA-256, isolates per-asset failures, checkpoints progress, resumes safely and groups equal hashes through a hash index;
- a versioned, typed and read-only **Immich v3 Intelligence Adapter** for supported person, person-asset, Smart Search and context signals, with bounded response/timeout handling;
- a protected deterministic **conversational photo-query backend** that parses a small documented query grammar, uses server-side person-constrained Smart Search where applicable, and returns explainable asset IDs without media download;
- a typed, capability-gated **Curator Tool / Action foundation** with one bounded LLM conversational vertical slice: closed READ tool calls, evidence-preserving responses and optional durable `create_album` proposals;
- a disabled-by-default demo reasoning path using mock observations only.

The exact SHA-256 feature is retained as one evidence source, not as the product identity:

```text
source: curator
signal: exact_content_match
algorithm: sha256
```

It remains separate from an Immich-provided visual duplicate signal:

```text
source: immich
signal: duplicate_group
```

### Implemented query scope and limits

`POST /api/query` currently supports only explicit deterministic English-like patterns: `find <person>`, `find <person> in front of <scene>` (also `near` or `with`), and `search <scene>`. For a query containing both a uniquely resolved person and a semantic constraint, Curator calls Immich `GET /search/person` once and then uses bounded `POST /search/smart` with both `query` and `personIds`; it does not retrieve person metadata candidates or locally intersect independently ranked top-*N* sets. Person-only and semantic-only patterns retain their dedicated bounded signal paths. The response preserves `available`, `unavailable` and `failed` signal states, limit/truncation metadata, strategy/source provenance and a deterministic explanation without claiming unlimited recall.

It does not claim general natural-language understanding. If a requested signal is unavailable, Curator returns an explicit partial or unavailable result; it does not download originals/thumbnails or invoke local media analysis.

### Planned

The following are deliberately not implemented yet:

- conversational web UI or persistent chat memory;
- richer context aggregation and ranking beyond bounded typed tools;
- event/moment inference beyond an explicitly marked LLM inference with evidence references;
- autonomous organisation, autonomous mutation confirmation or any generic action executor;
- mutation adapters or executable workflows beyond one explicitly confirmed `create_album` action; rename, add/remove assets, delete, tag, metadata and automatic organisation remain unavailable;
- custom perceptual hashing, custom embeddings, custom CLIP, custom face recognition and custom OCR.

The local VLM, OCR, quality, smart-album and deletion plugins remain alpha scaffolding. They are not production capabilities and do not define the project roadmap.

## Conversational product vertical slices

The deterministic backend **conversational photo search** vertical slice remains available with a small grammar and a protected API:

```text
User: “Find Andrii in front of a red Subaru.”
  ↓
Resolve the person through supported Immich people search
  ↓
Run bounded Immich Smart Search with both semantic query and person constraint
  ↓
Return server-ranked bounded results with strategy evidence and explanation
```

The first bounded LLM conversational vertical slice is also implemented at `POST /api/conversations`. A vendor/model-agnostic `LLMProvider` may autonomously choose multiple allowed read tools within fixed Curator budgets, receives only privacy-minimised typed summaries, and returns structured facts/inferences/recommendation with evidence references. It can prepare a typed album proposal, but only the existing separate action-confirmation API can execute the PR #8 create-album workflow. It has no direct Immich, HTTP, database, media or mutation-execution access. See [CONVERSATIONS.md](CONVERSATIONS.md).

## Safety boundary

All Immich intelligence calls are read-only except one separately reviewed workflow: a persisted, explicitly confirmed `create_album` action may call the versioned Immich v3 mutation adapter. The LLM layer cannot access that adapter, call confirmation or form arbitrary HTTP/database operations. Curator never modifies the Immich database directly and never automatically deletes media. Conversation, query and action endpoints require `X-API-Key`; conversation input does not accept a tool, provider, URL, method, headers, raw request body or confirmation flag. One action ID has at most one Curator-side claimed attempt; because Immich does not document `POST /albums` idempotency, Curator never retries an ambiguous create after timeout/crash. See [CONVERSATIONS.md](CONVERSATIONS.md) and [CURATOR_TOOLS.md](CURATOR_TOOLS.md).

The `/health` endpoint is unauthenticated for container checks. Query, analysis, facts, recommendation, explanation, statistics and exact-discovery endpoints require `X-API-Key`; set `IMMICH_AI_CURATOR_API_KEY` before starting the service.

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m immich_ai_curator analyze asset-1
```

Or use Docker Compose:

```bash
docker compose up --build
```

Configure `IMMICH_API_KEY` and `IMMICH_API_BASE_URL` before making authenticated Immich requests. The current CLI/API analysis path is alpha infrastructure, not the planned conversational interface.

## Current API surface

| Endpoint | Current purpose |
|---|---|
| `GET /health` | Unauthenticated container health check. |
| `POST /api/query` | Deterministic first-slice query API for supported `find <person>`, `find <person> in front of <scene>`, and `search <scene>` patterns. It returns bounded, explainable Immich-backed asset IDs. |
| `POST /api/conversations` | Bounded LLM conversational research through closed typed READ tools. Returns structured answer, fact/inference/recommendation separation, provenance trace and optional `awaiting_confirmation` album action; never executes a mutation. |
| `POST /api/analyze` and `POST /api/analysis/{asset_id}` | Alpha analysis surface. |
| `GET /api/facts/{asset_id}` | Returns facts from the disabled-by-default demo reasoning path when enabled. |
| `GET /api/recommendations/{asset_id}` and `GET /api/explanation/{asset_id}` | Alpha/demo response surfaces; production recommendation defaults to `noop`. |
| `GET /api/statistics` | Current service statistics. |
| `POST /api/duplicates/discover` | Curator Exact Evidence Provider: bounded/resumable SHA-256 exact-content discovery. |

## Project structure

| Path | Responsibility |
|---|---|
| `src/immich_ai_curator/adapters` | Versioned external boundaries, including Immich and storage adapters. |
| `src/immich_ai_curator/services` | Signal/evidence orchestration, exact evidence and application services. |
| `src/immich_ai_curator/api` | Protected service API surface. |
| `src/immich_ai_curator/plugins` | Legacy alpha plugin scaffolding; not the long-term product centre. |
| `tests` | Unit, regression and real-HTTP integration coverage. |
| `ARCHITECTURE_PIVOT_AUDIT.md` | Keep/reposition/deprecate audit for the Immich-first product direction. |

## Tests

Run non-integration tests:

```bash
python -m pytest -m "not integration"
```

Run HTTP integration tests:

```bash
python -m pytest -m integration
```

Run the full suite:

```bash
python -m pytest
```

The existing integration suite uses a lightweight TCP Immich-compatible server and real asynchronous HTTP transport. Exact-content discovery validates the confirmed `POST /api/search/metadata` pagination contract and streaming original-media SHA-256 path. Intelligence-adapter tests use read-only fixture endpoints and assert that no original-media or thumbnail request is made by that adapter.

## Roadmap

The roadmap is organised around product vertical slices rather than increasingly complex duplicate detection. See [ROADMAP.md](ROADMAP.md) for Foundation, conversational photo search, moments, summaries and reviewed organisation.

## Contributing

Contributions should preserve the Immich-first boundary: before adding a new detector or model, document whether Immich already provides the signal through a supported contract. Keep changes focused, evidence-bearing, privacy-conscious and non-destructive by default.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
