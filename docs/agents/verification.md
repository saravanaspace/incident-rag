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
- **Retrieval modes:** `make ask QUESTION="<question with an exact term>" ARGS="--retrieval-mode hybrid"` answers without re-ingesting, and the UI "Retrieved chunks" panel shows "Fused rank score" in hybrid mode and "Score" in vector mode. The default is `hybrid` ([ADR 0003](../adr/0003-hybrid-default-retrieval-mode.md)); `RETRIEVAL_MODE=vector` or `--retrieval-mode vector` selects vector.
- **Eval comparison:** `make eval ARGS=--retrieval-only` (no key needed) prints both modes side by side; after a full `make eval`, the "Eval results" tab shows the same rows (retrieval, answer-level, and judge rows labelled "approximate" with denominators) for both modes.

### Access-control smoke check

Run it for a change that touches retrieval, the pipeline, the manifest `allowed_users`, the CLI or the UI. Ask the same question as a permitted user, another user and no user:

```sh
Q="How did the leap second affect Cloudflare's DNS?"
make ask QUESTION="$Q" ARGS="--user alice"   # permitted: cited answer including the Cloudflare source
make ask QUESTION="$Q" ARGS="--user bob"     # restricted best match: generic "Access denied."
make ask QUESTION="$Q"                       # no user (INCIDENT_RAG_USER unset): Abstained, no provider call, $0
```

Distinguish the outcomes: alice's evidence includes the restricted document; bob gets the generic denial when that restricted source is the stronger vector match. The denied-source probe returns distances only; restricted text, title and URL do not enter returned chunks, the prompt, or the message, and generation is skipped. No user abstains before embedding or generation. In `make ui`, repeat with "Act as user" and confirm that switching user clears the history. The selector is a simulation, not authentication. With a live key this is a live smoke; with a failing key, record that honestly and say what was mocked, as in the [Phase 3a acceptance report](../evidence/phase3-access-control-acceptance.md).

The full `make eval` is slow and may exceed one day's free-tier token budget; record honestly whether it completed (an incomplete run exits 2) rather than claiming it did. For UI screenshots, a headless Chromium driven by Playwright against `make ui` works (the server needs `.env`, so start it through `make`); the empty state needs `data/eval-latest.json` moved aside, then restored.

Save a screenshot under `docs/evidence/`, stop any server you started, and never commit `.env`, cached source text or the index.

LLM answers vary between runs. Before calling a changed answer a regression, rerun the previous commit on the same question.

## Review checks

Review on two axes: the repo's documented standards (`AGENTS.md`, `prompt.md`, `pyproject.toml`) and the approved spec.

- **Defaults:** test config defaults with environment-only settings and mocked HTTP. A client library's own default endpoint can differ from the one the spec requires.
- **Counts and definitions:** check dataset entries against the spec's definition (for example, an RFC is not a postmortem), not only against the target number.
- **Docs:** the spec, README, map and glossary match the code in the same commit.
- **Whitespace:** `git diff --check` is clean.
