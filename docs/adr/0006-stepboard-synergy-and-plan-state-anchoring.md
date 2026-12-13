# Stepboard Narrative Synergy and Prompt-Cache-Safe Plan State Anchoring

We decided to remove the legacy 4-sentence prose limit and mutual-exclusion overrides on interactive Stepboards so diagrams compose freely alongside deep prose, RAG `[n]` citations, multi-selected skills, and inline expandable coding exercises in one stream, while attaching `plan_state` only as a lightweight tail checkpoint anchor that stays hidden on simple questions and activates only on multi-step (3+ steps) flows.

## Considered Options

- **Keep Stepboard text capped at 4 lines or isolate prose into a side drawer**: Minimizes output truncation and chat scroll, but shatters narrative continuity on mobile screens and hides contextual explanations.
- **Show `plan_state` permanently across every chat turn**: Makes simple Q&A slower, burns extra tokens updating trivial steps, and breaks prompt KV prefix caching if injected upstream.

## Consequences

- Multi-skill composition enforces higher output token headroom and stream-closing guards so rich diagrams never truncate mid-SVG.
- Static prompt prefixes preserve high cache hit rates while long sessions and mobile handoffs keep exact step state.
