# 09: Expand corpus from the full Dan Luu list

**What to build:** Include all viable, distinct postmortems from the curated list, without the prior 30-document or per-company caps.

**Status:** resolved

- [x] The ingestion gate requires at least 20 valid entries and has no upper limit.
- [x] Discovery returns all usable, distinct sources by default, keeps an optional limit, and excludes known non-postmortems.
- [x] Every newly included source has valid metadata and a hash; only unique canonical URLs are added.
- [x] The local index contains the expanded corpus, and a second ingestion leaves it unchanged.
- [x] The approved spec, ADR, README, and issue map reflect the new corpus policy.

## Comments

- The user approved including all viable entries from Dan Luu's list and requested more data and publisher diversity.

## Answer

Added 159 new unique sources from the reviewed discovery batch, bringing the
manifest and local index to 189 documents across 76 company labels (56 labels
were not present in the original 30-document corpus). `make verify-corpus`
reports 189 approved documents: 6 with recorded licenses and 183 with
unverified reuse terms. Two changed source pages were reconciled to their
ingested local-cache hashes and retrieval times.

The first `make ingest` indexed 159 documents (3,240 chunks); the second
reported all 189 unchanged and removed none. `make test` passed (359 tests),
including strict mypy. Manual CLI access checks produced an alice cited answer,
a bob access denial, and a no-user abstention without generation.
