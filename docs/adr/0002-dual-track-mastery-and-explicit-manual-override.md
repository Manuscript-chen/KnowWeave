# Dual-Track Mastery Attribution and Explicit Manual Override

We decided to separate passive study signals (note review capped under Dual-Evidence at `0.72` without interactive quiz/recall proof) from explicit user manual mastery overrides ("标为学会" and user-adjusted mastery sliders) inside the single Concept Event Store, while keeping manual overrides non-exempt from future verified wrong-answer decay so forgotten material naturally re-enters review queues unless overridden again.

## Considered Options

- **Enforce strict Dual-Evidence unconditionally**: Prevents self-deception, but frustrates learners with prior knowledge who want to mark already-known concepts directly.
- **Lock manual mastery permanently against future wrong answers**: Honors initial manual edits forever, but blinds the forgetting curve and wrong-book loop even when a user later fails real test questions.

## Consequences

- `record_concept_event()` remains the single write entry point for mastery (`concepts`), preserving distinct attribution between passive reading, verified testing, and explicit manual overrides.
- Subsequent wrong answers on a manually mastered concept gently lower readiness back into review with clear attribution explaining why.
