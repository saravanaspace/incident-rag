# 04: Ingest postmortems into a persistent local index

**What to build:** A repeatable ingestion workflow that fetches the manifest's postmortems, caches their text locally, chunks them with source metadata, and persists them in a local Chroma index without duplication.

**Blocked by:** 01: Scaffold the runnable Python project; 02: Build the shared evidence-grounded answer pipeline; 03: Verify the postmortem corpus

**Status:** resolved

- [x] `make ingest` refuses to ingest when the corpus gate (at least 20 valid manifest entries) is closed.
- [x] Source text is cached locally (keyed by the fetched URL) and is not committed; HTML sources are converted to Markdown.
- [x] Indexed chunks retain title, company, canonical source URL, upstream format, license and license URL (omitted when unknown), discovery URL, fetch URL, and the Markdown hash.
- [x] The Chroma index persists after the process exits and is available to the answer pipeline; it records its embedding model and a mismatch fails clearly.
- [x] Re-running ingestion for unchanged sources does not create duplicates or re-embed them (embeddings run locally); changed sources are replaced and removed sources deleted.
- [x] A run below the 20-document gate reports the counts and does not ingest.

## Answer

Implemented in [`ingest.py`](../../../src/incident_rag/ingest.py) with tests in
[`test_ingest.py`](../../../tests/test_ingest.py) (real Chroma, mocked
embeddings). Against the real corpus, all 26 sources fetch and convert with
hashes matching the manifest (503 chunks). The persistent index records the
configured embedding model; a current `make ingest` run reports 26 unchanged
and does not re-embed them. The setup and workflow are documented in the
[`README`](../../../README.md). Manual API-backed answer checks remain part of
issue 07; ingestion uses local embeddings and needs no API key.

## Comments

- Chia Markdown entries now carry a raw `fetch_url`; their `source_url` is the
  GitHub page used for citations.
- The cache is read and written as bytes: `read_text` normalizes CRLF line
  endings and would change the hash.
