## Agent skills

### Issue tracker

Issues and specs are tracked as local Markdown under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Verification and review

Run `make test` before pushing; follow the smoke test and review checks in `docs/agents/verification.md`.

### Debugging

For incorrect answers, missing results, errors or regressions, use the `diagnosing-bugs` skill. Reproduce the exact input and settings before diagnosing; see `docs/agents/verification.md`.

### Domain docs

Use the single-context layout with a root `GLOSSARY.md` and `docs/adr/`. See `docs/agents/domain.md`.

## Workflow

- Before changing scope or corpus rules, read `.scratch/<feature>/spec.md`; it overrides `prompt.md`. Land spec edits in the same commit as the code they govern.
- Resolve an issue only with an `## Answer`, ticked boxes, and a [map](.scratch/incident-rag-phase1/map.md) entry; `make test` checks this.
- Quote corpus counts from `make verify-corpus`, not from docs.
- Run scripts through `uv run`.
- Start implementation in a dedicated branch and worktree with `make start-worktree BRANCH=<branch> BASE=<ref>`; see `docs/agents/worktrees.md`.
- Run `make hooks` once per clone to run `make test` before each push.
- If code contradicts the approved spec, update the spec in the same commit, record a dropped or relaxed constraint as an ADR, and tell the user. See `docs/agents/issue-tracker.md`.
- Read credentials from the gitignored `.env`; never commit secrets, cached source text or `data/chroma/`.
- Put every new change on a separate branch. Never commit to `main`, or merge into it, without the user's explicit approval.
- Commit with conventional-commit messages, and do not push or open a PR unless asked.
- Turn recurring review findings into a test or CI check rather than a prose rule.
