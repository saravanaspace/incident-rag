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
    [tests](../../tests/test_ingest.py), [workflow documentation](../../README.md).
- [05: Expose the answer pipeline through the CLI](./issues/05-expose-answer-pipeline-cli.md)
  - Context: [CLI](../../src/incident_rag/cli.py),
    [tests](../../tests/test_cli_ui.py).
- [06: Expose independent questions through the Streamlit UI](./issues/06-expose-independent-questions-streamlit-ui.md)
  - Context: [UI](../../src/incident_rag/ui.py),
    [tests](../../tests/test_cli_ui.py).

- [07: Document and verify the Phase 1 workflow](./issues/07-document-and-verify-phase1-workflow.md)
  - Context: [README](../../README.md),
    [UI walkthrough screenshot](../../docs/evidence/ui-walkthrough.png).

- [08: Resolve the deferred Phase 1 gaps](./issues/08-resolve-deferred-phase1-gaps.md)
  - Context: [pipeline](../../src/incident_rag/pipeline.py),
    [discovery](../../src/incident_rag/discover.py),
    [gate](../../src/incident_rag/corpus.py), [glossary](../../GLOSSARY.md),
    [ADR 0001](../../docs/adr/0001-drop-license-eligibility-for-local-prototype.md).
- [09: Expand corpus from the full Dan Luu list](./issues/09-expand-corpus-from-dan-luu-list.md)
  - Context: [manifest](../../corpus/manifest.json),
    [discovery](../../src/incident_rag/discover.py),
    [gate](../../src/incident_rag/corpus.py),
    [ADR 0006](../../docs/adr/0006-expand-corpus-to-all-list-candidates.md),
    [README](../../README.md).

## Deferred

None.
