# Vision

## Why this project exists

Immich AI Curator exists to become a **conversational intelligence layer for a personal Immich media library**. It should help a user ask questions about their library, understand the supporting signals, discover relevant context and review safe organisation suggestions.

Immich is the primary authoritative source for media storage, indexing, metadata and intelligence signals **that it exposes through supported interfaces**. Curator is not intended to duplicate those available layers by default. Its product value is intent understanding, query planning, signal aggregation, context reasoning and explanation.

## The problem we solve

A large media library contains more information than a timeline can surface. The user may remember a person, object, phrase, trip, moment or relationship without remembering the date, album or filename. Curator should eventually turn a natural-language request into a bounded, explainable use of existing Immich signals.

Examples of intended questions include:

- “Find Andrii in front of a red Subaru.”
- “Show the screenshots where I looked at an Ender 3 V3 KE.”
- “What was interesting about my Kyiv trip in 2023?”
- “Show the best moments of summer 2024.”

These are future product interactions. They do not imply that an LLM, natural-language planner or web UI is already implemented.

## Who the user is

The primary user is a self-hosting person who wants to:

- search and understand a large personal media library through natural language;
- see why an asset or group was selected;
- keep media, metadata and reasoning under local control;
- review suggestions before any organisation mutation is proposed or performed.

## What this project is not

Immich AI Curator is not:

- a replacement for Immich;
- a generic cloud AI image classifier;
- a product whose primary purpose is duplicate detection;
- a black-box recommendation engine;
- an automatic deletion service;
- a reason to re-run vision, OCR, embedding or face analysis when Immich already supplies a supported signal.

## Immich-first capability policy

Every proposed capability begins with one question:

> **Does Immich expose the required signal through a supported contract, and is it available for this request?**

If the answer is yes, Curator should use and preserve the Immich signal with provenance. Only a measured, documented gap justifies considering a custom fallback provider. Absence of a signal is an availability state, not permission to silently download media and run a replacement model.

## Facts, inferences and recommendations

Curator must preserve this distinction:

| Layer | Example | Requirement |
|---|---|---|
| **Signal / fact** | Immich reports a person ID, duplicate group, timestamp, album, favorite state or OCR result. | Preserve provider, source version, availability and fetch time. |
| **Evidence / context** | The assets share a duplicate group, day window and album membership. | State exactly which signals were combined. |
| **Inference** | “This is likely a Kyiv trip in 2023.” | Label it as Curator’s interpretation, including uncertainty. |
| **Recommendation** | “Review these 12 assets” or “consider the title ‘Kyiv Trip 2023’.” | Require human review before a mutation workflow exists. |

## Local-first promise

The user should retain control over data, models, reasoning and future actions. Curator should use narrow provider contracts, minimise stored sensitive fields and avoid copying original paths, filenames, raw GPS, face coordinates or OCR text into generic logs.

## What success looks like

Success begins with a small but real vertical slice: a user asks one constrained media-library question, Curator plans bounded supported Immich queries, combines the returned signals and gives an answer that explains why the result was selected.

Over time, Curator may add event/moment context, summaries and reviewed organisation suggestions. It should expand only where evidence, privacy and supported provider boundaries remain clear.
