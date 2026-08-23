# Roadmap

## Product direction

Immich AI Curator is becoming a conversational intelligence layer over Immich. The roadmap therefore progresses through user-visible vertical slices:

```text
user intent
  ↓
supported Immich signals
  ↓
context and evidence
  ↓
explicit inference
  ↓
explainable answer or reviewed suggestion
```

The roadmap does **not** progress through increasingly complex custom duplicate/perceptual detectors. Immich remains the first source for perception, indexing, metadata and ML signals.

## Foundation — implemented

| Capability | Status | Role in the new direction |
|---|---|---|
| Immich connectivity and API-key validation | Implemented | Secure provider foundation. |
| Asynchronous HTTP client and isolated Immich v3 metadata-search contract | Implemented | Versioned external boundary. |
| Protected FastAPI surface, Docker and health checks | Implemented | Service foundation. |
| Real-TCP HTTP integration tests | Implemented | Regression protection for real transport/API flow. |
| SQLite storage abstraction | Implemented | Future evidence/context persistence foundation. |
| Checkpointing, resume and per-asset failure isolation | Implemented | Bounded processing pattern; retained as infrastructure. |
| Curator Exact Evidence Provider (streaming SHA-256) | Implemented | Independent exact-content evidence, not the product centre. |

## Current work — read-only Immich intelligence adapter

The current bounded work is a versioned, typed, read-only adapter for existing Immich signals. It normalizes duplicate groups, minimal asset context, people/faces context, albums, stacks and Smart Search capability. It must retain provenance and typed availability, apply strict timeout/response caps, and never perform media download, model inference or mutation.

This is foundation work, not a completed conversational experience.

## Conversational photo search vertical slice — implemented

**Goal:** answer one constrained natural-language media question through existing Immich signals and an explainable result.

```text
User: “Find Andrii in front of a red Subaru.”
  ↓
Intent and constraint extraction
  ↓
People lookup + Smart Search query
  ↓
Bounded candidate aggregation
  ↓
Result explanation: which Immich signals selected each candidate
```

The deterministic query-plan/evidence contract is retained. A bounded, vendor-neutral LLM planner now performs a fixed number of closed READ tool calls and returns structured evidence references; it cannot access Immich directly or execute/confirm a mutation. UI, persistent memory and a broad autonomous planner remain out of scope. See [CONVERSATIONS.md](CONVERSATIONS.md).

## Next — moments and event context

**Goal:** identify reviewable event candidates from existing structured signals.

```text
time
+ location
+ people
+ albums
+ stacks
+ favorites
+ duplicate groups
  ↓
possible moment / event context
```

A label such as “Kyiv Trip 2023” must be presented as a Curator **inference**, not as an Immich fact. The user should be able to see the underlying time/location/person/album evidence.

## Then — richer evidence-grounded summaries

**Goal:** answer questions such as “What was interesting about this trip?” by passing a minimal structured context/evidence bundle to an optional LLM.

This work begins only after the query-plan, evidence and privacy boundary exists. The LLM must not silently become a source of facts, and it must not receive unnecessary raw media or private metadata.

## Then — curated organisation with approval

**Goal:** offer suggestions for tags, event titles, descriptions and organisation.

```text
Suggestion
  ↓
User review
  ↓
Explicit approval
  ↓
Narrow mutation workflow
```

No destructive automation, auto-delete, duplicate resolution, archive/favorite changes or uncontrolled metadata edits are planned by default.

## Deferred unless a supported-API gap is demonstrated

The following are not roadmap defaults:

- pHash or dHash;
- custom embeddings or CLIP inference;
- custom face recognition;
- custom OCR;
- full-library background media analysis;
- direct Immich database reads;
- a plugin marketplace;
- distributed workers.

Each may be reconsidered only when Immich lacks a needed supported capability and a bounded real-world gap has been documented.
