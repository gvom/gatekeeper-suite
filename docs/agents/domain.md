# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

## Before exploring, read these

- **`docs/context/INDEX.md`**, then the records that cover the area you're about to work in. They hold past investigations, decisions and measurements.
- **`GLOSSARY.md`** at the repo root.
- **`docs/adr/`**: read ADRs that touch the area you're about to work in.

If `GLOSSARY.md` or `docs/adr/` don't exist, **proceed silently**. Don't flag their absence; don't suggest creating them upfront. The `/domain-modeling` skill (reached via `/grill-with-docs` and `/improve-codebase-architecture`) creates them lazily when terms or decisions actually get resolved.

## File structure

Single-context repo:

```
/
├── GLOSSARY.md
└── docs/
    ├── adr/        ← lasting architectural decisions
    └── context/    ← tickets and records, one per gap, listed in INDEX.md
```

## Use the glossary's vocabulary

When your output names a domain concept (in a ticket title, a refactor proposal, a hypothesis, a test name), use the term as defined in `GLOSSARY.md`. Don't drift to synonyms the glossary explicitly avoids.

If the concept you need isn't in the glossary yet, that's a signal: either you're inventing language the project doesn't use (reconsider) or there's a real gap (note it for `/domain-modeling`).

## Flag conflicts with past decisions

If your output contradicts an existing ADR or a decision recorded in `docs/context/`, surface it explicitly rather than silently overriding:

> _Contradicts GATE-20261223-06 (implicit task actions), but worth reopening because…_
