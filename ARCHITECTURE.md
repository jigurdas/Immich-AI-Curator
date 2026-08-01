# Immich AI Curator Architecture

## Product vision
Immich AI Curator is not a photo-tagging plugin. It is a semantic intelligence platform for personal media libraries. Immich is the first supported backend, but the architecture is designed to support future backends such as Nextcloud Photos, PhotoPrism, Synology Photos, Apple Photos exports, and local folders.

## Core architectural shift
The system is centered on entities, not on photos.

Any item in the library may become an entity:
- Asset
- Photo
- Video
- Person
- Animal
- Trip
- Document
- Project
- Object
- Location
- Album
- Concept
- Event
- Collection
- Conversation
- Memory

The reasoning layer does not ask only “what is in this photo?” It asks:
- which entities exist?
- what relationships exist between them?
- what context is active?
- what knowledge can be inferred?

## Domain model
The architecture separates the following domain concepts explicitly:

1. RawObservation
   - low-level input from a provider
   - example: a bounding box, a label, an OCR token, an EXIF field

2. Evidence
   - structured support for a claim
   - example: vision says “cat” with 0.94 confidence; OCR says “Murka”; Immich metadata says album “Pets”

3. Fact
   - a validated statement about reality
   - example: “asset contains cat”

4. FusedFact
   - a consolidated fact derived from multiple evidence sources

5. Knowledge
   - an interpretation or higher-level understanding derived from facts
   - example: “this asset belongs to an electronics workspace context”

6. Context
   - a situational frame that gives meaning to entities and facts
   - examples: Programming, Electronics, Vacation, School, Workshop, Meeting, Gaming, Cooking, Family Event, Pets, Travel

7. Hypothesis
   - an intermediate, uncertain interpretation that may later become knowledge
   - example: “this may be an electronics lab” with 0.64 confidence

8. Recommendation
   - a suggested action derived from knowledge, context, rules, and user behavior

9. UserDecision
   - a user acceptance, rejection, ignore, or override action

10. LearningSignal
   - feedback that updates reasoning weights and user preferences without changing the underlying facts

## Reasoning pipeline
The system follows a strict pipeline and never skips stages:

1. Knowledge Sources
2. Raw Observations
3. Evidence Collection
4. Fact Validation
5. Fact Fusion
6. Semantic Memory
7. Context Inference
8. Reasoning
9. Recommendations
10. Explainability
11. User Feedback
12. Learning

## Facts vs Knowledge
Facts describe reality. Knowledge interprets reality.

Example:
- Fact: asset contains PCB
- Fact: asset contains oscilloscope
- Fact: asset contains soldering iron
- Knowledge: this asset belongs to an electronics workspace context
- Context: repair session
- Recommendation: create a smart collection for electronics projects

Everything above Fact must be reproducible from evidence, facts, graph state, and rules.

## Semantic memory architecture
The graph is not merely a graph. It is the semantic memory of the system.

This subsystem is responsible for storing:
- entities
- relationships
- facts
- fused facts
- contexts
- concepts
- provenance
- confidence
- historical state

The semantic memory should be implemented through a stable abstraction, not through a specific backend.

## Working memory vs Semantic memory
The architecture separates two memory layers:

### Semantic Memory
Long-term memory of the system.
Contains:
- all facts
- all concepts
- all entities
- all historical relationships
- all long-lived interpretations

### Working Memory
Short-lived reasoning context for the current task.
Contains:
- the current asset or asset set
- neighboring assets
- active albums or collections
- current workflow state
- temporary hypotheses
- user context

Reasoning operates on Working Memory, while Semantic Memory provides durable knowledge.

## Provider model
Providers do not generate recommendations. They observe and contribute evidence.

Examples:
- VisionProvider
- OCRProvider
- ImmichAPIProvider
- EXIFProvider
- LocationProvider
- FaceProvider
- DuplicateProvider
- QualityProvider
- EmbeddingProvider
- ManualUserProvider
- Future providers such as audio, video, speech, calendar, weather, and Home Assistant integrations

Each provider contributes structured evidence that is later validated into facts.

## Core subsystem responsibilities
- Provider Layer: observes reality and emits raw observations and evidence
- Fact Layer: validates and stores facts
- Fusion Layer: merges conflicting or complementary evidence
- Semantic Memory Layer: stores persistent entities, relationships, and concepts
- Context Engine: infers higher-level contexts and concepts
- Reasoning Layer: derives knowledge, hypotheses, recommendations, and explanations
- Rules Layer: automates behavior over facts and graph state
- Learning Layer: updates reasoning weights and preference models from user decisions
- API Layer: exposes stable, versioned interfaces for users and contributors

## Explainability model
Every recommendation must be explainable.

A recommendation should be able to show:
- which observations contributed
- which evidence supported them
- which facts were validated
- which fused facts were used
- which graph relationships mattered
- which rules fired
- which confidence values were assigned

The system should never produce black-box recommendations.

## Uncertainty model
The system preserves uncertainty rather than pretending certainty.

Instead of only saying “this is a cat,” it stores:
- claim: cat
- confidence: 0.82
- provider: vision
- evidence: ears, tail, whiskers
- contradictions: possible alternative labels

Reasoning must preserve uncertainty across all layers.

## Multi-provider consensus
Knowledge should not depend on a single provider.

Multiple providers contribute evidence.
The fusion layer and reasoning layer decide which claims are strong enough to become knowledge.

## Personal semantics
Users should be able to define concepts that evolve over time.

Examples:
- Ender 3 + Filament + Nozzle -> 3D Printing
- Router + Switch + Server + NAS -> Homelab

These concepts should be inferred or refined over time, not hardcoded forever.

## Architectural principles
- Providers observe reality.
- Facts describe reality.
- Semantic memory stores reality.
- Reasoning understands reality.
- Rules automate reality.
- Recommendations suggest actions.
- Users make decisions.
- Learning improves future reasoning.

## Design principles
- Prefer extensibility over simplicity
- Keep the core stable while providers evolve
- Make every layer replaceable
- Make every recommendation reproducible
- Make every claim traceable
- Prefer local execution and privacy
- Treat maintainability as the primary product feature

## Roadmap
- Phase 1: formalize the domain model and core interfaces
- Phase 2: define provider contracts, evidence model, and fact validation
- Phase 3: define semantic memory abstraction and reasoning layer contracts
- Phase 4: define workflows, rules, explainability, and learning interfaces
- Phase 5: evolve toward multi-worker, multi-backend, and distributed deployment
