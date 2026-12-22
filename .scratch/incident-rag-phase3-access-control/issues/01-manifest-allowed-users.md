# 01: Add `allowed_users` to the corpus manifest

**What to build:** Every manifest entry can list the users allowed to see it, the loader exposes that list, and validation rejects malformed values. Missing or empty means nobody. The existing entries get a reviewed demo assignment. Spec: [spec.md](../spec.md).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] `CandidateDocument` carries `allowed_users` (a tuple of strings); a missing, `null` or empty value loads as no users.
- [x] `find_problems` rejects a value that is not a list of non-empty strings; the document is not silently treated as empty.
- [x] Existing manifest entries gain `allowed_users`: a small demo user set and a few restricted documents, reviewed by the user before commit; `make verify-corpus` still passes and reports the counts.
- [x] Ingestion is unchanged: documents nobody can see are still indexed, and chunk metadata gains nothing.
- [x] Tests in `tests/test_corpus.py` cover valid lists, missing and empty lists loading as deny, and wrong types failing validation. `make test` passes offline.

## Answer

`CandidateDocument` gains `allowed_users: tuple[str, ...]` (default `()`) in `src/incident_rag/corpus.py`. The loader turns a missing, `null` or empty value into `()` and a list into a tuple. A malformed value is kept as-is so `find_problems` reports `allowed_users must be a list of non-empty strings`, which rejects the document in `evaluate_corpus`. `save_manifest` writes the field, so manifests round-trip.

Evidence per criterion:

- Tuple and deny-by-default load: `test_allowed_users_load_as_a_tuple_and_round_trip` and `test_missing_null_or_empty_allowed_users_load_as_nobody` in `tests/test_corpus.py`.
- Malformed values rejected: `test_malformed_allowed_users_fail_validation` (string, int, dict, empty or blank string, non-string or nested items).
- Migration, user-approved: `alice` has all 26 documents; `bob` has all but three Alice-only documents (EU West EC2/EBS/RDS summary, Nov 8 2021 "not running" jobs report, Cloudflare leap second DNS). `test_committed_manifest_gives_alice_everything_and_bob_all_but_three` pins it. `make verify-corpus` still reports 6 licensed, 20 unverified-reuse, 26 approved, ingestion enabled.
- Ingestion unchanged: `src/incident_rag/ingest.py` was not touched and builds chunk metadata from an explicit key list, so it gains no access field; documents nobody can see stay approved and indexed.
- `make test`: 192 passed, mypy clean, offline.
