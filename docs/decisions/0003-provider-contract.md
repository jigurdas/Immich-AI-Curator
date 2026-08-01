# ADR-0003: Providers expose observations and evidence, not direct memory mutations

## Status
Accepted

## Context
Providers must remain interchangeable and must not create hidden coupling.

## Decision
Providers emit observations and evidence through a defined contract.
They do not directly mutate semantic memory or create recommendations.

## Consequences
- Providers are easier to test
- The core remains stable under provider changes
- The system becomes more modular and predictable
