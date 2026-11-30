# Incident RAG Phase 1 issue map

## Resolved

- [02: Build the shared evidence-grounded answer pipeline](./issues/02-build-shared-answer-pipeline.md)
  - Context: [pipeline implementation](../../src/incident_rag/pipeline.py),
    [focused tests](../../tests/test_pipeline.py).
- [03: Verify the approved postmortem corpus](./issues/03-verify-eligible-postmortem-corpus.md)
  - Context: [gate implementation](../../src/incident_rag/corpus.py),
    [tests](../../tests/test_corpus.py), [manifest](../../corpus/manifest.json),
    [discovery](../../src/incident_rag/discover.py),
    [discovery tests](../../tests/test_discover.py),
    [verification command](../../Makefile), [corpus documentation](../../README.md).
