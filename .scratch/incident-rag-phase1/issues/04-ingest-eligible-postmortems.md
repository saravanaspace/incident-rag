# 04: Ingest eligible postmortems into a persistent local index

**What to build:** A repeatable ingestion workflow that fetches only approved postmortems, caches their text locally, chunks them with source metadata, and persists them in a local Chroma index without duplication.

**Blocked by:** 01: Scaffold the runnable Python project; 02: Build the shared evidence-grounded answer pipeline; 03: Verify the eligible postmortem corpus

**Status:** ready-for-agent

- [ ] `make ingest` refuses to ingest sources that have not passed the corpus approval gate.
- [ ] Approved source text is cached locally and is not committed to version control; approved HTML sources are converted to Markdown.
- [ ] Indexed chunks retain title, company, canonical source URL, upstream format, license and license URL (null when unknown), approved-exception provenance, and any separate fetch URL.
- [ ] The Chroma index persists after the process exits and is available to the answer pipeline.
- [ ] Re-running ingestion for unchanged sources does not create duplicate indexed documents.
- [ ] A run with fewer than 20 approved documents reports verified and exception-approved counts separately and does not ingest.
