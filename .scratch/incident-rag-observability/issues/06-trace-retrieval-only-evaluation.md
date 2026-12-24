# 06: Trace retrieval-only evaluation runs

**What to build:** A maintainer can follow a retrieval-only evaluation from one command trace ID through each Retrieval mode/question and results persistence, with unchanged scoring and no generation or Judge calls. Establish the shared evaluation run structure that answer-level evaluation will extend.

**Blocked by:** 02: Explain retrieval, generation and unsuccessful questions.

**Status:** resolved

- [x] Each retrieval-only evaluation invocation owns one root and exposes one CLI trace ID after recording starts. Nested standalone-capable retrieval reuses that root and emits no extra command IDs.
- [x] Mode/question operations correlate actual shared retrieval stages to the run. Question ordinals are consistent across modes within the invocation; categories and selected Retrieval mode are allowed, while raw questions, unvalidated question IDs and source/User identifiers are not.
- [x] Retrieval-only execution emits no generation/Judge provider spans and makes no such calls. Fixed-reason events describe inapplicable/skipped stages without fabricating work.
- [x] Denials retain the existing retrieval-evaluation treatment, rather than aborting or silently changing scoring. Invalid Manifest, incompatible/missing Index and operational failures have safe stage/root outcomes consistent with the existing evaluation contract.
- [x] Executed results persistence is traced, and write failures remain primary application failures with safe diagnostics rather than false completion. Existing reports, result schemas, scoring metrics, fingerprints, User requirements and exit behavior are unchanged.
- [x] Direct public evaluation calls work without an entry point and nest correctly when invoked under an existing operation. Enabled/disabled and failed-sink behavior follow the shared contract without extra retrieval or provider work.
- [x] Existing evaluation/public pipeline seams test both Retrieval modes, one root with valid parentage, safe ordinals, unchanged scores, denial/error handling, results-write failure and zero generation/Judge calls. Actual captured records remain complete across diagnostic thresholds.
- [x] INFO/DEBUG sentinel checks exclude question text, source metadata, User names, secrets, paths and exception payloads from telemetry and new warnings.
- [x] Retrieval-only trace structure and limitations are documented with the implementation, providing the common run/mode/question contract for 07. `make test` passes; any smoke evaluation states whether it used a real local Index or test doubles.

## Answer

- Added the retrieval-only CLI root, direct public run/comparison roots and
  nested mode/question/retrieval operations. Mode/question records use only
  selected retrieval mode, category and per-run ordinal; skipped answer/Judge
  work uses fixed reasons. Existing access-denial scoring and result formats
  are preserved.
- Results writes now have their own operation. Write failures propagate, are
  recorded as errors and do not produce a success report. Existing pipeline
  retrieval stages remain nested; no generation or Judge calls are made.
- Tests cover both modes and ordinal alignment, one CLI ID and valid parentage,
  score/report compatibility, denied retrieval, invalid Manifest, missing
  Index, invalid eval-set path, result-write failure, no provider calls, and
  enabled/disabled/unavailable telemetry without additional retrieval work.
  INFO and DEBUG checks exclude input, identifiers, paths and error payloads.
- Verification run: `uv run pytest -q tests/test_eval.py` (64 passed) and
  `uv run mypy src tests` (27 source files); final `make test` passed with
  339 tests and strict mypy.
- No live evaluation smoke was run. Tests used a temporary local Chroma Index,
  fake embeddings and no generation/Judge providers.
