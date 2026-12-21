# Domain Docs

How engineering skills and implementation agents consume KnowWeave's domain documentation when exploring or modifying the codebase.

## Before exploring, read these

- **`GLOSSARY.md`** at the repo root: canonical Chinese/English domain vocabulary and explicitly avoided synonyms.
- **`docs/adr/`**: architectural decision records (`0001` through `0008`) governing encrypted remote envelopes, dual-track mastery, per-session Project Mode, V6 memory isolation, dual-track AI quotas & background local-model locks, Stepboard synergy & `plan_state` anchoring, compliant media/store & Drafts staging gates, and zero-build CSS `@layer` / English error codes.
- **`PRODUCT.md`** and **`DESIGN.md`** at the repo root: public-release product boundaries, 7 primary destinations (`今日 / 对话 / 笔记 / 知识网 / 练习 / 网课 / 设置`), and `Line & Inversion` visual rules.

## File structure

Single-context repo:

```text
/
├── GLOSSARY.md
├── PRODUCT.md
├── DESIGN.md
├── docs/
│   ├── adr/0001..0008-*.md
│   ├── agents/{domain,issue-tracker,triage-labels}.md
│   ├── plans/00..21_*.md
│   └── tickets/issues/01..27-*.md
├── backend/
├── frontend/
└── mobile/
```

## Use the glossary's vocabulary

When naming a domain concept in a ticket, API payload, UI label, or test name, use the exact term defined in `GLOSSARY.md` rather than synonyms listed under `_Avoid_`.

## Flag ADR conflicts

If a proposed change contradicts an existing ADR in `docs/adr/`, surface the conflict explicitly rather than silently overriding it:

> _Contradicts ADR-0005 (background local-model lock), worth reopening only if…_
