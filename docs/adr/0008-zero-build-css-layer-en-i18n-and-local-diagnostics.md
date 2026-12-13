# Zero-Build CSS Layer Refactoring, Decoupled EN Error Codes, and Local Sanitized Diagnostics

We decided to keep our zero-build native ESM frontend and eliminate `app.css` specificity wars using native CSS `@layer` plus a single design-token source (organizing all 8 retained settings across primary and compact collapsible sections), decouple full Chinese/English backend localization into stable English error codes + structured payload keys translated by frontend dictionaries (keeping Japanese as a lightweight experimental shell), and adopt local crash recovery plus voluntary user-exported sanitized bundles with zero silent telemetry uploads.

## Considered Options

- **Rewrite the frontend in React/Vite or maintain bilingual prose strings inside all 11 backend API routers**: Doubles project timelines or introduces fragile duplicated strings across backend and frontend.
- **Silent background crash telemetry**: Surfaces aggregate errors proactively, but requires always-on ingestion infra and erodes local-first privacy trust.

## Consequences

- Styling layers clear the 352 `!important` overrides incrementally without adding Node bundler steps to desktop or mobile builds.
- Backend API error evolution remains decoupled from UI copy edits while guaranteeing complete bilingual coverage.
