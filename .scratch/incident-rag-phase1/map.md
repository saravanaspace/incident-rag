# Incident RAG Phase 1 issue map

## Resolved

- [01: Scaffold the runnable Python project](./issues/01-scaffold-runnable-python-project.md)
  - Context: [Makefile](../../Makefile), [pyproject](../../pyproject.toml),
    [paths](../../src/incident_rag/paths.py).
- [02: Build the shared evidence-grounded answer pipeline](./issues/02-build-shared-answer-pipeline.md)
  - Context: [pipeline implementation](../../src/incident_rag/pipeline.py),
    [focused tests](../../tests/test_pipeline.py).
- [03: Verify the approved postmortem corpus](./issues/03-verify-eligible-postmortem-corpus.md)
  - Context: [gate implementation](../../src/incident_rag/corpus.py),
    [tests](../../tests/test_corpus.py), [manifest](../../corpus/manifest.json),
    [discovery](../../src/incident_rag/discover.py),
    [discovery tests](../../tests/test_discover.py),
    [verification command](../../Makefile), [corpus documentation](../../README.md).
- [04: Ingest postmortems into a persistent local index](./issues/04-ingest-eligible-postmortems.md)
  - Context: [ingestion](../../src/incident_rag/ingest.py),
    [tests](../../tests/test_ingest.py).
- [05: Expose the answer pipeline through the CLI](./issues/05-expose-answer-pipeline-cli.md)
  - Context: [CLI](../../src/incident_rag/cli.py),
    [tests](../../tests/test_cli_ui.py).
- [06: Expose independent questions through the Streamlit UI](./issues/06-expose-independent-questions-streamlit-ui.md)
  - Context: [UI](../../src/incident_rag/ui.py),
    [tests](../../tests/test_cli_ui.py).

## Deferred

Known gaps left out of Phase 1 on purpose; address them later.

- **`prompt.md` still states the original license-only rule** ("only when an
  explicit license or reuse policy covers the text"). The [spec](./spec.md)
  (revised 2026-11-30) and the README say license is not an eligibility
  criterion and that the spec is the source of truth. Update or annotate
  `prompt.md` to match.
- **Clients are not reused across UI calls.** `answer_question` builds a new
  OpenAI client and Chroma client on every question. Fine for the CLI; cache them
  for Streamlit if latency matters (Phase 2 adds latency measurements).
- **Discovery aborts on a mid-read network error.** In
  [`discover.py`](../../src/incident_rag/discover.py) the per-URL `except` does
  not catch a connection reset while reading a response (`OSError`), so one bad
  URL aborts the whole run and loses its proposals. Catch `OSError` per URL.
- **The 30-document maximum is not enforced.** The gate only enforces the
  20-document minimum; 30 is a target.
- **No `GLOSSARY.md` or `docs/adr/`.** [`docs/agents/domain.md`](../../docs/agents/domain.md)
  says to create them when decisions are resolved. Candidate ADR: dropping the
  license restriction for the local prototype. Candidate terms: "licensed",
  "unverified reuse terms", "citation", "abstention".
- **Manual API-backed checks and UI screenshot** are tracked in issue 07.

## Open

- [07: Document and verify the Phase 1 workflow](./issues/07-document-and-verify-phase1-workflow.md)
  - Documentation is done; the manual API-backed checks and UI screenshot need
    `OPENAI_API_KEY`.
