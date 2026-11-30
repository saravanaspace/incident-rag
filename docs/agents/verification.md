# Verification and review

How to prove a change works, and what reviewers should check.

## Automated

- `make test` runs pytest and strict mypy offline: provider calls are mocked and no network is used. CI and the pre-push hook (`make hooks`) run it too.
- Quote counts and figures from a command such as `make verify-corpus`, never from docs, which drift.
- Turn any recurring review finding that a script can enforce into a test or CI check, not a prose rule.

## Manual smoke test

Run it for a change that touches ingestion, retrieval, generation or the UI, with the Groq key in the gitignored `.env`. The steps are in the README's "Manual smoke test". It must show:

- **Idempotency:** a second `make ingest` reports every document unchanged.
- **Grounded answer:** a question the corpus answers prints an answer with numbered sources.
- **Abstention:** an off-topic question prints `Abstained: ...` in the cautious wording; answers and abstentions both show latency and estimated cost.
- **Independence:** two unrelated UI questions do not affect each other.

Save a screenshot under `docs/evidence/`, stop any server you started, and never commit `.env`, cached source text or the index.

LLM answers vary between runs. Before calling a changed answer a regression, rerun the previous commit on the same question.

## Review checks

Review on two axes: the repo's documented standards (`AGENTS.md`, `prompt.md`, `pyproject.toml`) and the approved spec.

- **Defaults:** test config defaults with environment-only settings and mocked HTTP. A client library's own default endpoint can differ from the one the spec requires.
- **Counts and definitions:** check dataset entries against the spec's definition (for example, an RFC is not a postmortem), not only against the target number.
- **Docs:** the spec, README, map and glossary match the code in the same commit.
- **Whitespace:** `git diff --check` is clean.
