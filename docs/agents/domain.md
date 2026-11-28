# Domain Docs

How engineering skills should consume this repo's domain documentation.

## Before exploring, read these

- `GLOSSARY.md` at the repo root, or `GLOSSARY-MAP.md` if present (read the relevant context glossary).
- Relevant ADRs in `docs/adr/` and, if applicable, `src/<context>/docs/adr/`.

If these files do not exist, proceed silently. Do not flag their absence or suggest creating them upfront; create them when domain terms or decisions are resolved.

## Layout

This is a single-context repo: use a root `GLOSSARY.md` and `docs/adr/` for domain terminology and decisions.

## Use the glossary's vocabulary

Use glossary terms in issues, proposals, hypotheses, and tests. If a needed concept is missing, reconsider whether it belongs in the project vocabulary or note the gap for domain modeling.

## Flag ADR conflicts

If a recommendation contradicts an existing ADR, surface the conflict explicitly rather than silently overriding it.
