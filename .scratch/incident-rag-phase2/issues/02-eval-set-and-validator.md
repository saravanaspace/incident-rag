# 02: Add a validated eval set of about 35 questions

**What to build:** A committed, human-reviewable **eval set** of factual, cross-document and unanswerable questions with known expected source postmortems, and a `make eval` entry point that loads and validates it. The agent drafts the questions by reading the cached corpus; the user reviews the diff. Bundle A.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] A plain committed JSON file holds questions, each with a stable ID, question text, category (`factual`, `cross-document`, `unanswerable`) and the canonical source URLs of its expected postmortems from the manifest.
- [ ] Loading validates unique IDs, known categories, expected sources that exist in the manifest, at least one source for factual, at least two for cross-document, and none for unanswerable; malformed input fails with a clear message.
- [ ] `make eval` loads the set, validates it and reports the question count and category counts; `ARGS` is forwarded through the Makefile.
- [ ] The set contains about 35 questions (roughly 15 factual, 10 cross-document, 10 unanswerable), drafted from the cached corpus using glossary vocabulary, and is ready for user review.
- [ ] Validator tests cover each rejection rule, including source cardinality by category and manifest membership. `make test` passes offline.
