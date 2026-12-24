# 04: Trace corpus verification and Candidate discovery

**What to build:** A corpus maintainer can follow verification or Candidate discovery from its command trace ID, see the Corpus gate outcome and safe discovery counts/reasons, and diagnose failed fetches without collecting source identifiers or changing the reviewed Manifest.

**Blocked by:** 01: Trace a CLI question from start to finish.

**Status:** resolved

- [x] Verification and discovery each produce a correlated root with the approved safe outcomes and exactly one CLI trace ID after recording starts. Direct public workflow calls also get tracing, nesting under an existing operation when present.
- [x] Verification records executed validation and the Corpus gate outcome with safe aggregate counts/reason codes, preserving eligibility rules, reports, return values and existing exit behavior.
- [x] Discovery traces executed list/source fetching, conversion and Candidate persistence as applicable. It distinguishes accepted Candidates, deliberate skips, unusable content and fetch failures with fixed reason codes and aggregate counts.
- [x] Per-Candidate operations use ephemeral per-run ordinals, not titles, company names, source/fetch URLs, source hashes or other document identifiers. A skipped item has an explanatory event without a fabricated executed stage.
- [x] Discovery still writes only unreviewed Candidates and never edits the Manifest, including on rejected output, empty results and fetch failure. Argument-parser failures before workflow initialization retain their existing diagnostics and need not produce a trace.
- [x] Unknown exception payloads, local paths and fetched source text remain excluded. Enabled/disabled and sink-failure modes preserve original results and source-fetch counts, aside from agreed telemetry diagnostics.
- [x] Existing public workflow tests cover a rejected Corpus gate, successful verification, accepted/skipped discovery Candidates, failed fetching and unchanged Manifest contents. Captured INFO/DEBUG JSONL and new warnings contain none of the sentinel source/content/secret/error values.
- [x] Nested verification or fetching does not create duplicate root IDs, duplicate handlers or new network calls. Tests inspect behavior and records without asserting private logger calls.
- [x] Command coverage and safe diagnostic limits are documented; `make test` passes. Any quoted corpus counts come from `make verify-corpus`, not historical documents.

## Answer

- Added traced public workflows and one CLI root for Corpus verification and
  Candidate discovery. Verification preserves the Corpus gate and emits only
  aggregate counts and fixed reason codes. Discovery traces executed fetch,
  conversion and persistence stages, uses ephemeral Candidate ordinals and
  fixed skip reasons, and still writes only separate unreviewed Candidates.
- The public workflow tests cover gate rejection and success, CLI trace IDs,
  accepted/excluded/unusable/fetch-failed Candidates, unchanged reviewed
  Manifest contents on success and failures, telemetry-disabled/sink-failure
  behavior, source-fetch counts and sentinel exclusion from JSONL.
- Verification run: `uv run pytest -q tests/test_discover.py tests/test_corpus.py`
  (62 passed), `uv run mypy src tests` (27 source files), `make test`
  (319 passed and strict mypy), and `make verify-corpus` (gate enabled).
- No live-network discovery smoke test was run; discovery HTTP behavior was
  exercised with offline test doubles. The corpus verification command ran
  locally against the reviewed Manifest.
