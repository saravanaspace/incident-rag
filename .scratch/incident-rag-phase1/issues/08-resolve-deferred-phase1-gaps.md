# 08: Resolve the deferred Phase 1 gaps

**What to build:** Close the known gaps recorded as deferred in the map: client reuse, per-URL discovery resilience, the 30-document maximum, and the missing domain docs.

**Blocked by:** 07: Document and verify the Phase 1 workflow

**Status:** resolved

- [x] Generation and Chroma clients are reused across questions.
- [x] Discovery catches `OSError` per URL, so one bad URL no longer aborts the run.
- [x] The corpus gate enforces the 30-document maximum as well as the 20-document minimum.
- [x] `GLOSSARY.md` and an ADR for dropping the license restriction exist.

## Answer

- [`pipeline.py`](../../../src/incident_rag/pipeline.py) caches the OpenAI and
  Chroma clients (keyed by factory and settings, so changed configuration gets a
  new client); the embedder was already cached. Test:
  [`test_pipeline.py`](../../../tests/test_pipeline.py).
- [`discover.py`](../../../src/incident_rag/discover.py) now catches `OSError`
  (which covers `URLError`, timeouts, and connection resets). Test:
  [`test_discover.py`](../../../tests/test_discover.py).
- [`corpus.py`](../../../src/incident_rag/corpus.py) enables ingestion only for
  20–30 valid entries; the report states the maximum. The spec and README were
  updated; the committed manifest (26) still passes. Tests:
  [`test_corpus.py`](../../../tests/test_corpus.py).
- Added [`GLOSSARY.md`](../../../GLOSSARY.md) and
  [ADR 0001](../../../docs/adr/0001-drop-license-eligibility-for-local-prototype.md).
- `make test`: 73 tests and strict mypy pass.
