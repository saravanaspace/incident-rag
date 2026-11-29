# Incident RAG Phase 1 issue map

## Resolved

- [02: Build the shared evidence-grounded answer pipeline](./issues/02-build-shared-answer-pipeline.md)
  - Context: [pipeline implementation](../../src/incident_rag/pipeline.py),
    [focused tests](../../tests/test_pipeline.py).

## In progress

- [03: Verify the eligible postmortem corpus](./issues/03-verify-eligible-postmortem-corpus.md)
  - Context: [gate implementation](../../src/incident_rag/corpus.py),
    [tests](../../tests/test_corpus.py). Manifest still has 0 verified documents.
