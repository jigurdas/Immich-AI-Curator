# Legacy Plugin Scaffolding

The repository contains a plugin interface from the initial alpha architecture. It is retained for compatibility, tests and possible narrow provider experiments, but it is **not** the primary product model for Immich AI Curator.

The product direction is Immich-first conversational intelligence:

```text
User intent
  ↓
Supported Immich signal/provider queries
  ↓
Evidence and context
  ↓
Explainable result
```

Before introducing or enabling any local-analysis plugin, contributors must answer:

> **Does Immich already provide this signal through a supported contract?**

If yes, use the Immich signal with provenance instead of re-analyzing media. If no, document the measured gap, privacy implications, resource budget and failure semantics before proposing a custom provider.

## Current plugin status

| Plugin | Status | Product positioning |
|---|---|---|
| `duplicate_detector` | Legacy alpha path | Does not define duplicate discovery. Exact SHA-256 discovery is a separate Curator Exact Evidence Provider. |
| `vlm` | Scaffolding | Not a production vision provider; no custom media analysis is in the current roadmap. |
| `ocr` | Scaffolding | Prefer Immich OCR signals when available. |
| `quality` | Scaffolding | Not a current product capability. |
| `smart_album` | Scaffolding | Future organisation suggestions require evidence and human approval. |
| `delete_recommendation` | Scaffolding | No automatic deletion or destructive recommendation workflow is enabled. |

## Extension direction

New work should generally be expressed as one of the following:

- a **versioned provider/adapter** that reads an authoritative supported signal;
- an **evidence/context** normalizer that preserves provenance and availability;
- a **query-plan** or explanation component once the conversational vertical slice begins.

A local custom model is a conditional fallback provider, not a default extension mechanism. It must never silently replace an unavailable Immich capability by downloading original media.
