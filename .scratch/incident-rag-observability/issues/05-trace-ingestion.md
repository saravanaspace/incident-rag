# 05: Trace ingestion and demonstrate idempotency

**What to build:** A corpus maintainer can use one ingestion trace to explain cache use, fetching, chunking, local embedding and Index mutations, including why a second ingestion did no new embedding or writes. Changes and failures are observable without recording Postmortem identities or content.

**Blocked by:** 01: Trace a CLI question from start to finish.

**Status:** resolved

- [x] An ingestion command has one root and one stderr trace ID after recording starts. Direct public ingestion calls get their own root only when no caller context exists; nested checks and shared helpers do not create duplicate roots or print extra IDs.
- [x] Executed verification, Index opening, cache hit/miss, fetch, conversion, chunking, embedding batches and Index addition/replacement/deletion are represented by correlated stages/events as appropriate. Do not add network requests, embedding calls or per-Chunk tracing merely for diagnostics.
- [x] Safe final counts report added, unchanged, removed and drifted Postmortems plus added Chunks. Document operations use ephemeral per-run ordinals; no source URL/hash, title, company, text, embedding or other document identifier is emitted.
- [x] An unchanged second ingestion reports unchanged counts and explanatory skipped-work events without fabricating embedding/write spans. Actual embedding and mutation calls remain consistent with existing idempotency behavior.
- [x] Fetch, cache, embedding and Index failures mark the failing executed stage and enclosing outcome safely while preserving the original exception, summaries and exit behavior. Existing ordering and safeguards, including embedding before destructive replacement, remain intact.
- [x] Manifest validation and the Corpus gate remain unchanged. An ingestion failure or telemetry failure never widens eligibility, changes the reviewed Manifest or introduces a success-shaped fallback.
- [x] Existing ingestion/public workflow tests use temporary stores, fake embeddings and injected fetching to exercise initial ingestion, unchanged rerun, changed/stale documents, content drift and fetch/embedding/write failures. Assertions compare records with actual work and unchanged enabled/disabled application behavior.
- [x] INFO/DEBUG sentinel tests check telemetry and new warnings for prohibited source metadata/content, credentials, paths and exception payloads. Diagnostic thresholds retain lifecycle and skipped-work records.
- [x] Ingestion trace interpretation, idempotency evidence and privacy limits are documented. `make test` passes; the existing ingestion smoke check records honestly whether source fetching and other external dependencies were live or mocked.

## Answer

- Added correlated CLI and direct-call ingestion traces for Corpus validation,
  Index opening, per-document cache/fetch/conversion/chunking, embedding batches
  and Index changes. Final aggregate counts expose added, unchanged, removed,
  drifted and added-Chunk totals without source identifiers or content.
- Tests verify first and unchanged runs against actual embedding/Index work,
  changed and stale document replacement, cache hit/miss, CLI trace IDs,
  telemetry disabled and unavailable behavior, and safely classified fetch,
  cache-lookup, cache-write, embedding and Index-add failures. The embedding
  failure test proves old chunks remain because embedding still precedes deletion.
- Verification run: `uv run pytest -q tests/test_ingest.py tests/test_corpus.py`
  (57 passed), `uv run mypy src tests` (27 source files), and `make test`
  (329 passed and strict mypy).
- No live `make ingest` smoke test was run because it fetches external sources
  and may alter the local index. Ingestion fetch and embedding behavior was
  tested offline with injected fetchers and fake embeddings.
