## Agent skills

### Issue tracker

Issues and specs are tracked as local Markdown under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Domain docs

Use the single-context layout with a root `GLOSSARY.md` and `docs/adr/`. See `docs/agents/domain.md`.

## Workflow

- Before changing scope or corpus rules, read `.scratch/<feature>/spec.md`; it overrides `prompt.md`. Land spec edits in the same commit as the code they govern.
- Resolve an issue only with an `## Answer`, ticked boxes, and a [map](.scratch/incident-rag-phase1/map.md) entry; `make test` checks this.
- Quote corpus counts from `make verify-corpus`, not from docs.
- Run scripts through `uv run`.
- When another session may be active in this repo, work in a `git worktree`.
- Run `make hooks` once per clone to run `make test` before each push.
