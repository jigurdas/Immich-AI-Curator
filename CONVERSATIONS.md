# Bounded LLM Conversational Curator

## Purpose

The conversational vertical slice turns one user message into **bounded autonomous research** over supported Immich signals. It is not a general agent, a media-analysis pipeline or a mutation executor.

```text
user message
  ↓
LLMProvider decision (structured, vendor-neutral)
  ↓
closed CuratorToolService READ dispatcher
  ↓
versioned Immich adapter
  ↓
typed result + provenance
  ↓
LLMProvider final structured answer
  ↓
optional durable create-album proposal
  ↓
separate human-controlled confirmation endpoint
```

The LLM never receives an Immich API key, base URL, HTTP method, headers, raw request body, database connector, original/thumbnail media or a mutation-execution capability.

## Model provider configuration

The application uses a small `LLMProvider` interface. `OpenAICompatibleLLMProvider` is one transport implementation, not a product dependency on one model vendor. The configured model can be changed without modifying tool orchestration, action infrastructure or API response contracts.

| Environment variable | Purpose |
|---|---|
| `IMMICH_AI_CURATOR_LLM_API_BASE_URL` | OpenAI-compatible API root, normally ending in `/v1`. |
| `IMMICH_AI_CURATOR_LLM_API_KEY` | Server-side provider credential; never given to the model prompt or API client. |
| `IMMICH_AI_CURATOR_LLM_MODEL` | Model identifier; default `gpt-5-mini`, configurable for a Qwen-compatible endpoint or another compatible model. |
| `IMMICH_AI_CURATOR_LLM_COMPLETION_TOKEN_PARAMETER` | `max_completion_tokens` or `max_tokens`, allowing vendor compatibility. |
| `IMMICH_AI_CURATOR_LLM_USE_JSON_SCHEMA` | Enables strict JSON Schema where the selected endpoint supports it. When disabled, Curator still validates every JSON response and tool call. |
| `IMMICH_AI_CURATOR_LLM_TIMEOUT_SECONDS` | Bounded provider request timeout. |
| `IMMICH_AI_CURATOR_LLM_MAX_RESPONSE_BYTES` | Bounded provider response size. |
| `IMMICH_AI_CURATOR_LLM_MAX_COMPLETION_TOKENS` | Bounded model output budget. |

If LLM configuration is absent, `POST /api/conversations` returns a typed unavailable result. It does not silently call an external provider.

## Closed read tools

The LLM sees only the currently exposed typed READ definitions from `CuratorToolService`:

| Tool | Extra Curator constraint |
|---|---|
| `conversational_search` | Existing deterministic bounded query only; fixed result limit. |
| `search_person` | Bounded name input. |
| `search_smart_for_person` | Person ID must have been returned by a prior person/people tool result; fixed first page and size. |
| `list_albums` | No LLM input. |
| `list_people` | No LLM input; fixed first page and size. |
| `get_asset_context` | Asset ID must have been returned by a prior successful read tool. |

No model output can select an endpoint, URL, request method, header, arbitrary JSON body, provider class, database query or mutation. `create_album`, confirm and every other mutation are absent from the LLM tool catalogue.

## Hard budgets

Curator, not the model, enforces the default limits: four reasoning rounds, eight read-tool calls, two calls of the same tool, two calls in one round, 20 result items per tool summary, 20 evidence references and a 20-second whole-conversation deadline. Exact duplicate calls, unknown tools, unavailable tools, malformed input, oversized input and invalid reference IDs return typed rejected traces. A limit is not adjustable through a model tool call.

> Budget exhaustion produces a **partial** answer. It is never an unlimited search claim.

## Privacy-minimised model context

The model receives a structured user message, a compact closed catalogue and prior tool summaries. Approved summaries include minimal person IDs/display names, bounded asset IDs, date/time, stack/album IDs, safe state flags, album counts/share state, tool status, typed error reason, provenance and truncation. The serializer excludes original paths, filenames, raw GPS, raw OCR, face coordinates, thumbnails and originals.

## Evidence, answer and proposal semantics

Final output has separate `facts`, `inferences`, `recommendation`, `tool_trace` and optional durable `action`. Every retained claim must cite available trace IDs. A trace preserves source, version, count, error/unavailable/rejected status and truncation. Failed/unavailable signals are not converted to empty data. Empty available results remain distinct from failures.

A model may return an album-suggestion candidate, but Curator accepts it only if all asset IDs were observed in successful read results and all evidence references are available. Curator deduplicates the IDs, converts the candidate through the existing typed suggestion contract and persists it via `DurableActionService` as `awaiting_confirmation`.

No conversation path calls `confirm_action()` or a mutation adapter. A person must use the existing protected action confirmation endpoint to perform the separately reviewed PR #8 create-album mutation.

## Non-goals

This slice does not implement UI, chat history/memory, training/fine-tuning, raw-photo RAG, custom vision/OCR/embeddings, media download, background jobs, scheduling, multi-agent coordination, automatic organisation, mutation confirmation by language, live-gallery smoke calls or real Immich mutations.
