# Immich AI Curator Architecture

## Product boundary

Immich AI Curator is a planned **conversational intelligence layer over an Immich media library**. It does not replace Immich. Immich is the primary authoritative source for media storage, indexing, metadata and intelligence signals **that it exposes through supported interfaces**. Curator will interpret a user request, select available supported provider capabilities, aggregate bounded context, produce an explainable result and eventually present reviewed organisation suggestions.

```text
User
  ↓ natural-language request
Curator
  ├─ bounded LLM intent/query plan (implemented vertical slice)
  ├─ typed Curator Tool / Action layer
  ├─ supported-signal provider calls
  ├─ bounded evidence-grounded inference (implemented vertical slice)
  └─ explanation and reviewed recommendations
  ↓
Immich signals
  ├─ people / faces / Smart Search / duplicate groups
  ├─ OCR / EXIF / time / location / metadata
  ├─ albums / stacks / tags
  └─ favorites / archive state / ratings
  ↓
Immich
  └─ storage + indexing + ML
```

## Architectural rule

Every future capability must first answer:

> **Does Immich expose the required signal through a supported contract, and is it available for this request?**

If yes, Curator consumes the authoritative signal. If the required signal is unavailable or not exposed, Curator returns an explicit unavailable or partial-result state; it does not silently fall back to media analysis. A custom provider is considered only after a documented API gap, a bounded real workload and an explicit privacy/performance design review.

## Current implementation boundary

The repository already has production-oriented foundation infrastructure: protected API access, asynchronous Immich HTTP integration, an isolated v3 metadata-search contract, exact SHA-256 evidence discovery, durable checkpoints/resume, local persistence and real-HTTP integration fixtures.

The existing exact discovery path is intentionally separate from the future conversational flow:

```text
Curator Exact Evidence Provider
  source: curator
  signal: exact_content_match
  algorithm: sha256

Immich Duplicate Signal
  source: immich
  signal: duplicate_group
```

Neither source overwrites the other. Exact-content evidence is a useful independently verifiable capability, but it is not the central product purpose.

The in-progress Immich v3 Intelligence Adapter establishes a second, media-free provider boundary. It is restricted to typed read-only retrieval of existing Immich intelligence and uses explicit timeout and response-size limits. It never calls original-media or thumbnail endpoints and does not perform ML.

## Core concepts

| Concept | Definition | Example |
|---|---|---|
| **Signal / Fact** | Authoritative provider value. | Immich person ID, `duplicateId`, timestamp, album ID, favorite state. |
| **Evidence** | Structured, provenance-preserving support for an answer or future inference. | Curator SHA-256 exact match; Immich duplicate group. |
| **Context** | A bounded combination of related signals for a user request. | Same person, time window, stack and album membership. |
| **Query** | A user request or a supported provider operation. | “photos from Kyiv in 2023”; Smart Search text query. |
| **Query Plan** | A future bounded sequence of provider operations chosen for a query. | Resolve person → Smart Search → metadata filter → aggregate. |
| **Inference** | Curator’s interpretation derived from evidence and context. | “Likely Kyiv trip, 2023.” |
| **Recommendation** | A proposed action presented to the user. | “Review these 12 assets.” |

The type boundary is strict. A signal is not an inference; an inference is not a recommendation. Every inference should show its inputs and uncertainty. Every future mutation must require explicit human approval.

## Provider architecture

```text
Curator service
  ↓
Provider interface
  ↓
Versioned Immich v3 adapter
  ↓
Supported Immich API
```

Providers observe and normalize; they do not generate recommendations or mutate Immich state. A typed signal result contains:

```text
status: available | unavailable | failed
source: immich
source_version: 3.x
fetched_at: timestamp
data: normalized minimal fields
signal_present: true | false | unknown
error_reason: optional typed reason
```

This distinction is essential:

| State | Meaning | Example |
|---|---|---|
| `available`, `signal_present=true` | Request succeeded and a signal exists. | A duplicate group contains assets. |
| `available`, `signal_present=false` | Request succeeded but signal is empty. | No duplicate groups returned. |
| `unavailable` | Immich cannot provide this capability or resource in the requested context. | `embedding_unavailable`; missing asset. |
| `failed` | Transport, authorization, rate limit, server or schema condition prevented trustworthy use. | Timeout, 429, malformed response, oversized response. |

## Typed Curator Tool / Action boundary

The repository includes a typed Tool / Action boundary and the first **bounded LLM conversational** vertical slice. It has no UI, public generic tool endpoint or unrestricted agent. A vendor-neutral `LLMProvider` may request only currently exposed READ tools through a closed Curator dispatcher; it cannot provide a URL, HTTP method, raw request body, database query, credential, provider class or mutation tool.

The runner, rather than the model, validates every call and controls four reasoning rounds, eight tool calls, repeated-call prevention, result/evidence caps and whole-request deadline. Output remains typed and provenance-bearing. SUGGEST creates a non-authoritative proposal with structured evidence, explanation and uncertainty. ACTION persists a proposal and requires explicit human confirmation. MUTATION is executed only by a versioned adapter after the durable confirmation boundary; the LLM cannot construct, confirm or execute any Immich mutation. See [CONVERSATIONS.md](CONVERSATIONS.md).

The first and only implemented mutation workflow is durable `create_album`. A protected typed API persists a `proposed → awaiting_confirmation → confirmed → executing → succeeded|failed` action record; `awaiting_confirmation → rejected` is also allowed. Only a storage-backed conditional `confirmed → executing` claim may reach `ImmichV3MutationAdapter.create_album()`. The adapter accepts only the verified create-album fields and declares `album.create` only because it implements that method. Every other mutation remains unavailable.

This provides Curator-side at-most-one locally claimed attempt per action ID, including concurrent confirmation calls against the same SQLite action store. Immich does not document an idempotency mechanism for `POST /albums`, so the system does not claim exactly-once upstream creation in the crash window after request send but before durable result persistence. It leaves that action `executing` and never automatically retries it. See [CURATOR_TOOLS.md](CURATOR_TOOLS.md) for lifecycle, confirmation, failure and capability policy.

## Data minimisation and safety

Curator normalizes only the fields required for an explanation. It does not put original paths, filenames, raw GPS, face coordinates or OCR text into generic logs. It uses scoped API credentials and preserves no partially parsed oversize response as an authoritative success.

All provider calls in the current Immich intelligence boundary are read-only. `POST /search/*` is allowed only for read-only search. The separate mutation boundary permits only `POST /albums` for a previously persisted, explicitly confirmed `create_album` action. Delete, resolve, dismiss, trash, stack, add/remove asset, rename, favorite, archive, tag, metadata and ML-job mutations remain outside the current boundary.

## Existing alpha paths

The repository contains a plugin-oriented `analyze_asset` path and a disabled demo reasoning pipeline. These are retained for compatibility and tests, but are **not** the blueprint for the conversational product. Local VLM, OCR, quality, smart-album and deletion plugins are scaffolding. They should not be promoted as implemented product features, and any future use must first assess whether Immich already provides an equivalent signal.

## Planned vertical slices

1. **Conversational photo search:** user request → bounded plan → Immich people/Smart Search signals → deterministic aggregation → explanation.
2. **Moments:** time, location, people, albums, favorites, stacks and duplicate groups → event/moment candidates, explicitly marked as inferences.
3. **Summaries:** structured context/evidence → optional LLM summary, only after the evidence boundary is implemented.
4. **Curated organisation:** suggestions for tags, titles, descriptions or grouping → user review → explicit approved mutation workflow.

The project now has one bounded conversational query planner/answer path over typed Immich tools and one narrow confirmed create-album action. It does not implement a web UI, persistent conversation memory, moment engine, raw-media summary engine, autonomous organisation, background action runner, generic mutation adapter or any other mutation workflow.
