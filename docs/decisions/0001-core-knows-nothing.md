# ADR-0001: The core must not depend on AI or Immich

## Status
Accepted

## Context
The project must remain a general semantic intelligence platform, not a fragile AI-only feature layer.

## Decision
The core domain must remain independent from:
- AI models
- Immich-specific assumptions
- photo-specific assumptions

## Consequences
- The core can be reused by other backends
- AI providers can be swapped without rewriting the core
- Architecture remains backend-agnostic
