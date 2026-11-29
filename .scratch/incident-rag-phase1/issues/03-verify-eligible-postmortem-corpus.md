# 03: Verify the eligible postmortem corpus

**What to build:** A reviewed manifest of reusable English Markdown postmortems that records the metadata and reuse terms needed to safely enable ingestion.

**Blocked by:** None (can start immediately)

**Status:** in-progress (gate implemented; corpus not yet populated)

- [ ] Each candidate records its title, company, canonical source URL, license, and license URL.
- [ ] Each selected document is plain Markdown and has an explicit reuse policy that covers its text.
- [ ] Retrieval time and a content hash are recorded for repeatability.
- [x] Ingestion is enabled only when at least 20 eligible documents are verified.
- [x] If fewer than 20 documents qualify, the workflow reports the verified count and candidates without relaxing the gate.

## Comments

- Implemented the manifest schema, validation, and ingestion gate in
  [`corpus.py`](../../../src/incident_rag/corpus.py) with tests in
  [`test_corpus.py`](../../../tests/test_corpus.py). `make verify-corpus` reports
  the verified count and rejected candidates and exits non-zero below 20.
- The first three criteria remain open: [`corpus/manifest.json`](../../../corpus/manifest.json)
  has no candidates. Each needs a human-reviewed license check (Dan Luu's list is
  only a discovery index), so no documents were claimed eligible. Current
  report: 0 of 20 verified, ingestion disabled.
