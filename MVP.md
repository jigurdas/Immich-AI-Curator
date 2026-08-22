# MVP Definition

## MVP product question

The first real Curator vertical slice must prove that a user can ask a constrained question about an Immich media library and receive an **explainable result grounded in supported Immich signals**.

It is not a goal to prove that Curator can re-analyze arbitrary images.

## MVP MUST CONTAIN

- an Immich-first, versioned read-only signal adapter;
- typed signal availability and provenance;
- a bounded query-plan contract for one constrained user request;
- supported Immich people and Smart Search signal calls;
- deterministic candidate aggregation with minimal metadata context;
- an explanation that separates source signals from Curator inference;
- a protected API surface and real-HTTP integration coverage;
- local-first configuration and privacy-minimised persistence.

## MVP MUST NOT CONTAIN

- custom pHash/dHash;
- custom embeddings, CLIP, face recognition or OCR;
- full-library background media analysis;
- a generic autonomous planning engine;
- a web UI;
- mutation, deletion or automatic organisation;
- direct Immich database reads;
- distributed workers or multi-backend expansion;
- opaque recommendations without evidence.

## MVP flow

```text
Constrained user request
  ↓
Intent / supported constraints
  ↓
Bounded Immich provider queries
  ↓
Signals and minimal context
  ↓
Candidate aggregation
  ↓
Explainable answer
```

A future example is “Find Andrii in front of a red Subaru.” The system may use an Immich person signal and a Smart Search signal, but must clearly state which queries succeeded, which capabilities were unavailable and why a candidate was selected.

## Existing infrastructure retained

The exact SHA-256 pipeline, checkpoints, resume behavior, fault isolation, persistence and integration tests are retained as foundation infrastructure. SHA-256 is **Curator Exact Evidence Provider**, not an alternative product mission.
