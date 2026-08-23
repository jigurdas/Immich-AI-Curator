# Typed Curator Tool / Action Layer

## Purpose

The typed Curator Tool / Action layer is the **only planned execution boundary** between a future reasoning component and Immich. It is intentionally useful before any LLM exists. It exposes a small closed registry of typed operations, delegates through existing Curator services and versioned adapters, preserves provenance, and prevents a reasoning caller from constructing arbitrary HTTP/database operations.

```text
Future reasoning / LLM (not implemented)
        ↓ typed operation request only
CuratorToolService
        ↓ closed tool registry + validation + capability check
PhotoQueryService / IntelligenceProvider
        ↓
Versioned Immich adapter
        ↓
Supported Immich API
```

No LLM, chat interface, autonomous loop or generic remote-command interface is implemented by this layer.

## Categories

| Category | Meaning | Current execution policy |
|---|---|---|
| **READ** | Bounded, typed retrieval of a supported signal. | May be called by a future conversational layer through the closed registry. |
| **SUGGEST** | A non-authoritative proposal with evidence and uncertainty. | Does not mutate Immich or promote an inference to a fact. |
| **MUTATE** | A potential user-authorized action that would change Immich. | Not exposed as an executable tool. It is represented only as a typed proposal and is disabled. |

Every registered tool has a stable name, category, typed input/output classes, required declared capabilities, confirmation requirement, source and version. Tool definitions never accept a URL, HTTP method, headers, arbitrary JSON payload, database query or provider object from the caller.

## Current READ registry

The registry is derived from `IntelligenceProvider.get_capabilities()`. The Immich v3 adapter declares only the read operations it actually implements. If a capability is absent, the corresponding tool is not registered; direct invocation returns a typed `unsupported_capability` result and does not call the provider.

| Tool name | Delegation | Boundary |
|---|---|---|
| `conversational_search` | Existing `PhotoQueryService`. | Reuses the bounded PR #6 person-constrained Smart Search path; no duplicate HTTP logic. |
| `search_person` | `IntelligenceProvider.search_people()`. | Typed people signal only. |
| `search_smart_for_person` | `IntelligenceProvider.search_text_for_person()`. | One bounded Immich Smart Search with `query + personIds`. |
| `list_albums` | `IntelligenceProvider.list_albums()`. | Minimal album context only. |
| `list_people` | `IntelligenceProvider.list_people()`. | Bounded typed people page. |
| `get_asset_context` | `IntelligenceProvider.get_asset_context()`. | Minimal context; no media endpoint. |
| `suggest_album` | Curator-only typed constructor. | Validates caller-supplied evidence; does not infer an event or call Immich. |

The registry does not expose original downloads, thumbnails, generic metadata retrieval, database operations, arbitrary API paths, tags, album mutations or any undocumented endpoint.

## Evidence, inference, recommendation and action

The layer preserves the existing terminology and type boundary.

```text
Signal / Fact      authoritative provider information
Evidence           structured support with source and version
Context            bounded aggregation of relevant signals
Inference          future Curator/LLM interpretation (not implemented)
Recommendation     non-authoritative suggestion
Action             explicit proposed mutation with confirmation requirement
```

A suggestion requires structured evidence, an explanation and an uncertainty statement. It is not a fact and does not cause a mutation. A `ToolResult` preserves status, typed data, evidence, provenance and typed error reason.

## Mutation safety and the first durable action

Official Immich documentation confirms stable album operations such as create album, add assets to album and update album information.[1] [2] [3] The repository implements exactly **one** mutation workflow: `create_album`. Add-assets, rename, remove, delete, tag, metadata and any other mutation remain unavailable.

A typed `POST /api/actions/albums` request creates a durable `awaiting_confirmation` action record. It persists structured create-album parameters, bounded evidence, explanation, timestamps, affected asset count, provider/version and typed result/failure fields through the existing storage abstraction. The public lifecycle is `proposed → awaiting_confirmation → confirmed → executing → succeeded|failed`, with `awaiting_confirmation → rejected`; `expired` is reserved but no automatic expiry process is implemented. Only a persisted `confirmed` record may claim the `executing` state and reach the versioned `ImmichV3MutationAdapter`.

`POST /api/actions/{action_id}/confirm` never accepts an arbitrary body or a client-side `confirmed=true` shortcut. The service performs parameter validation and capability verification, then makes a conditional durable `confirmed → executing` transition before calling Immich. It never exposes URL, method, headers, credentials or raw request bodies to a caller. Unconfirmed/rejected/failed/succeeded actions never enter the adapter.

The mutation adapter implements only documented `POST /albums` with `albumName`, initial `assetIds`, and optional `description`. It declares `album.create` only because this method exists. When capability is unavailable, the action becomes a typed `failed` action with `unsupported_capability` and no network call.

> Curator guarantees at-most-one locally claimed mutation attempt per action ID through a storage-backed conditional state transition. Immich does not document an idempotency key for `POST /albums`; therefore Curator does not claim exactly-once upstream creation across a process crash after request send but before result persistence. Such an action remains `executing` and is never retried automatically.

## Security boundary

All external access remains behind a versioned adapter. The tool layer has no HTTP client, no dynamic route construction, no raw credential handling and no database connector. The narrow action API has only proposal, inspect, confirm and reject routes, all protected by the existing `X-API-Key` dependency. It adds no public `/api/tools` endpoint; a future API/UI integration must keep the closed registry and confirmation policy rather than exposing a generic invocation endpoint.

## Known limits

Capabilities are declared by the adapter version, not dynamically inferred from private server internals. Runtime permission/capability failures remain typed results. The layer does not implement an LLM planner, event detection, automatic grouping, automatic organization, background jobs, persistent user identity/approval audit, automatic expiry, add-assets/rename/delete/tag/metadata mutations, cloud AI or custom media analysis.

## References

[1]: https://api.immich.app/endpoints/albums/createAlbum "Immich API — Create an album"
[2]: https://api.immich.app/endpoints/albums/addAssetsToAlbum "Immich API — Add assets to an album"
[3]: https://api.immich.app/endpoints/albums/updateAlbumInfo "Immich API — Update an album"
