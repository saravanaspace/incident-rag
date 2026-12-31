# Verification and review

How to prove a change works, and what reviewers should check.

## Automated

- `make test` runs pytest and strict mypy offline: provider calls are mocked and no network is used. CI and the pre-push hook (`make hooks`) run it too.
- Quote counts and figures from a command such as `make verify-corpus`, never from docs, which drift.
- Turn any recurring review finding that a script can enforce into a test or CI check, not a prose rule.
- README figures marked `fig:corpus` are checked against the reviewed Manifest;
  evaluation figures remain checked against their historical committed records.

## Bug reproduction and handoff

Before diagnosing a reported failure, run a reproduction with the user's exact
input, simulated User, Retrieval mode and relevant configuration. A reworded
question or a successful nearby query is not evidence that the reported query
works. For retrieval bugs, distinguish Manifest membership, indexed content,
permitted results, ranking and generated answers.

Turn the reproduction into a focused offline regression test at the shared
pipeline seam when possible. Include metadata-only company/title matches when
the change introduces or fixes that behavior, and preserve the existing
permitted, restricted and no-User cases in both Retrieval modes.

Record the worktree, branch and head commit with the commands and outcomes.
Identify any subsequent edits and rerun their affected checks; run `make test`
on the final state before a push. Label retrieval-only, mocked-generation and
live-provider results separately. An unrun smoke test or incomplete evaluation
remains unverified, even if the offline suite passes.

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

### MCP smoke check

Run this for an MCP server change. Listing needs no API key, Index or network
listener; search needs the local Index (and the embedding model); ask also needs
the Groq key in the checkout's gitignored `.env`:

1. Connect a real stdio Agent host using the `make mcp` configuration in the
   README. Keep provider keys in `.env`, never in the host configuration.
   Confirm exactly three tools are advertised, all read-only, with only
   `ask_postmortems` open-world.
2. Call `list_postmortems` as alice and bob, then with no User. Verify each
   result contains only that User's permitted title, company and source URL;
   the no-User result is empty. Try an unexpected `user` argument and confirm it
   is rejected and does not change the process's configured User.
3. Call `search_postmortems` in both `vector` and `hybrid` modes as alice, bob and
   no User with the access-control question below. Verify ranked excerpts with
   Citations for alice, the generic `Access denied.` for bob and an empty result
   for no User. The first call loads the embedding model and is slower. It
   needs no key and makes no provider call.
4. Call `ask_postmortems` with the same question as alice, bob and no User, first
   with `ANSWER_CACHE=off`, then with the cache on and the question repeated:
   alice gets a cited answer including the Cloudflare source, bob the generic
   `Access denied.`, and no User an Abstention at $0 with no generation. With the
   cache on the repeat reports `cached: true`, $0 and 0 tokens. Quote latency
   and cost from the run, not from docs.
5. Configure an unknown User and verify its one-time warning is on stderr.
   Close the host connection and confirm the server exits successfully.
6. Run `make -n mcp ARGS="--user alice"` and verify it expands to the expected
   command and arguments. Confirm an ordinary launch does not echo the Make
   recipe. Automated subprocess tests also cover clean protocol stdout (including
   a library `print` during a search) and startup rejection for malformed
   telemetry and Retrieval-mode settings.

The access-control question is `How did the leap second affect Cloudflare's DNS?`.
Offline protocol tests (`tests/test_mcp_server.py`) use a fake embedder and a
mocked generation client; they are not a live-provider result.

Record the worktree, branch, head, exact host and commands, and observed results.
Label mocked protocol tests separately from a real-host smoke, and live-provider
from mocked results; an unavailable or unrun host check remains unverified.

Save a screenshot under `docs/evidence/`, stop any server you started, and never commit `.env`, cached source text or the index.

Run regression reruns and live smoke tests with `ANSWER_CACHE=off` so they observe fresh generation rather than a stored answer; `make clear-cache` empties the Answer cache.

**Answer cache check:** ask the same question twice with `make ask`. The second answer must end its metrics line with `Cached (no provider call)`, show `$0.000000` and a much lower generation latency, and `make trace ID=<id>` must show `pipeline.generation` skipped with `cache_hit`. Repeat the Access-control smoke check as alice, bob and no User; outcomes must be unchanged. Record whether the provider was live or mocked.

LLM answers vary between runs. Before calling a changed answer a regression, rerun the previous commit on the same question with `ANSWER_CACHE=off`.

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

- **Review efficiently:** start with `git diff --stat` and the changed-file list.
  Read focused diffs for relevant source and tests; for large generated
  manifests or result records, validate structure and invariants with scripts
  and inspect targeted entries instead of repeatedly loading the entire file.
  Statistics and scripts supplement review; they do not replace checking
  changed behavior or representative generated data. Keep parallel review
  inputs bounded to their assigned axis and avoid rereading the same material
  when its evidence has not changed.
- **Defaults:** test config defaults with environment-only settings and mocked HTTP. A client library's own default endpoint can differ from the one the spec requires.
- **Counts and definitions:** check dataset entries against the spec's definition (for example, an RFC is not a postmortem), not only against the target number.
- **Docs:** the spec, README, map and glossary match the code in the same commit.
- **Scope changes:** read the full affected spec, including every exclusion,
  rather than only changed lines. Reconcile conflicting constraints and record
  a relaxed or dropped constraint in an ADR in the same change.
- **Finding evidence:** cite the governing requirement, affected code path and
  concrete consequence. Verify delegated findings before presenting them;
  separate unverified concerns and optional refactors from confirmed defects.
- **Review cost:** when discussing session or model cost, distinguish measured
  usage from an estimate. Tool-call counts, diff size and conversation length
  can suggest causes, but do not establish token usage or credit cost; state
  when usage telemetry is unavailable.
- **Whitespace:** `git diff --check` is clean.
