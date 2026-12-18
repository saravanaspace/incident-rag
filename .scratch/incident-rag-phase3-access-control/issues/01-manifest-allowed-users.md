# 01: Add `allowed_users` to the corpus manifest

**What to build:** Every manifest entry can list the users allowed to see it, the loader exposes that list, and validation rejects malformed values. Missing or empty means nobody. The existing entries get a reviewed demo assignment. Spec: [spec.md](../spec.md).

**Blocked by:** None (can start immediately)

**Status:** open

- [ ] `CandidateDocument` carries `allowed_users` (a tuple of strings); a missing, `null` or empty value loads as no users.
- [ ] `find_problems` rejects a value that is not a list of non-empty strings; the document is not silently treated as empty.
- [ ] Existing manifest entries gain `allowed_users`: a small demo user set and a few restricted documents, reviewed by the user before commit; `make verify-corpus` still passes and reports the counts.
- [ ] Ingestion is unchanged: documents nobody can see are still indexed, and chunk metadata gains nothing.
- [ ] Tests in `tests/test_corpus.py` cover valid lists, missing and empty lists loading as deny, and wrong types failing validation. `make test` passes offline.
