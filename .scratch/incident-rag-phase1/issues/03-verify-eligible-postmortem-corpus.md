# 03: Verify the eligible postmortem corpus

**What to build:** A reviewed manifest of reusable English Markdown postmortems that records the metadata and reuse terms needed to safely enable ingestion.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Each candidate records its title, company, canonical source URL, license, and license URL.
- [x] Each selected document is plain Markdown and has an explicit reuse policy that covers its text.
- [x] Retrieval time and a content hash are recorded for repeatability.
- [x] Ingestion is enabled only when at least 20 eligible documents are verified.
- [x] If fewer than 20 documents qualify, the workflow reports the verified count and candidates without relaxing the gate.

## Comments

- Implemented the manifest schema, validation, and ingestion gate in
  [`corpus.py`](../../../src/incident_rag/corpus.py) with tests in
  [`test_corpus.py`](../../../tests/test_corpus.py). `make verify-corpus` reports
  the verified count and rejected candidates and exits non-zero below 20.
- Populated [`corpus/manifest.json`](../../../corpus/manifest.json) with 30
  Markdown postmortems from
  [Chia-Network/post-mortem](https://github.com/Chia-Network/post-mortem), a
  repository of Chia's own public postmortems licensed Apache-2.0 at repository
  level (its `LICENSE` applies to all files in it). Retrieval time and SHA-256 were
  recorded at fetch. Security-incident and credential/phishing notes were left
  out. `make verify-corpus`: 30 verified, ingestion enabled.
- Caveat: the corpus comes from a single publisher, and the repo has no
  per-file license headers. Other searched sources (Dan Luu's list, awesome
  postmortem lists) have no reuse terms and were excluded.
- User approved relaxing the license requirement for sources discovered from
  Dan Luu's list (the list repo is open; the linked pages are not). Added
  [`discover.py`](../../../src/incident_rag/discover.py) (`make discover-corpus`),
  which records those pages with `user_approved_exception: true`. The manifest is
  now 6 licensed Chia documents plus 21 discovered pages (status pages and a Wikipedia article were reviewed and excluded). Their reuse terms are
  unverified.
