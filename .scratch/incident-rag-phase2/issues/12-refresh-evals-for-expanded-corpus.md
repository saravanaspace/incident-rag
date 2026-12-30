# 12: Refresh evals for the expanded corpus

**What to build:** Update the current evaluation data and tests to cover newly
ingested postmortems, without invalidating historical evaluation records.

**Status:** resolved

- [x] The default eval set includes representative new sources and reclassifies
  questions that are now answerable.
- [x] The original 35-question set is preserved and its historical records still
  match its hash.
- [x] A retrieval-only comparison is recorded for the expanded eval set and
  Chroma index.
- [x] Tests validate new source coverage and the generated retrieval record;
  documentation distinguishes historical and expanded results.

## Answer

Updated the default eval set to 50 questions (27 factual, 14 cross-document,
9 unanswerable). Four previously unanswerable questions (`u01`–`u04`) were
reclassified because their sources are now ingested; they are reissued as
`f16`–`f19` and the old IDs are retired. The set also gains eight new factual
questions (`f20`–`f27`), four cross-document questions (`x11`–`x14`) and three
unanswerable questions (`u11`–`u13`). The original 35-question set is preserved
as `eval/eval_set_original_35.json`, and its two historical result records
remain byte-for-byte compatible.

`eval/baselines/corpus-expanded-retrieval-only.json` records both retrieval
modes on the 3,239-chunk expanded index. All 12 added factual questions
(including the four reclassified) were hits in both modes; all four added
cross-document questions retrieved both expected sources in both modes. The
full answer-level and judge evaluation was not run.

Verified with `make eval ARGS="--retrieval-only --user alice"`,
`uv run python -m incident_rag.eval --validate-only`, and `make test` (364
tests; strict mypy passed).
