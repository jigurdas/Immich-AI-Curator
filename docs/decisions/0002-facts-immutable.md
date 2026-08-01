# ADR-0002: Facts are immutable

## Status
Accepted

## Context
The system needs a durable and explainable record of validated observations.

## Decision
Facts must be immutable records. If a fact changes, a new version or replacement fact must be introduced.

## Consequences
- Provenance stays intact
- Historical reasoning remains reproducible
- The system avoids silent data mutation
