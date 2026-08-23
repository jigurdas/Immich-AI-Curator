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

## Mutation safety

Official Immich documentation confirms stable future album operations such as create album, add assets to album and update album information.[1] [2] [3] The current Curator adapter intentionally implements **none** of them. Therefore the current registry does not expose mutation tools.

`MutationActionProposal` exists only to make a future approval workflow explicit. It contains an action ID, action type, typed parameters, affected-count summary, evidence, explanation, `confirmation_required=true` and status. The service rejects an unconfirmed proposal before an executor is invoked. Even a confirmed proposal reaches only `DisabledMutationExecutor`, which returns `not_implemented` without network access.

> Confirmation is necessary but not currently sufficient for mutation. A separately reviewed, versioned and officially-contract-audited mutation adapter is required before execution can exist.

## Security boundary

All external access remains behind the versioned adapter. The tool layer has no HTTP client, no dynamic route construction, no raw credential handling and no database connector. It adds no public `/api/tools` endpoint; existing protected API authentication remains unchanged. A future API/UI integration must keep the closed registry and confirmation policy rather than exposing a generic invocation endpoint.

## Known limits

Capabilities are declared by the adapter version, not dynamically inferred from private server internals. Runtime permission/capability failures remain typed provider results. The layer does not implement an LLM planner, event detection, automatic grouping, automatic album creation, persistent action approvals, album mutation execution, cloud AI or custom media analysis.

## References

[1]: https://api.immich.app/endpoints/albums/createAlbum "Immich API — Create an album"
[2]: https://api.immich.app/endpoints/albums/addAssetsToAlbum "Immich API — Add assets to an album"
[3]: https://api.immich.app/endpoints/albums/updateAlbumInfo "Immich API — Update an album"
