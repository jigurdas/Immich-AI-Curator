# Architecture Fitness Tests

These tests validate architectural boundaries rather than feature behavior.

## Core independence
- Test: Core compiles without AI packages.
- Test: Core compiles without Immich-specific packages.
- Test: Core compiles without photo-specific assumptions.

## Provider boundaries
- Test: Providers can emit observations without mutating memory.
- Test: Providers do not call other providers directly.

## Memory boundaries
- Test: Facts cannot be modified in place.
- Test: Recommendations do not create facts.
- Test: Working memory is not treated as persistent semantic memory.

## Explainability
- Test: Every recommendation exposes provenance data.
- Test: Every recommendation exposes evidence and confidence.

## Extensibility
- Test: A new backend adapter can be introduced without changing the core domain model.
- Test: A new provider can be added without changing the core reasoning contract.
