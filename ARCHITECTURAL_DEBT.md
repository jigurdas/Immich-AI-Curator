# Architectural Debt

## Deferred subsystems

### Planning Engine
Deferred until v0.6.
Reason: no validated user need yet; the system can deliver value without it.

### Procedural Memory
Deferred until v0.6.
Reason: the initial product should prove the value of facts, evidence, and semantic memory first.

### Full multi-provider fusion
Deferred until v0.5.
Reason: a single provider is sufficient to validate the core architecture.

### Distributed workers
Deferred until v1.0.
Reason: local-first single-node deployment is the correct first milestone.

### Advanced workflow UI
Deferred until v0.7.
Reason: API-first and backend-driven workflows should come before a visual editor.

## Debt policy
Any deferred subsystem must remain explicitly documented and isolated.
It must not block the MVP or compromise the core architecture.
