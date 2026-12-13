# V6 Hybrid Memory Isolation and Bounded Extensible Habit Model

We decided to make V6 Hybrid the sole user-facing memory strategy (demoting V0–V5 to Dev Lab eval baselines), give V6 its own storage namespace isolated from V2 and Vault normal note/sync trees, and keep user preference modeling in a middle-ground bounded extensible structure rather than pure static enums or unconstrained 30-item free keys.

## Considered Options

- **Expose V0–V5 toggles to all users**: Adds confusion and leaves the V2/V6 shared namespace destructive overlap unresolved.
- **Implement full Plan 11 free-key 30-item dynamic habit diff**: Expressive, but risks prompt bloat, preference drift, and high background inference cost.

## Consequences

- `_memories/` never pollutes user search indexes (`note_embeddings`), note lists, or cloud note sync bundles.
- Prompt budgets remain predictable while preserving nuanced adaptation between sessions.
