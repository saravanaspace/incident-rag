# 07: Cold-read the README with a Groq key

**What to build:** Follow the README's Quick start from a clean clone using only the README, with a real Groq key in the gitignored `.env`, through `make ingest`, `make ask` and `make ui`, and fix any gap found. Human in the loop: the final-pass worktree for ticket 06 had no key or `.env`, so this part of AC-1 was not run there. Follow-up to ticket 06.

**Blocked by:** none

**Status:** ready-for-agent

- [ ] From a clean clone, `uv sync --group dev`, `make test`, `make ingest` (twice, the second run reporting every document unchanged), `make ask QUESTION="..."` and `make ui` work as the Quick start says, using only the README.
- [ ] Any wrong command, missing prerequisite or unclear wording found is fixed in the README, and `make test` still passes.
- [ ] No key or `.env` content is committed or pasted into a report.

## Comments

2026-11-30: opened by ticket 06. Keyless steps (`uv sync --group dev`, `make test`, `make verify-corpus`, `make eval ARGS=--validate-only`) were run in a clean worktree; `make ingest` was skipped there because it downloads the sources and the embedding model. The Ask and UI flows were captured live under ticket 05.
