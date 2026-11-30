# 02: Add a validated eval set of about 35 questions

**What to build:** A committed, human-reviewable **eval set** of factual, cross-document and unanswerable questions with known expected source postmortems, and a `make eval` entry point that loads and validates it. The agent drafts the questions by reading the cached corpus; the user reviews the diff. Bundle A.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] A plain committed JSON file holds questions, each with a stable ID, question text, category (`factual`, `cross-document`, `unanswerable`) and the canonical source URLs of its expected postmortems from the manifest.
- [x] Loading validates unique IDs, known categories, expected sources that exist in the manifest, at least one source for factual, at least two for cross-document, and none for unanswerable; malformed input fails with a clear message.
- [x] `make eval` loads the set, validates it and reports the question count and category counts; `ARGS` is forwarded through the Makefile.
- [x] The set contains about 35 questions (roughly 15 factual, 10 cross-document, 10 unanswerable), drafted from the cached corpus using glossary vocabulary, and is ready for user review.
- [x] Validator tests cover each rejection rule, including source cardinality by category and manifest membership. `make test` passes offline.

## Answer

Added `eval/eval_set.json` (35 questions: 15 factual, 10 cross-document, 10 unanswerable), drafted from the cached corpus and ready for user review. `src/incident_rag/eval.py` loads and validates it: unique IDs, known categories, sources present in the manifest, and source cardinality by category (factual ≥1, cross-document ≥2 distinct, unanswerable 0). Malformed input exits 1 with a clear message. `make eval` prints the question and category counts and forwards `ARGS` (for example `ARGS="--path other.json"`).

Verified by `tests/test_eval.py` (each rejection rule, summary output, and the committed set validating against the real manifest) and `make test`, offline. `make eval` reports 35 / 15 / 10 / 10.
