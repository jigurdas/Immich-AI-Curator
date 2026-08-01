# Architectural Constraints

This document defines what the system is not allowed to become.
It is the architectural constitution of the project.

## Core principles

### Constraint 1 — Core knows nothing about AI
The core domain must not depend on any specific AI model, provider, or inference stack.
AI may be removed, replaced, or swapped without breaking the core.

### Constraint 2 — Core knows nothing about Immich
Immich is a backend adapter, not part of the core domain.
The core must remain backend-agnostic.

### Constraint 3 — Core knows nothing about photos
The core operates on entities, not on media files as a special concept.
Photos, videos, documents, people, and locations are all entities in the domain model.

### Constraint 4 — Reasoning never calls providers directly
Reasoning works only from memory, facts, context, and derived state.
It must not call providers or models directly.

### Constraint 5 — Providers never modify memory directly
Providers emit observations and evidence.
They do not write facts, knowledge, or recommendations directly into memory.

### Constraint 6 — Facts are immutable
Facts are historical records of validated observations.
They must never be edited in place.
If a fact is wrong, a new version or replacement must be introduced.

### Constraint 7 — Knowledge is reproducible
Knowledge must be derivable from facts, evidence, context, rules, and graph state.
It must not be stored as a black-box output that cannot be reproduced.

### Constraint 8 — Recommendations are disposable
Recommendations are temporary suggestions.
They are not authoritative truth and must not be treated as immutable facts.

### Constraint 9 — Every recommendation must be explainable
Every recommendation must expose the evidence, facts, rules, context, and confidence behind it.

### Constraint 10 — Every inference has provenance
Every derived output must retain source information, provider identity, timestamps, and confidence.

## Domain invariants

### Invariant 1 — Fact cannot exist without evidence
A fact must always be backed by one or more evidence items.

### Invariant 2 — Knowledge cannot exist without facts
Knowledge must be derived from validated facts and context.

### Invariant 3 — Recommendation cannot exist without knowledge
A recommendation must emerge from reasoning over knowledge, context, rules, and memory.

### Invariant 4 — Learning cannot modify facts
User feedback may improve reasoning weights or preferences, but it must not alter the underlying facts.

### Invariant 5 — Working memory never persists as authoritative state
Working memory is a temporary reasoning context.
It is not a permanent source of truth.

### Invariant 6 — Semantic memory never contains hypotheses as authoritative truth
Semantic memory stores durable facts, concepts, and relationships.
Hypotheses may be stored transiently, but not as permanent truth.

### Invariant 7 — Hypotheses may expire
Hypotheses are temporary interpretations and must eventually be revalidated or removed.

### Invariant 8 — Evidence never disappears
Evidence must be preserved as provenance for facts and recommendations.

### Invariant 9 — Providers never communicate directly
Providers must interact through the platform boundary, not by calling each other.

### Invariant 10 — Only events cross subsystem boundaries
Subsystems should exchange information through events, commands, or explicit contracts, not by hidden direct calls.

## Anti-patterns

### Anti-pattern 1 — Plugin directly modifies semantic memory
Plugins must not write into semantic memory without going through the domain boundary.

### Anti-pattern 2 — Recommendation writes facts
Recommendations may influence future reasoning, but they must not create facts directly.

### Anti-pattern 3 — Provider calls another provider
Providers should not depend on one another directly.

### Anti-pattern 4 — Reasoning queries a vision model directly
Reasoning must consume memory and derived state, not bypass the system.

### Anti-pattern 5 — Rule engine mutates knowledge directly
Rules may trigger actions or influence reasoning, but they should not silently rewrite knowledge state.

### Anti-pattern 6 — UI accesses semantic memory directly
The UI must consume API or application services, not reach into the domain storage layer directly.

## Architectural decision records

The project should maintain ADRs for major architectural choices.
Suggested ADR topics:
- Why facts are immutable
- Why semantic memory is separate from working memory
- Why providers never communicate directly
- Why the core is backend agnostic
- Why recommendations are disposable
- Why provenance is mandatory for all inferences

## Review rule

Any new feature, plugin, or refactor must be reviewed against these constraints.
If a change violates one of them, it must be redesigned before merging.
