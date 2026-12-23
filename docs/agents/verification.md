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

## Observability acceptance

The shared recorder and every covered workflow are implemented. Each check
below maps to an
[implementation ticket](../../.scratch/incident-rag-observability/map.md);
this checklist is not itself evidence that a workflow works. Use the
[approved spec](../../.scratch/incident-rag-observability/spec.md) for exact
configuration, schema and storage contracts. Historical acceptance reports stay
historical; report new evidence against the implemented slices.

- **Trace reader:** after `make ask` or a `make ui` question, `make traces` lists the new trace and `make trace ID=<id>` shows its stage tree with outcomes and durations; no question, answer or User text appears.

### Automated behavior checks

- **Public seams:** exercise the shared pipeline and existing corpus, discovery,
  ingestion, evaluation and CLI/Streamlit entry points. Inspect captured JSONL
  alongside returned results, exceptions and actual provider-call counts, rather
  than private logger calls or incidental helper ordering. Preserve offline
  pytest and strict mypy through `make test`.
- **Lifecycle and isolation:** verify valid correlation/parentage, fresh
  independent roots, stage outcomes and monotonic durations. With a working
  non-rotating captured sink, every started span must finish once during normal
  execution/handled unwinding. Confirm all diagnostic thresholds retain lifecycle
  and required skip/reuse events, and concurrent operations do not share context.
- **Access and privacy:** test both Retrieval modes, no-User Abstention and
  generic denial without generation or added metadata queries. Seed distinct
  sentinel content, source/User identifiers, secrets, paths and provider/chained
  exception payloads; none may appear in INFO/DEBUG telemetry or new warnings.
  Existing independently emitted dependency output is outside this recorder's
  sanitization guarantee.
- **Presentation and reruns:** verify one CLI root ID on stderr only after
  recording starts, unchanged answer stdout and no nested IDs. Cover UI IDs for
  successful and unsuccessful submissions, clearing on User switch, stable
  display-only history and no duplicate handlers or setting reloads on reruns.
- **Configuration and failure:** exercise defaults, malformed active values,
  explicit OFF with invalid unused settings, fixed settings until restart,
  opening/write/rotation failures and preservation of the original application
  error. A failed sink warns once, stops retrying and remains visibly unavailable
  in the UI across reruns; it must not expose misleading new IDs.
- **Storage:** inspect actual temporary UTF-8 JSONL for the approved schema and
  record bounds. Test rollover with a small injected limit, concurrent writes,
  separate process streams and supported owner-only creation permissions.
  Inject failures deterministically rather than relying solely on permission
  bits. Do not write large test logs or touch real local data.
- **Workflow semantics:** verify the Corpus gate and unchanged discovery
  Manifest; ingestion's unchanged second run; retrieval-only evaluation without
  generation/Judge; and answer/Judge failure, pacing, budget-stop and persistence
  outcomes. Resumed runs need fresh traces; reuse must not fabricate work or
  double-count newly incurred provider usage/cost. Unknown usage/cost stays null.

### Manual evidence once a slice is implemented

Repeat the existing applicable ingestion, question, UI, Access-control and
retrieval-mode smoke checks, now correlating the observed work with its trace ID.
Confirm an unchanged ingestion has no fabricated embedding/write stages, no-User
Abstention/denial has no generation stage, and the UI keeps sink-unavailability
status visible after a rerun. Record the implemented ticket, commands, observed
outcomes and whether each dependency/provider was live or mocked; an incomplete
full evaluation remains incomplete.

For local inspection after implementation, choose a JSONL stream and filter its
`trace_id` field with a JSON tool. For example, with optional `jq` installed and
`TRACE_ID`/`LOG_FILE` set to the observed ID and chosen stream:

```sh
jq -c --arg id "$TRACE_ID" 'select(.trace_id == $id)' "$LOG_FILE"
```

Inspect rotated files too when relevant. Retention is per process stream, not a
global disk quota; older streams need manual cleanup. Crashes, sink failures and
rotation can remove records, so unmatched starts are not automatically an
application regression. Synchronous writes can add I/O latency; no new
performance benchmark, nonblocking guarantee, paid telemetry integration or
dashboard is an acceptance requirement. SDK retries are included in call
durations, not separately visible.

## Review checks

Review on two axes: the repo's documented standards (`AGENTS.md`, `prompt.md`, `pyproject.toml`) and the approved spec.

- **Defaults:** test config defaults with environment-only settings and mocked HTTP. A client library's own default endpoint can differ from the one the spec requires.
- **Counts and definitions:** check dataset entries against the spec's definition (for example, an RFC is not a postmortem), not only against the target number.
- **Docs:** the spec, README, map and glossary match the code in the same commit.
- **Whitespace:** `git diff --check` is clean.
