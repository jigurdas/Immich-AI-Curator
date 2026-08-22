# Initial Schema Sketch — Deprecated as a Target Contract

> This file describes an early conceptual sketch. It is **not** the authoritative live SQLAlchemy schema and must not be used as the design contract for new Curator features.

The earlier sketch was asset/path/plugin/recommendation oriented. That model is insufficient for an Immich-first conversational intelligence layer because it can blur authoritative provider data, Curator inference and user-approved action. It also risks unnecessary retention of sensitive paths and original filenames.

## Target persistence vocabulary

Future storage design should distinguish these entities:

| Entity | Purpose | Minimum provenance requirement |
|---|---|---|
| **Signal** | A normalized authoritative provider value. | Source, source version, fetch time, availability, minimal data. |
| **Evidence** | Structured support for a claim or result. | Source signal reference and immutable payload/hash where appropriate. |
| **Context** | A bounded aggregation of signals for one query or review. | Query/request scope and input evidence references. |
| **Inference** | Curator interpretation derived from evidence. | Explanation, uncertainty and evidence references. |
| **Recommendation** | Proposed user action. | Rationale, target scope and explicit approval state. |
| **User decision** | Approval, rejection or dismissal of a recommendation. | User action time and affected recommendation. |

## Data-minimisation rules

New generic records should not persist original paths, original filenames, raw GPS coordinates, face bounding-box coordinates or OCR text unless a narrow approved feature demonstrably requires them. Provider payloads must not be stored as opaque catch-all blobs when a minimal typed signal is sufficient.

A numerical `probability` is not a generic substitute for provenance or uncertainty. Any future confidence/score must identify its source, semantics and calibration. An Immich duplicate group, for example, is a server signal; Curator must not invent a similarity probability if the server did not provide one.

## Existing live persistence

Existing storage used by the application, including exact SHA-256 evidence and discovery checkpoints, remains valid infrastructure. The exact-evidence namespace should be preserved as:

```text
source: curator
signal: exact_content_match
algorithm: sha256
```

It remains distinct from an Immich-provided duplicate-group signal.

## Migration policy

Do not rewrite working storage solely to match this document. Any future schema migration requires a dedicated design, backward compatibility plan, privacy review and tests. This document establishes terminology and constraints, not a migration request.
