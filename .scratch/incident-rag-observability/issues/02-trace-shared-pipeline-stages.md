# 02: Explain retrieval, generation and unsuccessful questions

**What to build:** A maintainer can follow an Independent question through the shared pipeline in either Retrieval mode and identify which executed stage was slow, denied, skipped or failed. The same stages work for CLI, future UI/evaluation callers and standalone retrieval, without weakening Access control or adding provider work.

**Blocked by:** 01: Trace a CLI question from start to finish.

**Status:** resolved

- [x] Executed access/manifest validation, Index opening, embedding, vector retrieval, distance-only denial classification, keyword search, fusion, generation and response validation appear as correctly parented stages when applicable. Standalone retrieval owns a root; nested calls reuse their caller's trace rather than creating duplicate roots or printing IDs.
- [x] Answered, model-Abstention, no-User Abstention, generic denial, invalid Manifest, missing/incompatible Index, malformed provider response and provider failure paths have the correct root/stage outcomes. With a working captured sink, started stages emit exactly one finish during normal execution and handled unwinding, including cancellation when Python permits it.
- [x] No-User questions still skip embedding and generation. Denials still skip generation and remain generic in both Retrieval modes. Fixed-reason events explain skipped work on enclosing operations; no skipped provider stage is fabricated.
- [x] Denied-source probes remain distance-only, with no additional metadata lookup. Denied-source counts, distances, ranks, identifiers and content never enter telemetry. Returned evidence, generation inputs and access decisions are unchanged.
- [x] Approved aggregate counts, selected Retrieval mode, provider-reported usage and estimated cost are recorded safely. Unknown usage/cost stays null rather than zero. Application-level provider spans include SDK retry time but do not expose individual attempts or alter retry behavior.
- [x] Rate-limit, timeout, connection and other failures use fixed safe codes and numeric HTTP status only when safely available. A failing stage records diagnostic details once; ancestors record outcomes without copying exception payloads. Safe application frame locations contain no locals, source text or absolute paths.
- [x] Public-seam offline tests cover the specified outcomes, both Retrieval modes and all diagnostic thresholds. They inspect emitted records and actual provider-call counts, not private logger calls or exact incidental helper order.
- [x] Sentinel tests prove questions, source/User details, provider bodies, headers/secrets, paths and chained exception text remain absent from telemetry and new warnings at INFO/DEBUG. Existing human-facing error behavior is preserved.
- [x] Deterministic concurrent/nested question tests prove fresh independent IDs, valid parentage, no context contamination and context restoration after failures. These extend existing mocked-provider and access-control test seams rather than creating per-helper seams.
- [x] Pipeline coverage and retry/privacy limitations are documented with the implementation; `make test` passes. Existing question/access-control smoke checks distinguish real provider results from mocked checks.

## Answer

Implemented shared-pipeline tracing and safe skip/outcome reporting for both
retrieval modes, including standalone retrieval roots, access-denial paths,
provider usage/cost, retry-inclusive generation durations, and cancellation-
safe context restoration. Added offline tests for the specified pipeline,
privacy, concurrency and failure cases; updated the README, verification guide
and issue map.

Verification: `uv run pytest -q tests/test_pipeline.py tests/test_access.py`
(100 passed); `make test` (308 passed and strict mypy passed); `git diff --check`
passed. Provider/API calls were mocked; live question and access-control smoke
checks were not run.
