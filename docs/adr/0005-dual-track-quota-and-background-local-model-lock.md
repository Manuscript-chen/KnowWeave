# Dual-Track AI Quotas, Clean Keyword Cold-Start RAG, and Background Local-Model Lock

We decided to split AI usage controls into explicit model billing tracks—call/Token quota bars for subscription/zero-price models alongside editable reference price tables for PAYG USD limits—aligned to the customizable `rollover_hour` (default `00:00`), forbid background jobs from waking local models unless explicitly selected by the user, and keep installers lightweight by running pure keyword/BM25 retrieval when no real embedding model is configured while banning fake vector writes.

## Considered Options

- **Single USD budget gate or virtual retail pricing for subscription plans**: Either fails completely when `price=0` or confuses Coding Plan users with phantom dollar limits.
- **Bundle a multi-hundred-MB local embedding model & auto-run local Ollama**: Grants offline semantic embeddings out of the box, but balloons installer size and triggers unwanted CPU/fan saturation.

## Consequences

- Transient embedding failures enqueue retries rather than polluting `note_embeddings` with `mock_embed` noise.
- Out-of-the-box onboarding leads with cloud/Coding Plan setup plus an explicit non-failing offline demo fallback.
