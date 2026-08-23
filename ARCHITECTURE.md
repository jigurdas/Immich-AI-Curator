# Immich AI Curator Architecture

## Product boundary

Immich AI Curator is a planned **conversational intelligence layer over an Immich media library**. It does not replace Immich. Immich is the primary authoritative source for media storage, indexing, metadata and intelligence signals **that it exposes through supported interfaces**. Curator will interpret a user request, select available supported provider capabilities, aggregate bounded context, produce an explainable result and eventually present reviewed organisation suggestions.

```text
User
  ↓ natural-language request
Curator
  ├─ intent understanding and query plan        (planned)
  ├─ typed Curator Tool / Action layer
  ├─ supported-signal provider calls
  ├─ context aggregation and bounded inference  (planned)
  └─ explanation and reviewed recommendations   (planned)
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

The repository includes a small typed Tool / Action foundation for a **future** reasoning layer. It does not include an LLM, a UI, a public generic tool endpoint or an autonomous agent. The closed tool registry is capability-gated by the versioned adapter and delegates only through `PhotoQueryService` or `IntelligenceProvider`; a reasoning caller cannot provide a URL, HTTP method, raw request body, database query or credential.

Read tools may eventually be requested automatically by a conversational layer, but all output remains typed and provenance-bearing. Suggestion construction is non-mutating and requires structured evidence, an explanation and uncertainty. Mutation actions are represented only as typed proposals with an action ID, parameters, affected-count summary, evidence, explanation and `confirmation_required=true`.

The current mutation executor is deliberately disabled. It rejects unconfirmed actions before any executor invocation, and a confirmed action still returns `not_implemented` without network access. Although supported upstream album mutation contracts may be audited for future work, the current Immich adapter exposes no mutation operation. See [CURATOR_TOOLS.md](CURATOR_TOOLS.md) for the exact registry and policy.

## Data minimisation and safety

Curator normalizes only the fields required for an explanation. It does not put original paths, filenames, raw GPS, face coordinates or OCR text into generic logs. It uses scoped API credentials and preserves no partially parsed oversize response as an authoritative success.

All provider calls in the current Immich intelligence boundary are read-only. `POST /search/*` is allowed only for read-only search. Delete, resolve, dismiss, trash, stack, album, favorite, archive, metadata and ML-job mutations are outside the current boundary.

## Existing alpha paths

The repository contains a plugin-oriented `analyze_asset` path and a disabled demo reasoning pipeline. These are retained for compatibility and tests, but are **not** the blueprint for the conversational product. Local VLM, OCR, quality, smart-album and deletion plugins are scaffolding. They should not be promoted as implemented product features, and any future use must first assess whether Immich already provides an equivalent signal.

## Planned vertical slices

1. **Conversational photo search:** user request → bounded plan → Immich people/Smart Search signals → deterministic aggregation → explanation.
2. **Moments:** time, location, people, albums, favorites, stacks and duplicate groups → event/moment candidates, explicitly marked as inferences.
3. **Summaries:** structured context/evidence → optional LLM summary, only after the evidence boundary is implemented.
4. **Curated organisation:** suggestions for tags, titles, descriptions or grouping → user review → explicit approved mutation workflow.

The project now has the typed safety foundation for future tool use, but does not implement a query planner, LLM, web UI, moment inference, summary engine, mutation adapter or mutation workflow.
