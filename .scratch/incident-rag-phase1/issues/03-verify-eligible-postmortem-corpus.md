# 03: Verify the approved postmortem corpus

**What to build:** A reviewed manifest of English postmortems with verified reuse terms or explicitly approved Dan Luu license/HTML exceptions, recording the metadata needed to enable ingestion.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Each candidate records its title, company, canonical source URL, upstream format, and reuse terms or approved-exception provenance. Unknown license fields are null; archive URLs are separate fetch metadata.
- [x] Each selected document is licensed upstream Markdown or a reviewed Dan Luu exception allowing unverified reuse terms and HTML-to-Markdown conversion.
- [x] Retrieval time and the SHA-256 of native or converted Markdown are recorded for repeatability.
- [x] Ingestion is enabled only when at least 20 documents are approved, reporting licensed and exception-approved counts separately.
- [x] If fewer than 20 documents qualify, the workflow reports the counts and candidates without extending the approved exceptions.
- [x] Discovery proposes diverse, unreviewed candidates separately and never overwrites the reviewed manifest or caches source text.

## Answer

- Implemented the manifest schema, validation, and ingestion gate in
  [`corpus.py`](../../../src/incident_rag/corpus.py) with tests in
  [`test_corpus.py`](../../../tests/test_corpus.py). `make verify-corpus` reports
  licensed, approved-exception, and rejected candidates and exits non-zero below
  20 approved documents.
- Validation: `make test` passed all 53 offline tests and strict mypy checks.
  `make verify-corpus` reports 6 licensed Markdown documents, 20 approved
  exceptions, and 26 approved documents; the ingestion gate is enabled.
- Preserved the reviewed set of 26 postmortems from 16 publishers in
  [`corpus/manifest.json`](../../../corpus/manifest.json): 6 licensed Markdown
  sources from
  [Chia-Network/post-mortem](https://github.com/Chia-Network/post-mortem) and 20
  reviewed HTML sources discovered through Dan Luu's list. The smaller licensed
  subset is intentional: it leaves room for diverse examples within the
  20-30-document target. An RFC discovered through that list was excluded
  because it is not an incident postmortem. Original retrieval timestamps and
  content hashes for the retained sources are preserved.
- The Chia repository's Apache-2.0 license covers the selected Markdown files.
  The other sources have unverified reuse terms, recorded as null license fields
  rather than treating the discovery list as a license. Canonical publisher URLs
  are retained for citations; archive snapshots are recorded in `fetch_url`.
- [`discover.py`](../../../src/incident_rag/discover.py) proposes candidates
  round-robin across incident categories with at most two per company. Proposals
  are unapproved and written to a separate, new file; source text is processed
  only in memory. Offline behavior tests are in
  [`test_discover.py`](../../../tests/test_discover.py). Caching and indexing
  remain part of issue 04.

## Comments

- The user explicitly approved retaining the Dan Luu reuse-terms exception and
  HTML-to-Markdown conversion for reviewed linked postmortems. These exceptions
  are documented in the [approved spec](../spec.md); no broader crawling or
  automatic source approval is authorized.
- **Revised 2026-11-30:** license/reuse terms are no longer an eligibility
  criterion (local prototype). The `user_approved_exception` field was removed;
  the gate now only validates metadata and reports entries with a recorded
  license separately from those with unverified reuse terms. The wording above
  describes the original implementation.
