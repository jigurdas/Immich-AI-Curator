# Architecture Pivot Audit — Immich AI Curator

**Scope:** architecture and documentation audit after the product pivot to a **conversational intelligence layer over an Immich media library**. This audit preserves working infrastructure and separates current implementation facts from product-direction changes.

## Decision frame

> **Immich is the primary authoritative source for media, metadata, indexing and intelligence signals that it exposes through supported interfaces. Curator is the layer that will understand a user request, select available supported signals, aggregate bounded context, make clearly marked inferences and explain a result.**

The architectural test for every future capability is:

> **Does Immich expose the required signal through a supported contract, and is it available for this request?**

An unavailable or unexposed signal must produce an explicit unavailable or partial-result state; it cannot silently trigger custom media analysis. Only a documented supported-API gap can justify considering a custom analysis provider. This audit does not implement an LLM, query planner, web UI, pHash/dHash, custom embedding generation, custom face recognition or custom OCR.

## Component classification

| Area | Classification | Reason and required action |
|---|---|---|
| Immich v3 HTTP client and contract adapter | **KEEP** | The confirmed v3 metadata-search, single-asset and original-media boundaries are valuable integration infrastructure. Keep endpoint-specific code isolated from business services. |
| Async HTTP, API-key boundary, real-TCP integration fixtures | **KEEP** | These are prerequisite safety infrastructure for every future Curator vertical slice. |
| SHA-256 exact duplicate discovery | **REPOSITION** | Retain it as **Curator Exact Evidence Provider**: `source=curator`, `signal=exact_content_match`, `algorithm=sha256`. It is an independently verified exact-content capability, not the product’s central purpose. |
| Hash index, durable checkpoints, resume and individual-failure isolation | **KEEP** | These are reusable bounded-processing and evidence-provenance patterns. They are not duplicate-detector branding. |
| Exact duplicate evidence namespace | **KEEP** | It remains separate from any Immich-provided duplicate-group signal and must never be overwritten by it. |
| Immich server duplicate groups | **REPOSITION** | Treat as **Immich Duplicate Signal**: `source=immich`, `signal=duplicate_group`. Curator consumes and explains the authoritative server signal; it does not invent similarity score, distance or confidence. |
| New v3 intelligence adapter work on this branch | **KEEP / IN PROGRESS** | Its typed read-only signal results, response byte caps, timeout handling and `embedding_unavailable` state directly support the new direction. It does not fetch originals/thumbnails or perform ML. |
| `AnalysisService.analyze_asset` thumbnail/plugin path | **DEPRECATE (product positioning)** | It is a legacy alpha demonstration path, not a product architecture template. Preserve behavior for compatibility while documentation marks it as development/scaffolding and does not present it as the core Curator flow. |
| VLM, local OCR, quality, smart-album and delete-recommendation plugins | **DEPRECATE (product positioning)** | Keep source files and tests. They are scaffolding, not implemented production capabilities, and should not lead project messaging or roadmap. Any future use must first evaluate the equivalent Immich signal. |
| Mock reasoning / demo vertical slice | **DEPRECATE (product positioning)** | Keep disabled by default as an explicit demo only. It must never be represented as current conversational reasoning. |
| FastAPI endpoints and protected API boundary | **KEEP** | The API and authentication guard are foundation infrastructure. Existing analysis and exact-discovery endpoints retain their current behavior. |
| SQLite/storage abstractions and semantic-memory sketches | **KEEP** | These are potential context/evidence storage foundations, but their current product claims must be clearly marked as planned rather than implemented. |
| `SCHEMA.md` initial path/name/plugin/probability sketch | **REMOVE ONLY IF REDUNDANT** | It is neither the live SQLAlchemy schema nor a safe target design. Replace its authority with a documented *deprecated sketch* and define any future schema around signal, evidence, inference and recommendation provenance. Do not delete live persistence. |
| Direct Immich PostgreSQL access | **REMOVE ONLY IF REDUNDANT** | Do not add it. It is not a supported production integration boundary and bypasses API authorization/schema compatibility. |
| pHash/dHash/custom CLIP/custom recognition/custom OCR | **REMOVE ONLY IF REDUNDANT** | None is in the accepted product plan. Do not implement until a specific supported-API gap has been measured and approved. |

## Architecture terminology

| Concept | Meaning | Rule |
|---|---|---|
| **Signal / Fact** | Authoritative value received from Immich or another provider, such as a person ID, duplicate group, date, album, OCR output or favorite state. | Preserve source, version, availability and fetch time. Never relabel it as Curator knowledge. |
| **Evidence** | Structured support that allows a future Curator answer to cite one or more signals. | Exact SHA-256 is evidence; an Immich duplicate group is a separate evidence source. |
| **Context** | A bounded aggregation of signals relevant to a request, such as time, people, albums and stack membership. | Context is not an inference. |
| **Inference** | A Curator interpretation such as “likely Kyiv trip, 2023.” | It must show its source signals and uncertainty; it must never masquerade as a fact. |
| **Recommendation** | A proposed user action, for example “review these 12 assets” or “consider this event title.” | It requires human review before mutation. |
| **Query / Query Plan** | A future decomposition of natural language into supported Immich queries and bounded local aggregation. | This is planned, not implemented. |

## Old assumptions removed

The project is not positioned as a generic image-analysis engine, a duplicate detector or a replacement for Immich. Successful media download is not a default measure of product progress. The product is not allowed to claim custom visual, face, OCR, quality or semantic analysis where it has only scaffolding or a server-provided Immich signal.

A result that Immich cannot provide is not a license to silently download media and run a fallback model. It is an explicit availability condition. The new intelligence adapter’s `embedding_unavailable` state is the reference behavior for this distinction.

## Documentation changes required by this audit

| Document | Required change |
|---|---|
| `README.md` | Reframe first impression around conversational Immich intelligence; separate implemented, in-progress and planned; identify exact SHA-256 as one evidence provider. |
| `VISION.md` | Make Immich-first signal use and conversational media-library experience explicit; remove multi-backend expansion as an immediate product claim. |
| `ARCHITECTURE.md` | Define User → Curator → supported Immich signals → Immich, and clearly distinguish Signal/Fact, Evidence, Context, Inference and Recommendation. |
| `ROADMAP.md` | Replace detector/plugin sequence with Foundation → conversational photo search → moments → summaries → reviewed organisation. |
| `MVP.md` | Reposition MVP around a first query-to-explainable-answer vertical slice, not a local vision provider. |
| `PLUGINS.md` | Mark local-analysis plugins as scaffolding/deferred and document signal/provider preference. |
| `SCHEMA.md` | Mark as a deprecated initial sketch; prohibit treating paths, filenames, generic payloads or probability fields as the target contract. |

## Explicit non-goals of this pivot

This documentation and terminology pivot does not change the behavior of existing endpoints, delete working infrastructure, create an LLM, build a UI, run a full Immich scan, make any Immich mutation, or automate destructive actions.

## Scope decision for the current adapter work

The small in-progress **Immich v3 Intelligence Adapter** remains in scope because it is a prerequisite to the new product direction, not a duplicate/perceptual engine. Its allowed scope is strictly limited to typed, read-only retrieval and normalization of existing Immich signals: duplicate groups, minimal asset context, people/faces context, albums, stacks and bounded Smart Search capability. It must preserve provenance, distinguish `available`, `unavailable` and `failed`, enforce strict timeout/response-size limits, and return `embedding_unavailable` rather than falling back to media analysis.

The adapter must not add a conversational API, LLM, query planner, UI, persistence sync, background job, original/thumbnail request, model invocation, recommendation mutation or bulk Smart Search fan-out. Those are vertical slices after the adapter foundation. Existing exact SHA-256 discovery remains unchanged and separately names its evidence namespace.
